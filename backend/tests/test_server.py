"""The Python half as Electron sees it: a line of JSON for each message, both ways."""

import json
import os
import queue
import re
import subprocess
import sys
import threading
from pathlib import Path

import pytest
from conftest import write
from test_claude import Api
from test_engine import FakeClaude

from lazycat import __version__, server
from lazycat.controller import CALLS, SECTIONS, Controller
from lazycat.core import engine
from lazycat.core.settings import Settings
from lazycat.loop import Loop

ROOT = Path(__file__).resolve().parents[2]


class Window:
    """Runs the server on a thread and talks to it through pipes."""

    def __init__(self):
        (there, self._to_server), (from_server, back) = os.pipe(), os.pipe()
        self._to_server = os.fdopen(self._to_server, "w", encoding="utf-8")
        self._messages, self._seen, self._number, self.result = queue.Queue(), [], 0, None
        loop = Loop()
        wire = server.Wire(os.fdopen(there, "rb"), os.fdopen(back, "wb"), loop)

        def serve():
            self.result = server.serve(loop, wire)

        def read():
            for line in os.fdopen(from_server, "rb"):
                assert line.isascii()
                self._messages.put(json.loads(line))

        self._thread = threading.Thread(target=serve, daemon=True)
        self._thread.start()
        threading.Thread(target=read, daemon=True).start()

    def hear(self, wanted, seconds=8):
        """The first message from now on for which `wanted(message)` is true."""
        while True:
            message = self._messages.get(timeout=seconds)
            self._seen.append(message)
            if wanted(message):
                return message

    def event(self, name, wanted=lambda data: True):
        return self.hear(lambda message: message.get("event") == name and wanted(message["data"]))["data"]

    def call(self, name, *args):
        self._number += 1
        self._to_server.write(json.dumps({"id": self._number, "call": name, "args": args}) + "\n")
        self._to_server.flush()
        return self.hear(lambda message: message.get("id") == self._number)

    def close(self):
        self._to_server.close()
        self._thread.join(8)
        return self.result


@pytest.fixture
def window(folders, impatient, recycle_bin, monkeypatch):
    monkeypatch.setattr(engine, "Claude", FakeClaude)
    FakeClaude.asked, FakeClaude.fail, FakeClaude.delay = [], None, 0.0
    downloads, documents = folders
    (documents / "Trips").mkdir()
    Settings(watch_folder=str(downloads), library_folders=[str(documents)], panel_x=7, panel_y=9).save()
    window = Window()
    yield window
    window.close()


def test_from_hello_to_goodbye(window, folders, home):
    downloads, documents = folders
    assert window.event("hello") == {"version": __version__, "home": str(home), "damaged": False, "panel": [7, 9]}
    for section in SECTIONS:  # in this order, before anything else
        assert window.hear(lambda message: message.get("event") != "cat")["event"] == section

    window.event("folders", lambda folders: folders["revision"])  # it's watching by now
    write(downloads / "Trips – Zürich ✈.txt")  # no matter what's in a name
    assert window.event("needsAnswer") == "Trips – Zürich ✈.txt"
    card = window.call("matchFolders", "tri")
    assert [match["short"] for match in card["result"]] == ["…\\Trips"]
    problem = {"action": "move", "folder": str(documents / "Trips"), "subfolder": "", "filename": "a?", "renameTo": ""}
    number = window.call("plan")["result"]["files"][0]["id"]
    assert "can't contain" in window.call("approve", number, problem)["result"]["filename"]
    assert window.call("approve", number, problem | {"filename": "Zürich.txt"}) == {"id": 4, "result": {}}
    window.event("status", lambda status: status["text"] == "Moved to Trips" and status["phase"] == "idle")
    assert (documents / "Trips" / "Zürich.txt").exists()

    # A mistake in one call is no reason to stop.
    assert "KeyError" in window.call("fly")["error"]
    assert "TypeError" in window.call("undo")["error"]
    assert window.call("history")["result"][0]["name"] == "Zürich.txt"
    assert window.close() == 0


def test_only_one_at_a_time(window, monkeypatch):
    window.event("hello")
    single = server.system.SingleInstance
    monkeypatch.setattr(server.system, "SingleInstance", lambda: single(patience=0))
    second = Window()
    assert second.event("taken") is None
    window.event("summoned")  # so that the first one can show itself
    assert second.close() == 0


def test_the_real_process_reaches_claude(home, tmp_path):
    """Everything as it is in the app: this program, started by another one, and
    the helper process it starts itself. Only the API is a stand-in."""
    api = Api()
    environment = os.environ | {"USERPROFILE": str(tmp_path), "ANTHROPIC_API_KEY": "x", "ANTHROPIC_BASE_URL": api.url}
    process = subprocess.Popen([sys.executable, str(ROOT / "backend" / "main.py")], env=environment,
                               stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    try:
        process.stdin.write(b'{"id": 1, "call": "checkClaude", "args": []}\n')
        process.stdin.flush()
        # From here on it waits for the next line, which doesn't come.
        states = []
        while "ok" not in states:
            message = json.loads(process.stdout.readline())
            if message.get("event") == "claude":
                states.append(message["data"]["state"])
        assert states[0] == "" and "checking" in states
        process.stdin.close()
        assert process.wait(10) == 0
    finally:
        process.kill()
        api.server.shutdown()


# -- what both halves have to agree on, in Python and in TypeScript ------------

PROTOCOL = (ROOT / "app" / "shared" / "protocol.ts").read_text(encoding="utf-8")


def members(interface):
    """The names in one of the interfaces of protocol.ts"""
    body = re.search(rf"^export interface {interface}\b.*?{{\n(.*?)^}}", PROTOCOL, re.M | re.S)[1]
    return set(re.findall(r"^  (\w+)\??[:(<]", body, re.M))


def test_both_halves_speak_the_same_language(folders, store, monkeypatch, impatient, recycle_bin):
    assert set(CALLS) == members("Calls")
    assert set(SECTIONS) == members("State")
    assert json.loads((ROOT / "package.json").read_text(encoding="utf-8"))["version"] == __version__

    downloads, documents = folders
    (documents / "Trips").mkdir()
    write(documents / "a.txt", "twin")
    write(documents / "b.txt", "twin")
    monkeypatch.setattr(engine, "Claude", FakeClaude)
    FakeClaude.asked, FakeClaude.fail, FakeClaude.delay = [], None, 0.0
    settings = Settings(watch_folder=str(downloads), library_folders=[str(documents)])
    loop = Loop()
    controller = Controller(settings, store, lambda *_: None, loop)

    def until(condition):
        for _ in range(800):
            if condition():
                return
            loop.turn(0.01)
        raise AssertionError("timed out waiting")

    controller.start()
    try:
        until(lambda: controller.match_folders(""))
        write(downloads / "Trips.txt")
        until(lambda: controller.phase == "review")
        status = controller.status_section()
        card = status["card"]
        suggestion = card["suggestion"]
        plan = controller.plan()
        controller.scan()
        until(lambda: controller.duplicates["state"] == "done")
        controller.approve(card["id"], {"action": "move", "folder": suggestion["folder"]["path"], "subfolder": "",
                                        "filename": "Trips.txt", "renameTo": ""})
        until(lambda: controller.entries())
        group = controller.duplicates["groups"][0]
        shapes = {
            "Options": controller.options_section(), "Model": controller.options_section()["models"][0],
            "ClaudeStatus": controller.claude_section(), "Status": status, "Card": card, "Suggestion": suggestion,
            "Folder": suggestion["folder"], "Plan": plan, "Entry": controller.entries()[0],
            "Duplicates": controller.duplicates, "CopyGroup": group, "CopyOfFile": group["files"][0],
        }
        assert {name: set(shape) for name, shape in shapes.items()} == {name: members(name) for name in shapes}
        # A match is a folder with a few things more.
        assert set(controller.match_folders("")[0]) == members("Match") | members("Folder")
    finally:
        controller.stop()
