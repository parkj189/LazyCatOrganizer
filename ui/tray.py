import threading

import pystray
from PIL import Image, ImageDraw

from ui import theme


def _make_icon_image(paused=False):
    size = 64
    image = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    fill = theme.ACCENT_MUTED if paused else theme.ACCENT
    draw.rounded_rectangle((4, 4, size - 4, size - 4), radius=14, fill=fill)
    draw.text((16, 20), "LO", fill="white")
    return image


class Tray:
    """System tray icon. Menu clicks run on pystray's own thread, so they
    only ever push events onto `event_queue` - the tkinter main loop is the
    one that actually acts on them."""

    def __init__(self, event_queue):
        self.event_queue = event_queue
        self._paused = False
        self.icon = pystray.Icon(
            "lazyorganizer",
            _make_icon_image(),
            "LazyOrganizer",
            menu=self._build_menu(),
        )

    def _build_menu(self):
        return pystray.Menu(
            pystray.MenuItem(
                lambda item: "Resume Watching" if self._paused else "Pause Watching",
                self._toggle_pause,
            ),
            pystray.MenuItem("Recent Activity", self._open_history),
            pystray.MenuItem("Find Duplicate Files...", self._find_duplicates),
            pystray.MenuItem("Quit", self._quit),
        )

    def _toggle_pause(self, icon, item):
        self._paused = not self._paused
        self.event_queue.put({"type": "toggle_pause", "paused": self._paused})
        icon.icon = _make_icon_image(self._paused)
        icon.title = "LazyOrganizer (Paused)" if self._paused else "LazyOrganizer"
        icon.update_menu()

    def _open_history(self, icon, item):
        self.event_queue.put({"type": "open_history"})

    def _find_duplicates(self, icon, item):
        self.event_queue.put({"type": "find_duplicates"})

    def _quit(self, icon, item):
        self.event_queue.put({"type": "quit"})
        icon.stop()

    def start(self):
        threading.Thread(target=self.icon.run, daemon=True).start()
