import os

from organizer.config import LOG_DIR
from organizer.logging_setup import get_logger

logger = get_logger(__name__)

_STATE_FILE = os.path.join(LOG_DIR, "last_scan.txt")


def get_last_scan_time():
    """Epoch seconds of the last startup scan, or None if LazyOrganizer has
    never run before - callers should treat None as "this is the first run,
    don't retroactively sweep in everything already sitting in the folder,"
    not as "no cutoff, scan everything." """
    try:
        with open(_STATE_FILE, "r", encoding="utf-8") as f:
            return float(f.read().strip())
    except (OSError, ValueError):
        return None


def set_last_scan_time(timestamp):
    try:
        os.makedirs(LOG_DIR, exist_ok=True)
        with open(_STATE_FILE, "w", encoding="utf-8") as f:
            f.write(repr(timestamp))
    except OSError:
        logger.warning("Could not persist last scan time")
