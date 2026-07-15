import os
import threading
import time

from watchdog.events import FileSystemEventHandler
from watchdog.observers import Observer

from organizer.logging_setup import get_logger

logger = get_logger(__name__)

TEMP_EXTENSIONS = (".tmp", ".crdownload", ".part", ".partial", ".download")

# Give up waiting on a single stalled/interrupted download after this long,
# so it can never block detection of every other download forever - long
# enough for a big file over a slow connection, but anything beyond that on
# a personal Downloads folder is almost certainly stuck.
MAX_WAIT_SECONDS = 30 * 60

_claimed_lock = threading.Lock()
_claimed_paths = set()


def is_temp_file(path):
    return path.lower().endswith(TEMP_EXTENSIONS)


def _claim(path):
    """First caller to claim a path wins. Used to dedupe the live watchdog
    event and the startup folder scan in case both see the same file."""
    abspath = os.path.abspath(path)
    with _claimed_lock:
        if abspath in _claimed_paths:
            return False
        _claimed_paths.add(abspath)
        return True


def wait_for_download(file_path, poll_interval=1, max_wait_seconds=MAX_WAIT_SECONDS):
    """Wait until file is fully downloaded by checking if size stops
    changing. Gives up after max_wait_seconds instead of polling forever.
    Returns True if the file appears finished, False if we gave up."""
    previous_size = -1
    elapsed = 0
    while elapsed < max_wait_seconds:
        try:
            current_size = os.path.getsize(file_path)
        except (FileNotFoundError, PermissionError):
            # file may have been renamed away, or is still locked by the browser
            time.sleep(poll_interval)
            elapsed += poll_interval
            continue
        if current_size == previous_size:
            # size stopped changing = download complete
            return True
        previous_size = current_size
        time.sleep(poll_interval)
        elapsed += poll_interval

    logger.warning(f"Gave up waiting for download to finish after {max_wait_seconds}s: {file_path}")
    return False


def _wait_and_ready(path, on_file_ready):
    """Runs on its own short-lived thread - never the shared watchdog
    dispatcher thread - so a stalled download only ever blocks itself,
    instead of blocking every future download from being detected."""
    if not wait_for_download(path):
        return
    if not os.path.exists(path):
        # file disappeared (e.g. renamed again) while we were waiting
        return
    if not _claim(path):
        # already handled via the other detection path (live event vs
        # startup scan racing on the same file)
        return
    logger.info(f"Download complete: {path}")
    on_file_ready(path)


class DownloadHandler(FileSystemEventHandler):
    def __init__(self, on_file_ready):
        self.on_file_ready = on_file_ready

    def _handle_ready_path(self, path):
        if is_temp_file(path):
            return
        logger.info(f"Download detected: {path}")
        threading.Thread(
            target=_wait_and_ready, args=(path, self.on_file_ready), daemon=True
        ).start()

    def on_created(self, event):
        if event.is_directory:
            return
        self._handle_ready_path(event.src_path)

    def on_moved(self, event):
        # browsers often download to X.crdownload / X.part and rename to the
        # final name once complete - that rename is an on_moved event, not
        # on_created, so it has to be handled here too
        if event.is_directory:
            return
        self._handle_ready_path(event.dest_path)


def scan_existing_files(folder_path, on_file_ready, newer_than=None):
    """Submit files already sitting in folder_path (non-recursive, matching
    the live watcher's scope) the same way a live download event would be.
    Recovers two cases the live watcher alone can't: a file that arrived
    while the app wasn't running at all, and a file whose approval was
    still pending when the app was last closed - either way, it's still
    sitting here un-moved.

    `newer_than`, if given (epoch seconds), skips any file whose last-modified
    time is at or before it - so files that have been sitting in the folder
    since long before this run (or long before LazyOrganizer ever ran at
    all) are never swept in and treated as if they were fresh downloads;
    only genuinely new arrivals since the last time this ran are."""
    try:
        entries = os.scandir(folder_path)
    except OSError as exc:
        logger.warning(f"Could not scan WATCH_FOLDER for pre-existing files: {exc}")
        return
    with entries:
        for entry in entries:
            try:
                if not entry.is_file(follow_symlinks=False):
                    continue
                if newer_than is not None and entry.stat().st_mtime <= newer_than:
                    continue
            except OSError:
                continue
            if is_temp_file(entry.path):
                continue
            threading.Thread(
                target=_wait_and_ready, args=(entry.path, on_file_ready), daemon=True
            ).start()


def start_watching(folder_path, on_file_ready, scan_newer_than=None):
    handler = DownloadHandler(on_file_ready)
    observer = Observer()
    observer.schedule(handler, folder_path, recursive=False)
    observer.start()
    logger.info(f"Watching folder: {folder_path}")

    # Live watching is already active before this snapshot runs, so at worst
    # a file arriving in this exact instant is seen by both paths - _claim()
    # in _wait_and_ready ensures it's only ever submitted once either way.
    scan_existing_files(folder_path, on_file_ready, newer_than=scan_newer_than)

    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        observer.stop()
    observer.join()
