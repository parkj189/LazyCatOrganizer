"""The API key, kept in Windows Credential Manager instead of a plain text file."""

import ctypes
import os
import time
from ctypes import wintypes

from lazycat import APP_NAME

_GENERIC, _LOCAL_MACHINE, _NOT_FOUND = 1, 2, 1168


class _Credential(ctypes.Structure):
    _fields_ = [
        ("Flags", wintypes.DWORD), ("Type", wintypes.DWORD), ("TargetName", wintypes.LPWSTR),
        ("Comment", wintypes.LPWSTR), ("LastWritten", wintypes.FILETIME), ("BlobSize", wintypes.DWORD),
        ("Blob", ctypes.POINTER(ctypes.c_char)), ("Persist", wintypes.DWORD),
        ("AttributeCount", wintypes.DWORD), ("Attributes", ctypes.c_void_p),
        ("TargetAlias", wintypes.LPWSTR), ("UserName", wintypes.LPWSTR),
    ]


_api = ctypes.WinDLL("advapi32", use_last_error=True)
_api.CredReadW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                           ctypes.POINTER(ctypes.POINTER(_Credential))]
_api.CredWriteW.argtypes = [ctypes.POINTER(_Credential), wintypes.DWORD]
_api.CredDeleteW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD]
_api.CredFree.argtypes = [ctypes.c_void_p]


def _target():
    # A redirected data folder gets its own entry, so a trial run can't
    # overwrite the key the real app uses.
    home = os.environ.get("LAZYCAT_HOME")
    return f"{APP_NAME}/api-key" + (f"@{os.path.normcase(os.path.abspath(home))}" if home else "")


def read_api_key():
    found = ctypes.POINTER(_Credential)()
    if not _api.CredReadW(_target(), _GENERIC, 0, ctypes.byref(found)):
        return ""
    try:
        credential = found.contents
        return ctypes.string_at(credential.Blob, credential.BlobSize).decode("utf-8")
    finally:
        _api.CredFree(found)


def write_api_key(key):
    """Store the key, or remove it if `key` is empty."""
    # Windows can report success and still lose a change when another program
    # changes its own credentials at the same moment, so check that it arrived.
    for _ in range(5):
        _write(key)
        if read_api_key() == key:
            return
        time.sleep(0.1)
    raise OSError("Windows Credential Manager didn't keep the key")


def _write(key):
    if not key:
        if not _api.CredDeleteW(_target(), _GENERIC, 0) and ctypes.get_last_error() != _NOT_FOUND:
            raise ctypes.WinError(ctypes.get_last_error())
        return
    blob = key.encode("utf-8")
    buffer = ctypes.create_string_buffer(blob, len(blob))
    credential = _Credential(
        Type=_GENERIC, TargetName=_target(), BlobSize=len(blob),
        Blob=ctypes.cast(buffer, ctypes.POINTER(ctypes.c_char)), Persist=_LOCAL_MACHINE, UserName=APP_NAME,
    )
    if not _api.CredWriteW(ctypes.byref(credential), 0):
        raise ctypes.WinError(ctypes.get_last_error())
