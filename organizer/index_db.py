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
from organizer.logging_setup import get_logger

logger = get_logger(__name__)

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
        conn.execute(
            "CREATE TABLE IF NOT EXISTS created_folders (path TEXT PRIMARY KEY)"
        )
        yield conn
        conn.commit()
    finally:
        conn.close()


def mark_folder_created(path):
    """Record that LazyOrganizer itself created this folder (as opposed to
    it being a folder the user already had). Only folders in this list are
    ever eligible for the AI's "rename this folder" suggestion - a folder
    the user organized by hand should never get silently renamed."""
    with _lock, _connection() as conn:
        conn.execute(
            "INSERT OR IGNORE INTO created_folders (path) VALUES (?)",
            (_normcase(path),),
        )


def is_app_created_folder(path):
    with _lock, _connection() as conn:
        row = conn.execute(
            "SELECT 1 FROM created_folders WHERE path = ?", (_normcase(path),)
        ).fetchone()
    return row is not None


def _normcase(path):
    return os.path.normcase(os.path.normpath(path))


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
    """Yields indexable file paths under each root, giving every root an
    equal share of MAX_INDEXED_FILES rather than letting an early, large
    root silently consume the whole global budget and starve later ones."""
    if not root_folders:
        return
    per_root_budget = max(1, MAX_INDEXED_FILES // len(root_folders))
    for root in root_folders:
        if not os.path.isdir(root):
            continue
        scanned = 0
        stack = [root]
        while stack:
            if scanned >= per_root_budget:
                logger.info(
                    f"{root}: reached the per-root indexing limit "
                    f"({per_root_budget} files) - some files under it may not "
                    f"be indexed (increase organizer/index_db.py "
                    f"MAX_INDEXED_FILES if needed)"
                )
                break
            current = stack.pop()
            try:
                entries = os.scandir(current)
            except OSError:
                continue
            with entries:
                for entry in entries:
                    if scanned >= per_root_budget:
                        break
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
    on_progress(seen_count), if given, is called once per file *seen*
    (not just re-hashed) so a rescan where nothing changed still reports
    live progress. Returns the number of files (re)hashed."""
    with _lock, _connection() as conn:
        known = {
            path: (size, mtime)
            for path, size, mtime in conn.execute("SELECT path, size, mtime FROM files")
        }

    seen_paths = set()
    seen_count = 0
    rehashed = 0
    for path in _iter_indexable_files(root_folders):
        seen_paths.add(path)
        seen_count += 1
        if on_progress:
            on_progress(seen_count)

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

    stale = [p for p in known if p not in seen_paths and not os.path.exists(p)]
    if stale:
        with _lock, _connection() as conn:
            conn.executemany("DELETE FROM files WHERE path = ?", [(p,) for p in stale])

    return rehashed
