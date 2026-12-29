"""The bits that talk to Windows directly."""

import ctypes
import os
import sys
import threading
import winreg
from ctypes import wintypes

from lazycat import APP_NAME
from lazycat.core.paths import FROZEN, PACKAGE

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
_dwm = ctypes.WinDLL("dwmapi")
_dwm.DwmSetWindowAttribute.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]
_user32 = ctypes.WinDLL("user32")
_shell32 = ctypes.WinDLL("shell32")

_ALREADY_EXISTS = 183
_RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"


class SingleInstance:
    """One running copy per user session. Starting the app again brings the
    first copy's panel to the front instead."""

    def __init__(self):
        # The name the old version used, so the two can't both sort the same
        # folder. Trial runs with their own data folder don't count.
        name = "LazyOrganizer_SingleInstance_9f3c1a"
        if home := os.environ.get("LAZYCAT_HOME"):
            name += "_" + "".join(ch if ch.isalnum() else "_" for ch in os.path.abspath(home).lower())[-150:]
        self._event_name = f"Local\\{name}_show"
        self._mutex = _k32.CreateMutexW(None, False, f"Global\\{name}")
        self.is_first = ctypes.get_last_error() != _ALREADY_EXISTS

    def call_first(self):
        """Ask the copy that's already running to show itself. False if it
        doesn't listen, which means that it is the old version."""
        event = _k32.OpenEventW(0x2, False, self._event_name)
        if not event:
            return False
        _user32.AllowSetForegroundWindow(-1)
        _k32.SetEvent(event)
        _k32.CloseHandle(event)
        return True

    def listen(self, called):
        event = _k32.CreateEventW(None, False, False, self._event_name)

        def wait():
            while _k32.WaitForSingleObject(event, 0xFFFFFFFF) == 0:
                called()

        threading.Thread(target=wait, name="second-launch", daemon=True).start()


def message_box(text):
    _user32.MessageBoxW(None, text, APP_NAME, 0x40)


def name_the_app():
    """Lets Windows group the windows and notifications under this app's name."""
    _shell32.SetCurrentProcessExplicitAppUserModelID(ctypes.c_wchar_p(APP_NAME))


def _set_dwm(window, attribute, value):
    value = ctypes.c_int(value)
    _dwm.DwmSetWindowAttribute(int(window.winId()), attribute, ctypes.byref(value), ctypes.sizeof(value))


def round_corners(window):
    """The rounded corners and shadow every other Windows 11 window has. Has no
    effect on Windows 10."""
    _set_dwm(window, 33, 2)


def restore_quietly(window):
    """Undo minimizing without taking the keyboard away from anybody. Qt can only
    do both at once."""
    _user32.ShowWindow(wintypes.HWND(int(window.winId())), 4)  # SW_SHOWNOACTIVATE


def dark_title_bar(window, dark):
    _set_dwm(window, 20, int(dark))


def may_interrupt():
    """False during presentations, games and other full-screen apps."""
    state = ctypes.c_int()
    if _shell32.SHQueryUserNotificationState(ctypes.byref(state)) != 0:
        return True
    return state.value not in (2, 3, 4)


def animations_enabled():
    """Settings > Accessibility > Visual effects > Animation effects."""
    enabled = wintypes.BOOL(True)
    _user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(enabled), 0)
    return bool(enabled.value)


# -- starting with Windows --------------------------------------------------


def _start_command():
    if FROZEN:
        return f'"{sys.executable}" --quiet'
    python = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    return f'"{python}" "{PACKAGE.parent / "main.py"}" --quiet'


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
