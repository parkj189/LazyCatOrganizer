import json
import os
from datetime import datetime, timezone

from organizer.config import LOG_DIR, LOG_FILE


def record(entry):
    """entry: dict with original_path, action, destination, filename, reason"""
    os.makedirs(LOG_DIR, exist_ok=True)
    entry = dict(entry)
    entry["timestamp"] = datetime.now(timezone.utc).isoformat()
    with open(LOG_FILE, "a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")


def read_recent(limit=50):
    """Most recent entries first."""
    if not os.path.exists(LOG_FILE):
        return []
    with open(LOG_FILE, "r", encoding="utf-8") as f:
        lines = f.readlines()[-limit:]
    entries = [json.loads(line) for line in lines if line.strip()]
    entries.reverse()
    return entries


def last_undoable_entry():
    """The most recent log entry, if it's a move that can still be undone.
    Only the single latest entry is ever undoable - once anything else
    happens (including the undo itself, logged as its own entry), it's gone.
    """
    entries = read_recent(limit=1)
    if not entries:
        return None
    entry = entries[0]
    if entry.get("action") == "moved" and entry.get("destination"):
        return entry
    return None
