"""Connects the engine with what's on screen.

The windows are a React app in another process. They are sent a section of the
state (SECTIONS) whenever something in it has changed, and send back what the
user does (CALLS). app/shared/protocol.ts is the other side of both.

The rule for what the panel shows: a finished suggestion always wins, and
"looking at..." only fills the gap while there is none. A file that comes in
while the user is busy with another one never interrupts; it waits in line.

Between a click and the call it leads to, things can change. So a call says
what the user was looking at, and if that's gone by now, nothing happens.
"""

import itertools
import os
import sqlite3
import time
from datetime import date, datetime

from lazycat import __version__, system
from lazycat.core import classify, secrets
from lazycat.core.actions import Decision
from lazycat.core.claude import NEEDS_SETTINGS, PROBLEMS
from lazycat.core.engine import Engine, suggested_decision
from lazycat.core.filetypes import describe, format_size, keep_extension, kind_of
from lazycat.core.log import log
from lazycat.core.names import clean_subfolder, name_problem, same_path
from lazycat.core.settings import DEFAULT_MODEL, true_path
from lazycat.loop import Timer

FLASH_SECONDS = 3  # how long a message stays in the status line, unless it takes longer to read
UNDO_SECONDS = 8  # and one that can be undone
RECENT = 6
IN_SIGHT = 6  # files in line that the cat hears about; it never has a use for more

MODELS = (
    (DEFAULT_MODEL, "Sonnet 5", "The one the app was set up with"),
    ("claude-haiku-5-5", "Haiku 5.5", "Fastest and cheapest"),
    ("claude-sonnet-5-6", "Sonnet 5.6", "Newer, same price as Sonnet 5"),
    ("claude-opus-5-6", "Opus 5.6", "Most careful, costs more"),
)

SECTIONS = ("options", "claude", "status", "history", "folders", "duplicates")

# What the windows can ask for, and which method does it
CALLS = {
    "check": "check", "approve": "approve", "skip": "skip", "askAgain": "ask_again",
    "plan": "plan", "approveAll": "approve_all", "undoLast": "undo_last", "undo": "undo",
    "refreshFolders": "refresh_folders", "matchFolders": "match_folders", "history": "entries",
    "scan": "scan", "cancelScan": "cancel_scan", "removeCopies": "remove_copies",
    "setOption": "set_option", "setWatchFolder": "set_watch_folder", "addLibraryFolder": "add_library_folder",
    "removeLibraryFolder": "remove_library_folder", "saveKey": "save_key", "removeKey": "remove_key",
    "checkClaude": "check_claude", "togglePause": "toggle_pause", "rememberPanel": "remember_panel",
    "explainTray": "explain_tray", "mayInterrupt": "may_interrupt",
}


class Controller:
    def __init__(self, settings, store, send, loop):
        """`send(event, data)` tells the windows something. Everything in here
        happens on the thread of `loop`."""
        self.settings, self._store, self._send, self._loop = settings, store, send, loop
        self.engine = Engine(settings, store,
                             lambda event, *args: loop.call_soon(getattr(self, f"_on_{event}"), *args))
        self._stale = set()  # sections that have changed since they were sent
        self._reading, self._ready = {}, {}  # id -> Item, in order of arrival
        self._called = set()  # ids of those the user has been called for
        self._suggestions = itertools.count(1)  # numbers for them; a file that's looked at again gets another
        self._numbers = {}  # id -> number of its suggestion
        self._current = None
        self._busy = set()  # ids the user has answered, not filed yet
        self._batch = 0  # how many were approved at once
        self.paused, self._reachable = False, True
        self._folders, self._missing, self._folder_revision = [], [], 0
        self._flash, self._flash_seconds = "", 0
        self._undoable = []  # history entries the Undo next to the message takes back
        self._undoing, self._undone = set(), {}  # entries still to be undone, and id -> error of those that are through
        self._undo_errors = {}  # history entry id -> why it couldn't be undone
        self._rows, self._history_revision = None, 0  # as stored; None if they have to be read again
        self._history_timer = Timer(loop, self._show_history)
        self._today = date.today()
        self._clock = Timer(loop, self._tick)
        self._scan = {"state": "idle", "done": 0, "total": 0, "groups": [], "files": 0, "onlineOnly": 0, "note": "",
                      "number": 0}
        self._scan_news = {}  # what has changed about it since it was sent
        self._checks = 0  # of the connection to Claude, still under way
        self._flash_timer = Timer(loop, self._end_flash)

    def introduce(self):
        """Send everything, for windows that don't know anything yet."""
        self._scan_news = self._scan
        for section in SECTIONS:
            self._send(section, getattr(self, f"{section}_section")())
        self._scan_news = {}

    def start(self):
        self._on_history()
        self._clock.start(60)
        self.engine.start()
        self._check_once()

    def stop(self):
        self.engine.stop()

    def _touch(self, *sections):
        """These have changed. They are sent once everything that's in line by
        now has been dealt with, so many changes in a row are one update."""
        if not self._stale:
            self._loop.call_soon(self._publish)
        self._stale.update(sections)

    def _publish(self):
        stale, self._stale = self._stale, set()
        for section in SECTIONS:
            if section in stale:
                self._send(section, getattr(self, f"{section}_section")())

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
        self._numbers[item.id] = next(self._suggestions)
        self._update()
        self._touch("claude")  # if it was asked, that may have changed how things stand
        if item.id not in self._called:
            self._called.add(item.id)
            self._loop.call_soon(self._send, "needsAnswer", item.name)  # after the card

    def _on_removed(self, item):
        self._drop(item, "gone")
        self._update()

    def _on_finished(self, item, outcome, entry_id):
        self._busy.discard(item.id)
        if self._batch < 2:
            self._undoable = []
        if outcome.status == "failed" and item.state != "filing":  # it's still waiting for an answer
            self._tell_cat("stumble")
            self._batch = max(0, self._batch - 1)
            self._say("That didn't work")  # the card says why
        else:
            self._drop(item, {"moved": "goal", "deleted": "goal", "skipped": "away"}.get(outcome.status, "gone"))
            if outcome.status == "failed":
                self._say(outcome.error)
            else:
                if entry_id is not None:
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
            text = f"Moved to {last_part(os.path.dirname(outcome.destination))}"
            return text + (", which has a new name now" if outcome.folder_was else "")
        return "Moved to the Recycle Bin" if outcome.status == "deleted" else "Skipped"

    def _on_undone(self, entry_id, error):
        self._undoing.discard(entry_id)
        self._undone[entry_id] = error
        if error:
            self._undo_errors[entry_id] = error  # for the list
            self._on_history()
        if self._undoing:
            return  # one message for all of them
        problems, count = [e for e in self._undone.values() if e], len(self._undone)
        if not problems:
            self._say("Put back where it was" if count == 1 else f"{count} files put back")
        elif count == 1:
            self._say(f"Couldn't undo. {error}")
        else:
            self._say(f"{len(problems)} of {count} couldn't be put back. {problems[0]}")
        self._update()

    def _on_history(self):
        """Dozens of files can be filed within a second. The lists on screen
        follow at a pace that leaves time for everything else."""
        self._rows = None
        if not self._history_timer.active:
            self._history_timer.start(0.2)

    def _on_folders(self, folders, labels):
        self._folders = folders
        self._folder_revision += 1
        self._touch("folders")

    def _on_missing(self, folders):
        self._missing = folders
        self._update()

    def _on_reachable(self, reachable):
        self._reachable = reachable
        self._update()

    def _on_switched(self):
        self._touch("claude")

    def _drop(self, item, how):
        self._reading.pop(item.id, None)
        self._ready.pop(item.id, None)
        self._busy.discard(item.id)
        self._called.discard(item.id)
        self._numbers.pop(item.id, None)
        self._tell_cat("finish", item.id, how)

    # -- deciding what to show ----------------------------------------------

    def _update(self):
        if self._current not in self._ready:
            waiting = [i for i in self._ready if i not in self._busy]
            self._current = waiting[0] if waiting else None
            self.engine.shown = self._current
        self._direct()
        self._touch("status")

    def _in_hand(self):
        """The file to show: the one under review or, if there is none, the one being read."""
        reading = () if self.stranded else self._reading.values()
        return self._ready.get(self._current) or next(iter(reading), None)

    def _tell_cat(self, *message):
        """These are all sent, and in order: to the cat they are a story."""
        self._send("cat", message)

    def _direct(self):
        """Tell the cat how things stand."""
        item = self._in_hand()
        star = item and {"id": item.id, "kind": item.kind, "ready": item.id in self._ready}
        others = ({"id": i.id, "kind": i.kind} for i in (*self._ready.values(), *self._reading.values())
                  if i is not item)
        self._tell_cat("scene", star, list(itertools.islice(others, IN_SIGHT)), self.paused)

    def _say(self, text):
        """A message in the status line. Undo next to it always means that message."""
        self._flash = text
        self._flash_seconds = max(UNDO_SECONDS if self._undoable else FLASH_SECONDS, len(text) / 10)
        self._flash_timer.start(self._flash_seconds)

    def _end_flash(self):
        if self._batch:
            self._flash_timer.start(self._flash_seconds)  # not finished yet
            return
        self._flash, self._undoable = "", []
        self._touch("status")

    @property
    def phase(self):
        if not self.settings.ready:
            return "setup"
        if self._current is not None:
            return "review"
        return "thinking" if self._in_hand() else "idle"

    @property
    def headline(self):
        if self._flash:
            return self._flash
        phase = self.phase
        if phase == "setup":
            return "Hello! Let's get set up"
        if phase == "review":
            return "Found something!"
        if phase == "thinking":
            return f"Looking at {self._in_hand().name}…"
        if not self._reachable or self.stranded:
            return f"Can't find {last_part(self.missing[0] if self._reachable else self.settings.watch_folder)}"
        return "Not watching" if self.paused else "Waiting for a download…"

    @property
    def missing(self):
        """Library folders that aren't there, on an unplugged drive perhaps."""
        return [folder for folder in self._missing if folder in self.settings.library_folders]

    @property
    def stranded(self):
        """Whether that's all of them. Until one is back, new files have to wait."""
        return bool(self._missing) and set(self.settings.library_folders) <= set(self._missing)

    @property
    def waiting(self):
        """Files in line behind the one on the card."""
        return max(0, len(self._ready) + len(self._reading) - 1)

    @property
    def can_undo(self):
        return bool(self._undoable)

    def status_section(self):
        return {
            "phase": self.phase, "text": self.headline,
            "flashing": bool(self._flash),  # whether that's a message that will be gone soon
            "undoable": list(self._undoable), "paused": self.paused, "reachable": self._reachable,
            "missing": self.missing, "stranded": self.stranded, "waiting": self.waiting,
            "sureCount": len(self._sure_ones()), "card": self.card,
        }

    @property
    def card(self):
        """Everything about the file under review, or the one being read."""
        item = self._in_hand()
        if item is None:
            return None
        card = {
            "id": item.id, "name": item.name, "kind": item.kind,
            "about": f"{describe(item.name)} · {format_size(item.size)}", "suggestion": None,
        }
        s = item.suggestion
        if item.id not in self._ready or s is None:
            return card
        folder = s.folder if s.source != "duplicate" or s.folder in self._folders else ""
        folder = folder or (self._folders[0] if self._folders else "")
        return card | {"suggestion": {
            "number": self._numbers[item.id], "busy": item.id in self._busy, "error": item.error,
            "action": {classify.DELETE: "delete", classify.NEW_FOLDER: "new"}.get(s.action, "move"),
            "folder": self._place(folder), "subfolder": s.new_subfolder.replace("\\", "/"), "filename": s.filename,
            "renameTo": s.rename_folder_to, "reason": s.reason, "source": s.source, "sure": s.confident,
            "original": item.original, "originalLabel": self.label(item.original) if item.original else "",
        }}

    def _place(self, path):
        """A folder the way the windows need it. `own` is whether the app made
        it, which is when it may rename it."""
        return {"path": path, "label": self.label(path) if path else "",
                "own": os.path.normcase(path) in self._own_folders()}

    def _own_folders(self):
        try:
            return self._store.own_folders()
        except sqlite3.Error:
            log.exception("Couldn't read which folders are ours")
            return ()

    # -- answers ------------------------------------------------------------

    def check(self, choice):
        """What's wrong with the user's input, by field. Empty if nothing."""
        problems = {}
        if choice["action"] == "delete":
            return problems
        if problem := name_problem(choice["filename"]):
            problems["filename"] = f"The name {problem}."
        # Asking Windows whether it exists could take half a minute, if it's on a
        # network drive that isn't there. The engine does that later.
        if not choice["folder"] or choice["folder"] not in (*self._folders, self._suggested_folder()):
            problems["folder"] = "Pick a folder from the list."
        if choice["action"] == "new":
            _, problem = clean_subfolder(choice["subfolder"])
            if problem:
                problems["subfolder"] = problem
        elif choice["renameTo"].strip() and (problem := name_problem(choice["renameTo"].strip())):
            problems["renameTo"] = f"The folder name {problem}."
        return problems

    def _suggested_folder(self):
        card = self.card
        return card["suggestion"]["folder"]["path"] if card and card["suggestion"] else None

    def approve(self, number, choice):
        """File number `number` the way the user wants it. Returns what's wrong
        with the input, if there is something, like `check`."""
        if self._current is None or number != self._current:
            return {}
        if problems := self.check(choice):
            return problems
        filename = keep_extension(choice["filename"].strip(), self._ready[number].name)
        if choice["action"] == "delete":
            decision = Decision("delete")
        elif choice["action"] == "new":
            decision = Decision("move", choice["folder"], filename,
                                new_subfolder=clean_subfolder(choice["subfolder"])[0])
        else:
            rename = choice["renameTo"].strip()
            if rename == os.path.basename(choice["folder"]):
                rename = ""
            decision = Decision("move", choice["folder"], filename, rename)
        self._answer(number, decision)
        return {}

    def skip(self, number):
        if self._current is not None and number == self._current:
            self._answer(number, Decision("skip"))

    def ask_again(self, number):
        """Another try at getting more than a guess for the file under review."""
        if self._current is not None and number == self._current and number not in self._busy:
            self.engine.look_again(number)

    def _answer(self, number, decision):
        if number in self._busy:
            return
        self._busy.add(number)
        self._ready[number].error = ""
        self.engine.answer(number, decision)
        self._touch("status")

    def _sure_ones(self):
        return [i for i, item in self._ready.items() if item.suggestion.confident and i not in self._busy]

    def plan(self):
        """What "approve all" would do, file by file, for the user to look over."""
        lines = []
        for number in self._sure_ones():
            item = self._ready[number]
            decision = suggested_decision(item)
            if decision.action == "delete":
                name, where = item.name, "Recycle Bin" + (", you already have it" if item.original else "")
            else:
                name, where = decision.filename, self.label(decision.destination)
                if decision.new_subfolder:
                    where = f"New: {where}"
                elif decision.rename_folder_to:
                    where += f", renamed to {decision.rename_folder_to}"
            lines.append({"id": number, "kind": item.kind, "name": name, "where": where})
        return {"files": lines, "remaining": len(self._ready) - len(lines)}

    def approve_all(self, numbers):
        """Approve these files as suggested: the ones on the list the user saw."""
        chosen = [number for number in self._sure_ones() if number in numbers]
        self._batch, self._undoable = len(chosen), []
        self._busy.update(chosen)
        self.engine.answer_as_suggested(chosen)
        self._touch("status")

    def undo_last(self, entries):
        """Take back what the message in the status line was about."""
        chosen = [entry_id for entry_id in self._undoable if entry_id in entries]
        self._undoable = [entry_id for entry_id in self._undoable if entry_id not in entries]
        self._undo(reversed(chosen), ask_again=True)

    def undo(self, entry_id):
        self._undoable = [other for other in self._undoable if other != entry_id]
        self._undo([entry_id])

    def _undo(self, entries, ask_again=False):
        if not self._undoing:
            self._undone = {}
        for entry_id in entries:
            self._undoing.add(entry_id)
            self._undo_errors.pop(entry_id, None)
            self.engine.undo(entry_id, ask_again)
        self._touch("status")

    # -- folders ------------------------------------------------------------

    def label(self, path):
        """A folder as "Documents › Finance", starting at the library folder."""
        return classify.readable(path, [*self.settings.library_folders, self.settings.watch_folder])

    def folders_section(self):
        """A number that changes whenever `match_folders` has something new to say."""
        return {"revision": self._folder_revision}

    def refresh_folders(self):
        """Notice folders the user has made in the meantime."""
        self.engine.refresh_folders()

    def match_folders(self, query):
        """Folders for the picker. Names that begin with what was typed come
        first, then names containing it, then paths containing it."""
        wanted = query.strip().lower().replace("/", "\\")
        ranked = []
        for path in self._folders:
            name = os.path.basename(path).lower()
            if wanted in path.lower():
                ranked.append((not name.startswith(wanted), wanted not in name, len(ranked), path))
        matches = [entry[-1] for entry in (sorted(ranked) if wanted else ranked)]
        ours, roots = self._own_folders(), {os.path.normcase(root) for root in self.settings.library_folders}
        return [{"path": path, "label": self.label(path), "own": os.path.normcase(path) in ours,
                 "short": picker_label(path, query), "parent": self.label(os.path.dirname(path)),
                 "root": os.path.normcase(path) in roots} for path in matches]

    # -- history ------------------------------------------------------------

    def _tick(self):
        self._look_at_the_date()
        self._clock.start(60)

    def _look_at_the_date(self):
        """What was filed today was filed yesterday from midnight on."""
        if date.today() != self._today:
            self._today = date.today()
            self._on_history()

    def _show_history(self):
        self._history_revision += 1
        self._touch("history")

    def _stored(self):
        if self._rows is None:
            try:
                self._rows = self._store.history()
            except sqlite3.Error:
                log.exception("Couldn't read the history")
                self._rows = []
        return self._rows

    def _describe(self, entry):
        source, destination = entry["source"], entry["destination"] or ""
        moved = entry["action"] == "moved"
        shown = destination if moved else source
        return {
            "id": entry["id"], "action": entry["action"], "name": os.path.basename(shown),
            "kind": kind_of(shown), "oldName": os.path.basename(source) if moved and os.path.basename(
                source) != os.path.basename(destination) else "",
            "where": self.label(os.path.dirname(destination)) if moved else
            {"deleted": "Recycle Bin", "skipped": "Left where it was", "failed": "Not moved"}.get(entry["action"], ""),
            "when": when(entry["at"]), "reason": entry["error"] or entry["reason"], "undone": bool(entry["undone"]),
            "undoable": can_be_undone(entry), "problem": self._undo_errors.get(entry["id"], ""),
            "path": source if entry["undone"] or not moved else destination,
        }

    def entries(self):
        """The whole history. That's a lot, so it's only sent to a window that shows it."""
        return [self._describe(entry) for entry in self._stored()]

    @property
    def recent(self):
        return [self._describe(entry) for entry in itertools.islice(filter(can_be_undone, self._stored()), RECENT)]

    def history_section(self):
        return {"recent": self.recent, "revision": self._history_revision}

    # -- duplicates ---------------------------------------------------------

    @property
    def duplicates(self):
        return self._scan

    def duplicates_section(self):
        """Only what's new: the groups can be many, and while scanning a lot happens."""
        news, self._scan_news = self._scan_news, {}
        return news

    def _set_scan(self, **changes):
        self._scan = {**self._scan, **changes}
        self._scan_news = {**self._scan_news, **changes}
        self._touch("duplicates")

    def scan(self):
        if self._scan["state"] != "scanning":
            self._set_scan(state="scanning", done=0, total=0, note="")
            self.engine.scan()

    def cancel_scan(self):
        self.engine.cancel_scan()

    def _on_scan_progress(self, done, total):
        self._set_scan(done=done, total=total)

    def _on_scan_finished(self, groups, files, online_only):
        def show(group):
            surplus = set(group.surplus(self.settings.watch_folder))
            return {"size": group.size, "sizeText": format_size(group.size), "kind": kind_of(group.files[0]),
                    "name": os.path.basename(group.files[0]),
                    "files": [{"path": path, "name": os.path.basename(path), "surplus": path in surplus,
                               "where": self.label(os.path.dirname(path))} for path in group.files]}

        self._set_scan(state="done", files=files, onlineOnly=online_only, groups=[show(group) for group in groups],
                       number=self._scan["number"] + 1)

    def _on_scan_stopped(self, problem):
        # Back to what the scan before found, if there was one.
        self._set_scan(state="done" if self._scan["files"] else "idle", note=problem or "Stopped.",
                       number=self._scan["number"] + 1)

    def remove_copies(self, paths):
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

    def options_section(self):
        s = self.settings
        models = [{"id": m, "name": name, "about": about} for m, name, about in MODELS]
        if s.model not in {m["id"] for m in models}:
            models.insert(0, {"id": s.model, "name": s.model, "about": "From your settings"})
        return {
            "watchFolder": s.watch_folder, "watchLabel": self.label(s.watch_folder),
            "libraryFolders": s.library_folders, "model": s.model, "models": models,
            "theme": s.theme, "popup": s.popup, "hasKey": bool(secrets.read_api_key()), "signIn": s.sign_in,
            "autostart": system.starts_with_windows(), "version": __version__,
        }

    def _save(self, restart_engine):
        self.settings.save()
        if restart_engine:
            self.engine.use(self.settings)
        self._touch("options")
        self._update()

    def set_option(self, name, value):
        if name == "autostart":
            system.start_with_windows(value)
        else:
            setattr(self.settings, {"signIn": "sign_in", "model": "model", "theme": "theme", "popup": "popup"}[name],
                    value)
        self._save(restart_engine=name in ("model", "signIn"))
        if name in ("model", "signIn"):
            self.check_claude()

    def set_watch_folder(self, path):
        if path and not same_path(path, self.settings.watch_folder):
            self.settings.watch_folder = true_path(path)
            self._save(restart_engine=True)

    def add_library_folder(self, path):
        if path and not any(same_path(path, folder) for folder in self.settings.library_folders):
            self.settings.library_folders = [*self.settings.library_folders, true_path(path)]
            self._save(restart_engine=True)
            self._check_once()

    def remove_library_folder(self, path):
        self.settings.library_folders = [f for f in self.settings.library_folders if f != path]
        self._save(restart_engine=True)

    def save_key(self, key):
        """Store the API key. Returns what went wrong."""
        # Copied from an e-mail, it can have a line break in the middle.
        key = "".join(ch for ch in key if "!" <= ch <= "~")
        if not key:
            return "Paste your API key here first."
        problem = self._keep_key(key)
        if not problem:
            self.check_claude()
        return problem

    def remove_key(self):
        """From then on Claude isn't used, even if other programs on this
        computer have a way to. Returns what went wrong."""
        self.settings.sign_in = False
        return self._keep_key("")

    def _keep_key(self, key):
        try:
            secrets.write_api_key(key)
        except OSError:
            log.exception("Couldn't store the API key")
            return "Windows Credential Manager didn't accept the key."
        self._save(restart_engine=True)
        return ""

    def _check_once(self):
        """The first time there are folders to sort into. A missing key should
        be noticed then, and not when the first download needs it."""
        if self.settings.ready and not self._store.get("claude_checked"):
            self._store.set("claude_checked", "1")
            self.check_claude()

    def check_claude(self):
        self._checks += 1
        self._touch("claude")
        self.engine.check_claude()

    def _on_claude_checked(self):
        self._checks -= 1
        self._touch("claude")

    @property
    def claude(self):
        """How the connection to Claude is doing, as far as we know."""
        state = "checking" if self._checks else self.engine.claude_state
        return {"state": state, "needsSettings": state in NEEDS_SETTINGS,
                "text": {"": "", "checking": "Checking…", "ok": "Connected.", **PROBLEMS}[state]}

    def claude_section(self):
        return self.claude

    # -- the windows --------------------------------------------------------

    def toggle_pause(self):
        self.paused = not self.paused
        self.engine.pause(self.paused)
        self._update()

    def remember_panel(self, x, y):
        """Where to put the panel next time."""
        if (self.settings.panel_x, self.settings.panel_y) != (x, y):
            self.settings.panel_x, self.settings.panel_y = x, y
            self.settings.save()

    def explain_tray(self):
        """Whether the user has yet to be told that the app goes on in the tray."""
        if self._store.get("explained_tray"):
            return False
        self._store.set("explained_tray", "1")
        return True

    def may_interrupt(self):
        return system.may_interrupt()


def can_be_undone(entry):
    return entry["action"] in ("moved", "deleted") and bool(entry["destination"]) and not entry["undone"]


def last_part(folder):
    """What a folder is called. For a whole drive, that's its letter."""
    return os.path.basename(folder) or folder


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
