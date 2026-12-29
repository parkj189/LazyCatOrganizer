import os
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
# Off-screen, Qt would otherwise use a font of its own that is twice as wide.
os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ["SystemRoot"], "Fonts"))

from lazycat.core import actions, inbox, secrets  # noqa: E402
from lazycat.core.store import Store  # noqa: E402


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    """Every test gets its own data folder and an empty key store. The store is
    not the real one, which loses changes when many tests write at once."""
    folder = tmp_path / "home"
    folder.mkdir()
    monkeypatch.setenv("LAZYCAT_HOME", str(folder))
    for name in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_BASE_URL"):
        monkeypatch.delenv(name, raising=False)
    key = {"value": ""}
    monkeypatch.setattr(secrets, "read_api_key", lambda: key["value"])
    monkeypatch.setattr(secrets, "write_api_key", lambda value: key.update(value=value))
    return folder


@pytest.fixture(scope="session")
def qt():
    """The one Qt application there can be in a process."""
    from PySide6.QtGui import QFont

    from lazycat.ui.app import make_application

    application = make_application()
    font = application.font()
    font.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
    application.setFont(font)  # text as wide as on a real screen, and not rounded to whole pixels
    return application


@pytest.fixture
def store(home):
    store = Store(home / "test.db")
    yield store
    store.close()


@pytest.fixture
def recycle_bin(tmp_path, monkeypatch):
    """Stands in for the Recycle Bin, so tests don't fill up the real one."""
    folder = tmp_path / "bin"
    folder.mkdir()

    def recycle(path):
        target = folder / f"{len(list(folder.iterdir()))}-{os.path.basename(path)}"
        os.rename(path, target)
        return str(target)

    monkeypatch.setattr(actions, "recycle", recycle)
    return folder


@pytest.fixture
def impatient(monkeypatch):
    """New files count as finished sooner, for tests that are about what comes next."""
    monkeypatch.setattr(inbox, "SETTLE", 0.12)


@pytest.fixture
def folders(tmp_path):
    """(downloads, documents), both empty."""
    downloads, documents = tmp_path / "Downloads", tmp_path / "Documents"
    downloads.mkdir()
    documents.mkdir()
    return downloads, documents


def write(path, content="x"):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content if isinstance(content, bytes) else content.encode("utf-8"))
    return str(path)


def record(store, action, source, destination=None, reason="", **details):
    entry_id = store.begin(source, reason)
    store.complete(entry_id, action, destination, **details)
    return entry_id


def wait_for(condition, seconds=8.0):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if result := condition():
            return result
        time.sleep(0.02)
    raise AssertionError("timed out waiting")
