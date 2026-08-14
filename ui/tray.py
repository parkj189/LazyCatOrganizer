import threading

import pystray
from PIL import Image, ImageDraw

ACCENT = "#3b6fed"
ACCENT_MUTED = "#a7b0c2"


def _make_icon_image(paused=False):
    size = 64
    image = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    fill = ACCENT_MUTED if paused else ACCENT
    draw.rounded_rectangle((4, 4, size - 4, size - 4), radius=14, fill=fill)
    draw.text((16, 20), "LO", fill="white")
    return image


class Tray:
    """System tray icon. Menu clicks run on pystray's own thread, so each
    handler calls straight into the App instance's own (thread-safe) methods
    - no event queue/main-loop polling needed here, unlike the old tkinter
    version, since there's no single-threaded UI loop to route through."""

    def __init__(self, app):
        self.app = app
        self.icon = pystray.Icon(
            "lazyorganizer",
            _make_icon_image(),
            "LazyCatOrganizer",
            menu=self._build_menu(),
        )

    def _build_menu(self):
        return pystray.Menu(
            pystray.MenuItem(
                lambda item: "Resume Watching" if self.app.pipeline.paused else "Pause Watching",
                self._toggle_pause,
            ),
            pystray.MenuItem("Recent Activity", self._open_history),
            pystray.MenuItem("Find Duplicate Files...", self._find_duplicates),
            pystray.MenuItem("Quit", self._quit),
        )

    def _toggle_pause(self, icon, item):
        if self.app.pipeline.paused:
            self.app.pipeline.resume()
        else:
            self.app.pipeline.pause()
        paused = self.app.pipeline.paused
        icon.icon = _make_icon_image(paused)
        icon.title = "LazyCatOrganizer (Paused)" if paused else "LazyCatOrganizer"
        icon.update_menu()

    def _open_history(self, icon, item):
        self.app.open_history_window()

    def _find_duplicates(self, icon, item):
        self.app.open_duplicates_window()

    def _quit(self, icon, item):
        icon.stop()
        self.app.quit()

    def start(self):
        threading.Thread(target=self.icon.run, daemon=True).start()
