"""The app's memory: one small SQLite file.

Each thread gets its own connection, so the UI can read history while a scan is
writing. File contents are never indexed up front: `digests` only ever holds
files that share their size with another file, because no other file can have a
twin.

Any call can fail with sqlite3.Error, when the disk is full for example.
"""

import contextlib
import json
import os
import sqlite3
import threading
import time
from datetime import datetime

from lazycat.core.log import log
from lazycat.core.names import is_inside, series_key

HISTORY = 1000  # entries to show

_SCHEMA = """
CREATE TABLE IF NOT EXISTS history(
    id INTEGER PRIMARY KEY,
    at REAL NOT NULL,
    action TEXT NOT NULL,              -- moved, deleted, skipped or failed; unfinished until that is certain
    source TEXT NOT NULL,
    destination TEXT,                  -- for deletes: where it is in the Recycle Bin
    reason TEXT NOT NULL DEFAULT '',
    error TEXT,
    series TEXT,                       -- names.series_key(source)
    folder_was TEXT,                   -- the destination folder's old name, if this move renamed it
    undone INTEGER NOT NULL DEFAULT 0,
    born INTEGER                       -- the moved file's creation time, to know it again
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
        self.was_damaged = not self._is_sound()
        if self.was_damaged:
            self._set_aside()
        self.db.executescript(_SCHEMA)
        if "born" not in {column["name"] for column in self.db.execute("PRAGMA table_info(history)")}:
            self.db.execute("ALTER TABLE history ADD COLUMN born INTEGER")
        # The app was closed in the middle of these.
        self.db.execute("DELETE FROM history WHERE action='unfinished'")

    def _is_sound(self):
        try:
            return self.db.execute("PRAGMA quick_check(1)").fetchone()[0] == "ok"
        except sqlite3.DatabaseError as problem:
            if getattr(problem, "sqlite_errorcode", 0) & 0xFF in (sqlite3.SQLITE_CORRUPT, sqlite3.SQLITE_NOTADB):
                return False
            raise

    def _set_aside(self):
        """Keep the damaged file for whoever wants to rescue something, and start over."""
        self.close()
        self._local = threading.local()
        name = f"{os.path.splitext(self._path)[0]}.damaged-{datetime.now():%Y%m%d-%H%M%S}.db"
        for ending in ("", "-wal", "-shm"):
            if os.path.exists(self._path + ending):
                os.replace(self._path + ending, name + ending)
        log.error("The database was damaged. It's now %s, and there is a new one", name)

    @property
    def db(self):
        connection = getattr(self._local, "connection", None)
        if connection is None:
            connection = sqlite3.connect(self._path, isolation_level=None, timeout=10, check_same_thread=False)
            connection.row_factory = sqlite3.Row
            try:
                connection.execute("PRAGMA journal_mode=WAL")
                connection.execute("PRAGMA synchronous=NORMAL")
            except sqlite3.Error:
                connection.close()
                raise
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
            db.execute("COMMIT")
        except BaseException:
            if db.in_transaction:  # a full disk ends it by itself
                db.execute("ROLLBACK")
            raise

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

    def save_proposal(self, name, proposal):
        """The suggestion for a file in the inbox, or None once it has been answered."""
        self.db.execute("UPDATE inbox SET proposal=? WHERE name=?", (proposal, name))

    # -- history ------------------------------------------------------------

    def begin(self, source, reason="", at=None):
        """Note that something is about to happen to a file, and get the entry's
        number for `complete`. If this fails, better leave the file alone:
        without an entry there is no undo."""
        return self.db.execute(
            "INSERT INTO history(at, action, source, reason, series) VALUES(?, 'unfinished', ?, ?, ?)",
            (at or time.time(), source, reason, series_key(os.path.basename(source))),
        ).lastrowid

    def complete(self, entry_id, action, destination=None, error=None, folder_was=None, born=None):
        self.db.execute("UPDATE history SET action=?, destination=?, error=?, folder_was=?, born=? WHERE id=?",
                        (action, destination, error or None, folder_was, born, entry_id))

    def history(self, limit=HISTORY):
        return [dict(row) for row in self.db.execute(
            "SELECT * FROM history WHERE action != 'unfinished' ORDER BY id DESC LIMIT ?", (limit,))]

    def entry(self, entry_id):
        row = self.db.execute("SELECT * FROM history WHERE id=?", (entry_id,)).fetchone()
        return dict(row) if row else None

    def mark_undone(self, entry_id, undone=True):
        self.db.execute("UPDATE history SET undone=? WHERE id=?", (int(undone), entry_id))

    def filed_later(self, entry):
        """Whether another file got the same place since. This one was gone by then."""
        return self.db.execute(
            "SELECT 1 FROM history WHERE id>? AND action='moved' AND undone=0 AND destination=? COLLATE NOCASE",
            (entry["id"], entry["destination"])).fetchone() is not None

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

    def disown(self, folders):
        """These are the user's own, and so is whatever they are in. The app
        may have made them, but it won't rename or remove them any more."""
        for own in self.own_folders():
            if any(is_inside(folder, own) for folder in folders):
                self.drop_own_folder(own)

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
            for line in journal.read_text(encoding="utf-8", errors="replace").splitlines():
                try:
                    old = json.loads(line)
                    source = os.path.normpath(old["original_path"])
                    if old["action"] == "undone":
                        self.db.execute("UPDATE history SET undone=1 WHERE destination=?", (source,))
                        continue
                    destination = old.get("destination")
                    entry_id = self.begin(source, old.get("reason") or "",
                                          datetime.fromisoformat(old["timestamp"]).timestamp())
                    self.complete(entry_id, old["action"], destination and os.path.normpath(destination),
                                  old.get("error"))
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
