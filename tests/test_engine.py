import os
import threading
import time

import pytest
from conftest import wait_for, write

from lazycat.core import classify, secrets
from lazycat.core import engine as engine_module
from lazycat.core.actions import Decision
from lazycat.core.claude import ClaudeError
from lazycat.core.engine import Engine, suggested_decision
from lazycat.core.library import Library, Snapshot
from lazycat.core.settings import Settings


class FakeClaude:
    """Files everything under the first folder whose name occurs in the file name.
    Set `fail` to a kind of problem to have every request fail with it, unless
    the key is "good key"."""

    asked, fail, delay = [], None, 0.0

    def __init__(self, key, model):
        self.key, self.state = key, ""

    def warm_up(self):
        pass

    def close(self):
        pass

    def check(self):
        self.state = "ok" if self.key == "good key" else FakeClaude.fail or "ok"

    def ask(self, request):
        time.sleep(FakeClaude.delay)
        name = request["messages"][0]["content"][-1]["text"].splitlines()[0].removeprefix("File name: ")
        FakeClaude.asked.append(name)
        self.check()
        if self.state != "ok":
            raise ClaudeError(self.state)
        folders = request["system"][0]["text"].partition("Folders:\n")[2].splitlines()
        number = next((n for n, line in enumerate(folders, 1) if line.rpartition("\\")[2].strip(" *") in name), 0)
        return {"action": classify.MOVE if number else classify.NEW_FOLDER, "folder": number or 1,
                "new_subfolder": "" if number else "Misc", "filename": name, "reason": "Because.",
                "rename_folder_to": ""}


class Run:
    def __init__(self, folders, store):
        self.downloads, self.documents = folders
        (self.documents / "Trips").mkdir(exist_ok=True)
        self.store, self.events, self.engine = store, [], None

    def start(self):
        self.events.clear()
        settings = Settings(watch_folder=str(self.downloads), library_folders=[str(self.documents)])
        self.engine = Engine(settings, self.store, lambda *event: self.events.append(event))
        self.engine.start()
        wait_for(lambda: self.store.get("inbox_folder"))
        time.sleep(0.15)
        return self

    def of(self, kind):
        return [event[1:] for event in list(self.events) if event[0] == kind]

    def ready(self, name):
        return wait_for(lambda: next((e[0] for e in reversed(self.of("ready")) if e[0].name == name), None))

    def finished(self, count):
        wait_for(lambda: len(self.of("finished")) >= count)
        return self.of("finished")[count - 1]


@pytest.fixture
def run(folders, store, monkeypatch, recycle_bin, impatient):
    monkeypatch.setattr(engine_module, "Claude", FakeClaude)
    FakeClaude.asked, FakeClaude.fail, FakeClaude.delay = [], None, 0.0
    run = Run(folders, store)
    yield run
    if run.engine:
        run.engine.stop()


def test_from_download_to_folder_and_back(run):
    run.start()
    path = write(run.downloads / "Trips to Rome.txt", "ciao")
    item = run.ready("Trips to Rome.txt")
    assert run.of("added")[0][0] is item and item.kind == "text"
    assert suggested_decision(item) == Decision("move", str(run.documents / "Trips"), "Trips to Rome.txt")
    run.engine.answer(item.id, suggested_decision(item))
    _, outcome, entry = run.finished(1)
    assert outcome.destination == str(run.documents / "Trips" / "Trips to Rome.txt")
    assert run.store.entry(entry)["reason"] == "Because."
    time.sleep(0.5)
    assert run.of("removed") == []  # it left because of us

    run.engine.undo(entry, ask_again=True)
    wait_for(lambda: len(run.of("ready")) == 2)
    again = run.of("ready")[1][0]
    assert os.path.exists(path) and again.path == path and again.suggestion == item.suggestion
    time.sleep(1.2)
    assert len(run.of("added")) == 2 and len(FakeClaude.asked) == 1  # not mistaken for a new download
    run.engine.undo(entry)
    run.engine.answer(again.id, Decision("skip"))
    run.finished(2)
    assert os.path.exists(path)


def test_choosing_something_else_is_noted(run):
    run.start()
    write(run.downloads / "Trips.txt", "x")
    item = run.ready("Trips.txt")
    run.engine.answer(item.id, Decision("move", str(run.documents), "Trips.txt"))
    entry = run.finished(1)[2]
    assert run.store.entry(entry)["reason"] == "Your choice. The suggestion was Documents\\Trips: Because."


def test_new_folder_then_learned(run):
    run.start()
    write(run.downloads / "Payslip January.txt", "1")
    item = run.ready("Payslip January.txt")
    run.engine.answer(item.id, suggested_decision(item))
    assert run.finished(1)[1].destination == str(run.documents / "Misc" / "Payslip January.txt")
    wait_for(lambda: any(str(run.documents / "Misc") in folders for folders, _ in run.of("folders")))
    write(run.downloads / "Payslip February.txt", "2")
    item = run.ready("Payslip February.txt")
    assert item.suggestion.source == "learned" and item.suggestion.folder == str(run.documents / "Misc")
    assert FakeClaude.asked == ["Payslip January.txt"]


def test_duplicate(run, recycle_bin):
    original = write(run.documents / "a" / "original.txt", "the same")
    run.start()
    path = write(run.downloads / "copy.txt", "the same")
    item = run.ready("copy.txt")
    assert item.original == original and item.suggestion.source == "duplicate" and FakeClaude.asked == []
    run.engine.answer(item.id, suggested_decision(item))
    _, outcome, entry = run.finished(1)
    assert outcome.status == "deleted" and not os.path.exists(path) and os.path.exists(original)
    run.engine.undo(entry)
    wait_for(lambda: os.path.exists(path))


def test_failure_puts_the_file_back_in_line(run):
    run.start()
    path = write(run.downloads / "Trips.txt", "x")
    item = run.ready("Trips.txt")
    with open(path, "rb"):
        run.engine.answer(item.id, suggested_decision(item))
        assert run.finished(1)[1].status == "failed"
    assert item.state == "ready" and "open in another program" in item.error
    run.engine.answer(item.id, suggested_decision(item))
    assert run.finished(2)[1].status == "moved"


def test_approving_everything_skips_the_unsure_ones(run):
    run.start()
    write(run.downloads / "Trips one.txt", "1")
    write(run.downloads / "Trips two.txt", "2")
    one, two = run.ready("Trips one.txt"), run.ready("Trips two.txt")
    FakeClaude.fail = "network"
    write(run.downloads / "Trips three.txt", "3")
    three = run.ready("Trips three.txt")
    assert three.suggestion.source == "offline" and three.suggestion.folder == str(run.documents / "Trips")
    run.engine.answer_as_suggested([one.id, two.id, three.id])
    run.finished(2)
    time.sleep(0.3)
    assert os.listdir(run.downloads) == ["Trips three.txt"] and three.state == "ready"


def test_renaming_a_folder_updates_suggestions_still_waiting(run, monkeypatch):
    own = run.documents / "New"
    own.mkdir()
    run.store.add_own_folder(str(own))
    original = FakeClaude.ask

    def ask_and_rename(self, request):
        return original(self, request) | {"rename_folder_to": "Invoices"}

    monkeypatch.setattr(FakeClaude, "ask", ask_and_rename)
    run.start()
    write(run.downloads / "New one.txt", "1")
    write(run.downloads / "New two.txt", "2")
    one, two = run.ready("New one.txt"), run.ready("New two.txt")
    assert one.suggestion.rename_folder_to == two.suggestion.rename_folder_to == "Invoices"
    run.engine.answer_as_suggested([one.id, two.id])
    entry = run.finished(1)[2]
    run.finished(2)
    assert sorted(os.listdir(run.documents)) == ["Invoices", "Trips"]
    assert sorted(os.listdir(run.documents / "Invoices")) == ["New one.txt", "New two.txt"]
    run.engine.undo(entry, ask_again=True)
    wait_for(lambda: len(run.of("ready")) == 3)
    again = run.of("ready")[2][0]
    assert os.path.isdir(again.suggestion.folder) and os.listdir(run.documents / "New") == ["New two.txt"]


def test_user_removes_the_file(run):
    run.start()
    path = write(run.downloads / "Trips.txt", "x")
    item = run.ready("Trips.txt")
    os.remove(path)
    wait_for(lambda: run.of("removed") == [(item,)])
    run.engine.answer(item.id, suggested_decision(item))
    time.sleep(0.3)
    assert run.of("finished") == []


def test_restart_remembers_suggestions_and_skips(run):
    run.start()
    write(run.downloads / "Trips.txt", "x")
    write(run.downloads / "Skipped.txt", "y")
    run.ready("Trips.txt")
    run.engine.answer(run.ready("Skipped.txt").id, Decision("skip"))
    run.finished(1)
    run.engine.stop()
    asked = len(FakeClaude.asked)
    write(run.downloads / "Trips meanwhile.txt", "z")
    run.start()
    assert run.ready("Trips.txt").suggestion.folder == str(run.documents / "Trips")
    run.ready("Trips meanwhile.txt")
    time.sleep(0.5)
    assert sorted(item.name for item, in run.of("ready")) == ["Trips meanwhile.txt", "Trips.txt"]
    assert FakeClaude.asked[asked:] == ["Trips meanwhile.txt"]


def test_new_key_gives_offline_guesses_another_chance(run):
    write(run.documents / "twin.bin", b"twin" * 9)
    FakeClaude.fail = "key"
    run.start()
    write(run.downloads / "copy.bin", b"twin" * 9)
    write(run.downloads / "Trips.txt", "x")
    copy, item = run.ready("copy.bin"), run.ready("Trips.txt")
    assert copy.suggestion.source == "duplicate" and item.suggestion.source == "offline"
    assert run.engine.claude_state == "key"
    secrets.write_api_key("good key")
    run.events.clear()
    run.engine.use(run.engine.settings)
    wait_for(lambda: run.of("ready"))
    assert item.suggestion.source == "claude" and run.engine.claude_state == "ok"
    time.sleep(0.5)
    assert run.of("added") == run.of("ready") == [(item,)]  # and nothing else is announced again
    assert [event[0] for event in run.events if event[0] in ("added", "ready", "switched")][0] == "added"
    assert len(run.of("switched")) == 1


def test_watching_another_folder(run, tmp_path):
    run.start()
    write(run.downloads / "Trips.txt", "x")
    item = run.ready("Trips.txt")
    settings = Settings(watch_folder=str(tmp_path / "Inbox"), library_folders=[str(run.documents)])
    os.mkdir(settings.watch_folder)
    run.engine.use(settings)
    wait_for(lambda: run.of("switched"))
    assert run.of("removed") == [(item,)] and os.path.exists(item.path)
    wait_for(lambda: run.store.get("inbox_folder") == os.path.normcase(settings.watch_folder))
    write(tmp_path / "Inbox" / "Trips again.txt", "y")
    assert run.ready("Trips again.txt").path.startswith(settings.watch_folder)


def test_changing_folders_while_a_file_is_being_read(run, tmp_path):
    FakeClaude.delay = 0.8
    run.start()
    write(run.downloads / "Music.txt", "x")
    wait_for(lambda: run.of("added"))
    time.sleep(0.3)
    other = tmp_path / "Other"
    (other / "Music").mkdir(parents=True)
    settings = Settings(watch_folder=str(run.downloads), library_folders=[str(other)])
    run.engine.use(settings)
    assert run.ready("Music.txt").suggestion.folder == str(other / "Music")


def test_changing_the_key_cuts_a_request_short(run, monkeypatch):
    """The file must not end up with a guess because of that."""
    asking, closed = threading.Event(), threading.Event()
    answer = FakeClaude.ask

    def ask(self, request):
        if self.key == "good key":
            return answer(self, request)
        asking.set()
        closed.wait(5)
        raise ClaudeError("answer")

    monkeypatch.setattr(FakeClaude, "ask", ask)
    monkeypatch.setattr(FakeClaude, "close", lambda self: (closed.set(), time.sleep(0.2)))
    run.start()
    write(run.downloads / "Trips.txt", "x")
    asking.wait(5)
    secrets.write_api_key("good key")
    run.engine.use(run.engine.settings)
    assert run.ready("Trips.txt").suggestion.source == "claude" and len(run.of("ready")) == 1


def test_works_only_a_little_ahead(run, monkeypatch):
    monkeypatch.setattr(engine_module, "AHEAD", 4)
    run.start()
    for number in range(12):
        write(run.downloads / f"Trips {number}.txt", str(number))
    wait_for(lambda: len(run.of("added")) == 12)
    time.sleep(0.6)
    ready = [item for item, in run.of("ready")]
    assert 4 <= len(ready) <= 6
    run.engine.answer_as_suggested([item.id for item in ready])
    wait_for(lambda: len(run.of("ready")) >= 2 * len(ready) - 2)


def test_scan_and_remove_copies(run, recycle_bin):
    keep = write(run.documents / "a.bin", b"same" * 9999)
    time.sleep(0.05)
    copy = write(run.documents / "Trips" / "b.bin", b"same" * 9999)
    run.start()
    run.engine.scan()
    wait_for(lambda: run.of("scan_finished"))
    groups, files, online_only = run.of("scan_finished")[0]
    assert groups[0].files == (keep, copy) and files == 2 and online_only == 0
    run.engine.remove_copies([([copy], [keep]), ([keep], [copy])])
    wait_for(lambda: run.of("copies_removed"))
    removed, errors = run.of("copies_removed")[0]
    assert removed == [copy] and list(errors) == [keep] and os.path.exists(keep)
    run.engine.undo(run.store.history()[0]["id"])
    wait_for(lambda: os.path.exists(copy))


def test_stopping_a_scan(run, monkeypatch):
    run.start()
    started = threading.Event()

    def endless(self, progress, cancelled):
        started.set()
        wait_for(cancelled)
        return [], Snapshot(files=5)

    monkeypatch.setattr(Library, "duplicates", endless)
    run.engine.scan()
    started.wait(5)
    run.engine.cancel_scan()
    wait_for(lambda: run.of("scan_stopped") == [("",)])
    monkeypatch.setattr(Library, "duplicates", lambda *_: 1 / 0)
    run.engine.scan()
    wait_for(lambda: len(run.of("scan_stopped")) == 2)
    assert "log" in run.of("scan_stopped")[1][0] and run.of("scan_finished") == []


def test_no_library_folders_means_nothing_happens(run):
    run.engine = Engine(Settings(watch_folder=str(run.downloads)), run.store, lambda *e: run.events.append(e))
    run.engine.start()
    write(run.downloads / "a.txt", "x")
    time.sleep(1.2)
    assert run.events == []
    run.engine.use(Settings(watch_folder=str(run.downloads), library_folders=[str(run.documents)]))
    wait_for(lambda: run.of("folders"))


def test_stopping_in_the_middle_of_things(run):
    """Settings change, scan, check and quit all at once. Closing a handle twice
    here once took the whole process down, sometimes only a little later."""
    for _ in range(12):
        run.start()
        for _ in range(3):
            run.engine.use(Settings(watch_folder=str(run.downloads), library_folders=[str(run.documents)]))
            run.engine.check_claude()
        run.engine.scan()
        run.engine.stop()
        assert not [t for t in (*run.engine._threads, *run.engine._errands, run.engine._inbox) if t.is_alive()]
        count = len(run.events)
        time.sleep(0.05)
        assert len(run.events) == count  # and nothing is reported afterwards
        run.engine.stop()  # a second time does no harm


def test_stopping_before_starting(run):
    Engine(Settings(), run.store, run.events.append).stop()
