import time
import os
from watchdog.observers import Observer
from watchdog.events import FileSystemEventHandler

def wait_for_download(file_path):
    """Wait until file is fully downloaded by checking if size stops changing"""
    previous_size = -1
    while True:
        current_size = os.path.getsize(file_path)
        if current_size == previous_size:
            # size stopped changing = download complete
            break
        previous_size = current_size
        time.sleep(1)  # check every second

class DownloadHandler(FileSystemEventHandler):
    def on_created(self, event):
        if event.is_directory:
            return
        
        # ignore temporary download files
        if event.src_path.endswith(".tmp"):
            return
        
        print(f"Download started: {event.src_path}")
        
        # wait until fully downloaded
        wait_for_download(event.src_path)
        
        print(f"Download complete: {event.src_path}")
        # next step → pass to AI pipeline

def start_watching(folder_path):
    handler = DownloadHandler()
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