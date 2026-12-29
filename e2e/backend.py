"""The Python half of the app for the tests of the windows. It's the real thing, but
Claude is a stand-in, and so are the Recycle Bin and everything else that belongs
to the computer. The call `pretend` says how they behave."""

import os
import sys
import time
from pathlib import Path

HOME = Path(os.environ["LAZYCAT_HOME"])
os.environ["USERPROFILE"] = str(HOME.parent)  # so that Downloads isn't the real one
ROOT = Path(__file__).resolve().parent.parent / "backend"
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]

from test_engine import FakeClaude  # noqa: E402

from lazycat import controller, server, system  # noqa: E402
from lazycat.core import actions, engine, inbox, secrets  # noqa: E402

now = {"key": "", "keys accepted": True, "may interrupt": True, "answers": {}, "autostart": False}


def recycle(path):
    folder = HOME / "bin"
    folder.mkdir(exist_ok=True)
    target = folder / f"{len(list(folder.iterdir()))}-{os.path.basename(path)}"
    os.rename(path, target)
    return str(target)


def write_key(key):
    if not now["keys accepted"]:
        raise OSError
    now["key"] = key


class Claude(FakeClaude):
    def ask(self, request):
        """`answers` has what to say about a file, with the end of a folder's path instead of its number."""
        answer = super().ask(request)
        wanted = now["answers"].get(answer["filename"], now["answers"].get("*", {}))
        if "folder" in wanted:
            lines = request["system"][0]["text"].partition("Folders:\n")[2].splitlines()
            number = next(n for n, line in enumerate(lines, 1) if line.strip(" *").endswith(wanted["folder"]))
            wanted = wanted | {"folder": number}
        return answer | wanted


def pretend(**changes):
    for name, value in changes.items():
        name = name.replace("_", " ")
        if name in ("fail", "delay"):
            setattr(FakeClaude, name, value)
        else:
            now[name] = value


actions.recycle = recycle
engine.Claude, inbox.SETTLE = Claude, 0.12
secrets.read_api_key, secrets.write_api_key = lambda: now["key"], write_key
system.starts_with_windows, system.start_with_windows = lambda: now["autostart"], lambda on: pretend(autostart=on)
system.may_interrupt = lambda: now["may interrupt"]
controller.UNDO_SECONDS = 30
controller.CALLS |= {"pretend": "pretend", "say": "say"}
controller.Controller.pretend = lambda self, changes: pretend(**changes)
controller.Controller.say = lambda self, text: (self._say(text), self._touch("status")) and None

if __name__ == "__main__":
    sys.exit(server.main())
