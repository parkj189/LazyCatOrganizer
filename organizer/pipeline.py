import queue
import threading

from organizer import index_db
from organizer.config import ROOT_FOLDERS
from organizer.classifier import classify
from organizer.duplicates import find_duplicate
from organizer.extractor import extract_summary
from organizer.logging_setup import get_logger
from organizer.scanner import scan_candidate_folders

logger = get_logger(__name__)


class Pipeline:
    """Runs file analysis (extractor -> scanner -> classifier) on a
    background worker thread so the Claude API call never blocks the UI
    thread, and pushes results onto `result_queue` for the UI to consume."""

    def __init__(self, result_queue, root_folders=ROOT_FOLDERS):
        self.root_folders = root_folders
        self.result_queue = result_queue
        self._work_queue = queue.Queue()
        self._paused = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def submit(self, file_path):
        if self._paused.is_set():
            return
        self._work_queue.put(file_path)

    def pause(self):
        self._paused.set()

    def resume(self):
        self._paused.clear()

    @property
    def paused(self):
        return self._paused.is_set()

    def _run(self):
        while True:
            file_path = self._work_queue.get()
            try:
                self._process(file_path)
            except Exception as exc:
                logger.exception(f"Failed to process {file_path}")
                self.result_queue.put(
                    {"type": "error", "file_path": file_path, "error": str(exc)}
                )

    def _process(self, file_path):
        # Pushed before extraction begins (not just once classification
        # finishes) so the panel can show a "thinking" state as soon as a
        # file is detected, not only once a proposal is ready.
        self.result_queue.put({"type": "processing_started", "file_path": file_path})

        summary = extract_summary(file_path)
        existing_folders = scan_candidate_folders(self.root_folders)

        duplicate_of = find_duplicate(file_path, self.root_folders)
        if duplicate_of:
            # Exact content match already exists somewhere under the root
            # folders - no need to spend an AI call, the answer is obvious.
            suggestion = {
                "action": "delete",
                "target_folder": "",
                "suggested_filename": summary["name"],
                "reason": f"Identical to an existing file: {duplicate_of}",
            }
        else:
            suggestion = classify(summary, existing_folders)
            # A folder rename is only ever offered for folders LazyOrganizer
            # itself created earlier - never one the user already had, even
            # if the AI thinks a better name is now obvious.
            if suggestion.get("rename_folder_to") and not index_db.is_app_created_folder(
                suggestion.get("target_folder")
            ):
                suggestion["rename_folder_to"] = ""

        self.result_queue.put(
            {
                "type": "proposal",
                "file_path": file_path,
                "summary": summary,
                "existing_folders": existing_folders,
                "suggestion": suggestion,
                "duplicate_of": duplicate_of,
            }
        )
