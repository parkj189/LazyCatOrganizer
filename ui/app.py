import os
import queue
import threading
import tkinter as tk

from organizer import actions, history, index_db
from organizer.config import ROOT_FOLDERS, WATCH_FOLDER
from organizer.pipeline import Pipeline
from ui import theme
from ui.confirm_dialog import show_confirm_dialog
from ui.duplicates_window import open_duplicates_window
from ui.history_window import open_history_window
from ui.tray import Tray
from watch.monitor import start_watching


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

        watcher_thread = threading.Thread(
            target=start_watching,
            args=(WATCH_FOLDER,),
            kwargs={"on_file_ready": self.pipeline.submit},
            daemon=True,
        )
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
            print(f"[LazyOrganizer] Failed to analyze {message['file_path']}: {message['error']}")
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
            self._apply_decision(proposal, decision)
            self._maybe_show_next()

        show_confirm_dialog(self.root, proposal, on_done)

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
            print(f"[LazyOrganizer] Failed to apply decision for {file_path}: {exc}")
            return

        if result["status"] == "moved":
            self._index_moved_file(result["destination"])

        history.record(
            {
                "original_path": file_path,
                "action": result["status"],
                "destination": result.get("destination"),
                "filename": decision.get("filename"),
                "reason": proposal["suggestion"].get("reason", ""),
            }
        )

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
    App().start()
