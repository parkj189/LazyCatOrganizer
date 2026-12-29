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
    missing(paths)            library folders that can't be found, on an unplugged drive perhaps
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
import sqlite3
import threading
import time
from collections import deque
from dataclasses import asdict, dataclass, field, replace

from lazycat.core import actions, classify, secrets
from lazycat.core.actions import Decision, Outcome
from lazycat.core.claude import PASSING, Claude, ClaudeError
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
CHECK_MISSING = 5  # seconds between two looks for library folders that aren't there
RETRY_FIRST, RETRY_LAST = 60, 900  # and between two tries to get more than a guess out of Claude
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
    trouble: str = ""  # why Claude couldn't help, one of claude.PROBLEMS

    @property
    def name(self):
        return os.path.basename(self.path)

    @property
    def kind(self):
        return kind_of(self.path)


class _NoLibrary(Exception):
    """There are no folders to suggest: the drive with all of them isn't there."""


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
        self.shown = None  # id of the item the user has in front of them
        self._folders, self._missing = ([], []), []  # as announced
        self._announced = 0.0  # when the snapshot those came from was taken
        self._stranded = False  # whether files wait because there is no library
        self._chores = threading.Event()  # wakes the housekeeper
        self._relist = False  # whether it should list the folders again
        self._retry_at, self._retry_after = None, RETRY_FIRST
        self._cancel_scan = threading.Event()
        self._scanning = threading.Lock()
        self._switches = 0  # changes of settings that are still in line
        self._threads = []  # the readers, the housekeeper and, last, the filing thread
        self._errands = []  # threads for a single task
        self._inbox = self._library = self._claude = None

    # -- life cycle ---------------------------------------------------------

    def start(self):
        self._running = True
        self._connect()
        self._watch()
        self._threads = [threading.Thread(target=self._read_files, name=f"reader-{n}", daemon=True)
                         for n in range(READERS)]
        self._threads.append(threading.Thread(target=self._keep_house, name="housekeeper", daemon=True))
        self._threads.append(threading.Thread(target=self._do_jobs, name="filing", daemon=True))
        for thread in self._threads:
            thread.start()

    def stop(self):
        """Finishes the answers in line; everything else is cut short. Nothing
        is reported any more once this has been called."""
        self._running = False
        self._cancel_scan.set()
        self._chores.set()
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

    def _note(self, write, *args):
        """For what the app can do without. A full disk mustn't stop the rest."""
        try:
            write(*args)
        except sqlite3.Error:
            log.exception("Couldn't save %s %s", write.__name__, args)

    def _run_errand(self, task, name):
        self._errands = [thread for thread in self._errands if thread.is_alive()]
        self._errands.append(threading.Thread(target=task, name=name, daemon=True))
        self._errands[-1].start()

    def use(self, settings):
        """Switch to changed settings. Files are looked at again if they only
        got a guess, because a new key may have fixed the cause, or if they were
        to go to a folder that isn't part of the library any more."""
        settings = replace(settings)  # a copy, because the caller goes on changing the original
        with self._lock:
            self._switches += 1

        def switch():
            try:
                self._switch(settings)
            finally:
                with self._lock:
                    self._switches -= 1
        self._jobs.put(switch)

    def _switch(self, settings):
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
            again = [item for item in self._items.values() if item.state == "ready" and (
                item.suggestion.source == "offline" or not self._is_possible(item.suggestion))]
            self._stranded = False
        for item in dropped:
            self._post("removed", item)
        self._look_again(again)
        self._watch()
        self._post("switched")

    def _connect(self):
        """The library comes last. Readers check whether it was replaced while
        they were busy, and whoever sees the new one has to see the new Claude."""
        settings = self.settings
        self._note(self._store.disown, [*settings.library_folders, settings.watch_folder])
        self._claude = Claude(secrets.read_api_key(), settings.model, settings.sign_in)
        self._library = Library(settings.library_folders, settings.watch_folder, self._store)

    def _watch(self):
        self._inbox = Inbox(self.settings.watch_folder, self._store, self._on_arrived, self._on_gone,
                            self._on_incoming, lambda there: self._post("reachable", there))
        self._inbox.paused = self._paused
        if self.settings.ready:
            self._inbox.start()
        self.refresh_folders()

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
                while self._running and (not self._to_read or self._stranded or self._ready_count() >= AHEAD):
                    self._lock.wait()
                if not self._running:
                    return
                item = self._items.get(self._to_read.popleft())
                library = self._library
            if item is None:
                continue
            try:
                suggestion, original, trouble = self._suggest(item)
            except _NoLibrary:
                with self._lock:
                    self._to_read.appendleft(item.id)
                    self._stranded = self._stranded or library is self._library
                self.refresh_folders()
                continue
            except Exception:
                if not os.path.exists(item.path):
                    self._wait_for_folder(item)
                    continue
                log.exception("Couldn't analyse %s", item.path)
                suggestion, original, trouble = Suggestion(
                    classify.ASK, "This file couldn't be read, so there's no suggestion.", item.name,
                    source="offline"), "", ""
            with self._lock:
                if item.id not in self._items:
                    continue
                if library is not self._library:
                    self._to_read.append(item.id)  # settings changed halfway through
                    continue
                item.suggestion, item.original, item.trouble = suggestion, original, trouble
                item.state = "ready"
            self._remember(item)
            self._post("ready", item)
            if trouble:
                self._chores.set()

    def _ready_count(self):
        return sum(item.state == "ready" for item in self._items.values())

    def _wait_for_folder(self, item):
        """The file is gone. If its folder is too, both may come back; otherwise
        the inbox reports it."""
        if not os.path.isdir(os.path.dirname(item.path)):
            with self._lock:
                self._lock.wait(2)
                self._to_read.append(item.id)

    def look_again(self, item_id):
        """Have another try at a file that only got a guess."""
        def again():
            self._claude.try_again()
            with self._lock:
                item = self._items.get(item_id)
            if item:
                item.error = ""
                self._look_again([item])
        self._jobs.put(again)

    def _look_again(self, items):
        """Back to the readers with files that are waiting for an answer."""
        now = time.monotonic()
        with self._lock:
            items = [item for item in items if item.state == "ready" and item.id in self._items]
            for item in items:
                item.state, item.seen = "waiting", now
        for item in items:
            self._post("added", item)
        with self._lock:
            self._to_read.extend(item.id for item in items)
            self._lock.notify_all()

    def _suggest(self, item):
        library, claude = self._library, self._claude
        original = library.find_original(item.path, since=item.seen)
        if original:
            return Suggestion(classify.DELETE, "You already have this exact file.", item.name,
                              os.path.dirname(original), source="duplicate"), original, ""
        learned = classify.from_experience(item.name, self._store, library.roots)
        if learned:
            return learned, "", ""
        shot = library.snapshot(since=item.seen)
        folders, labels = shot.folders, self._announce(library, shot)
        if not folders:
            raise _NoLibrary
        preview = read_preview(item.path)
        own = self._store.own_folders()
        try:
            answer = claude.ask(classify.build_request(preview, folders, labels, own))
            return classify.read_answer(answer, preview, folders, own), "", ""
        except ClaudeError as problem:
            return classify.best_guess(preview, item.kind, folders, labels, str(problem)), "", problem.kind

    def _is_possible(self, suggestion):
        """Whether it names a folder that is part of the library, if it names one."""
        return suggestion.source == "duplicate" or not suggestion.folder or any(
            is_inside(suggestion.folder, root) for root in self._library.roots)

    def _places(self):
        """What the paths shown to the user start from."""
        return [*self._library.roots, self.settings.watch_folder]

    # -- the housekeeper ----------------------------------------------------

    def refresh_folders(self):
        self._relist = True
        self._chores.set()

    def _keep_house(self):
        """Takes care of what can wait a moment, so that filing never has to."""
        while self._running:
            self._chores.wait(self._until_next_chore())
            self._chores.clear()
            try:
                if self._running and (self._relist or any(map(os.path.isdir, self._missing))):
                    self._relist = False
                    library = self._library
                    self._announce(library, library.snapshot())
                if self._running:
                    self._retry_guesses()
            except Exception:
                log.exception("A chore failed")
            time.sleep(0.25)  # so that many changes at once lead to one walk

    def _until_next_chore(self):
        waits = [CHECK_MISSING] if self._missing else []
        if self._retry_at is not None:
            waits.append(max(0, self._retry_at - time.monotonic()))
        return min(waits, default=None)

    def _announce(self, library, shot):
        """Report what has changed about the folders. Returns their labels."""
        labels = classify.folder_labels(shot.folders, library.roots)
        with self._lock:
            if library is self._library and shot.taken > self._announced:
                self._announced = shot.taken
                if self._folders != (shot.folders, labels):
                    self._folders = shot.folders, labels
                    self._post("folders", shot.folders, labels)
                if self._missing != shot.missing:
                    self._missing = shot.missing
                    self._post("missing", shot.missing)
                    self._chores.set()
                if shot.folders and self._stranded:
                    self._stranded = False
                    self._lock.notify_all()
        return labels

    def _retry_guesses(self):
        """Files that came while Claude couldn't be reached only got a guess. Once
        it can, look at them again, but not at the one the user is looking at."""
        with self._lock:
            guesses = [item for item in self._items.values()
                       if item.state == "ready" and item.trouble in PASSING and item.id != self.shown]
        if not guesses:
            self._retry_at = None
        elif self._retry_at is None:
            self._retry_after = RETRY_FIRST
            self._retry_at = time.monotonic() + self._retry_after
        elif time.monotonic() >= self._retry_at:
            self._claude.check()
            if self._claude.state == "ok":
                self._retry_at = None
                self._look_again(guesses)
            else:
                self._retry_after = min(2 * self._retry_after, RETRY_LAST)
                self._retry_at = time.monotonic() + self._retry_after

    # -- remembering suggestions between runs -------------------------------

    def _remember(self, item, waiting=True):
        """Keep the suggestion with the file, so a restart neither forgets the
        file nor asks Claude again. Offline guesses do get another try."""
        proposal = None
        if waiting:
            proposal = "" if item.suggestion.source == "offline" else json.dumps(
                {"suggestion": asdict(item.suggestion), "original": item.original})
        self._note(self._store.save_proposal, item.name, proposal)

    def _restore(self, path, saved):
        if not saved:
            return None
        try:
            stored = json.loads(saved)
            suggestion, original = Suggestion(**stored["suggestion"]), stored["original"]
        except (ValueError, KeyError, TypeError):
            return None
        needed = original or suggestion.folder
        if needed and not os.path.exists(needed) or not self._is_possible(suggestion):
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
        decision, entry_id = item.decision, None
        try:
            entry_id = self._store.begin(item.path, explain_choice(item, decision, self._places()))
            outcome = actions.carry_out(item.path, decision, self._store, self._twins(item) if item.original else None)
        except Exception as problem:
            outcome = Outcome("skipped") if decision.action == "skip" else Outcome("failed", error=_explain(problem))
        if entry_id is not None:
            self._note(self._store.complete, entry_id, outcome.status, outcome.destination, outcome.error,
                       outcome.folder_was, outcome.born)
        self._library.forget_snapshot()
        # If the whole folder is out of reach, the file is probably still in it.
        stays = outcome.status == "failed" and (
            os.path.exists(item.path) or not os.path.isdir(os.path.dirname(item.path)))
        with self._lock:
            if stays:
                item.state, item.error = "ready", outcome.error
            else:
                self._items.pop(item.id, None)
                if entry_id is not None:
                    self._answers[entry_id] = item
                    while len(self._answers) > _ANSWERS_KEPT:
                        del self._answers[next(iter(self._answers))]
                self._lock.notify()
        if not stays:
            self._remember(item, waiting=False)
        if outcome.status == "moved":
            self._original_moved(item.path, outcome.destination)
        if outcome.folder_was:
            folder = os.path.dirname(outcome.destination)
            self._folder_renamed(os.path.join(os.path.dirname(folder), outcome.folder_was), folder)
        self._post("finished", item, outcome, entry_id)
        self._post("history")
        if stays and outcome.outdated:
            self._look_again([item])
        if decision.new_subfolder or outcome.folder_was:
            self.refresh_folders()

    def _twins(self, item):
        """Where a file identical to this one should be. The one it was compared
        with may have been filed or renamed since."""
        yield item.original
        if original := self._library.find_original(item.path):
            yield original

    def _original_moved(self, old, new):
        """Of two identical downloads, the first has just been filed."""
        with self._lock:
            for item in self._items.values():
                if item.original and same_path(item.original, old):
                    item.original = new
                    item.suggestion = replace(item.suggestion, folder=os.path.dirname(new))

    def _folder_renamed(self, old, new):
        """Point whatever is still waiting its turn at the new name. Otherwise
        the next file would bring the old folder back."""
        def follow(plan):
            if not plan or not plan.folder:
                return plan
            if is_inside(plan.folder, old):
                rename = "" if plan.rename_folder_to == os.path.basename(new) else plan.rename_folder_to
                return replace(plan, folder=new + plan.folder[len(old):], rename_folder_to=rename)
            planned = os.path.join(plan.folder, plan.new_subfolder)
            if plan.new_subfolder and is_inside(planned, old):  # it was still to be made then
                rest = planned[len(old):].strip("\\")
                kind = {} if rest or isinstance(plan, Decision) else {"action": classify.MOVE}
                return replace(plan, folder=new, new_subfolder=rest, **kind)
            return plan

        with self._lock:
            for item in (*self._items.values(), *self._answers.values()):
                item.suggestion, item.decision = follow(item.suggestion), follow(item.decision)

    def undo(self, entry_id, ask_again=False):
        self._jobs.put(lambda: self._undo(entry_id, ask_again))

    def _undo(self, entry_id, ask_again):
        try:
            entry = self._store.entry(entry_id)
            if entry is None or entry["undone"]:
                self._post("undone", entry_id, "")
                return
            self._store.mark_undone(entry_id)  # if this doesn't work, better leave the file where it is
        except sqlite3.Error as problem:
            self._post("undone", entry_id, _explain(problem))
            return
        try:
            path = entry["source"] if entry["action"] == "skipped" else actions.undo(entry, self._store)
        except Exception as problem:
            self._note(self._store.mark_undone, entry_id, False)
            self._post("undone", entry_id, _explain(problem))
            return
        self._library.forget_snapshot()
        if entry["folder_was"]:
            folder = os.path.dirname(entry["destination"])
            was = os.path.join(os.path.dirname(folder), entry["folder_was"])
            if os.path.isdir(was) and not os.path.isdir(folder):
                self._folder_renamed(folder, was)
        if same_path(os.path.dirname(path), self.settings.watch_folder):
            try:
                self._inbox.accept(os.path.basename(path))  # or it would look like a new download
            except (OSError, sqlite3.Error):
                log.warning("Couldn't tell the inbox about %s", path, exc_info=True)
        self._post("undone", entry_id, "")
        self._post("history")
        item = self._answers.pop(entry_id, None)
        if ask_again and item and os.path.exists(path):
            again = replace(item, path=path, state="ready", decision=None, error="", seen=time.monotonic())
            self._add(again)
            self._remember(again)
        self.refresh_folders()

    # -- duplicates ---------------------------------------------------------

    def scan(self):
        if self._scanning.acquire(blocking=False):
            self._cancel_scan.clear()
            self._run_errand(self._scan, "scan")

    def cancel_scan(self):
        self._cancel_scan.set()

    def _scan(self):
        while self._switches and not self._cancel_scan.wait(0.05):
            pass  # which folders to search has just been changed
        library = self._library
        try:
            groups, shot = library.duplicates(
                lambda done, total: self._post("scan_progress", done, total), self._cancel_scan.is_set)
            self._announce(library, shot)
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
                    twin = actions.make_sure_copy_remains(path, kept)
                    entry_id = self._store.begin(path, f"Same as {classify.readable(twin, self._places())}")
                    binned = actions.recycle(path)
                except Exception as problem:
                    errors[path] = _explain(problem)
                    continue
                removed.append(path)
                self._note(self._store.complete, entry_id, "deleted", binned)
        self._library.forget_snapshot()
        self._post("copies_removed", removed, errors)
        self._post("history")

    # -- the filing thread --------------------------------------------------

    def _do_jobs(self):
        self._note(actions.remove_half_copy, self._store)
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
    return Decision("move", s.folder, s.filename, s.rename_folder_to, s.new_subfolder)


def explain_choice(item, decision, roots):
    """The reason to keep in the history."""
    suggestion = item.suggestion
    if decision.action == "skip" or decision == suggested_decision(item) or suggestion.source == "offline":
        return suggestion.reason
    if suggestion.action == classify.DELETE:
        suggested = "deleting it"
    else:
        folder = suggested_decision(item).destination
        same = os.path.normcase(folder) == os.path.normcase(decision.destination)
        suggested = classify.readable(os.path.join(folder, suggestion.filename) if same else folder, roots)
    return f"Your choice. The suggestion was {suggested}: {suggestion.reason}"


def _explain(problem):
    """For the user. What nobody expected goes to the log in full."""
    if isinstance(problem, actions.EXPECTED):
        return actions.explain(problem)
    log.error("Unexpected problem", exc_info=problem)
    return "Something went wrong. The log has the details."
