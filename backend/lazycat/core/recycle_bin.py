"""Putting files into the Recycle Bin, and knowing where they went.

Without the name a file has in the bin there is no undo, and only one of
Windows' ways to delete a file tells it: IFileOperation, which reports to an
object that the caller brings along. That is `_Listener`, a COM object made by
hand, because this is the only place in the app that needs one.
"""

import contextlib
import ctypes
import uuid
from ctypes import POINTER, WINFUNCTYPE, byref, c_void_p, c_wchar_p, cast
from ctypes import c_long as _HRESULT
from ctypes import c_uint as _UINT
from ctypes import c_ulong as _DWORD

_ole32, _shell32 = ctypes.OleDLL("ole32"), ctypes.OleDLL("shell32")  # these raise OSError by themselves
_ole32.CoTaskMemFree.argtypes, _ole32.CoTaskMemFree.restype = [c_void_p], None
_ole32.CoUninitialize.argtypes, _ole32.CoUninitialize.restype = [], None

# No questions, no progress window, no error messages: the app has its own.
_QUIETLY_INTO_THE_BIN = 0x40 | 0x10 | 0x4 | 0x400 | 0x80000
_WILL_BE_RECYCLED = 0x80
_AS_FILE_PATH = 0x80058000
_OK, _FAILED, _NO_INTERFACE = 0, -2147467259, -2147467262


class _Guid(ctypes.Structure):
    _fields_ = [("bytes", ctypes.c_ubyte * 16)]

    def __init__(self, text):
        super().__init__((ctypes.c_ubyte * 16)(*uuid.UUID(text).bytes_le))


_FILE_OPERATION = _Guid("3ad05575-8857-4850-9277-11b85bdb8e09")
_I_FILE_OPERATION = _Guid("947aab5f-0a5c-4c13-b4d6-4bf7836fc9f8")
_I_LISTENER = _Guid("04b0f1a7-9490-44bc-96e1-4296a31252e2")
_I_SHELL_ITEM = _Guid("43826d1e-e718-42ee-bc55-a1e261c37bfe")
_I_UNKNOWN = _Guid("00000000-0000-0000-c000-000000000046")

# Where in an object's table of functions they are
_RELEASE = 2
_SET_FLAGS, _DELETE_ITEM, _PERFORM = 5, 18, 21  # of IFileOperation
_GET_NAME = 5  # of IShellItem


def _call(this, index, types=(), *arguments, result=ctypes.HRESULT):
    table = cast(this, POINTER(POINTER(c_void_p))).contents
    return WINFUNCTYPE(result, c_void_p, *types)(table[index])(this, *arguments)


@contextlib.contextmanager
def _released(this):
    try:
        yield this
    finally:
        if this:
            _call(this, _RELEASE, result=_DWORD)


class _Listener:
    """An IFileOperationProgressSink. Only two of its functions matter here; the
    others are there because Windows expects a complete table."""

    # What each function takes besides the object itself, in the order of the table
    _TAKES = {
        "query_interface": (c_void_p, POINTER(c_void_p)), "add_reference": (), "release": (),
        "start": (), "finish": (_HRESULT,),
        "before_rename": (_DWORD, c_void_p, c_wchar_p),
        "after_rename": (_DWORD, c_void_p, c_wchar_p, _HRESULT, c_void_p),
        "before_move": (_DWORD, c_void_p, c_void_p, c_wchar_p),
        "after_move": (_DWORD, c_void_p, c_void_p, c_wchar_p, _HRESULT, c_void_p),
        "before_copy": (_DWORD, c_void_p, c_void_p, c_wchar_p),
        "after_copy": (_DWORD, c_void_p, c_void_p, c_wchar_p, _HRESULT, c_void_p),
        "before_delete": (_DWORD, c_void_p),
        "after_delete": (_DWORD, c_void_p, _HRESULT, c_void_p),
        "before_new": (_DWORD, c_void_p, c_wchar_p),
        "after_new": (_DWORD, c_void_p, c_wchar_p, c_wchar_p, _DWORD, _HRESULT, c_void_p),
        "progress": (_UINT, _UINT), "reset_timer": (), "pause_timer": (), "resume_timer": (),
    }

    def __init__(self):
        self.deleted, self.place = False, None
        self._functions = [WINFUNCTYPE(_HRESULT, c_void_p, *takes)(getattr(self, name, self._ignore))
                           for name, takes in self._TAKES.items()]
        self._table = (c_void_p * len(self._functions))(*(cast(function, c_void_p).value
                                                          for function in self._functions))
        self._object = c_void_p(ctypes.addressof(self._table))
        self.pointer = cast(ctypes.pointer(self._object), c_void_p)

    @staticmethod
    def _ignore(this, *_):
        return _OK

    def query_interface(self, this, wanted, answer):
        known = ctypes.string_at(wanted, 16) in (bytes(_I_LISTENER.bytes), bytes(_I_UNKNOWN.bytes))
        answer[0] = this if known else None
        return _OK if known else _NO_INTERFACE

    def before_delete(self, this, flags, item):
        """Better not at all than for good, on a drive without a Recycle Bin."""
        return _OK if flags & _WILL_BE_RECYCLED else _FAILED

    def after_delete(self, this, flags, item, result, binned):
        self.deleted = result >= 0
        if binned:
            name = c_void_p()
            with contextlib.suppress(OSError):
                _call(binned, _GET_NAME, (_DWORD, POINTER(c_void_p)), _AS_FILE_PATH, byref(name))
                self.place = ctypes.wstring_at(name)
                _ole32.CoTaskMemFree(name)
        return _OK


def put(path):
    """Returns whether that worked, and what the file is called now if Windows
    says so. The file is never deleted for good."""
    listener, operation, item = _Listener(), c_void_p(), c_void_p()
    _ole32.CoInitializeEx(None, 2)
    try:
        _ole32.CoCreateInstance(byref(_FILE_OPERATION), None, 0x17, byref(_I_FILE_OPERATION), byref(operation))
        with _released(operation):
            _call(operation, _SET_FLAGS, (_DWORD,), _QUIETLY_INTO_THE_BIN)
            _shell32.SHCreateItemFromParsingName(c_wchar_p(path), None, byref(_I_SHELL_ITEM), byref(item))
            with _released(item):
                _call(operation, _DELETE_ITEM, (c_void_p, c_void_p), item, listener.pointer)
                _call(operation, _PERFORM)
    except OSError:
        pass  # `listener.deleted` says how it ended
    finally:
        _ole32.CoUninitialize()
    return listener.deleted, listener.place
