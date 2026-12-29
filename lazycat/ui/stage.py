"""Draws the cat's room. Everything is painted at art resolution (roughly
190 x 72 pixels) and scaled up by a whole number of screen pixels, so the pixel
art stays crisp at any display scaling and a frame costs next to nothing."""

import json
import math

from PySide6.QtCore import Property, QObject, QPoint, QRect, QRectF, QTimer, Signal, Slot
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtQuick import QQuickItem, QSGTexture

from lazycat.core.paths import asset
from lazycat.ui.choreography import FPS, Choreographer

APRON = 11  # height of the stage's front edge, where the status line goes
FEET = 14  # the cat's feet are this far above the bottom


class Sprites:
    def __init__(self):
        data = json.loads(asset("atlas.json").read_text(encoding="utf-8"))
        self.clips, self._names, self._frames = data["cat"], data["sprites"], data["frames"]
        self._sheet = self._load("atlas.png")
        self._rooms = {mode: self._load(f"room_{mode}.png") for mode in ("day", "night")}

    @staticmethod
    def _load(name):
        image = QImage(str(asset(name)))
        if image.isNull():
            raise FileNotFoundError(name)
        return image.convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)

    def paint(self, painter, columns, rows, picture, dark):
        """Paint one frame of the show at art resolution."""
        mode = "night" if dark else "day"
        room = self._rooms[mode]
        painter.drawImage(QPoint((columns - room.width()) // 2, rows - room.height()), room)
        middle, floor = columns // 2, rows - FEET
        for sprite, index, x, y in picture:
            x, y = middle + round(x), floor + round(y)
            if sprite == "confetti":
                painter.fillRect(x, y, 2, 2, QColor(index))
                continue
            if sprite == "cat":
                clip, frame, layer = index
                number = self.clips[clip][frame][layer]
            else:
                number = self._names[f"{sprite}_{mode}" if sprite.endswith("shadow") else sprite][index]
            left, top, width, height, dx, dy = self._frames[number]
            painter.drawImage(QPoint(x + dx, y + dy), self._sheet, QRect(left, top, width, height))

    def icon(self, kind, scale):
        """A file logo on its own, enlarged."""
        left, top, width, height, _, _ = self._frames[self._names[f"file_{kind}"][0]]
        return self._sheet.copy(left, top, width, height).scaled(width * scale, height * scale)


class Cat(QObject):
    """The show itself. Lives as long as the app; the stage only displays it."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.sprites = Sprites()
        self.show = Choreographer(self.sprites.clips)


class PixelStage(QQuickItem):
    """The show on screen: one small picture, enlarged so that every art pixel
    covers the same whole number of screen pixels."""

    changed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFlag(QQuickItem.Flag.ItemHasContents)
        self._cat, self._dark, self._still = None, False, False
        self._columns, self._rows = 0, 0
        self._unit = 2.0  # one art pixel, in device-independent pixels
        self._node = None
        self._timer = QTimer(self, interval=round(1000 / FPS))
        self._timer.timeout.connect(self._advance)

    @Slot(float, float, float)
    def fit(self, width, height, ratio):
        """Cover an area of this size with whole, equally sized art pixels."""
        pixel = max(2, math.floor(2 * ratio + 0.25))  # in screen pixels
        self._columns = math.ceil(width * ratio / pixel - 0.01)
        self._rows = math.ceil(height * ratio / pixel - 0.01)
        self._unit = pixel / ratio
        self.setWidth(self._columns * self._unit)
        self.setHeight(self._rows * self._unit)
        self.setX(-math.floor((self._columns * pixel - width * ratio) / 2) / ratio)
        self.setY(height - self._rows * self._unit)
        if self._cat:
            self._cat.show.resize(self._columns / 2)
        self.changed.emit()
        self.update()

    @Slot()  # needed: an undeclared slot can end up with the number of a function that QML adds to this item
    def _advance(self):
        self._cat.show.tick()
        self.update()

    def updatePaintNode(self, node, data):
        if self._cat is None or not self._columns:
            return node
        window = self.window()
        if node is None:
            self._node = window.createImageNode()
            self._node.setOwnsTexture(True)  # each picture replaces the one before
            self._node.setFiltering(QSGTexture.Filtering.Nearest)
        picture = QImage(self._columns, self._rows, QImage.Format.Format_RGB32)
        painter = QPainter(picture)
        self._cat.sprites.paint(painter, self._columns, self._rows, self._cat.show.picture(), self._dark)
        painter.end()
        self._node.setTexture(window.createTextureFromImage(picture))
        self._node.setSourceRect(QRectF(picture.rect()))
        self._node.setRect(self.boundingRect())
        return self._node

    # -- for QML ------------------------------------------------------------

    @Property(float, notify=changed)
    def apron(self):
        return APRON * self._unit

    def _get_cat(self):
        return self._cat

    def _set_cat(self, cat):
        self._cat = cat
        cat.show.resize(self._columns / 2 or 95)
        self.update()

    cat = Property(QObject, _get_cat, _set_cat, notify=changed)

    def _get_dark(self):
        return self._dark

    def _set_dark(self, dark):
        self._dark = dark
        self.update()

    dark = Property(bool, _get_dark, _set_dark, notify=changed)

    def _get_running(self):
        return self._timer.isActive()

    def _set_running(self, running):
        if running and not self._still:
            self._timer.start()
        else:
            self._timer.stop()

    running = Property(bool, _get_running, _set_running, notify=changed)

    def _get_still(self):
        return self._still

    def _set_still(self, still):
        """No movement: every change jumps straight to its final picture."""
        self._still = still
        if still:
            self._timer.stop()

    still = Property(bool, _get_still, _set_still, notify=changed)

    @Slot()
    def refresh(self):
        """Something happened. Matters only while standing still."""
        if self._still and self._cat:
            self._cat.show.settle()
            self.update()

    @Slot(float, float, result=bool)
    def pet(self, x, y):
        """A click at this spot. True if it was on the cat."""
        if self._still:
            return False  # the heart would stay there
        x, y = x / self._unit - self._columns / 2, y / self._unit - (self._rows - FEET)
        if not self._cat.show.is_cat(x, y):
            return False
        self._cat.show.pet()
        return True
