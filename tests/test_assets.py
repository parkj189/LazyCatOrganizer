from PySide6.QtGui import QImage, QImageReader

from lazycat.core.paths import asset


def test_the_icon_is_as_big_as_other_apps_icons():
    """Windows takes the picture that fits the display scaling, so a margin in
    a single one of them makes the cat look small on somebody's taskbar."""
    reader = QImageReader(str(asset("app.ico")))
    filled = {}
    for number in range(reader.imageCount()):
        reader.jumpToImage(number)
        mask = reader.read().convertToFormat(QImage.Format.Format_Alpha8)
        rows = [bytes(mask.constScanLine(y))[:mask.width()] for y in range(mask.height())]
        filled[mask.width()] = min(sum(map(any, rows)), sum(map(any, zip(*rows)))) / mask.width()
    assert {16, 24, 32, 40, 48, 60, 64, 80, 96, 256} <= filled.keys()
    assert min(filled.values()) > 0.95, filled
