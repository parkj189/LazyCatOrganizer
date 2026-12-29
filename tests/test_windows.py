"""The real windows, drawn off-screen and used with synthetic clicks and keys.
One long session, the way somebody would use the app. Any QML warning fails it."""

from conftest import wait_for, write
from PySide6.QtCore import QPointF, Qt, QTimer, qInstallMessageHandler
from PySide6.QtGui import QAccessible, QWindow
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QSystemTrayIcon
from test_engine import FakeClaude

from lazycat.core import engine as engine_module
from lazycat.core.library import DuplicateGroup
from lazycat.core.settings import Settings
from lazycat.ui import app as app_module
from lazycat.ui import controller as controller_module
from lazycat.ui import system
from lazycat.ui.stage import PixelStage


class Session:
    def __init__(self, app, downloads, documents):
        self.app, self.controller = app, app.controller
        self.downloads, self.documents = downloads, documents

    def until(self, condition, seconds=8):
        def met():
            QTest.qWait(10)
            return condition()
        return wait_for(met, seconds)

    def items(self, window=None, **wanted):
        """Everything visible with these properties, from top to bottom."""
        found, queue = [], [(window or self.app.panel).contentItem()]
        while queue:
            item = queue.pop()
            if item.isVisible() and item.width() > 0:
                if all(item.property(key) == value for key, value in wanted.items()):
                    found.append(item)
                queue += item.childItems()
        return sorted(found, key=lambda item: item.mapToScene(QPointF(0, 0)).y())

    def item(self, window=None, **wanted):
        try:
            return self.until(lambda: self.items(window, **wanted))[0]
        except AssertionError:
            texts = [item.property("text") for item in self.items(window) if item.property("text")]
            raise AssertionError(f"no {wanted} among {texts}") from None

    def click(self, window=None, **wanted):
        window = window or self.app.panel
        item = self.item(window, **wanted)
        self.until(item.isEnabled)
        spot = item.mapToScene(QPointF(item.width() / 2, item.height() / 2)).toPoint()
        assert 0 <= spot.x() < window.width() and 0 <= spot.y() < window.height()
        QTest.mouseClick(window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, spot)
        QTest.qWait(30)

    def type(self, text, window=None):
        window = window or self.app.panel
        QTest.keySequence(window, "Ctrl+A")
        for letter in text:
            QTest.keyClick(window, letter)
        QTest.qWait(20)

    def spoken(self, window=None):
        """What a screen reader finds: the names and descriptions of everything visible."""
        parts = filter(None, map(QAccessible.queryAccessibleInterface, self.items(window)))
        return {part.text(kind) for part in parts for kind in (QAccessible.Text.Name, QAccessible.Text.Description)}

    def download(self, name, content=None):
        write(self.downloads / name, content or f"content of {name}")
        self.until(lambda: any(item.name == name for item in self.controller._ready.values()))


def failing(problem):
    def fail(*_):
        raise problem
    return fail


def pose(show):
    return next(index[0] for sprite, index, *_ in show.picture() if sprite == "cat")


def stands_still(show):
    before = show.picture()
    QTest.qWait(250)
    return show.picture() == before


def test_a_long_session(folders, store, monkeypatch, recycle_bin, impatient, home):
    complaints = []
    previous = qInstallMessageHandler(lambda kind, context, text: complaints.append(text))
    downloads, documents = folders
    for name in ("Trips", "Finance/Invoices", "School", "R&D"):
        (documents / name).mkdir(parents=True)
    monkeypatch.setattr(engine_module, "Claude", FakeClaude)
    monkeypatch.setattr(system, "starts_with_windows", lambda: False)
    monkeypatch.setattr(system, "start_with_windows", lambda wanted: None)
    monkeypatch.setattr(controller_module, "UNDO_SECONDS", 30)
    FakeClaude.asked, FakeClaude.fail, FakeClaude.delay = [], None, 0.0
    qt = app_module.make_application()
    app = app_module.App(qt, Settings(watch_folder=str(downloads), library_folders=[]), store)
    s, c, panel = Session(app, downloads, documents), app.controller, app.panel
    stage, show = panel.findChildren(PixelStage)[0], c.cat.show
    try:
        # The cat's room is there from the first picture on, and it's alive
        assert stage.width() >= panel.width() and stage.height() >= 144
        app.show_panel()
        c.start()
        s.until(lambda: len({panel.grabWindow().pixelColor(x, 60).name() for x in range(0, 380, 3)}) > 5)
        scene, screen = show.picture(), panel.grabWindow()
        s.until(lambda: show.picture() != scene and panel.grabWindow() != screen)

        # Setting up
        assert s.item(text="Choose a folder")
        c.addLibraryFolder(str(documents))  # what the folder dialog leads to
        s.until(lambda: store.get("inbox_folder") and c._folders)
        assert s.item(text="Nothing filed yet")

        # Approve as suggested, then take it back and choose another folder
        s.download("Trips plan.txt")
        s.click(text="Approve")
        s.until(lambda: (documents / "Trips" / "Trips plan.txt").exists())
        assert s.item(text="Moved to Trips")
        s.click(text="Undo")
        s.until(lambda: c.phase == "review")
        s.click(label="Move to")
        s.type("schoo")
        QTest.keyClick(panel, Qt.Key.Key_Return)
        assert s.item(label="Move to").property("folder") == str(documents / "School")
        s.click(label="File name")
        s.type("bad?.txt")
        s.click(text="Approve")
        assert s.items(problem=c.check({"action": "move", "folder": str(documents), "filename": "bad?.txt",
                                        "renameTo": ""})["filename"])
        s.type("good.txt")
        QTest.keyClick(panel, Qt.Key.Key_Return)
        s.until(lambda: (documents / "School" / "good.txt").exists())
        s.until(lambda: c.recent and c.recent[0]["name"] == "good.txt")

        # A new folder
        s.download("Trips photo.png")
        s.click(text="New folder")
        s.click(label="Name of the new folder")
        s.type("Italy/Rome")
        s.click(text="Approve")
        s.until(lambda: (documents / "Trips" / "Italy" / "Rome" / "Trips photo.png").exists())

        # Several at once. A double click must not approve the next one unseen.
        for number in range(4):
            s.download(f"Trips {number}.txt")
        s.until(lambda: s.item(text="Approve").isEnabled())
        s.click(text="Approve")
        s.until(lambda: c.card["name"] == "Trips 1.txt")
        button = s.item(text="Approve")
        assert not button.isEnabled()
        s.click(text="Approve all 3")
        assert s.item(text="Approve all 3 as suggested?")
        s.click(text="Back")
        s.click(text="Approve all 3")
        s.item(text="Approve all 3 as suggested?")
        s.click(text="Approve all 3", primary=True)
        s.until(lambda: c.status == "3 files done" and c.phase == "idle")

        # The recycle bin, for a file that's already there
        write(documents / "same.bin", b"twin" * 99)
        s.download("copy.bin", b"twin" * 99)
        assert s.item(text="You already have this exact file") and not s.items(label="File name")
        s.click(text="Approve")
        s.until(lambda: not (downloads / "copy.bin").exists())

        # An open folder list goes away together with the file it was about
        s.download("Trips a.txt")
        s.download("Trips b.txt")
        for name in ("Trips a.txt", "Trips b.txt"):
            s.until(lambda: c.card["name"] == name)
            s.click(label="Move to")
            assert s.item(label="Search your folders")
            (downloads / name).unlink()
            s.until(lambda: not s.items(label="Search your folders"))

        # Without Claude
        FakeClaude.fail = "key"
        s.download("Trips to the School.txt")
        assert s.item(text="Only a guess")
        guess = s.item(label="Move to").property("folder")
        # Somebody who can't see the card is told the same
        QAccessible.setActive(True)
        assert {"Trips to the School.txt", "Only a guess", c.card["reason"], "File name", "Approve"} <= s.spoken()
        s.click(label="Move to")
        s.until(lambda: {"Search your folders", "…\\Documents", "Library folder", "…\\R&D"} <= s.spoken())
        QTest.keyClick(panel, Qt.Key.Key_Escape)
        # Once there is a good key, the card shows Claude's suggestion and not
        # the guess it had before.
        FakeClaude.delay = 0.3
        original = FakeClaude.ask
        monkeypatch.setattr(FakeClaude, "ask", lambda self, request: original(self, request) | {
            "folder": 1, "filename": "School trip.txt"})
        c.saveKey("good key")
        s.until(lambda: c.phase == "thinking")
        s.until(lambda: c.phase == "review")
        assert s.item(label="Move to").property("folder") == str(documents) != guess
        assert s.item(label="File name").property("text") == "School trip.txt" and c.card["filename"] == "School trip.txt"
        s.click(text="Skip")
        s.until(lambda: c.phase == "idle")
        c.saveKey("bad key")
        s.until(lambda: c.claude["state"] == "key")
        assert s.item(text="Claude didn't accept the API key.")
        FakeClaude.fail, FakeClaude.delay = None, 0.0
        monkeypatch.setattr(FakeClaude, "ask", original)

        # Every page of the big window, in both themes
        for theme in ("light", "dark"):
            c.setOption("theme", theme)
            app.show_dashboard("activity")
            big = app._dashboard
            assert s.item(big, text="good.txt")
            s.click(big, text="Duplicates")
            s.until(lambda: c.duplicates["state"] == "done")
            assert s.item(big, text="Scan again")
            s.click(big, text="Settings")
            assert s.item(big, text="API key")

        # Another key. The box is ready to type in, and a complaint about one key
        # is gone when the next one is typed.
        hint, complaint = "Paste your key from platform.claude.com", "Windows Credential Manager didn't accept the key."
        s.click(big, text="Replace")
        assert s.until(s.item(big, placeholderText=hint).hasActiveFocus) and hint in s.spoken(big)
        with monkeypatch.context() as broken:
            broken.setattr(controller_module.secrets, "write_api_key", failing(OSError()))
            s.type("one", big)
            s.click(big, text="Save")
            assert complaint in s.spoken(big)
            s.click(big, text="Cancel")
            assert not s.items(big, text=complaint) and not s.items(big, placeholderText=hint)
            s.click(big, text="Replace")
            s.type("two", big)
            s.click(big, text="Save")
            assert s.items(big, text=complaint)
            s.type("three", big)
            assert not s.items(big, text=complaint)
        s.click(big, text="Save")
        assert s.item(big, text="Connected.") and controller_module.secrets.read_api_key() == "three"

        # Duplicates. What the user unticks stays unticked when the others are gone.
        for name in ("w1", "w2", "x1", "x2"):
            write(documents / f"{name}.bin", name[0].encode() * (999 if name[0] == "w" else 998))
        s.click(big, text="Duplicates")
        s.until(lambda: c.duplicates["state"] == "done")
        s.click(big, text="Scan again")
        assert s.item(big, text="2 files selected, 2.0 KB")
        s.click(big, checked=True, tristate=False)  # the tick box at the top
        s.item(big, text="1 file selected, 998 B")
        s.click(big, text="Move to Recycle Bin")
        s.click(big, text="Move them")
        s.until(lambda: c.duplicates["note"])
        assert s.item(big, text="0 files selected, 0 B") and not s.item(big, text="Move to Recycle Bin").isEnabled()
        assert (documents / "x1.bin").exists() != (documents / "x2.bin").exists()
        assert (documents / "w1.bin").exists() and (documents / "w2.bin").exists()
        app.show_dashboard("duplicates")
        c._on_scan_finished([DuplicateGroup(3_000_000_000, ("C:\\a.iso", "C:\\b.iso"))], 2, 0)
        c._set_scan(state="scanning")
        c._set_scan(state="done")
        assert s.item(big, text="1 file selected, 2.8 GB")
        s.click(big, text="Activity")
        s.click(big, text="Undo")
        s.until(lambda: (documents / "x1.bin").exists() and (documents / "x2.bin").exists())
        big.hide()

        # Like any other window, the panel has a button in the taskbar and stays
        # there when it's minimized. The tray icon brings it back, too.
        minimized, tray_click = QWindow.Visibility.Minimized, QSystemTrayIcon.ActivationReason.Trigger
        assert panel.type() == Qt.WindowType.Window and panel.flags() & Qt.WindowType.WindowMinimizeButtonHint
        assert not panel.icon().isNull()
        app.show_panel()
        s.click(text="Minimize")
        assert panel.isVisible() and panel.visibility() == minimized
        assert stands_still(show)
        app._tray_clicked(tray_click)
        assert app._panel_open() and not stands_still(show)

        # Escape, a click on the tray icon and "Close window" in the taskbar all
        # put it away, and nothing moves then either. It stays the same window: a
        # new one wouldn't have round corners.
        window_id = panel.winId()
        for put_away in (lambda: QTest.keyClick(panel, Qt.Key.Key_Escape), lambda: app._tray_clicked(tray_click),
                         panel.close):
            app.show_panel()
            s.until(panel.isActive)
            put_away()
            assert not panel.isVisible() and stands_still(show) and panel.winId() == window_id

        # Coming back by itself when there's something to answer, but not
        # while a presentation is running
        monkeypatch.setattr(system, "restore_quietly", QWindow.showNormal)  # there's no taskbar in here
        for name, leave in (("Trips again.txt", app.hide_panel), ("Trips and again.txt", panel.showMinimized)):
            leave()
            monkeypatch.setattr(system, "may_interrupt", lambda: False)
            s.download(name)
            QTest.qWait(200)
            assert not app._panel_open()
            monkeypatch.setattr(system, "may_interrupt", lambda: True)
            app._call_for_attention()
            assert app._panel_open() and app._tray.toolTip().endswith("1 file waiting for you")
            s.click(text="Skip")
            s.until(lambda: c.phase == "idle")

        # With animations switched off in Windows, the cat goes from pose to pose
        stage.setProperty("still", True)
        s.download("Trips once more.txt")
        assert pose(show) == "hold"
        s.click(text="Skip")
        s.until(lambda: c.phase == "idle")
        assert pose(show) in ("sit", "lie")

        # Quitting isn't taken for closing the panel, so nobody hears that the cat
        # is still watching from the tray
        store.set("explained_tray", "")
        QTimer.singleShot(0, c.quit)
        QTimer.singleShot(3000, lambda: qt.exit(1))
        assert qt.exec() == 0 and not store.get("explained_tray")
    finally:
        app.stop()
        qInstallMessageHandler(previous)
    off_screen = ("QFontDatabase", "This plugin does not support")  # about the test platform, not about us
    assert "\n".join(text for text in complaints if not text.startswith(off_screen)) == ""
