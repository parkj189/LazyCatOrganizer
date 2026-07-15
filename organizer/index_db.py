"""Persistent index of file hashes under the user's ROOT_FOLDERS, stored in
a small SQLite database. This is what lets LazyOrganizer recognize files
that already existed before it ever ran (or before a given download
arrived), instead of only comparing against whatever it happens to have
seen since it started - and it powers the "Find Duplicate Files" scan,
which looks for duplicates already sitting in the library, not just in
newly downloaded files."""

import contextlib
import hashlib
import os
import sqlite3
import threading

from organizer.config import LOG_DIR

DB_PATH = os.path.join(LOG_DIR, "file_index.db")

HASH_CHUNK_SIZE = 65536
MAX_INDEXED_FILES = 100_000

JUNK_DIR_NAMES = {
    ".git", "node_modules", "__pycache__", "$RECYCLE.BIN",
    "System Volume Information", ".venv", "venv",
}

_lock = threading.Lock()


def hash_file(path):
    hasher = hashlib.sha256()
    try:
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(HASH_CHUNK_SIZE), b""):
                hasher.update(chunk)
    except OSError:
        return None
    return hasher.hexdigest()


@contextlib.contextmanager
def _connection():
    os.makedirs(LOG_DIR, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    try:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS files ("
            "path TEXT PRIMARY KEY, size INTEGER, mtime REAL, hash TEXT)"
        )
        conn.execute("CREATE INDEX IF NOT EXISTS idx_files_hash ON files(hash)")
        yield conn
        conn.commit()
    finally:
        conn.close()


def upsert(path, size, mtime, file_hash):
    with _lock, _connection() as conn:
        conn.execute(
            "INSERT INTO files (path, size, mtime, hash) VALUES (?, ?, ?, ?) "
            "ON CONFLICT(path) DO UPDATE SET size=excluded.size, "
            "mtime=excluded.mtime, hash=excluded.hash",
            (path, size, mtime, file_hash),
        )


def remove(path):
    with _lock, _connection() as conn:
        conn.execute("DELETE FROM files WHERE path = ?", (path,))


def find_by_hash(file_hash, exclude_path=None):
    """The first still-existing indexed file with this hash, other than
    exclude_path. None if there's no known match."""
    with _lock, _connection() as conn:
        rows = conn.execute("SELECT path FROM files WHERE hash = ?", (file_hash,)).fetchall()
    for (path,) in rows:
        if exclude_path and os.path.abspath(path) == os.path.abspath(exclude_path):
            continue
        if os.path.exists(path):
            return path
    return None


def find_duplicate_groups():
    """All sets of 2+ indexed files that share identical content, keyed by
    hash. Entries for files that have since disappeared are pruned."""
    with _lock, _connection() as conn:
        rows = conn.execute(
            "SELECT hash, path FROM files WHERE hash IS NOT NULL ORDER BY hash"
        ).fetchall()

    groups = {}
    stale = []
    for file_hash, path in rows:
        if os.path.exists(path):
            groups.setdefault(file_hash, []).append(path)
        else:
            stale.append(path)

    if stale:
        with _lock, _connection() as conn:
            conn.executemany("DELETE FROM files WHERE path = ?", [(p,) for p in stale])

    return {h: paths for h, paths in groups.items() if len(paths) > 1}


def _iter_indexable_files(root_folders):
    scanned = 0
    for root in root_folders:
        if not os.path.isdir(root):
            continue
        stack = [root]
        while stack:
            if scanned >= MAX_INDEXED_FILES:
                return
            current = stack.pop()
            try:
                entries = os.scandir(current)
            except OSError:
                continue
            with entries:
                for entry in entries:
                    if scanned >= MAX_INDEXED_FILES:
                        return
                    if entry.name.startswith(".") or entry.name in JUNK_DIR_NAMES:
                        continue
                    try:
                        if entry.is_dir(follow_symlinks=False):
                            stack.append(entry.path)
                            continue
                        if entry.is_file(follow_symlinks=False):
                            scanned += 1
                            yield entry.path
                    except OSError:
                        continue


def rebuild_index(root_folders, on_progress=None):
    """Walk every file under root_folders and (re)hash any that are new or
    changed since the last time this ran, so already-existing files (ones
    downloaded long before LazyOrganizer was watching) end up known too.
    Cheap to call again later - unchanged files are skipped using their
    size+mtime as a fingerprint, so only new/changed files get re-hashed.
    Returns the number of files (re)hashed."""
    with _lock, _connection() as conn:
        known = {
            path: (size, mtime)
            for path, size, mtime in conn.execute("SELECT path, size, mtime FROM files")
        }

    seen_paths = set()
    rehashed = 0
    for path in _iter_indexable_files(root_folders):
        seen_paths.add(path)
        try:
            stat = os.stat(path)
        except OSError:
            continue

        fingerprint = (stat.st_size, stat.st_mtime)
        if known.get(path) == fingerprint:
            continue

        file_hash = hash_file(path)
        if file_hash is None:
            continue
        upsert(path, stat.st_size, stat.st_mtime, file_hash)
        rehashed += 1
        if on_progress:
            on_progress(rehashed)

    stale = [p for p in known if p not in seen_paths and not os.path.exists(p)]
    if stale:
        with _lock, _connection() as conn:
            conn.executemany("DELETE FROM files WHERE path = ?", [(p,) for p in stale])

    return rehashed
