"""Connects the engine with what's on screen. QML sees this object as `App`.

The rule for what the panel shows: a finished suggestion always wins, and
"looking at..." only fills the gap while there is none. A file that comes in
while the user is busy with another one never interrupts; it waits in line.
"""

import os
import time
from datetime import datetime

from PySide6.QtCore import Property, QObject, QTimer, Signal, Slot
from PySide6.QtGui import QFontDatabase
from PySide6.QtWidgets import QFileDialog

from lazycat import __version__
from lazycat.core import actions, classify, secrets
from lazycat.core.actions import Decision
from lazycat.core.claude import NEEDS_SETTINGS, PROBLEMS
from lazycat.core.engine import Engine, suggested_decision
from lazycat.core.filetypes import describe, format_size, kind_of
from lazycat.core.log import log
from lazycat.core.names import clean_subfolder, name_problem, same_path
from lazycat.core.paths import data_dir
from lazycat.core.settings import DEFAULT_MODEL, true_path
from lazycat.ui import system
from lazycat.ui.choreography import AWAY, GOAL, GONE, Star
from lazycat.ui.stage import Cat

FLASH_SECONDS = 3  # how long a message stays in the status line
UNDO_SECONDS = 8  # and one that can be undone
MATCHES = 30
RECENT = 6

MODELS = (
    (DEFAULT_MODEL, "Sonnet 5", "The one the app was set up with"),
    ("claude-haiku-5-5", "Haiku 5.5", "Fastest and cheapest"),
    ("claude-sonnet-5-6", "Sonnet 5.6", "Newer, same price as Sonnet 5"),
    ("claude-opus-5-6", "Opus 5.6", "Most careful, costs more"),
)


class Controller(QObject):
    _posted = Signal(str, tuple)
    changed = Signal()  # status, card and counts
    historyChanged = Signal()
    foldersChanged = Signal()
    scanChanged = Signal()
    settingsChanged = Signal()
    claudeChanged = Signal()
    darkChanged = Signal()
    sceneChanged = Signal()
    needsAnswer = Signal()  # a file has just become ready for review
    panelRequested = Signal()
    dashboardRequested = Signal(str)
    quitRequested = Signal()

    def __init__(self, settings, store, parent=None):
        super().__init__(parent)
        self.settings, self._store = settings, store
        self.engine = Engine(settings, store, lambda event, *args: self._posted.emit(event, args))
        self._posted.connect(lambda event, args: getattr(self, f"_on_{event}")(*args))
        self._cat = Cat(self)
        self._reading, self._ready = {}, {}  # id -> Item, in order of arrival
        self._current = None
        self._busy = set()  # ids the user has answered, not filed yet
        self._batch = 0  # how many were approved at once
        self._paused, self._reachable = False, True
        self._folders, self._labels = [], []
        self._flash = ""
        self._undoable = []  # history entries the Undo next to the message takes back
        self._history = []
        self._scan = {"state": "idle", "done": 0, "total": 0, "groups": [], "files": 0, "onlineOnly": 0, "note": ""}
        self._checks = 0  # of the connection to Claude, still under way
        self._system_dark = False
        self._flash_timer = QTimer(self, singleShot=True)
        self._flash_timer.timeout.connect(self._end_flash)

    def start(self):
        self._load_history()
        self.engine.start()
        self._check_once()

    def stop(self):
        self.engine.stop()

    # -- events from the engine ---------------------------------------------

    def _on_added(self, item):
        # After a change of settings it can be one that was on the card already.
        self._ready.pop(item.id, None)
        self._busy.discard(item.id)
        self._reading[item.id] = item
        self._update()

    def _on_ready(self, item):
        if self._reading.pop(item.id, None) is None:
            return  # it left the folder in the meantime
        self._ready[item.id] = item
        self._update()
        self.claudeChanged.emit()  # if it was asked, that may have changed how things stand
        self.needsAnswer.emit()

    def _on_removed(self, item):
        self._drop(item, GONE)
        self._update()

    def _on_finished(self, item, outcome, entry_id):
        self._busy.discard(item.id)
        if self._batch < 2:
            self._undoable = []
        if outcome.status == "failed" and item.state == "ready":
            self._cat.show.stumble()
            self._batch = max(0, self._batch - 1)
            self._say("That didn't work")  # the card says why
        else:
            self._drop(item, {"moved": GOAL, "deleted": GOAL, "skipped": AWAY}.get(outcome.status, GONE))
            if outcome.status == "failed":
                self._say(outcome.error)
            else:
                self._undoable.append(entry_id)
                self._say(self._result_text(outcome))
        if not self._busy:
            self._batch = 0
        self._update()

    def _result_text(self, outcome):
        if self._batch > 1:
            done = self._batch - len(self._busy)
            return f"Done with {done} of {self._batch} files" if self._busy else f"{self._batch} files done"
        if outcome.status == "moved":
            text = f"Moved to {os.path.basename(os.path.dirname(outcome.destination))}"
            return text + (", which has a new name now" if outcome.folder_was else "")
        return "Moved to the Recycle Bin" if outcome.status == "deleted" else "Skipped"

    def _on_undone(self, entry_id, error):
        self._say(f"Couldn't undo. {error}" if error else "Put back where it was")
        self._update()

    def _on_history(self):
        self._load_history()

    def _on_folders(self, folders, labels):
        self._folders, self._labels = folders, labels
        self.foldersChanged.emit()

    def _on_reachable(self, reachable):
        self._reachable = reachable
        self._update()

    def _on_switched(self):
        self.claudeChanged.emit()

    def _drop(self, item, how):
        self._reading.pop(item.id, None)
        self._ready.pop(item.id, None)
        self._busy.discard(item.id)
        self._cat.show.finish(item.id, how)

    # -- deciding what to show ----------------------------------------------

    def _update(self):
        if self._current not in self._ready:
            waiting = [i for i in self._ready if i not in self._busy]
            self._current = waiting[0] if waiting else None
        self._direct()
        self.changed.emit()

    def _direct(self):
        """Tell the cat how things stand."""
        item = self._ready.get(self._current) or next(iter(self._reading.values()), None)
        star = item and Star(item.id, item.kind, item.id in self._ready)
        others = [(i.id, i.kind) for i in (*self._ready.values(), *self._reading.values()) if i is not item]
        self._cat.show.set_scene(star, others, asleep=self._paused)
        self.sceneChanged.emit()

    def _say(self, text):
        """A message in the status line. Undo next to it always means that message."""
        self._flash = text
        self._flash_timer.start(1000 * (UNDO_SECONDS if self._undoable else FLASH_SECONDS))

    def _end_flash(self):
        if self._batch:
            self._flash_timer.start()  # not finished yet
            return
        self._flash, self._undoable = "", []
        self.changed.emit()

    @Property(QObject, constant=True)
    def cat(self):
        return self._cat

    @Property(str, notify=changed)
    def phase(self):
        if not self.settings.ready:
            return "setup"
        if self._current is not None:
            return "review"
        return "thinking" if self._reading else "idle"

    @Property(str, notify=changed)
    def status(self):
        if self._flash:
            return self._flash
        phase = self.phase
        if phase == "setup":
            return "Hello! Let's get set up"
        if phase == "review":
            return "Found something!"
        if phase == "thinking":
            return f"Looking at {next(iter(self._reading.values())).name}…"
        if not self._reachable:
            return f"Can't find {os.path.basename(self.settings.watch_folder)}"
        return "Not watching" if self._paused else "Waiting for a download…"

    @Property(bool, notify=changed)
    def canUndo(self):
        return bool(self._undoable)

    @Property(bool, notify=changed)
    def paused(self):
        return self._paused

    @Property(bool, notify=changed)
    def reachable(self):
        return self._reachable

    @Property(int, notify=changed)
    def waiting(self):
        """Files in line behind the one on the card."""
        return max(0, len(self._ready) + len(self._reading) - 1)

    @Property("QVariantMap", notify=changed)
    def card(self):
        """Everything about the file under review, or the one being read."""
        item = self._ready.get(self._current) or next(iter(self._reading.values()), None)
        if item is None:
            return {}
        card = {
            "id": item.id, "name": item.name, "kind": item.kind,
            "about": f"{describe(item.name)} · {format_size(item.size)}",
        }
        s = item.suggestion
        if item.id not in self._ready or s is None:
            return card
        folder = s.folder if s.source != "duplicate" or s.folder in self._folders else ""
        return card | {
            "busy": item.id in self._busy, "error": item.error,
            "action": {classify.DELETE: "delete", classify.NEW_FOLDER: "new"}.get(s.action, "move"),
            "folder": folder or (self._folders[0] if self._folders else ""),
            "subfolder": s.new_subfolder.replace("\\", "/"), "filename": s.filename, "renameTo": s.rename_folder_to,
            "reason": s.reason, "source": s.source, "sure": s.confident,
            "original": item.original, "originalLabel": self.folderLabel(item.original) if item.original else "",
        }

    # -- answers ------------------------------------------------------------

    @Slot("QVariantMap", result="QVariantMap")
    def check(self, choice):
        """What's wrong with the user's input, by field. Empty if nothing."""
        problems = {}
        if choice["action"] == "delete":
            return problems
        if problem := name_problem(choice["filename"]):
            problems["filename"] = f"The name {problem}."
        if not os.path.isdir(choice["folder"]):
            problems["folder"] = "Pick a folder from the list."
        if choice["action"] == "new":
            _, problem = clean_subfolder(choice["subfolder"])
            if problem:
                problems["subfolder"] = problem
        elif choice["renameTo"].strip() and (problem := name_problem(choice["renameTo"].strip())):
            problems["renameTo"] = f"The folder name {problem}."
        return problems

    @Slot("QVariantMap")
    def approve(self, choice):
        if self._current is None or self.check(choice):
            return
        if choice["action"] == "delete":
            decision = Decision("delete")
        elif choice["action"] == "new":
            decision = Decision("move", os.path.join(choice["folder"], clean_subfolder(choice["subfolder"])[0]),
                                choice["filename"].strip())
        else:
            rename = choice["renameTo"].strip()
            if rename == os.path.basename(choice["folder"]):
                rename = ""
            decision = Decision("move", choice["folder"], choice["filename"].strip(), rename)
        self._answer(self._current, decision)

    @Slot()
    def skip(self):
        if self._current is not None:
            self._answer(self._current, Decision("skip"))

    def _answer(self, item_id, decision):
        if item_id in self._busy:
            return
        self._busy.add(item_id)
        self._ready[item_id].error = ""
        self.engine.answer(item_id, decision)
        self.changed.emit()

    def _sure_ones(self):
        return [i for i, item in self._ready.items() if item.suggestion.confident and i not in self._busy]

    @Property(int, notify=changed)
    def sureCount(self):
        return len(self._sure_ones())

    @Slot(result="QVariantMap")
    def plan(self):
        """What "approve all" would do, file by file, for the user to look over."""
        lines = []
        for number in self._sure_ones():
            item = self._ready[number]
            decision = suggested_decision(item)
            if decision.action == "delete":
                name, where = item.name, "Recycle Bin" + (", you already have it" if item.original else "")
            else:
                name, where = decision.filename, self.folderLabel(decision.folder)
                if item.suggestion.action == classify.NEW_FOLDER:
                    where = f"New: {where}"
            lines.append({"id": number, "kind": item.kind, "name": name, "where": where})
        return {"files": lines, "remaining": len(self._ready) - len(lines)}

    @Slot("QVariantList")
    def approveAll(self, numbers):
        """Approve these files as suggested: the ones on the list the user saw."""
        chosen = [number for number in self._sure_ones() if number in numbers]
        self._batch, self._undoable = len(chosen), []
        self._busy.update(chosen)
        self.engine.answer_as_suggested(chosen)
        self.changed.emit()

    @Slot()
    def undoLast(self):
        for entry_id in reversed(self._undoable):
            self.engine.undo(entry_id, ask_again=True)
        self._undoable = []
        self.changed.emit()

    @Slot(int)
    def undo(self, entry_id):
        self._undoable = [other for other in self._undoable if other != entry_id]
        self.engine.undo(entry_id)

    # -- folders ------------------------------------------------------------

    @Slot(str, result=str)
    def folderLabel(self, path):
        """A folder as "Documents › Finance", starting at the library folder."""
        label = classify.folder_labels([path], [*self.settings.library_folders, self.settings.watch_folder])[0]
        return label.rstrip("\\").replace("\\", " › ")

    @Slot(str, result="QVariantList")
    def matchFolders(self, query):
        """Folders for the picker. Names that begin with what was typed come
        first, then names containing it, then paths containing it."""
        wanted = query.strip().lower().replace("/", "\\")
        ranked = []
        for path in self._folders:
            name = os.path.basename(path).lower()
            if wanted in path.lower():
                ranked.append((not name.startswith(wanted), wanted not in name, len(ranked), path))
        matches = [entry[-1] for entry in (sorted(ranked) if wanted else ranked)[:MATCHES]]
        return [{"path": path, "label": picker_label(path, query), "parent": self.folderLabel(os.path.dirname(path)),
                 "root": any(same_path(path, root) for root in self.settings.library_folders)} for path in matches]

    @Slot(str, result=bool)
    def isOwnFolder(self, path):
        """Whether the app made this folder, which is when it may rename it."""
        return os.path.normcase(path) in self._store.own_folders()

    @Slot(str)
    def reveal(self, path):
        actions.reveal(path)

    # -- history ------------------------------------------------------------

    def _load_history(self):
        self._history = [self._describe(entry) for entry in self._store.history()]
        self.historyChanged.emit()

    def _describe(self, entry):
        source, destination = entry["source"], entry["destination"] or ""
        moved = entry["action"] == "moved"
        shown = destination if moved else source
        return {
            "id": entry["id"], "action": entry["action"], "name": os.path.basename(shown),
            "kind": kind_of(shown), "oldName": os.path.basename(source) if moved and os.path.basename(
                source) != os.path.basename(destination) else "",
            "where": self.folderLabel(os.path.dirname(destination)) if moved else
            {"deleted": "Recycle Bin", "skipped": "Left where it was", "failed": "Not moved"}.get(entry["action"], ""),
            "when": when(entry["at"]), "reason": entry["error"] or entry["reason"], "undone": bool(entry["undone"]),
            "undoable": entry["action"] in ("moved", "deleted") and bool(destination) and not entry["undone"],
            "path": source if entry["undone"] or not moved else destination,
        }

    @Property("QVariantList", notify=historyChanged)
    def history(self):
        return self._history

    @Property("QVariantList", notify=historyChanged)
    def recent(self):
        return [entry for entry in self._history if entry["undoable"]][:RECENT]

    # -- duplicates ---------------------------------------------------------

    @Property("QVariantMap", notify=scanChanged)
    def duplicates(self):
        return self._scan

    def _set_scan(self, **changes):
        self._scan = {**self._scan, **changes}
        self.scanChanged.emit()

    @Slot()
    def scan(self):
        if self._scan["state"] != "scanning":
            self._set_scan(state="scanning", done=0, total=0, note="")
            self.engine.scan()

    @Slot()
    def cancelScan(self):
        self.engine.cancel_scan()

    def _on_scan_progress(self, done, total):
        self._set_scan(done=done, total=total)

    def _on_scan_finished(self, groups, files, online_only):
        self._set_scan(state="done", files=files, onlineOnly=online_only, groups=[
            {"size": group.size, "sizeText": format_size(group.size), "kind": kind_of(group.files[0]),
             "name": os.path.basename(group.files[0]),
             "files": [{"path": path, "name": os.path.basename(path),
                        "where": self.folderLabel(os.path.dirname(path))} for path in group.files]}
            for group in groups])

    def _on_scan_stopped(self, problem):
        # Back to what the scan before found, if there was one.
        self._set_scan(state="done" if self._scan["files"] else "idle", note=problem or "Stopped.")

    @Slot(float, result=str)  # an int would end at 2 GB
    def sizeText(self, size):
        return format_size(int(size))

    @Slot("QVariantList")
    def removeCopies(self, paths):
        """Delete these files, as long as an identical one stays behind."""
        unwanted = set(paths)
        groups = []
        for group in self._scan["groups"]:
            files = [file["path"] for file in group["files"]]
            chosen, kept = [p for p in files if p in unwanted], [p for p in files if p not in unwanted]
            if chosen and kept:
                groups.append((chosen, kept))
        self._set_scan(state="removing")
        self.engine.remove_copies(groups)

    def _on_copies_removed(self, removed, errors):
        gone = set(removed)
        groups = []
        for group in self._scan["groups"]:
            files = [file for file in group["files"] if file["path"] not in gone]
            if len(files) > 1:
                groups.append({**group, "files": files})
        note = f"{len(removed)} {plural(len(removed), 'copy', 'copies')} moved to the Recycle Bin."
        if errors:
            note += f" {len(errors)} stayed: {next(iter(errors.values()))}"
        self._set_scan(state="done", groups=groups, note=note)

    # -- settings -----------------------------------------------------------

    @Property("QVariantMap", notify=settingsChanged)
    def options(self):
        s = self.settings
        models = [{"id": m, "name": name, "about": about} for m, name, about in MODELS]
        if s.model not in {m["id"] for m in models}:
            models.insert(0, {"id": s.model, "name": s.model, "about": "From your settings"})
        return {
            "watchFolder": s.watch_folder, "libraryFolders": s.library_folders, "model": s.model, "models": models,
            "theme": s.theme, "popup": s.popup, "hasKey": bool(secrets.read_api_key()),
            "autostart": system.starts_with_windows(), "version": __version__,
        }

    def _save(self, restart_engine):
        self.settings.save()
        if restart_engine:
            self.engine.use(self.settings)
        self.settingsChanged.emit()
        self._update()

    @Slot(str, "QVariant")
    def setOption(self, name, value):
        if name == "autostart":
            system.start_with_windows(value)
        else:
            setattr(self.settings, name, value)
        self._save(restart_engine=name == "model")
        if name == "model":
            self.checkClaude()
        elif name == "theme":
            self.darkChanged.emit()

    @Slot(str)
    def setWatchFolder(self, path):
        if path and not same_path(path, self.settings.watch_folder):
            self.settings.watch_folder = true_path(path)
            self._save(restart_engine=True)

    @Slot(str)
    def addLibraryFolder(self, path):
        if path and not any(same_path(path, folder) for folder in self.settings.library_folders):
            self.settings.library_folders = [*self.settings.library_folders, true_path(path)]
            self._save(restart_engine=True)
            self._check_once()

    @Slot(str)
    def removeLibraryFolder(self, path):
        self.settings.library_folders = [f for f in self.settings.library_folders if f != path]
        self._save(restart_engine=True)

    @Slot(str, result=str)
    def saveKey(self, key):
        """Store the API key, or remove it if empty. Returns what went wrong."""
        try:
            secrets.write_api_key(key.strip())
        except OSError:
            log.exception("Couldn't store the API key")
            return "Windows Credential Manager didn't accept the key."
        self._save(restart_engine=True)
        if key.strip():
            self.checkClaude()
        return ""

    def _check_once(self):
        """The first time there are folders to sort into. A missing key should
        be noticed then, and not when the first download needs it."""
        if self.settings.ready and not self._store.get("claude_checked"):
            self._store.set("claude_checked", "1")
            self.checkClaude()

    @Slot()
    def checkClaude(self):
        self._checks += 1
        self.claudeChanged.emit()
        self.engine.check_claude()

    def _on_claude_checked(self):
        self._checks -= 1
        self.claudeChanged.emit()

    @Property("QVariantMap", notify=claudeChanged)
    def claude(self):
        """How the connection to Claude is doing, as far as we know."""
        state = "checking" if self._checks else self.engine.claude_state
        return {"state": state, "needsSettings": state in NEEDS_SETTINGS,
                "text": {"": "", "checking": "Checking…", "ok": "Connected.", **PROBLEMS}[state]}

    @Slot(str, str, result=str)
    def pickFolder(self, title, start):
        path = QFileDialog.getExistingDirectory(None, title, start)
        return os.path.normpath(path) if path else ""

    # -- appearance and windows ---------------------------------------------

    def set_system_dark(self, dark):
        self._system_dark = dark
        self.darkChanged.emit()

    @Property(bool, notify=darkChanged)
    def dark(self):
        return self._system_dark if self.settings.theme == "system" else self.settings.theme == "dark"

    @Property(bool, constant=True)
    def animated(self):
        return system.animations_enabled()

    @Property(str, constant=True)
    def iconFont(self):
        modern = "Segoe Fluent Icons"  # Windows 11; the other one comes with 10
        return modern if QFontDatabase.hasFamily(modern) else "Segoe MDL2 Assets"

    @Slot()
    def togglePause(self):
        self._paused = not self._paused
        self.engine.pause(self._paused)
        self._update()

    @Slot(str)
    def openDashboard(self, page):
        self.dashboardRequested.emit(page)

    @Slot()
    def openLogs(self):
        os.startfile(data_dir() / "logs")

    @Slot()
    def quit(self):
        self.quitRequested.emit()


def plural(count, one, many=None):
    return one if count == 1 else many or one + "s"


def when(timestamp):
    then, now = datetime.fromtimestamp(timestamp), datetime.fromtimestamp(time.time())
    days = (now.date() - then.date()).days
    if days == 0:
        return f"{then:%H:%M}"
    if days == 1:
        return f"Yesterday {then:%H:%M}"
    return f"{then:%b} {then.day}" + (f", {then.year}" if then.year != now.year else "")


def picker_label(path, query):
    """A folder as the picker lists it: from the part being typed onwards.

    With "C:\\Users\\Pa" typed, C:\\Users\\Park\\Documents shows as
    "…\\Park\\Documents". With no path typed, only the last part shows."""
    parts = [part for part in path.split("\\") if part]
    typed = len([part for part in query.strip().replace("/", "\\").split("\\") if part]) - 1
    start = typed if 0 < typed < len(parts) else len(parts) - 1
    return path if start <= 0 else "…\\" + "\\".join(parts[start:])
