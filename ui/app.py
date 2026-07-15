import os
import queue
import threading
import time
import tkinter as tk
from tkinter import messagebox

from organizer import actions, history, index_db, scan_state
from organizer.config import ROOT_FOLDERS, WATCH_FOLDER
from organizer.logging_setup import get_logger
from organizer.pipeline import Pipeline
from organizer.single_instance import acquire_single_instance_lock
from ui import theme
from ui.confirm_dialog import show_confirm_dialog
from ui.duplicates_window import open_duplicates_window
from ui.history_window import open_history_window
from ui.tray import Tray
from watch.monitor import start_watching

logger = get_logger(__name__)

# Maps what the AI suggested to the decision-action category the user could
# have actually chosen, so history can tell "user did what the AI said" apart
# from "user overrode it" - ask_user has no implied category to compare against.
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
    actions.execute() expects, for bulk-approving without opening a dialog
    per file. Trusts the AI's target_folder as-is - if it turns out to be
    invalid, actions.execute() degrades to a logged 'failed' result rather
    than raising, so one bad suggestion can't break the rest of the batch."""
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


class App:
    def __init__(self):
        self.root = tk.Tk()
        theme.apply(self.root)
        self.root.withdraw()  # tray-only app, no main window

        self.event_queue = queue.Queue()
        self.pipeline = Pipeline(self.event_queue, root_folders=ROOT_FOLDERS)
        self.tray = Tray(self.event_queue)

        self._pending_proposals = []
        self._dialog_open = False

    def start(self):
        self.tray.start()

        watcher_thread = threading.Thread(target=self._run_watcher, daemon=True)
        watcher_thread.start()

        # Index whatever's already sitting under ROOT_FOLDERS in the
        # background, so duplicate checks (and the "Find Duplicate Files"
        # scan) know about files that were there before this run - not just
        # ones downloaded from now on.
        threading.Thread(
            target=index_db.rebuild_index, args=(ROOT_FOLDERS,), daemon=True
        ).start()

        self.root.after(200, self._poll)
        self.root.mainloop()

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

    def _poll(self):
        while True:
            try:
                message = self.event_queue.get_nowait()
            except queue.Empty:
                break
            self._handle_message(message)
        self.root.after(200, self._poll)

    def _handle_message(self, message):
        msg_type = message.get("type")
        if msg_type == "proposal":
            self._pending_proposals.append(message)
            self._maybe_show_next()
        elif msg_type == "error":
            logger.error(f"Failed to analyze {message['file_path']}: {message['error']}")
        elif msg_type == "toggle_pause":
            self.pipeline.pause() if message["paused"] else self.pipeline.resume()
        elif msg_type == "open_history":
            open_history_window(self.root)
        elif msg_type == "find_duplicates":
            open_duplicates_window(self.root)
        elif msg_type == "quit":
            self.root.quit()

    def _maybe_show_next(self):
        if self._dialog_open or not self._pending_proposals:
            return
        proposal = self._pending_proposals.pop(0)
        self._dialog_open = True

        def on_done(decision):
            self._dialog_open = False
            if decision.get("action") == "_bulk_approve_suggested":
                self._apply_decision(proposal, _decision_from_suggestion(proposal))
                # ask_user proposals are left queued for individual review -
                # the AI itself flagged those as not confident, so silently
                # auto-applying them would defeat the point of asking.
                for pending in self._pending_proposals[:]:
                    if pending["suggestion"].get("action") == "ask_user":
                        continue
                    self._apply_decision(pending, _decision_from_suggestion(pending))
                    self._pending_proposals.remove(pending)
            else:
                self._apply_decision(proposal, decision)
            self._maybe_show_next()

        # How many files "Approve All as Suggested" would actually touch -
        # this proposal plus every queued one except ask_user suggestions,
        # which stay queued for individual review either way. Shown to the
        # user in a confirmation prompt before that button can do anything,
        # so one click can never silently apply to a huge, unreviewed batch.
        bulk_eligible_count = 1 + sum(
            1 for p in self._pending_proposals if p["suggestion"].get("action") != "ask_user"
        )
        show_confirm_dialog(
            self.root,
            proposal,
            on_done,
            pending_count=len(self._pending_proposals),
            bulk_eligible_count=bulk_eligible_count,
        )

    def _apply_decision(self, proposal, decision):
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

        if result["status"] == "failed":
            self._notify_failure(file_path, result.get("error", "Unknown error"))

    def _notify_failure(self, file_path, error):
        try:
            self.tray.icon.notify(
                f"Couldn't organize {os.path.basename(file_path)}: {error}", "LazyOrganizer"
            )
        except Exception:
            logger.exception("Failed to show tray notification")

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


def run():
    if not acquire_single_instance_lock():
        root = tk.Tk()
        root.withdraw()
        messagebox.showerror(
            "LazyOrganizer",
            "LazyOrganizer is already running - check your system tray.",
        )
        root.destroy()
        return
    App().start()
