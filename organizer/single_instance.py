"""Prevents two copies of LazyOrganizer running at once (e.g. the user
double-clicks the launcher shortcut a second time). Without this, two
watchers would fire on the same downloads, spending two API calls per file
and racing each other to move it."""

import ctypes

from organizer.logging_setup import get_logger

logger = get_logger(__name__)

_MUTEX_NAME = "Global\\LazyOrganizer_SingleInstance_9f3c1a"
_ERROR_ALREADY_EXISTS = 183

_mutex_handle = None  # kept alive for the process lifetime; Windows releases
                       # it automatically on exit or crash - no cleanup needed


def acquire_single_instance_lock():
    """Returns True if this is the only running instance (and claims the
    lock for the rest of the process lifetime). Returns False if another
    instance already holds it."""
    global _mutex_handle
    _mutex_handle = ctypes.windll.kernel32.CreateMutexW(None, False, _MUTEX_NAME)
    if ctypes.GetLastError() == _ERROR_ALREADY_EXISTS:
        logger.error("Another instance of LazyOrganizer is already running.")
        return False
    return True
