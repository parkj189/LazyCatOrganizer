"""The bits of Windows that Electron has no way to."""

import ctypes
import os
import sys
import threading
import time
import winreg
from ctypes import wintypes

from lazycat import APP_NAME

_k32 = ctypes.WinDLL("kernel32", use_last_error=True)
_k32.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
_k32.CreateMutexW.restype = wintypes.HANDLE
_k32.CreateEventW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.BOOL, wintypes.LPCWSTR]
_k32.CreateEventW.restype = wintypes.HANDLE
_k32.OpenEventW.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR]
_k32.OpenEventW.restype = wintypes.HANDLE
_k32.SetEvent.argtypes = [wintypes.HANDLE]
_k32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
_k32.CloseHandle.argtypes = [wintypes.HANDLE]
_shell32 = ctypes.WinDLL("shell32")

_ALREADY_EXISTS = 183
_RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"


class SingleInstance:
    """One running copy per user session. Electron sees to that by itself; this
    is about the versions before it, so that no two sort the same folder."""

    def __init__(self, patience=3):
        # The name those versions use. Trial runs with their own data folder don't count.
        name = "LazyOrganizer_SingleInstance_9f3c1a"
        if home := os.environ.get("LAZYCAT_HOME"):
            name += "_" + "".join(ch if ch.isalnum() else "_" for ch in os.path.abspath(home).lower())[-150:]
        self._event_name = f"Local\\{name}_show"
        # It could also be our own last run, which is just about to end.
        deadline = time.monotonic() + patience
        while True:
            self._mutex = _k32.CreateMutexW(None, False, f"Global\\{name}")
            self.is_first = ctypes.get_last_error() != _ALREADY_EXISTS
            if self.is_first or time.monotonic() > deadline:
                break
            _k32.CloseHandle(self._mutex)
            time.sleep(0.1)

    def call_first(self):
        """Ask the copy that's already running to show itself."""
        event = _k32.OpenEventW(0x2, False, self._event_name)
        if event:
            _k32.SetEvent(event)
            _k32.CloseHandle(event)

    def listen(self, called):
        """`called` is run whenever somebody starts one of the older versions."""
        event = _k32.CreateEventW(None, False, False, self._event_name)

        def wait():
            while _k32.WaitForSingleObject(event, 0xFFFFFFFF) == 0:
                called()

        threading.Thread(target=wait, name="second-launch", daemon=True).start()


def may_interrupt():
    """False during presentations, games and other full-screen apps."""
    state = ctypes.c_int()
    if _shell32.SHQueryUserNotificationState(ctypes.byref(state)) != 0:
        return True
    return state.value not in (2, 3, 4)


# -- starting with Windows --------------------------------------------------


def _start_command():
    """Electron says how it was started; this process alone wouldn't be much of an app."""
    return os.environ.get("LAZYCAT_LAUNCHER", f'"{sys.executable}"') + " --quiet"


def starts_with_windows():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _RUN_KEY) as key:
            return winreg.QueryValueEx(key, APP_NAME)[0] == _start_command()
    except OSError:
        return False


def start_with_windows(wanted):
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, _RUN_KEY) as key:
        if wanted:
            winreg.SetValueEx(key, APP_NAME, 0, winreg.REG_SZ, _start_command())
        else:
            try:
                winreg.DeleteValue(key, APP_NAME)
            except FileNotFoundError:
                pass
