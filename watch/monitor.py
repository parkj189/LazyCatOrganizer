import time
import os
from watchdog.observers import Observer
from watchdog.events import FileSystemEventHandler

TEMP_EXTENSIONS = (".tmp", ".crdownload", ".part", ".partial", ".download")


def wait_for_download(file_path, poll_interval=1):
    """Wait until file is fully downloaded by checking if size stops changing"""
    previous_size = -1
    while True:
        try:
            current_size = os.path.getsize(file_path)
        except (FileNotFoundError, PermissionError):
            # file may have been renamed away, or is still locked by the browser
            time.sleep(poll_interval)
            continue
        if current_size == previous_size:
            # size stopped changing = download complete
            break
        previous_size = current_size
        time.sleep(poll_interval)


class DownloadHandler(FileSystemEventHandler):
    def __init__(self, on_file_ready):
        self.on_file_ready = on_file_ready

    def _is_temp(self, path):
        return path.lower().endswith(TEMP_EXTENSIONS)

    def _handle_ready_path(self, path):
        if self._is_temp(path):
            return

        print(f"Download detected: {path}")

        # wait until fully downloaded
        wait_for_download(path)

        if not os.path.exists(path):
            # file disappeared (e.g. renamed again) while we were waiting
            return

        print(f"Download complete: {path}")
        self.on_file_ready(path)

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


def start_watching(folder_path, on_file_ready):
    handler = DownloadHandler(on_file_ready)
    observer = Observer()
    observer.schedule(handler, folder_path, recursive=False)
    observer.start()
    print(f"Watching folder: {folder_path}")

    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        observer.stop()
    observer.join()
