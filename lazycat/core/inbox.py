"""Watches the downloads folder.

Windows only reports that *something* changed; the folder is then listed and
compared with what was there before. That beats following single events: nothing
gets lost when many files land at once, the renames browsers do at the end of a
download need no special case, and between changes the thread just sleeps.
"""

import ctypes
import os
import sqlite3
import threading
import time
from ctypes import wintypes
from typing import NamedTuple

from lazycat.core.log import log
from lazycat.core.names import is_usable

TEMPORARY = (".tmp", ".crdownload", ".part", ".partial", ".download", ".opdownload", ".aria2", ".!ut")
SETTLE = 0.6  # seconds a file has to stay unchanged before it counts as finished
SETTLE_EMPTY = 3.0
_BREATHER = 0.1  # least time between two looks, however fast changes come in

_HIDDEN_OR_SYSTEM = 0x2 | 0x4
_WATCH_FOR = 0x1 | 0x8 | 0x10  # names, sizes, last write
_INVALID = ctypes.c_void_p(-1).value
_SHARING_VIOLATION = 32

_k32 = ctypes.WinDLL("kernel32", use_last_error=True)
_k32.FindFirstChangeNotificationW.argtypes = [wintypes.LPCWSTR, wintypes.BOOL, wintypes.DWORD]
_k32.FindFirstChangeNotificationW.restype = wintypes.HANDLE
_k32.FindNextChangeNotification.argtypes = [wintypes.HANDLE]
_k32.FindCloseChangeNotification.argtypes = [wintypes.HANDLE]
_k32.CreateEventW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.BOOL, wintypes.LPCWSTR]
_k32.CreateEventW.restype = wintypes.HANDLE
_k32.SetEvent.argtypes = [wintypes.HANDLE]
_k32.CloseHandle.argtypes = [wintypes.HANDLE]
_k32.WaitForMultipleObjects.argtypes = [
    wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE), wintypes.BOOL, wintypes.DWORD]
_k32.WaitForMultipleObjects.restype = wintypes.DWORD
_k32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
                             wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
_k32.CreateFileW.restype = wintypes.HANDLE


class Stamp(NamedTuple):
    born: int
    size: int
    modified: int


class Unsettled(NamedTuple):
    stamp: Stamp
    since: float  # when it last changed
    paused: bool  # whether the app was paused then


def being_written(path):
    """Whether another program still has the file open for writing. A download
    that merely stalled keeps its size, so watching the size isn't enough."""
    handle = _k32.CreateFileW(path, 0x80000000, 0x1 | 0x4, None, 3, 0, None)
    if handle == _INVALID:
        return ctypes.get_last_error() == _SHARING_VIOLATION
    _k32.CloseHandle(handle)
    return False


class Inbox(threading.Thread):
    """Calls, all from this thread:

    arrived(path, saved)  a finished file; `saved` is the unanswered proposal
                          from last time, or "" if there is none
    gone(path)            a file left the folder
    incoming()            a download has started
    reachable(bool)       the folder disappeared or came back
    """

    def __init__(self, folder, store, arrived, gone, incoming, reachable):
        super().__init__(name="inbox", daemon=True)
        self.folder, self._store = folder, store
        self._arrived, self._gone, self._incoming, self._reachable = arrived, gone, incoming, reachable
        self.paused = False
        self._lock = threading.Lock()
        self._known = {}  # name -> Stamp of every file that has been noticed
        self._settling = {}  # name -> Unsettled, for files that aren't finished yet
        self._temporary = set()
        self._stopping = False
        self._wake = None  # an event that ends any waiting; exists while the thread runs

    def stop(self):
        with self._lock:
            self._stopping = True
            if self._wake:
                _k32.SetEvent(self._wake)
        if self.is_alive():
            self.join(5)

    def accept(self, name):
        """Treat a file as already dealt with; used when undo puts it back."""
        with self._lock:
            info = os.stat(os.path.join(self.folder, name))
            stamp = Stamp(info.st_birthtime_ns, info.st_size, info.st_mtime_ns)
            self._settling.pop(name, None)
            self._known[name] = stamp
        self._save({name: stamp})

    # -- thread -------------------------------------------------------------

    def run(self):
        with self._lock:
            self._wake = _k32.CreateEventW(None, False, False, None)
        try:
            self._run()
        finally:
            with self._lock:
                _k32.CloseHandle(self._wake)
                self._wake = None

    def _run(self):
        started = False
        was_reachable = True
        while not self._stopping:
            handle = _k32.FindFirstChangeNotificationW(self.folder, False, _WATCH_FOR)
            available = handle != _INVALID
            if available != was_reachable:
                was_reachable = available
                self._reachable(available)
            if not available:
                self._wait([self._wake], 5000)
                continue
            try:
                started = started or self._start()
                if started:
                    self._watch(handle)
            except Exception:
                log.exception("The inbox watcher hit a problem and is starting over")
                started = False
                self._wait([self._wake], 2000)
            finally:
                _k32.FindCloseChangeNotification(handle)

    @staticmethod
    def _wait(handles, milliseconds):
        array = (wintypes.HANDLE * len(handles))(*handles)
        return _k32.WaitForMultipleObjects(len(handles), array, False, milliseconds)

    def _watch(self, handle):
        while not self._stopping:
            listing = self._list()
            if listing is None:
                return
            self._compare(listing, time.monotonic())
            time.sleep(_BREATHER)
            if self._wait([handle, self._wake], self._patience()) == 0:
                # Re-arm before listing, so changes made meanwhile aren't missed.
                if not _k32.FindNextChangeNotification(handle):
                    return

    def _patience(self):
        if not self._settling:
            return 60_000  # nothing pending; look once a minute in case a network drive kept quiet
        # Look often at first, then ever less at a file some program keeps open.
        waited = time.monotonic() - max(file.since for file in self._settling.values())
        return int(min(10_000, max(100, waited * 50)))

    def _list(self):
        listing, temporary = {}, set()
        try:
            with os.scandir(self.folder) as entries:
                for entry in entries:
                    try:
                        info = entry.stat(follow_symlinks=False)
                        if not entry.is_file(follow_symlinks=False) or info.st_file_attributes & _HIDDEN_OR_SYSTEM:
                            continue
                    except OSError:
                        continue
                    name = entry.name
                    if name.lower().endswith(TEMPORARY):
                        temporary.add(name)
                    elif not name.startswith((".", "~$")) and is_usable(name):
                        listing[name] = Stamp(info.st_birthtime_ns, info.st_size, info.st_mtime_ns)
        except OSError:
            return None
        if temporary - self._temporary:
            self._incoming()
        self._temporary = temporary
        return listing

    def _start(self):
        listing = self._list()
        if listing is None:
            return False
        if self._store.get("inbox_folder") != os.path.normcase(self.folder):
            # First time here. Whatever is already in the folder has been lying
            # around for a while; only what comes next is a new download.
            with self._store.transaction() as db:
                db.execute("DELETE FROM inbox")
                db.executemany("INSERT INTO inbox VALUES(?, ?, ?, ?, NULL)", [(n, *s) for n, s in listing.items()])
                db.execute("INSERT OR REPLACE INTO meta VALUES('inbox_folder', ?)", (os.path.normcase(self.folder),))
            self._known = dict(listing)
            return True
        rows = self._store.db.execute("SELECT * FROM inbox").fetchall()
        self._known = {row["name"]: Stamp(row["born"], row["size"], row["modified"]) for row in rows}
        for row in rows:
            stamp = listing.get(row["name"])
            # One that has changed meanwhile is the first comparison's business.
            if row["proposal"] is not None and stamp and (stamp.size == row["size"] or self.paused):
                self._arrived(os.path.join(self.folder, row["name"]), row["proposal"])
        return True

    def _compare(self, listing, now):
        changed, arrivals = {}, []
        with self._lock:
            departed = {name: self._known.pop(name) for name in self._known.keys() - listing.keys()}
            renamed_from = {stamp: name for name, stamp in departed.items()}
            self._settling = {name: seen for name, seen in self._settling.items() if name in listing}
            for name, stamp in listing.items():
                known = self._known.get(name)
                if known == stamp:
                    continue
                edited = known and known.born == stamp.born
                # With other contents, a file still waiting needs another suggestion.
                if edited and known.size != stamp.size and not self.paused and self._is_waiting(name):
                    edited = False
                if edited or stamp in renamed_from:
                    # Edited or renamed by hand, so not a new download. If it is
                    # still waiting for an answer, ask again under the new name.
                    self._known[name] = changed[name] = stamp
                    if not known and self._is_waiting(renamed_from[stamp]):
                        arrivals.append(name)
                    continue
                if known:  # another file has taken its place
                    departed[name] = self._known.pop(name)
                before = self._settling.get(name)
                if before is None or before.stamp != stamp:
                    self._settling[name] = Unsettled(stamp, now, self.paused)
                elif self._finished(name, stamp, now - before.since):
                    del self._settling[name]
                    self._known[name] = changed[name] = stamp
                    if not before.paused and not self.paused:
                        arrivals.append(name)
        if changed or departed:
            try:
                self._save(changed, departed, arrivals)
            except sqlite3.Error:  # better asked again after a restart than not at all
                log.exception("Couldn't note what's in the inbox")
        for name in departed:
            self._gone(os.path.join(self.folder, name))
        for name in arrivals:
            self._arrived(os.path.join(self.folder, name), "")

    def _finished(self, name, stamp, unchanged_for):
        if stamp.size == 0:
            # Firefox parks an empty file under the final name while the real
            # data goes into a .part file.
            if unchanged_for < SETTLE_EMPTY or any(
                    being_written(os.path.join(self.folder, other)) for other in self._temporary):
                return False
        return unchanged_for >= SETTLE and not being_written(os.path.join(self.folder, name))

    def _is_waiting(self, name):
        row = self._store.db.execute("SELECT proposal FROM inbox WHERE name=?", (name,)).fetchone()
        return row is not None and row["proposal"] is not None

    def _save(self, changed, departed=(), arrivals=()):
        with self._store.transaction() as db:
            db.executemany("DELETE FROM inbox WHERE name=?", [(name,) for name in departed])
            db.executemany(
                "INSERT INTO inbox VALUES(?, ?, ?, ?, NULL) ON CONFLICT(name) DO UPDATE SET "
                "born=excluded.born, size=excluded.size, modified=excluded.modified",
                [(name, *stamp) for name, stamp in changed.items()])
            # Empty rather than NULL: still to be looked at, even after a crash.
            db.executemany("UPDATE inbox SET proposal='' WHERE name=?", [(name,) for name in arrivals])
