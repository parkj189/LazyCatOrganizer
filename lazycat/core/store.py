"""The app's memory: one small SQLite file.

Each thread gets its own connection, so the UI can read history while a scan is
writing. File contents are never indexed up front: `digests` only ever holds
files that share their size with another file, because no other file can have a
twin.
"""

import contextlib
import json
import os
import sqlite3
import threading
import time
from datetime import datetime

from lazycat.core.log import log
from lazycat.core.names import series_key

_SCHEMA = """
CREATE TABLE IF NOT EXISTS history(
    id INTEGER PRIMARY KEY,
    at REAL NOT NULL,
    action TEXT NOT NULL,              -- moved, deleted, skipped or failed
    source TEXT NOT NULL,
    destination TEXT,                  -- for deletes: where it is in the Recycle Bin
    reason TEXT NOT NULL DEFAULT '',
    error TEXT,
    series TEXT,                       -- names.series_key(source)
    folder_was TEXT,                   -- the destination folder's old name, if this move renamed it
    undone INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS history_by_series ON history(series, id);
CREATE TABLE IF NOT EXISTS own_folders(path TEXT PRIMARY KEY COLLATE NOCASE);
CREATE TABLE IF NOT EXISTS digests(
    path TEXT PRIMARY KEY, size INTEGER NOT NULL, modified INTEGER NOT NULL, quick BLOB, whole BLOB
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS inbox(
    name TEXT PRIMARY KEY, born INTEGER NOT NULL, size INTEGER NOT NULL, modified INTEGER NOT NULL,
    proposal TEXT                      -- set while the file is waiting for an answer
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT) WITHOUT ROWID;
"""


class Store:
    def __init__(self, path):
        self._path = str(path)
        self._local = threading.local()
        self._connections = {}  # thread -> its connection
        self._guard = threading.Lock()
        self.db.executescript(_SCHEMA)

    @property
    def db(self):
        connection = getattr(self._local, "connection", None)
        if connection is None:
            connection = sqlite3.connect(self._path, isolation_level=None, timeout=10, check_same_thread=False)
            connection.row_factory = sqlite3.Row
            connection.execute("PRAGMA journal_mode=WAL")
            connection.execute("PRAGMA synchronous=NORMAL")
            self._local.connection = connection
            with self._guard:
                # Scans and changed settings start new threads again and again.
                for ended in [thread for thread in self._connections if not thread.is_alive()]:
                    self._connections.pop(ended).close()
                self._connections[threading.current_thread()] = connection
        return connection

    @contextlib.contextmanager
    def transaction(self):
        db = self.db
        db.execute("BEGIN IMMEDIATE")
        try:
            yield db
        except BaseException:
            db.execute("ROLLBACK")
            raise
        db.execute("COMMIT")

    def close(self):
        with self._guard:
            for connection in self._connections.values():
                connection.close()
            self._connections.clear()

    def get(self, key, default=None):
        row = self.db.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        return row["value"] if row else default

    def set(self, key, value):
        self.db.execute("INSERT OR REPLACE INTO meta VALUES(?, ?)", (key, value))

    # -- history ------------------------------------------------------------

    def record(self, action, source, destination=None, reason="", error=None, folder_was=None, at=None):
        cursor = self.db.execute(
            "INSERT INTO history(at, action, source, destination, reason, error, series, folder_was) "
            "VALUES(?, ?, ?, ?, ?, ?, ?, ?)",
            (at or time.time(), action, source, destination, reason, error,
             series_key(os.path.basename(source)), folder_was),
        )
        return cursor.lastrowid

    def history(self, limit=200):
        return [dict(row) for row in self.db.execute("SELECT * FROM history ORDER BY id DESC LIMIT ?", (limit,))]

    def entry(self, entry_id):
        row = self.db.execute("SELECT * FROM history WHERE id=?", (entry_id,)).fetchone()
        return dict(row) if row else None

    def mark_undone(self, entry_id):
        self.db.execute("UPDATE history SET undone=1 WHERE id=?", (entry_id,))

    def folders_for_series(self, series, limit=3):
        """Where the latest files of this series were filed, newest first."""
        rows = self.db.execute(
            "SELECT destination FROM history WHERE series=? AND action='moved' AND undone=0 ORDER BY id DESC LIMIT ?",
            (series, limit),
        )
        return [os.path.dirname(row["destination"]) for row in rows]

    # -- folders this app created -------------------------------------------

    def add_own_folder(self, path):
        self.db.execute("INSERT OR IGNORE INTO own_folders VALUES(?)", (os.path.normpath(path),))

    def drop_own_folder(self, path):
        self.db.execute("DELETE FROM own_folders WHERE path=?", (os.path.normpath(path),))

    def own_folders(self):
        return {os.path.normcase(row["path"]) for row in self.db.execute("SELECT path FROM own_folders")}

    def folder_renamed(self, old, new):
        """Keep history pointing at files whose folder has a new name, so that
        moves made before the rename can still be undone."""
        prefix = os.path.normpath(old) + "\\"
        with self.transaction() as db:
            for table, column in (("history", "destination"), ("own_folders", "path")):
                db.execute(
                    f"UPDATE OR REPLACE {table} SET {column} = ? || substr({column}, ?) "
                    f"WHERE substr({column} || '\\', 1, ?) = ? COLLATE NOCASE",
                    (os.path.normpath(new), len(prefix), len(prefix), prefix),
                )

    # -- the old version's data ---------------------------------------------

    def import_legacy(self, log_dir):
        """Bring over history and the list of app-made folders, once."""
        if self.get("legacy_imported"):
            return
        count = 0
        journal = log_dir / "actions.jsonl"
        if journal.is_file():
            for line in journal.read_text(encoding="utf-8").splitlines():
                try:
                    old = json.loads(line)
                    source = os.path.normpath(old["original_path"])
                    if old["action"] == "undone":
                        self.db.execute("UPDATE history SET undone=1 WHERE destination=?", (source,))
                        continue
                    destination = old.get("destination")
                    self.record(old["action"], source, destination and os.path.normpath(destination),
                                old.get("reason") or "", old.get("error"),
                                at=datetime.fromisoformat(old["timestamp"]).timestamp())
                    count += 1
                except (ValueError, KeyError, TypeError):
                    log.warning("Skipped an unreadable line in the old history")
        index = log_dir / "file_index.db"
        if index.is_file():
            try:
                with contextlib.closing(sqlite3.connect(f"{index.as_uri()}?mode=ro", uri=True)) as old_db:
                    for (path,) in old_db.execute("SELECT path FROM created_folders"):
                        self.add_own_folder(path)
            except sqlite3.Error:
                log.warning("Couldn't read the old index", exc_info=True)
        self.set("legacy_imported", "1")
        log.info("Imported %d entries from the old history", count)
