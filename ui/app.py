import json
import os
import queue
import threading
import time

import webview

from organizer import actions, history, index_db, scan_state
from organizer.config import ROOT_FOLDERS, WATCH_FOLDER
from organizer.logging_setup import get_logger
from organizer.pipeline import Pipeline
from organizer.single_instance import acquire_single_instance_lock
from ui.tray import Tray
from watch.monitor import start_watching

logger = get_logger(__name__)

PANEL_WIDTH = 320
PANEL_HEIGHT = 480
PANEL_MARGIN = 24
DEV_SERVER_URL = "http://localhost:5173"

# Maps what the AI suggested to the decision-action category actually taken,
# so history can tell "user did what the AI said" apart from "user overrode
# it" - ask_user has no implied category to compare against.
_AI_ACTION_TO_DECISION_ACTION = {"move_existing": "move", "new_folder": "move", "delete": "delete"}


def _reason_for_history(suggestion, decision):
    reason = suggestion.get("reason", "")
    implied = _AI_ACTION_TO_DECISION_ACTION.get(suggestion.get("action"))
    if implied is None or implied == decision["action"]:
        return reason
    if reason:
        return f"User override (AI suggested {suggestion.get('action')}): {reason}"
    return "User override"


def _decision_from_suggestion(proposal):
    """Maps a proposal's own AI suggestion into the decision shape
    actions.execute() expects - used only for "Approve All as Suggested",
    which by definition never involves manual edits."""
    suggestion = proposal["suggestion"]
    action = suggestion.get("action")
    if action in ("move_existing", "new_folder"):
        filename = (suggestion.get("suggested_filename") or "").strip() or proposal["summary"]["name"]
        return {
            "action": "move",
            "target_folder": suggestion.get("target_folder") or "",
            "filename": filename,
            "rename_target_to": (suggestion.get("rename_folder_to") or "").strip() or None,
        }
    if action == "delete":
        return {"action": "delete"}
    return {"action": "skip"}


class JsApi:
    """Methods callable from any window's frontend via
    window.pywebview.api.<name>(...) - the same instance is handed to every
    window (panel, history, duplicates), so all three share one surface."""

    def __init__(self, app):
        self._app = app

    def approve(self, proposal, decision):
        return self._app.apply_decision(proposal, decision)

    def deny(self, proposal):
        return self._app.apply_decision(proposal, {"action": "skip"})

    def approve_all_suggested(self, proposals):
        return [self._app.apply_decision(p, _decision_from_suggestion(p)) for p in proposals]

    def reveal_in_explorer(self, path):
        actions.reveal_in_explorer(path)

    def is_valid_folder(self, path):
        return bool(path) and os.path.isdir(path)

    def get_history(self, limit=10):
        return {
            "entries": history.read_recent(limit=limit),
            "undoable": history.last_undoable_entry(),
        }

    def undo(self):
        return self._app.undo_last()

    def toggle_pause(self):
        if self._app.pipeline.paused:
            self._app.pipeline.resume()
        else:
            self._app.pipeline.pause()
        return {"paused": self._app.pipeline.paused}

    def quit(self):
        self._app.quit()

    def find_duplicates(self):
        self._app.start_duplicate_scan()

    def delete_duplicate_file(self, path):
        return self._app.delete_duplicate_file(path)


class App:
    def __init__(self):
        self.result_queue = queue.Queue()
        self.pipeline = Pipeline(self.result_queue, root_folders=ROOT_FOLDERS)
        self.window = None
        self.history_window = None
        self.duplicates_window = None
        self.tray = None

    def start(self):
        screen = webview.screens[0]
        x = screen.width - PANEL_WIDTH - PANEL_MARGIN
        y = PANEL_MARGIN
        self.window = webview.create_window(
            "LazyCatOrganizer",
            DEV_SERVER_URL,
            js_api=JsApi(self),
            width=PANEL_WIDTH,
            height=PANEL_HEIGHT,
            x=x,
            y=y,
            frameless=True,
            on_top=True,
            resizable=False,
            easy_drag=True,
        )
        webview.start(self._after_start)

    def _after_start(self):
        self.tray = Tray(self)
        self.tray.start()
        threading.Thread(target=self._pump_events, daemon=True).start()
        threading.Thread(target=self._run_watcher, daemon=True).start()
        # Index whatever's already sitting under ROOT_FOLDERS in the
        # background, so duplicate checks know about files that were there
        # before this run - not just ones downloaded from now on.
        threading.Thread(
            target=index_db.rebuild_index, args=(ROOT_FOLDERS,), daemon=True
        ).start()

    def _run_watcher(self):
        try:
            # Only the startup scan (not the live watcher) needs a cutoff -
            # it decides which already-sitting files count as "arrived since
            # I was last running" versus "has been here for years." None
            # (first run ever) means don't retroactively sweep in anything.
            cutoff = scan_state.get_last_scan_time()
            if cutoff is None:
                cutoff = time.time()
            scan_state.set_last_scan_time(time.time())
            start_watching(
                WATCH_FOLDER, on_file_ready=self.pipeline.submit, scan_newer_than=cutoff
            )
        except Exception:
            logger.exception(f"Watcher thread crashed for folder: {WATCH_FOLDER}")

    def _pump_events(self):
        """Blocks on result_queue and pushes each message straight into the
        panel via evaluate_js - push, not poll (see UI_PLAN.md §5)."""
        while True:
            message = self.result_queue.get()
            payload = json.dumps(message)
            try:
                self.window.evaluate_js(
                    f"window.onBackendEvent && window.onBackendEvent({payload})"
                )
            except Exception:
                logger.exception("Failed to push event to panel")

    def apply_decision(self, proposal, decision):
        file_path = proposal["file_path"]
        try:
            result = actions.execute(
                file_path,
                decision["action"],
                target_folder=decision.get("target_folder"),
                filename=decision.get("filename"),
                rename_target_to=decision.get("rename_target_to"),
            )
        except Exception as exc:
            # actions.execute() shouldn't raise anymore - this is defense in depth.
            logger.exception(f"Unexpected error applying decision for {file_path}")
            result = {"status": "failed", "error": str(exc), "destination": None}

        if result["status"] == "moved":
            self._index_moved_file(result["destination"])

        entry = {
            "original_path": file_path,
            "action": result["status"],
            "destination": result.get("destination"),
            "filename": decision.get("filename"),
            "reason": _reason_for_history(proposal["suggestion"], decision),
        }
        if result["status"] == "failed":
            entry["error"] = result.get("error", "")
        history.record(entry)
        return result

    def undo_last(self):
        entry = history.last_undoable_entry()
        if entry is None:
            return {"status": "failed", "error": "Nothing to undo."}
        try:
            restored_path = actions.undo_move(entry["original_path"], entry["destination"])
        except Exception as exc:
            logger.exception("Undo failed")
            return {"status": "failed", "error": str(exc)}
        index_db.remove(entry["destination"])
        # Recorded as "undone", never "moved" - last_undoable_entry() only
        # ever matches "moved" entries, so the undo itself can't be undone
        # again, matching history.py's "only the single latest entry" rule.
        history.record(
            {
                "original_path": entry["destination"],
                "action": "undone",
                "destination": restored_path,
                "filename": entry.get("filename"),
                "reason": f"Undo of move to {entry['destination']}",
            }
        )
        return {"status": "undone", "destination": restored_path}

    def _index_moved_file(self, destination):
        """Record the newly-organized file's hash right away, so it's known
        to future duplicate checks without waiting for the next full scan."""

        def work():
            file_hash = index_db.hash_file(destination)
            if file_hash is None:
                return
            try:
                stat = os.stat(destination)
            except OSError:
                return
            index_db.upsert(destination, stat.st_size, stat.st_mtime, file_hash)

        threading.Thread(target=work, daemon=True).start()

    # -- secondary windows (tray-triggered) ---------------------------------

    def open_history_window(self):
        self.history_window = webview.create_window(
            "Recent Activity - LazyCatOrganizer",
            f"{DEV_SERVER_URL}#history",
            js_api=JsApi(self),
            width=760,
            height=480,
            min_size=(600, 360),
        )

    def open_duplicates_window(self):
        self.duplicates_window = webview.create_window(
            "Duplicate Files - LazyCatOrganizer",
            f"{DEV_SERVER_URL}#duplicates",
            js_api=JsApi(self),
            width=780,
            height=520,
            min_size=(600, 360),
        )
        # No auto-started scan here on purpose: the page itself calls
        # find_duplicates() once it has mounted and registered its event
        # listener (same "wait to be actually ready" lesson from the main
        # panel's earlier pywebviewready race) - starting the scan from here
        # instead could finish and push results before anything is
        # listening, silently losing them.

    def start_duplicate_scan(self):
        threading.Thread(target=self._scan_duplicates, daemon=True).start()

    def _scan_duplicates(self):
        """Scan every file already sitting under ROOT_FOLDERS - not just new
        downloads - for byte-for-byte duplicates, same as the old
        duplicates_window.py did."""
        win = self.duplicates_window
        if win is None:
            return

        def on_progress(seen_count):
            # Throttled - pushing an event per file would flood the bridge
            # on a large library.
            if seen_count % 200 == 0:
                self._push(win, {"type": "scan_progress", "seen_count": seen_count})

        try:
            index_db.rebuild_index(ROOT_FOLDERS, on_progress=on_progress)
            groups = index_db.find_duplicate_groups()
        except Exception as exc:
            logger.exception("Duplicate scan failed")
            self._push(win, {"type": "scan_failed", "error": str(exc)})
            return
        self._push(win, {"type": "scan_done", "groups": groups})

    def delete_duplicate_file(self, path):
        try:
            actions.trash(path)
        except Exception as exc:
            logger.exception(f"Failed to delete {path}")
            return {"error": str(exc)}
        index_db.remove(path)
        return {"groups": index_db.find_duplicate_groups()}

    def _push(self, win, message):
        if win is None:
            return
        payload = json.dumps(message)
        try:
            win.evaluate_js(f"window.onDuplicatesEvent && window.onDuplicatesEvent({payload})")
        except Exception:
            logger.exception("Failed to push duplicates event")

    def quit(self):
        os._exit(0)


def run():
    if not acquire_single_instance_lock():
        logger.error("LazyOrganizer is already running - check for the panel or tray icon.")
        return
    App().start()
