"""The Python half of the app: a process that talks to the windows.

It is started by Electron (app/main/backend.ts) and exchanges one JSON object per
line with it, over its standard input and output:

    {"id": 7, "call": "approve", "args": [...]}       from the windows
    {"id": 7, "result": ...} or {"id": 7, "error": "..."}
    {"event": "status", "data": {...}}                at any time

app/shared/protocol.ts describes the calls and events. When the input ends, the
app is closing, and so does this process as soon as the last file is dealt with.
"""

import json
import os
import sys
import threading

from lazycat import APP_NAME, __version__, system
from lazycat.controller import CALLS, Controller
from lazycat.core import settings
from lazycat.core.log import configure, log
from lazycat.core.paths import data_dir, legacy_dirs
from lazycat.core.store import Store
from lazycat.loop import Loop


class Wire:
    """The connection to the windows."""

    def __init__(self, incoming, outgoing, loop):
        self._incoming, self._outgoing, self._loop = incoming, outgoing, loop
        self._calls = {}

    def send(self, event, data=None):
        self._write({"event": event, "data": data})

    def _write(self, message):
        try:
            # Plain ASCII, so that no file name can be cut in half or misread.
            self._outgoing.write(json.dumps(message, separators=(",", ":")).encode("ascii") + b"\n")
            self._outgoing.flush()
        except (OSError, ValueError):
            self._loop.stop()  # nobody is there any more

    def listen(self, calls):
        self._calls = calls
        threading.Thread(target=self._read, name="wire", daemon=True).start()

    def _read(self):
        for line in self._incoming:
            self._loop.call_soon(self._answer, line)
        self._loop.call_soon(self._loop.stop)

    def _answer(self, line):
        request = json.loads(line)
        try:
            result = self._calls[request["call"]](*request["args"])
        except Exception as problem:
            log.exception("%s failed", request["call"])
            self._write({"id": request["id"], "error": f"{type(problem).__name__}: {problem}"})
        else:
            self._write({"id": request["id"], "result": result})


def claim_pipes():
    """The connection to the windows, for messages only.

    Whatever some library might print goes the way of error messages from now on.
    And the input is ours alone: Windows would hand it on to the helper process for
    Claude, which can't even start then, because it has to wait until this process
    has finished reading from it."""
    incoming, outgoing = os.fdopen(os.dup(0), "rb"), os.fdopen(os.dup(1), "wb")
    nothing = os.open(os.devnull, os.O_RDONLY)
    os.dup2(nothing, 0)
    os.close(nothing)
    os.dup2(2, 1)
    sys.stdout = sys.stderr
    return incoming, outgoing


def main():
    configure()
    loop = Loop()
    wire = Wire(*claim_pipes(), loop)
    try:
        return serve(loop, wire)
    except Exception as problem:
        # There is no console, so the app would just not appear.
        log.exception("The app couldn't start")
        wire.send("broken", str(problem) or type(problem).__name__)
        return 1


def serve(loop, wire):
    instance = system.SingleInstance()
    if not instance.is_first:
        instance.call_first()
        wire.send("taken")
        return 0
    log.info("%s %s", APP_NAME, __version__)
    store = Store(data_dir() / "lazycat.db")
    for folder in legacy_dirs():
        if (folder / "organizer_log").is_dir():
            store.import_legacy(folder / "organizer_log")
            break
    chosen = settings.load()
    controller = Controller(chosen, store, wire.send, loop)
    instance.listen(lambda: loop.call_soon(wire.send, "summoned"))
    wire.send("hello", {"version": __version__, "home": str(data_dir()), "damaged": store.was_damaged,
                        "panel": None if None in (chosen.panel_x, chosen.panel_y) else [chosen.panel_x, chosen.panel_y]})
    controller.introduce()
    wire.listen({name: getattr(controller, method) for name, method in CALLS.items()})
    loop.call_soon(controller.start)
    loop.run()
    controller.stop()
    store.close()
    log.info("Closed")
    return 0
