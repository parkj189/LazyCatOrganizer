"""Starts the app: windows, tray icon and the engine behind them."""

import sys

from PySide6.QtCore import QObject, QPoint, Qt, QTimer, QUrl, Signal, qInstallMessageHandler
from PySide6.QtGui import QAction, QFont, QGuiApplication, QIcon, QWindow
from PySide6.QtQml import QQmlComponent, QQmlEngine, qmlRegisterSingletonInstance, qmlRegisterType
from PySide6.QtQuick import QQuickImageProvider, QQuickWindow, QSGRendererInterface
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from lazycat import APP_NAME, __version__
from lazycat.core import settings as settings_module
from lazycat.core.log import configure, log
from lazycat.core.paths import PACKAGE, asset, data_dir, legacy_dirs
from lazycat.core.store import Store
from lazycat.ui import system
from lazycat.ui.controller import Controller, plural
from lazycat.ui.stage import PixelStage

QML = PACKAGE / "ui" / "qml"
EDGE = 16  # distance from the corner of the screen


class FileIcons(QQuickImageProvider):
    """image://files/pdf and so on: the logos from the cat's world."""

    def __init__(self, sprites):
        super().__init__(QQuickImageProvider.ImageType.Image)
        self._sprites = sprites

    def requestImage(self, kind, size, requested_size):
        return self._sprites.icon(kind, 1)


class App(QObject):
    _second_launch = Signal()

    def __init__(self, qt, settings, store):
        super().__init__()
        self._store = store
        self.controller = Controller(settings, store, self)
        self._first_show = True
        self._dashboard = None

        hints = QGuiApplication.styleHints()
        self.controller.set_system_dark(hints.colorScheme() == Qt.ColorScheme.Dark)
        hints.colorSchemeChanged.connect(lambda scheme: self.controller.set_system_dark(scheme == Qt.ColorScheme.Dark))

        qmlRegisterSingletonInstance(Controller, "LazyCat", 1, 0, "App", self.controller)
        qmlRegisterType(PixelStage, "LazyCat", 1, 0, "PixelStage")
        self._engine = QQmlEngine(self)
        self._components = []  # a window lives as long as the component that made it
        self._engine.addImageProvider("files", FileIcons(self.controller.cat.sprites))
        self.panel = self._load("Panel.qml")
        self.panel.setProperty("_q_showWithoutActivating", True)
        self.panel.hideRequested.connect(self.hide_panel)
        self._place_panel()
        self._save_position = QTimer(self, singleShot=True, interval=600)
        self._save_position.timeout.connect(self._remember_position)
        self._news = []  # names of files to send a notification about
        self._notify = QTimer(self, singleShot=True, interval=1500)
        self._notify.timeout.connect(self._show_news)
        self._show_later = QTimer(self, singleShot=True, interval=5000)
        self._show_later.timeout.connect(self._call_for_attention)
        self.panel.xChanged.connect(self._save_position.start)
        self.panel.yChanged.connect(self._save_position.start)

        self._make_tray()
        self.controller.needsAnswer.connect(self._call_for_attention)
        self.controller.panelRequested.connect(self.show_panel)
        self.controller.dashboardRequested.connect(self.show_dashboard)
        self.controller.quitRequested.connect(qt.quit)
        self.controller.changed.connect(self._update_tray)
        self.controller.darkChanged.connect(self._update_title_bar)
        self._second_launch.connect(self.show_panel)

    def _load(self, name):
        component = QQmlComponent(self._engine, QUrl.fromLocalFile(str(QML / name)))
        window = component.create()
        if window is None:
            raise RuntimeError(component.errorString())
        self._components.append(component)
        window.setIcon(QGuiApplication.windowIcon())  # for the taskbar
        return window

    # -- the panel ----------------------------------------------------------

    def _place_panel(self):
        """Where it was last time, or in the corner next to the tray."""
        settings, size = self.controller.settings, self.panel.size()
        if settings.panel_x is not None and settings.panel_y is not None:
            spot = QPoint(settings.panel_x, settings.panel_y)
            if QGuiApplication.screenAt(spot + QPoint(size.width() // 2, 40)):
                self.panel.setPosition(spot)
                return
        area = QGuiApplication.primaryScreen().availableGeometry()
        self.panel.setPosition(area.right() - size.width() - EDGE, area.bottom() - size.height() - EDGE)

    def _panel_open(self):
        """Whether the panel can be seen: not in the tray and not minimized."""
        return self.panel.visibility() not in (QWindow.Visibility.Hidden, QWindow.Visibility.Minimized)

    def _remember_position(self):
        settings = self.controller.settings
        if self._panel_open() and (settings.panel_x, settings.panel_y) != (self.panel.x(), self.panel.y()):
            settings.panel_x, settings.panel_y = self.panel.x(), self.panel.y()
            settings.save()

    def show_panel(self, activate=True):
        if self.panel.isVisible() and not activate:
            system.restore_quietly(self.panel)
        else:
            self.panel.show()
        if self._first_show:
            self._first_show = False
            system.round_corners(self.panel)
        if activate:
            self.panel.raise_()
            self.panel.requestActivate()

    def hide_panel(self):
        self.panel.hide()
        if not self._store.get("explained_tray"):
            self._store.set("explained_tray", "1")
            self._tray.showMessage(APP_NAME, "I'm still watching from down here. Click my icon to bring me back.",
                                   self._tray.icon())

    def _call_for_attention(self, name=""):
        """A file needs an answer. Show up without taking the keyboard away
        from whatever the user is doing, and not at all over a presentation."""
        if self._panel_open() or self.controller.phase != "review":
            return
        if not self.controller.settings.popup:
            if name:
                self._news.append(name)
                if not self._notify.isActive():
                    self._notify.start()
        elif system.may_interrupt():
            self.show_panel(activate=False)
        else:
            self._show_later.start()

    def _show_news(self):
        """One notification for all the files that came within a moment."""
        names, self._news = self._news, []
        if self._panel_open() or self.controller.phase != "review":
            return
        title = "Where should this go?" if len(names) == 1 else f"{len(names)} files need an answer"
        self._tray.showMessage(title, names[0] + (f" and {len(names) - 1} more" if names[1:] else ""),
                               self._tray.icon())

    # -- the big window -----------------------------------------------------

    def show_dashboard(self, page):
        if self._dashboard is None:
            self._dashboard = self._load("Dashboard.qml")
        self._dashboard.setProperty("page", page)
        if not self._dashboard.isVisible():
            self._dashboard.show()
            self._update_title_bar()
        # Back from the taskbar, and maximized if it was.
        self._dashboard.setWindowStates(self._dashboard.windowStates() & ~Qt.WindowState.WindowMinimized)
        self._dashboard.raise_()
        self._dashboard.requestActivate()

    def _update_title_bar(self):
        if self._dashboard:
            system.dark_title_bar(self._dashboard, self.controller.dark)

    # -- the tray -----------------------------------------------------------

    def _make_tray(self):
        self._tray = QSystemTrayIcon(QIcon(str(asset("app.ico"))), self)
        self._menu = menu = QMenu()

        def add(text, action):
            entry = QAction(text, menu)
            entry.triggered.connect(lambda: action())
            menu.addAction(entry)
            return entry

        menu.setDefaultAction(add("Open", self.show_panel))
        self._pause = add("Pause watching", self.controller.togglePause)
        menu.addSeparator()
        add("Activity", lambda: self.show_dashboard("activity"))
        add("Find duplicate files", lambda: self.show_dashboard("duplicates"))
        add("Settings", lambda: self.show_dashboard("settings"))
        menu.addSeparator()
        add("Quit", self.controller.quit)
        self._tray.setContextMenu(menu)
        self._tray.activated.connect(self._tray_clicked)
        self._tray.messageClicked.connect(self.show_panel)
        self._update_tray()
        self._tray.show()

    def _tray_clicked(self, reason):
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            self.hide_panel() if self._panel_open() else self.show_panel()

    def _update_tray(self):
        controller = self.controller
        count = controller.waiting + (controller.phase == "review")
        self._pause.setText("Resume watching" if controller.paused else "Pause watching")
        self._tray.setToolTip(f"{APP_NAME}\n" + (
            f"{count} {plural(count, 'file')} waiting for you" if controller.phase == "review" else controller.status))

    # -- life cycle ---------------------------------------------------------

    def start(self, instance, quiet):
        instance.listen(self._second_launch.emit)
        if not quiet or self.controller.phase == "setup":
            self.show_panel()
        # Let the first frame appear before the disk gets busy.
        QTimer.singleShot(0, self.controller.start)
        if self._store.was_damaged:
            self._tray.showMessage(APP_NAME, "The file with the history was damaged, so I had to start a new one. Your "
                                             "files aren't affected.", self._tray.icon())

    def stop(self):
        self._tray.hide()
        self.panel.hide()
        if self._dashboard:
            self._dashboard.hide()
        self.controller.stop()


def make_application():
    # Draw without the graphics card. For windows this small and this still, that
    # takes less processor time than keeping Direct3D going, and half the memory.
    # It also happens on the main thread. With a render thread, Qt can wait for
    # Python's lock to paint the cat while the main thread holds that lock and
    # waits for the picture: the app would freeze.
    QQuickWindow.setGraphicsApi(QSGRendererInterface.GraphicsApi.Software)
    qt = QApplication(sys.argv[:1])
    QQuickWindow.setTextRenderType(QQuickWindow.TextRenderType.NativeTextRendering)  # like every other window
    qt.setApplicationName(APP_NAME)
    qt.setQuitOnLastWindowClosed(False)
    qt.setWindowIcon(QIcon(str(asset("app.ico"))))
    font = QFont(["Segoe UI Variable Text", "Segoe UI"])
    font.setPixelSize(14)
    qt.setFont(font)
    return qt


def main(arguments):
    try:
        return run(quiet="--quiet" in arguments)
    except Exception as problem:
        # There is no console, so the app would just not appear.
        log.exception("The app couldn't start")
        system.message_box(f"{APP_NAME} can't start: {problem}\n\n"
                           f"The details are in %LOCALAPPDATA%\\{APP_NAME}\\logs.")
        return 1


def run(quiet):
    configure()
    instance = system.SingleInstance()
    if not instance.is_first:
        if not instance.call_first():
            system.message_box("The previous version of LazyOrganizer is still running. Quit it from its icon in the "
                               "tray, then start this app again.")
        return 0
    log.info("%s %s", APP_NAME, __version__)
    qInstallMessageHandler(lambda kind, context, text: log.warning("Qt: %s", text))
    system.name_the_app()
    qt = make_application()
    store = Store(data_dir() / "lazycat.db")
    for folder in legacy_dirs():
        if (folder / "organizer_log").is_dir():
            store.import_legacy(folder / "organizer_log")
            break
    app = App(qt, settings_module.load(), store)
    app.start(instance, quiet)
    code = qt.exec()
    app.stop()
    store.close()
    qInstallMessageHandler(None)
    log.info("Closed")
    return code
