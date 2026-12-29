"""The folders files get sorted into, and finding identical files among them.

Nothing is indexed ahead of time. Windows hands back sizes and dates while
listing a folder, so walking thousands of files costs milliseconds, and a
fresh walk can't be out of date. Contents are only read when two files have
exactly the same size:

    new download   compared byte for byte with same-sized files, stopping at
                   the first difference
    full scan      same size -> same first and last 16 KB -> same whole-file
                   digest, each step only for the files the last one left over
"""

import os
import threading
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

import xxhash

from lazycat.core.log import log
from lazycat.core.names import is_inside, same_path

FOLDER_DEPTH = 3  # how deep to look for destination folders
FOLDER_LIMIT = 500  # how many of them to consider

_SKIP_DIRS = {"node_modules", "__pycache__", "$recycle.bin", "system volume information", "venv"}
_HIDDEN_OR_SYSTEM = 0x2 | 0x4
# OneDrive files that aren't on this PC. Reading one would download it.
_ONLINE_ONLY = 0x1000 | 0x40000 | 0x400000

_EDGE = 16 * 1024  # bytes read from each end for the quick digest
_CHUNK = 1024 * 1024
_READERS = 8


@dataclass
class Snapshot:
    folders: list[str] = field(default_factory=list)
    by_size: dict[int, list[str]] = field(default_factory=lambda: defaultdict(list))
    modified: dict[str, int] = field(default_factory=dict)
    files: int = 0
    online_only: int = 0
    taken: float = 0.0


@dataclass(frozen=True)
class DuplicateGroup:
    size: int
    files: tuple[str, ...]  # the one worth keeping comes first

    @property
    def wasted(self):
        return self.size * (len(self.files) - 1)


def take_snapshot(library_folders, inbox):
    """Walk every folder once, collecting destinations and file sizes together.

    Folders inside the inbox are left out: something unpacked there belongs
    together, and its files have identical twins for good reasons. That changes
    if the user makes the inbox a library folder as well."""
    shot = Snapshot(taken=time.monotonic())
    closed = None if any(same_path(folder, inbox) for folder in library_folders) else inbox
    roots = _without_nested([folder for folder in library_folders if os.path.isdir(folder)])
    by_depth = [list(roots)] + [[] for _ in range(FOLDER_DEPTH)]
    walk = list(roots)
    if os.path.isdir(inbox) and not any(is_inside(inbox, root) for root in roots):
        walk.append(inbox)

    for root in walk:
        stack = [(root, 0)]
        while stack:
            current, depth = stack.pop()
            files_only = closed is not None and same_path(current, closed)
            try:
                entries = os.scandir(current)
            except OSError:
                continue
            with entries:
                for entry in entries:
                    try:
                        info = entry.stat(follow_symlinks=False)
                        if entry.name[0] in ".~" or info.st_file_attributes & _HIDDEN_OR_SYSTEM:
                            continue
                        if entry.is_dir(follow_symlinks=False):
                            if files_only or entry.name.lower() in _SKIP_DIRS or entry.is_junction():
                                continue
                            stack.append((entry.path, depth + 1))
                            if depth < FOLDER_DEPTH and not (closed and same_path(entry.path, closed)):
                                by_depth[depth + 1].append(entry.path)
                        elif not entry.is_symlink():
                            shot.files += 1
                            if info.st_file_attributes & _ONLINE_ONLY:
                                shot.online_only += 1
                            elif info.st_size:
                                shot.by_size[info.st_size].append(entry.path)
                                shot.modified[entry.path] = info.st_mtime_ns
                    except OSError:
                        continue

    # Shallow folders first, so one deep tree can't crowd out the others.
    folders = [folder for level in by_depth for folder in sorted(level, key=str.lower)]
    shot.folders = sorted(folders[:FOLDER_LIMIT], key=str.lower)
    if len(folders) > FOLDER_LIMIT:
        log.info("%d folders found, considering the %d nearest the top", len(folders), FOLDER_LIMIT)
    return shot


def _without_nested(folders):
    """Drop folders that sit inside another one, or every file in them would be
    seen twice and look like its own duplicate."""
    unique = list({os.path.normcase(folder): folder for folder in folders}.values())
    return [f for f in unique if not any(other != f and is_inside(f, other) for other in unique)]


def identical(a, b):
    """Whether two different files hold exactly the same bytes. One file reached
    through two paths (a hard link, say) is not its own duplicate."""
    if os.path.samefile(a, b):
        return False
    with open(a, "rb", buffering=0) as first, open(b, "rb", buffering=0) as second:
        if os.fstat(first.fileno()).st_size != os.fstat(second.fileno()).st_size:
            return False
        step = 64 * 1024  # most different files differ early; read little until they don't
        while True:
            block = first.read(step)
            if block != second.read(step):
                return False
            if not block:
                return True
            step = _CHUNK


def _digest(path, whole):
    try:
        with open(path, "rb", buffering=0) as file:
            digest = xxhash.xxh3_128()
            if whole:
                while block := file.read(_CHUNK):
                    digest.update(block)
            else:
                digest.update(file.read(_EDGE))
                if os.fstat(file.fileno()).st_size > _EDGE:
                    file.seek(-_EDGE, os.SEEK_END)
                    digest.update(file.read(_EDGE))
            return digest.digest()
    except OSError:
        return None


class Library:
    def __init__(self, folders, inbox, store):
        self.roots, self.inbox, self._store = list(folders), inbox, store
        self._lock = threading.Lock()
        self._latest = None

    def snapshot(self, since=None):
        """A walk that started at `since` (time.monotonic) or later; by default,
        a new one. Files that arrive together can share one walk this way."""
        since = time.monotonic() if since is None else since
        with self._lock:
            if self._latest is None or self._latest.taken < since:
                self._latest = take_snapshot(self.roots, self.inbox)
            return self._latest

    def forget_snapshot(self):
        with self._lock:
            self._latest = None

    def find_original(self, path, since=None):
        """A file identical to `path` that was already here, or None. Pass the
        time `path` arrived as `since`: every file that came before it is then
        sure to be part of the comparison."""
        size, modified = os.path.getsize(path), os.stat(path).st_mtime_ns
        if not size:
            return None
        twins = [p for p in self.snapshot(since).by_size.get(size, ()) if not same_path(p, path)]
        for candidate in sorted(twins, key=lambda p: is_inside(p, self.inbox)):
            try:
                # Of two copies in the inbox only the later one is the
                # duplicate. Otherwise each would be reported as a copy of the
                # other, and approving both would delete the file altogether.
                if is_inside(candidate, self.inbox) and not self._was_first(candidate, path, modified):
                    continue
                if identical(path, candidate):
                    return candidate
            except OSError:
                continue
        return None

    @staticmethod
    def _was_first(candidate, path, modified):
        mine, theirs = os.stat(path), os.stat(candidate)
        return (theirs.st_birthtime_ns, theirs.st_mtime_ns, candidate) < (mine.st_birthtime_ns, modified, path)

    def duplicates(self, progress=lambda done, total: None, cancelled=lambda: False):
        """Every group of identical files. Digests are remembered, so scanning
        again only reads files that changed. Returns (groups, snapshot)."""
        shot = self.snapshot()
        suspects = {size: files for size, files in shot.by_size.items() if len(files) > 1}
        known = {row["path"]: row for row in self._store.db.execute("SELECT * FROM digests")}
        quick, whole = {}, {}
        for size, files in suspects.items():
            for path in files:
                row = known.get(path)
                if row and row["size"] == size and row["modified"] == shot.modified[path]:
                    quick[path] = row["quick"]
                    if row["whole"]:
                        whole[path] = row["whole"]

        with ThreadPoolExecutor(_READERS, "digest") as readers:
            def fill(into, paths, read_whole):
                todo = [path for path in paths if path not in into]
                for done, (path, digest) in enumerate(
                        zip(todo, readers.map(lambda p: None if cancelled() else _digest(p, read_whole), todo)), 1):
                    if digest:
                        into[path] = digest
                    if done % 50 == 0 or done == len(todo):
                        progress(done, len(todo))

            fill(quick, [path for files in suspects.values() for path in files], False)
            alike = defaultdict(list)
            for size, files in suspects.items():
                for path in files:
                    if path in quick:
                        alike[size, quick[path]].append(path)
            # Up to two edges' worth of bytes, the quick digest already saw everything.
            for (size, digest), files in alike.items():
                if size <= 2 * _EDGE:
                    whole.update(dict.fromkeys(files, digest))
            fill(whole, [path for files in alike.values() if len(files) > 1 for path in files], True)
        if cancelled():
            return [], shot

        self._remember(suspects, shot, quick, whole, known)
        same = defaultdict(list)
        for (size, _), files in alike.items():
            for path in files:
                if len(files) > 1 and path in whole:
                    same[size, whole[path]].append(path)
        groups = [DuplicateGroup(size, files) for (size, _), paths in same.items()
                  if len(files := self._distinct(paths, shot)) > 1]
        return sorted(groups, key=lambda group: -group.wasted), shot

    def _distinct(self, paths, shot):
        """Drop second names for the same file, and put the best keeper first:
        filed copies before ones still in the inbox, then the oldest."""
        by_identity = {}
        for path in sorted(paths, key=lambda p: (is_inside(p, self.inbox), shot.modified[p], len(p), p)):
            try:
                info = os.stat(path)
            except OSError:
                continue
            by_identity.setdefault((info.st_dev, info.st_ino), path)
        return tuple(by_identity.values())

    def _remember(self, suspects, shot, quick, whole, known):
        current = {path for files in suspects.values() for path in files}
        rows = [(path, size, shot.modified[path], quick[path], whole.get(path))
                for size, files in suspects.items() for path in files if path in quick]
        fresh = [row for row in rows if tuple(known.get(row[0]) or ()) != row]
        with self._store.transaction() as db:
            db.executemany("INSERT OR REPLACE INTO digests VALUES(?, ?, ?, ?, ?)", fresh)
            db.executemany("DELETE FROM digests WHERE path=?", [(path,) for path in known if path not in current])
