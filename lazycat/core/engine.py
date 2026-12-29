"""Runs everything: files come in from the inbox, get a suggestion, wait for the
user's answer, and are then filed.

The engine knows nothing about the UI. It reports through `post(event, *args)`,
which is called from its own threads:

    added(item)               a file is being looked at, for the first time or once more
    ready(item)               its suggestion is there, waiting for an answer
    removed(item)             the file left the folder by itself
    finished(item, outcome, entry_id)
    undone(entry_id, error)
    folders(paths, labels)    the possible destinations
    history()                 something was added to it or changed
    reachable(bool)           the watched folder went away or came back
    switched()                changed settings are in use from now on
    scan_progress(done, total)
    scan_finished(groups, files, online_only)
    scan_stopped(problem)     by the user, or because of a problem
    copies_removed(paths, errors)
    claude_checked()          see `claude_state` for the result

Every method returns at once; the work happens on the engine's threads.
"""

import json
import os
import queue
import threading
import time
from collections import deque
from dataclasses import asdict, dataclass, field, replace

from lazycat.core import actions, classify, secrets
from lazycat.core.actions import ActionError, Decision
from lazycat.core.claude import Claude, ClaudeError
from lazycat.core.classify import Suggestion
from lazycat.core.filetypes import kind_of
from lazycat.core.inbox import Inbox
from lazycat.core.library import Library
from lazycat.core.log import log
from lazycat.core.names import is_inside, same_path
from lazycat.core.preview import read_preview

READERS = 3
# Suggestions to have ready ahead of the user. After a holiday there may be
# hundreds of files, and most of them can wait until the user gets that far.
AHEAD = 20
_ANSWERS_KEPT = 50


@dataclass
class Item:
    id: int
    path: str
    size: int = 0
    seen: float = field(default_factory=time.monotonic)
    state: str = "waiting"  # waiting, ready, filing
    suggestion: Suggestion | None = None
    original: str = ""  # the identical file already here, if there is one
    decision: Decision | None = None  # the user's answer, once there is one
    error: str = ""  # why filing it failed last time

    @property
    def name(self):
        return os.path.basename(self.path)

    @property
    def kind(self):
        return kind_of(self.path)


class Engine:
    def __init__(self, settings, store, post):
        self.settings, self._store, self._report = replace(settings), store, post
        self._lock = threading.Condition()
        self._items = {}  # id -> Item, in order of arrival
        self._to_read = deque()
        self._jobs = queue.SimpleQueue()
        self._answers = {}  # history entry id -> Item, so that undo can ask again
        self._next_id = 1
        self._running = False
        self._paused = False
        self._folders = None
        self._cancel_scan = threading.Event()
        self._scanning = threading.Lock()
        self._threads = []  # the readers, then the filing thread
        self._errands = []  # threads for a single task
        self._inbox = self._library = self._claude = None

    # -- life cycle ---------------------------------------------------------

    def start(self):
        self._running = True
        self._connect()
        self._watch()
        self._threads = [threading.Thread(target=self._read_files, name=f"reader-{n}", daemon=True)
                         for n in range(READERS)]
        self._threads.append(threading.Thread(target=self._do_jobs, name="filing", daemon=True))
        for thread in self._threads:
            thread.start()

    def stop(self):
        """Finishes the answers in line; everything else is cut short. Nothing
        is reported any more once this has been called."""
        self._running = False
        self._cancel_scan.set()
        with self._lock:
            self._lock.notify_all()
        if not self._threads:
            return
        self._jobs.put(self._close)  # behind any change of settings still under way
        self._jobs.put(None)
        self._threads[-1].join(30)
        for thread in (*self._threads[:-1], *self._errands):
            thread.join(2)

    def _post(self, event, *args):
        if self._running:
            self._report(event, *args)

    def _run_errand(self, task, name):
        self._errands = [thread for thread in self._errands if thread.is_alive()]
        self._errands.append(threading.Thread(target=task, name=name, daemon=True))
        self._errands[-1].start()

    def use(self, settings):
        """Switch to changed settings. Files that only got an offline guess
        are looked at again, because a new key may have fixed the cause."""
        settings = replace(settings)  # a copy, because the caller goes on changing the original

        def switch():
            moved = not same_path(settings.watch_folder, self.settings.watch_folder)
            former = self._claude
            self._inbox.stop()
            self.settings = settings
            self._connect()
            former.close()  # not before: whoever was waiting for it finds the new one and starts over
            with self._lock:
                dropped = list(self._items.values()) if moved else []
                for item in dropped:
                    del self._items[item.id]
                again = [item for item in self._items.values()
                         if item.state == "ready" and item.suggestion.source == "offline"]
                for item in again:
                    item.state = "waiting"
            for item in dropped:
                self._post("removed", item)
            for item in again:
                self._post("added", item)
            with self._lock:
                self._to_read.extend(item.id for item in again)
                self._lock.notify_all()
            self._watch()
            self._post("switched")
        self._jobs.put(switch)

    def _connect(self):
        """The library comes last. Readers check whether it was replaced while
        they were busy, and whoever sees the new one has to see the new Claude."""
        settings = self.settings
        self._claude = Claude(secrets.read_api_key(), settings.model)
        self._library = Library(settings.library_folders, settings.watch_folder, self._store)

    def _watch(self):
        self._inbox = Inbox(self.settings.watch_folder, self._store, self._on_arrived, self._on_gone,
                            self._on_incoming, lambda there: self._post("reachable", there))
        self._inbox.paused = self._paused
        if self.settings.ready:
            self._inbox.start()
            self._jobs.put(self._share_folders)

    def _close(self):
        self._inbox.stop()
        self._claude.close()

    def pause(self, paused):
        self._paused = paused
        if self._inbox:
            self._inbox.paused = paused

    @property
    def claude_state(self):
        return self._claude.state if self._claude else ""

    def check_claude(self):
        def check():
            try:
                self._claude.check()
            finally:
                self._post("claude_checked")
        # By way of the filing thread, so that it follows any change of settings
        # still in line there, but without holding that thread up.
        self._jobs.put(lambda: self._run_errand(check, "check"))

    # -- files coming in ----------------------------------------------------

    def _on_incoming(self):
        if not self._paused:
            self._claude.warm_up()

    def _on_arrived(self, path, saved):
        with self._lock:
            if any(same_path(item.path, path) for item in self._items.values()):
                return  # after a change of settings, the inbox starts over but these are still here
        item = self._restore(path, saved) or Item(0, path)
        try:
            item.size = os.path.getsize(path)
        except OSError:
            return
        self._add(item)

    def _add(self, item):
        with self._lock:
            item.id, self._next_id = self._next_id, self._next_id + 1
            self._items[item.id] = item
            if item.state == "waiting":
                self._to_read.append(item.id)
                self._lock.notify()
        self._post("added", item)
        if item.state == "ready":
            self._post("ready", item)

    def _on_gone(self, path):
        with self._lock:
            item = next((i for i in self._items.values() if same_path(i.path, path)), None)
            if item is None or item.state == "filing":
                return
            del self._items[item.id]
            self._lock.notify()
        self._post("removed", item)

    # -- suggestions --------------------------------------------------------

    def _read_files(self):
        while True:
            with self._lock:
                while self._running and (not self._to_read or self._ready_count() >= AHEAD):
                    self._lock.wait()
                if not self._running:
                    return
                item = self._items.get(self._to_read.popleft())
                library = self._library
            if item is None:
                continue
            try:
                suggestion, original = self._suggest(item)
            except Exception:
                if not os.path.exists(item.path):
                    continue  # the inbox reports it as gone
                log.exception("Couldn't analyse %s", item.path)
                suggestion, original = Suggestion(
                    classify.ASK, "This file couldn't be read, so there's no suggestion.", item.name,
                    source="offline"), ""
            with self._lock:
                if item.id not in self._items:
                    continue
                if library is not self._library:
                    self._to_read.append(item.id)  # settings changed halfway through
                    continue
                item.suggestion, item.original, item.state = suggestion, original, "ready"
            self._remember(item)
            self._post("ready", item)

    def _ready_count(self):
        return sum(item.state == "ready" for item in self._items.values())

    def _suggest(self, item):
        library, claude = self._library, self._claude
        original = library.find_original(item.path, since=item.seen)
        if original:
            return Suggestion(classify.DELETE, "You already have this exact file.", item.name,
                              os.path.dirname(original), source="duplicate"), original
        learned = classify.from_experience(item.name, self._store)
        if learned:
            return learned, ""
        preview = read_preview(item.path)
        folders = library.snapshot(since=item.seen).folders
        labels = self._announce_folders(folders)
        own = self._store.own_folders()
        try:
            answer = claude.ask(classify.build_request(preview, folders, labels, own))
            return classify.read_answer(answer, preview, folders, own), ""
        except ClaudeError as problem:
            return classify.best_guess(preview, item.kind, folders, labels, str(problem)), ""

    def _announce_folders(self, folders):
        labels = classify.folder_labels(folders, self._library.roots)
        if folders != self._folders:
            self._folders = folders
            self._post("folders", folders, labels)
        return labels

    def _share_folders(self):
        self._announce_folders(self._library.snapshot().folders)

    # -- remembering suggestions between runs -------------------------------

    def _remember(self, item, waiting=True):
        """Keep the suggestion with the file, so a restart neither forgets the
        file nor asks Claude again. Offline guesses do get another try."""
        proposal = None
        if waiting:
            proposal = "" if item.suggestion.source == "offline" else json.dumps(
                {"suggestion": asdict(item.suggestion), "original": item.original})
        self._store.db.execute("UPDATE inbox SET proposal=? WHERE name=?", (proposal, item.name))

    @staticmethod
    def _restore(path, saved):
        if not saved:
            return None
        try:
            stored = json.loads(saved)
            suggestion, original = Suggestion(**stored["suggestion"]), stored["original"]
        except (ValueError, KeyError, TypeError):
            return None
        needed = original or suggestion.folder
        if needed and not os.path.exists(needed):
            return None  # things have changed since; look at the file again
        return Item(0, path, state="ready", suggestion=suggestion, original=original)

    # -- answers ------------------------------------------------------------

    def answer(self, item_id, decision):
        with self._lock:
            item = self._items.get(item_id)
            if item is None or item.state != "ready":
                return
            item.state, item.decision = "filing", decision
        self._jobs.put(lambda: self._file(item))

    def answer_as_suggested(self, item_ids):
        for item_id in item_ids:
            with self._lock:
                item = self._items.get(item_id)
            if item and item.suggestion and item.suggestion.confident:
                self.answer(item_id, suggested_decision(item))

    def _file(self, item):
        decision = item.decision
        outcome = actions.carry_out(item.path, decision, self._store, item.original)
        failed = outcome.status == "failed"
        self._library.forget_snapshot()
        entry_id = self._store.record(outcome.status, item.path, outcome.destination,
                                      explain_choice(item, decision, self._library.roots),
                                      outcome.error or None, outcome.folder_was)
        with self._lock:
            if failed and os.path.exists(item.path):
                item.state, item.error = "ready", outcome.error
            else:
                self._items.pop(item.id, None)
                self._answers[entry_id] = item
                while len(self._answers) > _ANSWERS_KEPT:
                    del self._answers[next(iter(self._answers))]
                self._lock.notify()
        if item.state != "ready":
            self._remember(item, waiting=False)
        if outcome.folder_was:
            folder = os.path.dirname(outcome.destination)
            self._folder_renamed(os.path.join(os.path.dirname(folder), outcome.folder_was), folder)
        self._post("finished", item, outcome, entry_id)
        self._post("history")
        if outcome.status == "moved":
            self._share_folders()

    def _folder_renamed(self, old, new):
        """Point whatever is still waiting its turn at the new name. Otherwise
        the next file would bring the old folder back."""
        def follow(plan):
            if not plan or not plan.folder or not is_inside(plan.folder, old):
                return plan
            rename = "" if plan.rename_folder_to == os.path.basename(new) else plan.rename_folder_to
            return replace(plan, folder=new + plan.folder[len(old):], rename_folder_to=rename)

        with self._lock:
            for item in (*self._items.values(), *self._answers.values()):
                item.suggestion, item.decision = follow(item.suggestion), follow(item.decision)

    def undo(self, entry_id, ask_again=False):
        self._jobs.put(lambda: self._undo(entry_id, ask_again))

    def _undo(self, entry_id, ask_again):
        entry = self._store.entry(entry_id)
        if entry is None or entry["undone"]:
            return
        try:
            path = entry["source"] if entry["action"] == "skipped" else actions.undo(entry, self._store)
        except (OSError, ActionError) as problem:
            self._post("undone", entry_id, actions.explain(problem))
            return
        self._store.mark_undone(entry_id)
        self._library.forget_snapshot()
        if entry["folder_was"]:
            folder = os.path.dirname(entry["destination"])
            was = os.path.join(os.path.dirname(folder), entry["folder_was"])
            if os.path.isdir(was) and not os.path.isdir(folder):
                self._folder_renamed(folder, was)
        if same_path(os.path.dirname(path), self.settings.watch_folder):
            try:
                self._inbox.accept(os.path.basename(path))  # or it would look like a new download
            except OSError:
                log.warning("%s vanished right after undo", path)
        self._post("undone", entry_id, "")
        self._post("history")
        item = self._answers.pop(entry_id, None)
        if ask_again and item and os.path.exists(path):
            again = replace(item, path=path, state="ready", decision=None, error="", seen=time.monotonic())
            self._add(again)
            self._remember(again)
        self._share_folders()

    # -- duplicates ---------------------------------------------------------

    def scan(self):
        if self._scanning.acquire(blocking=False):
            self._cancel_scan.clear()
            self._run_errand(self._scan, "scan")

    def cancel_scan(self):
        self._cancel_scan.set()

    def _scan(self):
        try:
            groups, shot = self._library.duplicates(
                lambda done, total: self._post("scan_progress", done, total), self._cancel_scan.is_set)
            result = "scan_finished", groups, shot.files, shot.online_only
            if self._cancel_scan.is_set():
                result = "scan_stopped", ""
        except Exception:
            log.exception("The duplicate scan failed")
            result = "scan_stopped", "The scan didn't work. The log has the details."
        self._scanning.release()  # before reporting, so that the answer to it can be a new scan
        self._post(*result)

    def remove_copies(self, groups):
        """`groups` is a list of (paths to delete, paths to keep)."""
        self._jobs.put(lambda: self._remove_copies(groups))

    def _remove_copies(self, groups):
        removed, errors = [], {}
        for unwanted, kept in groups:
            for path in unwanted:
                try:
                    actions.make_sure_copy_remains(path, kept)
                    binned = actions.recycle(path)
                except (OSError, ActionError) as problem:
                    errors[path] = actions.explain(problem)
                    continue
                removed.append(path)
                self._store.record("deleted", path, binned, f"Same as {kept[0]}")
        self._library.forget_snapshot()
        self._post("copies_removed", removed, errors)
        self._post("history")

    # -- the filing thread --------------------------------------------------

    def _do_jobs(self):
        while (job := self._jobs.get()) is not None:
            try:
                job()
            except Exception:
                log.exception("A job failed")


def suggested_decision(item):
    """What approving the suggestion unchanged means."""
    s = item.suggestion
    if s.action == classify.DELETE:
        return Decision("delete")
    folder = os.path.join(s.folder, s.new_subfolder) if s.new_subfolder else s.folder
    return Decision("move", folder, s.filename, s.rename_folder_to)


def explain_choice(item, decision, roots):
    """The reason to keep in the history."""
    suggestion = item.suggestion
    if decision.action == "skip" or decision == suggested_decision(item) or suggestion.source == "offline":
        return suggestion.reason
    if suggestion.action == classify.DELETE:
        suggested = "deleting it"
    else:
        folder = suggested_decision(item).folder
        suggested = classify.folder_labels([folder], roots)[0]
        if os.path.normcase(folder) == os.path.normcase(decision.folder):
            suggested += f"\\{suggestion.filename}"
    return f"Your choice. The suggestion was {suggested}: {suggestion.reason}"
