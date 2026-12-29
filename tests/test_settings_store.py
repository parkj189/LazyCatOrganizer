import json
import os
import sqlite3
from concurrent.futures import ThreadPoolExecutor

import pytest
from conftest import write

from lazycat.core import secrets, settings
from lazycat.core.settings import Settings

# The real functions; conftest puts a stand-in in their place for each test.
read_api_key, write_api_key = secrets.read_api_key, secrets.write_api_key


def test_settings_survive_a_restart(home, tmp_path):
    Settings(watch_folder="D:\\In", library_folders=["D:\\Docs"], theme="dark", panel_x=5).save()
    loaded = settings.load()
    assert (loaded.watch_folder, loaded.library_folders, loaded.theme, loaded.panel_x) == (
        "D:\\In", ["D:\\Docs"], "dark", 5)


def test_damaged_or_newer_settings_do_not_stop_the_app(home):
    (home / "settings.json").write_text("{ not json", encoding="utf-8")
    assert settings.load().model == settings.DEFAULT_MODEL
    (home / "settings.json").write_text(json.dumps({"theme": "light", "from_the_future": 1}), encoding="utf-8")
    assert settings.load().theme == "light"


def test_first_launch_takes_over_the_old_env(home, tmp_path, monkeypatch):
    downloads, documents = tmp_path / "In", tmp_path / "Docs"
    downloads.mkdir(), documents.mkdir()
    write(tmp_path / "old" / ".env",
          f"# comment\nANTHROPIC_API_KEY=sk-ant-test-123\nWATCH_FOLDER={downloads}\n"
          f"ROOT_FOLDERS={documents},{tmp_path / 'missing'}\nCLAUDE_MODEL=claude-haiku-5-5\n")
    monkeypatch.setattr(settings, "legacy_dirs", lambda: [tmp_path / "old"])
    loaded = settings.load()
    assert loaded.watch_folder == str(downloads)
    assert loaded.library_folders == [str(documents)]
    assert loaded.model == "claude-haiku-5-5"
    assert secrets.read_api_key() == "sk-ant-test-123"
    assert "sk-ant" not in (home / "settings.json").read_text(encoding="utf-8")


def test_the_example_key_is_not_a_key(home, tmp_path, monkeypatch):
    write(tmp_path / "old" / ".env", "ANTHROPIC_API_KEY=sk-ant-...\n")
    monkeypatch.setattr(settings, "legacy_dirs", lambda: [tmp_path / "old"])
    settings.load()
    assert secrets.read_api_key() == ""


def test_the_real_key_store(home, monkeypatch):
    monkeypatch.setattr(secrets, "read_api_key", read_api_key)
    try:
        write_api_key("one")
        write_api_key("두번째 key")
        assert read_api_key() == "두번째 key"
    finally:
        write_api_key("")
    write_api_key("")  # removing nothing is fine
    assert read_api_key() == ""


def test_a_lost_key_is_noticed(home, monkeypatch):
    attempts = []
    monkeypatch.setattr(secrets, "_write", attempts.append)
    monkeypatch.setattr(secrets.time, "sleep", lambda _: None)
    with pytest.raises(OSError):
        write_api_key("never arrives")
    assert len(attempts) == 5


def test_true_path_uses_the_real_spelling(tmp_path):
    folder = tmp_path / "MixedCase"
    folder.mkdir()
    assert settings.true_path(str(folder).lower()).endswith("MixedCase")
    assert settings.true_path(f'"{folder}" ') == str(folder)


def test_connections_are_closed_with_their_threads(store):
    def connection_of_a_thread():
        with ThreadPoolExecutor(1) as pool:
            return pool.submit(lambda: store.db).result()

    left_behind = connection_of_a_thread()
    connection_of_a_thread()
    with pytest.raises(sqlite3.ProgrammingError, match="closed"):
        left_behind.execute("SELECT 1")
    store.set("still", "works")
    assert store.get("still") == "works"


def test_history(store):
    first = store.record("moved", "C:\\In\\Tracker_1.xlsx", "C:\\Docs\\T\\Tracker_1.xlsx", "why")
    store.record("moved", "C:\\In\\Tracker_2.xlsx", "C:\\Docs\\U\\Tracker_2.xlsx")
    assert [entry["reason"] for entry in store.history()] == ["", "why"]
    series = "tracker #.xlsx"
    assert store.folders_for_series(series) == ["C:\\Docs\\U", "C:\\Docs\\T"]
    store.mark_undone(first)
    assert store.folders_for_series(series) == ["C:\\Docs\\U"]
    assert store.entry(first)["undone"] == 1


def test_renaming_a_folder_updates_history(store):
    inside = store.record("moved", "C:\\In\\a.txt", "C:\\Docs\\New\\sub\\a.txt")
    neighbour = store.record("moved", "C:\\In\\b.txt", "C:\\Docs\\Newer\\b.txt")
    store.add_own_folder("C:\\Docs\\New")
    store.add_own_folder("C:\\Docs\\New\\sub")
    store.folder_renamed("C:\\Docs\\New", "C:\\Docs\\Invoices")
    assert store.entry(inside)["destination"] == "C:\\Docs\\Invoices\\sub\\a.txt"
    assert store.entry(neighbour)["destination"] == "C:\\Docs\\Newer\\b.txt"
    assert store.own_folders() == {"c:\\docs\\invoices", "c:\\docs\\invoices\\sub"}


def test_old_history_is_imported_once(store, tmp_path):
    old = tmp_path / "organizer_log"
    lines = [
        {"original_path": "C:\\Users\\me/Downloads\\a.docx", "action": "moved", "destination": "C:\\Docs\\a.docx",
         "reason": "fits", "timestamp": "2026-08-14T20:26:22+00:00"},
        {"original_path": "C:\\Docs\\a.docx", "action": "undone", "destination": "C:\\Users\\me\\Downloads\\a.docx",
         "timestamp": "2026-08-14T20:26:27+00:00"},
        {"original_path": "C:\\Users\\me\\Downloads\\b.png", "action": "skipped", "destination": None,
         "reason": "no", "timestamp": "2026-08-15T20:26:27+00:00"},
    ]
    write(old / "actions.jsonl", "\n".join(map(json.dumps, lines)) + "\nnot json\n")
    with sqlite3.connect(old / "file_index.db") as db:
        db.execute("CREATE TABLE created_folders(path TEXT PRIMARY KEY)")
        db.execute("INSERT INTO created_folders VALUES('C:\\Docs\\Notes')")
    db.close()
    store.import_legacy(old)
    store.import_legacy(old)
    newest, oldest = store.history()
    assert (newest["action"], oldest["action"], oldest["undone"]) == ("skipped", "moved", 1)
    assert oldest["source"] == "C:\\Users\\me\\Downloads\\a.docx"
    assert store.own_folders() == {os.path.normcase("C:\\Docs\\Notes")}
