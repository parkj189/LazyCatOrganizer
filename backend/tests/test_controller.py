import json
import os
import time
from datetime import datetime, timedelta

import pytest
from conftest import wait_for, write
from test_engine import FakeClaude

from lazycat import controller as controller_module
from lazycat import system
from lazycat.controller import SECTIONS, Controller, picker_label, when
from lazycat.core import engine as engine_module
from lazycat.core.library import DuplicateGroup
from lazycat.core.settings import Settings
from lazycat.loop import Loop


class Desk:
    """The controller with a real engine behind it, and the user's hands."""

    def __init__(self, folders, store, library=True):
        self.store, self.loop = store, Loop()
        self.sent = []  # everything the windows were told
        self.downloads, self.documents = folders
        self.trips = self.documents / "Trips"
        self.trips.mkdir()
        (self.documents / "Finance" / "Invoices").mkdir(parents=True)
        self.app = Controller(Settings(watch_folder=str(self.downloads),
                                       library_folders=[str(self.documents)] if library else []), store,
                              lambda *message: self.sent.append(json.loads(json.dumps(message))), self.loop)
        self.app.introduce()
        self.app.start()
        if library:
            self.until(lambda: store.get("inbox_folder") and self.app._folders and self.app.claude["state"] == "ok")

    def until(self, condition, seconds=8):
        def met():
            while self.loop.turn(0.002):
                pass
            return condition()
        return wait_for(met, seconds)

    def settle(self, seconds=0.3):
        end = time.monotonic() + seconds
        self.until(lambda: time.monotonic() > end)

    def told(self, event):
        """What the windows were told under this name, in order."""
        return [data for name, data in self.sent if name == event]

    def screen(self):
        """The state as the windows know it, put together from what they were told."""
        state = {}
        for name, data in self.sent:
            if name in SECTIONS:
                state[name] = state.get(name, {}) | data
        return state

    def download(self, name, content=None):
        path = write(self.downloads / name, content or f"content of {name}")
        self.until(lambda: any(item.name == name for item in self.app._ready.values()))
        return path

    @property
    def suggestion(self):
        return self.app.card["suggestion"]

    def choice(self, **changes):
        s = self.suggestion
        return {"action": s["action"], "folder": s["folder"]["path"], "subfolder": s["subfolder"],
                "filename": s["filename"], "renameTo": s["renameTo"]} | changes

    def answer(self, **changes):
        """Click Approve, without waiting for what comes of it."""
        return self.app.approve(self.app.card["id"], self.choice(**changes))

    def approve(self, **changes):
        self.answer(**changes)
        self.until(lambda: not self.app._busy)

    def skip(self):
        self.app.skip(self.app.card["id"])

    def approve_all(self):
        self.app.approve_all([line["id"] for line in self.app.plan()["files"]])
        self.until(lambda: not self.app._busy)

    def undo_last(self):
        self.app.undo_last(self.app.status_section()["undoable"])


@pytest.fixture
def make_desk(folders, store, monkeypatch, recycle_bin, impatient):
    monkeypatch.setattr(engine_module, "Claude", FakeClaude)
    monkeypatch.setattr(system, "starts_with_windows", lambda: False)
    FakeClaude.asked, FakeClaude.fail, FakeClaude.delay = [], None, 0.0
    desks = []

    def make(**options):
        desks.append(Desk(folders, store, **options))
        return desks[-1]

    yield make
    for desk in desks:
        desk.app.stop()


@pytest.fixture
def desk(make_desk):
    return make_desk()


def test_a_file_from_arrival_to_undo(desk):
    app = desk.app
    assert app.phase == "idle" and app.headline == "Waiting for a download…" and app.card is None
    FakeClaude.delay = 0.4
    write(desk.downloads / "Trips plan.txt", "x")
    desk.until(lambda: app.phase == "thinking")
    assert app.headline == "Looking at Trips plan.txt…" and app.card["about"] == "Text file · 1 B"
    desk.until(lambda: app.phase == "review")
    s = desk.suggestion
    assert app.headline == "Found something!"
    assert (s["action"], s["folder"]["path"], s["filename"], s["reason"], s["sure"]) == (
        "move", str(desk.trips), "Trips plan.txt", "Because.", True)
    assert s["folder"]["label"] == "Documents › Trips" and not s["folder"]["own"]
    desk.approve()
    assert (desk.trips / "Trips plan.txt").exists()
    assert app.phase == "idle" and app.headline == "Moved to Trips" and app.can_undo
    assert app.recent[0]["name"] == "Trips plan.txt" and app.recent[0]["where"] == "Documents › Trips"
    desk.undo_last()
    desk.until(lambda: app.phase == "review")
    assert (desk.downloads / "Trips plan.txt").exists() and not app.can_undo
    assert desk.suggestion["folder"]["path"] == str(desk.trips) and app.recent == [] and len(FakeClaude.asked) == 1


def test_changes_by_the_user_count(desk):
    desk.download("Trips plan.txt")
    desk.approve(action="new", folder=str(desk.documents), subfolder="Italy / Rome", filename="Plan.txt")
    assert (desk.documents / "Italy" / "Rome" / "Plan.txt").exists()
    entry = desk.app.entries()[0]
    assert entry["oldName"] == "Trips plan.txt" and entry["where"] == "Documents › Italy › Rome"
    assert entry["reason"].startswith("Your choice. The suggestion was Documents › Trips")


def test_a_typed_name_keeps_its_ending(desk):
    desk.download("Trips plan.txt")
    desk.approve(filename="Plan v1.2")
    assert (desk.trips / "Plan v1.2.txt").exists()


def test_bad_input_is_refused(desk):
    path = desk.download("Trips plan.txt")
    check = lambda **changes: desk.app.check(desk.choice(**changes))
    assert check() == {}
    assert "can't contain" in check(filename="a:b.txt")["filename"]
    assert check(filename=" ")["filename"]
    assert check(folder=str(desk.documents / "nope"))["folder"]
    assert check(action="new", subfolder="")["subfolder"] and check(action="new", subfolder="..\\up")["subfolder"]
    assert check(renameTo="CON")["renameTo"]
    assert check(action="delete", filename="", folder="") == {}
    assert desk.answer(filename="a:b.txt") == check(filename="a:b.txt")
    desk.settle(0.2)
    assert os.path.exists(path) and desk.app.phase == "review"


def test_new_files_wait_in_line(desk):
    desk.download("Trips one.txt")
    desk.download("Trips two.txt")
    write(desk.downloads / "Trips three.txt", "3")
    desk.until(lambda: desk.app.waiting == 2)
    assert desk.app.card["name"] == "Trips one.txt"
    desk.approve()
    assert desk.app.card["name"] == "Trips two.txt" and desk.app.headline == "Moved to Trips"


def test_approve_all_does_what_the_list_said(desk):
    app = desk.app
    write(desk.documents / "same.bin", b"twin" * 100)
    for name in ("Trips one.txt", "other.txt"):
        desk.download(name)
    desk.download("copy.bin", b"twin" * 100)
    FakeClaude.fail = "network"
    desk.download("unclear.txt")
    plan = app.plan()
    assert [(line["name"], line["where"]) for line in plan["files"]] == [
        ("Trips one.txt", "Documents › Trips"), ("other.txt", "New: Documents › Misc"),
        ("copy.bin", "Recycle Bin, you already have it")]
    assert plan["remaining"] == 1 and app.status_section()["sureCount"] == 3
    FakeClaude.fail = None
    late = desk.download("Trips late.txt")  # came in while the user was looking at the list
    app.approve_all([line["id"] for line in plan["files"]])
    desk.until(lambda: not app._busy)
    assert os.path.exists(late) and sorted(os.listdir(desk.downloads)) == ["Trips late.txt", "unclear.txt"]
    assert app.headline == "3 files done" and app.can_undo
    desk.undo_last()
    desk.until(lambda: len(os.listdir(desk.downloads)) == 5)


def test_approve_all_mentions_that_a_folder_gets_another_name(desk, monkeypatch):
    desk.store.add_own_folder(str(desk.trips))
    ask = FakeClaude.ask
    monkeypatch.setattr(FakeClaude, "ask", lambda self, request: ask(self, request) | {"rename_folder_to": "Travel"})
    desk.download("Trips plan.txt")
    assert [line["where"] for line in desk.app.plan()["files"]] == ["Documents › Trips, renamed to Travel"]


def test_undoing_several_of_which_one_is_gone(desk):
    app = desk.app
    for number in range(3):
        desk.download(f"Trips {number}.txt")
    desk.approve_all()
    (desk.trips / "Trips 1.txt").unlink()
    desk.undo_last()
    desk.until(lambda: not app._undoing)
    assert app.headline.startswith("1 of 3 couldn't be put back. ") and len(os.listdir(desk.downloads)) == 2
    entry, = [entry for entry in app.entries() if entry["problem"]]
    assert entry["name"] == "Trips 1.txt" and entry["undoable"]


def test_the_lists_follow_at_their_own_pace(desk):
    app = desk.app
    desk.settle(0.4)
    before = len(desk.told("history"))
    for _ in range(20):
        app._on_history()
    app._look_at_the_date()
    desk.settle(0.5)
    assert len(desk.told("history")) == before + 1
    app._today -= timedelta(days=1)  # and then it's midnight: "14:05" has to become "Yesterday 14:05"
    app._look_at_the_date()
    desk.until(lambda: len(desk.told("history")) == before + 2)


def test_a_failure_stays_on_the_card(desk):
    app = desk.app
    path = desk.download("Trips plan.txt")
    with open(path, "rb"):
        desk.approve()
        assert app.phase == "review" and "open in another program" in desk.suggestion["error"]
        assert app.headline == "That didn't work" and not app.can_undo
    desk.approve()
    assert app.phase == "idle" and (desk.trips / "Trips plan.txt").exists()


def test_skip_can_be_undone_while_the_message_shows(desk, monkeypatch):
    app = desk.app
    desk.download("Trips plan.txt")
    desk.skip()
    desk.until(lambda: app.phase == "idle")
    assert app.headline == "Skipped" and app.can_undo and app.recent == []
    desk.undo_last()
    desk.until(lambda: app.phase == "review")
    monkeypatch.setattr(controller_module, "UNDO_SECONDS", 0.3)
    desk.skip()
    desk.until(lambda: app.phase == "idle")
    desk.until(lambda: app.headline == "Waiting for a download…")
    assert not app.can_undo


def test_a_file_that_disappears(desk):
    path = desk.download("Trips plan.txt")
    os.remove(path)
    desk.until(lambda: desk.app.phase == "idle")
    assert desk.app.card is None


def test_trouble_with_claude(desk):
    FakeClaude.fail = "key"
    desk.download("Trips plan.txt")
    s = desk.suggestion
    assert s["source"] == "offline" and not s["sure"] and desk.app.status_section()["sureCount"] == 0
    assert "API key" in s["reason"] and s["folder"]["path"] == str(desk.trips)
    assert desk.app.claude["needsSettings"] and "API key" in desk.app.claude["text"]


def test_asking_claude_again(desk):
    app = desk.app
    FakeClaude.fail = "busy"
    desk.download("Trips plan.txt")
    assert desk.suggestion["source"] == "offline"
    FakeClaude.fail = None
    app.ask_again(app.card["id"])
    desk.until(lambda: app.phase == "review" and desk.suggestion["source"] == "claude")
    assert desk.told("needsAnswer") == ["Trips plan.txt"]  # it's the same file, so nobody is called for it twice


def test_replacing_the_key_while_a_file_is_waiting(desk):
    app = desk.app
    FakeClaude.fail = "key"
    desk.download("Trips plan.txt")
    FakeClaude.delay = 0.3
    desk.answer(folder="", filename="")  # refused, so nothing is under way
    app.save_key("good-key")
    desk.answer()  # this can come too late: the file may be getting a second look by now
    desk.until(lambda: app.phase != "review")
    if app.phase == "thinking":
        desk.until(lambda: app.phase == "review")
        assert desk.suggestion["source"] == "claude" and not desk.suggestion["busy"] and app.waiting == 0
        desk.approve()
    assert (desk.trips / "Trips plan.txt").exists()
    desk.until(lambda: app.claude["state"] == "ok")


def test_waiting_files_survive_a_change_of_settings(desk):
    desk.download("Trips plan.txt")
    before = desk.app.card
    desk.app.set_option("model", "claude-haiku-5-5")
    desk.until(lambda: desk.app.claude["state"] == "ok")
    desk.settle(0.5)
    assert desk.app.card == before and desk.app.waiting == 0


def test_watching_another_folder(desk, tmp_path):
    path = desk.download("Trips plan.txt")
    (tmp_path / "Inbox").mkdir()
    desk.app.set_watch_folder(str(tmp_path / "Inbox"))
    desk.until(lambda: desk.app.phase == "idle")
    assert os.path.exists(path)


def test_the_connection_to_claude(desk):
    app = desk.app
    FakeClaude.fail = "network"
    app.check_claude()
    app.check_claude()
    assert app.claude["state"] == "checking"
    desk.until(lambda: app.claude["state"] == "network")
    assert app.claude["text"] == "Claude can't be reached." and not app.claude["needsSettings"]
    FakeClaude.fail = None
    desk.download("Trips plan.txt")
    assert app.claude["text"] == "Connected."
    app.remove_key()
    desk.until(lambda: app.claude["state"] == "")  # another key, or none, is another story
    assert not app.settings.sign_in  # nor is Claude used in some other way


def test_a_missing_key_is_noticed_during_setup(make_desk):
    FakeClaude.fail = "nokey"
    desk = make_desk(library=False)
    app = desk.app
    desk.settle(0.2)
    assert app.claude["state"] == ""
    app.add_library_folder(str(desk.documents))
    desk.until(lambda: app.claude["needsSettings"])
    assert app.phase == "idle" and app.claude["text"] == "There is no API key for Claude yet."
    app.add_library_folder(str(desk.downloads))  # it doesn't go on about it
    assert app.claude["state"] != "checking"


def test_a_duplicate(desk):
    write(desk.trips / "old.bin", b"12345" * 50)
    desk.download("new.bin", b"12345" * 50)
    s = desk.suggestion
    assert s["action"] == "delete" and s["originalLabel"] == "Documents › Trips › old.bin"
    assert s["folder"]["path"] == str(desk.trips)  # what the picker starts with if the user keeps it


def test_a_library_folder_that_is_away(desk, monkeypatch):
    app, away = desk.app, desk.documents.with_name("Away")
    monkeypatch.setattr(engine_module, "CHECK_MISSING", 0.2)
    desk.documents.rename(away)
    app.refresh_folders()
    desk.until(lambda: app.stranded)
    assert app.missing == [str(desk.documents)] and app.headline == "Can't find Documents"
    write(desk.downloads / "Trips plan.txt", "x")
    desk.settle(0.6)
    assert app.phase == "idle" and app.headline == "Can't find Documents"  # it isn't "Looking at" anything
    away.rename(desk.documents)
    desk.until(lambda: app.phase == "review")
    assert app.missing == [] and desk.suggestion["folder"]["path"] == str(desk.trips)


def test_pausing(desk):
    app = desk.app
    app.toggle_pause()
    assert app.paused and app.headline == "Not watching"
    write(desk.downloads / "while away.txt", "x")
    desk.settle(0.15)
    app.toggle_pause()
    desk.settle(0.6)
    assert app.phase == "idle"  # it's left alone, even though the app was back that soon
    desk.download("Trips back.txt")


def test_starts_with_setup(make_desk):
    desk = make_desk(library=False)
    app = desk.app
    assert app.phase == "setup"
    app.add_library_folder(str(desk.documents))
    app.add_library_folder(str(desk.documents).upper())  # the same one
    assert app.phase == "idle" and app.options_section()["libraryFolders"] == [str(desk.documents)]
    desk.until(lambda: desk.store.get("inbox_folder") and app._folders)
    desk.download("Trips plan.txt")
    app.remove_library_folder(str(desk.documents))
    assert app.phase == "setup"


def test_options_are_kept(desk, home, monkeypatch):
    app, calls = desk.app, []
    monkeypatch.setattr(system, "start_with_windows", calls.append)
    app.set_option("theme", "dark")
    app.set_option("popup", False)
    app.set_option("autostart", True)
    app.set_option("model", "claude-haiku-5-5")
    assert calls == [True] and app.claude["state"] == "checking"
    saved = json.loads((home / "settings.json").read_text(encoding="utf-8"))
    assert (saved["theme"], saved["popup"], saved["model"]) == ("dark", False, "claude-haiku-5-5")
    assert not app.options_section()["hasKey"] and app.save_key(" sec\r\nret\u200b ") == ""
    assert controller_module.secrets.read_api_key() == "secret"
    assert app.options_section()["hasKey"] and "secret" not in (home / "settings.json").read_text(encoding="utf-8")
    assert app.save_key(" \n") and app.options_section()["hasKey"]  # pressing Enter in an empty box doesn't delete anything


def test_duplicate_scan(desk):
    app = desk.app
    for place in (desk.documents / "a.bin", desk.trips / "b.bin", desk.downloads / "c.bin"):
        write(place, b"copy" * 300)
    app.scan()
    desk.until(lambda: app.duplicates["state"] == "done")
    group, = app.duplicates["groups"]
    assert group["size"] == 1200 and {file["where"] for file in group["files"]} == {
        "Documents", "Documents › Trips", "Downloads"}
    assert [file["where"] for file in group["files"] if file["surplus"]] == ["Downloads"]
    paths = [file["path"] for file in group["files"]]
    app.remove_copies(paths)  # all of them: refused, one has to stay
    desk.until(lambda: app.duplicates["state"] == "done")
    assert all(os.path.exists(path) for path in paths)
    app.remove_copies(paths[1:])
    desk.until(lambda: app.duplicates["note"].startswith("2 copies"))
    assert os.path.exists(paths[0]) and not os.path.exists(paths[1]) and app.duplicates["groups"] == []
    assert [entry["action"] for entry in app.entries()[:2]] == ["deleted", "deleted"]


def test_stopping_a_scan(desk, monkeypatch):
    app = desk.app
    monkeypatch.setattr(app.engine, "scan", lambda: None)
    app.scan()
    assert app.duplicates["state"] == "scanning"
    app._on_scan_stopped("")
    assert (app.duplicates["state"], app.duplicates["note"]) == ("idle", "Stopped.")
    group = DuplicateGroup(3_000_000_000, (str(desk.trips / "a.iso"), str(desk.trips / "b.iso")))
    app._on_scan_finished([group], 2, 0)
    app.scan()
    app._on_scan_stopped("")
    assert app.duplicates["state"] == "done" and len(app.duplicates["groups"]) == 1  # what it knew before


def test_folder_search(desk):
    app = desk.app
    labels = lambda query: [match["short"] for match in app.match_folders(query)]
    assert labels("") == ["…\\Documents", "…\\Finance", "…\\Invoices", "…\\Trips"]
    assert labels("in")[:2] == ["…\\Invoices", "…\\Finance"]  # beginning with it comes first
    assert labels("nothing like it") == []
    assert app.match_folders("")[0]["root"] and not app.match_folders("trips")[0]["root"]
    assert app.match_folders("inv")[0]["parent"] == "Documents › Finance"
    before = app.folders_section()["revision"]
    for number in range(40):  # made while the list is open
        (desk.documents / f"Area {number}").mkdir()
    app.refresh_folders()
    desk.until(lambda: app.folders_section()["revision"] > before)
    assert len(labels("")) == 44 and len(labels("area")) == 40


@pytest.mark.parametrize("query, label", [
    ("", "…\\Finance"),
    ("fin", "…\\Finance"),
    ("C:\\Users\\Pa", "…\\Park\\Documents\\Finance"),
    ("c:/users/park/documents/f", "…\\Finance"),
    ("C:", "…\\Finance"),
    ("C:\\", "…\\Finance"),
    ("documents\\fin", "…\\Users\\Park\\Documents\\Finance"),
])
def test_picker_label(query, label):
    assert picker_label("C:\\Users\\Park\\Documents\\Finance", query) == label


def test_when():
    now = datetime.now().replace(hour=12, minute=5)
    assert when(now.timestamp()) == "12:05"
    assert when((now - timedelta(days=1)).timestamp()) == "Yesterday 12:05"
    long_ago = now.replace(year=now.year - 2, month=3, day=4)
    assert when(long_ago.timestamp()) == f"Mar 4, {now.year - 2}"
