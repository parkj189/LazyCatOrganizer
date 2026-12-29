from pathlib import Path

from PIL import Image

ICON = Path(__file__).resolve().parents[2] / "app" / "icons" / "app.ico"


def test_the_icon_is_as_big_as_other_apps_icons():
    """Windows takes the picture that fits the display scaling, so a margin in
    a single one of them makes the cat look small on somebody's taskbar."""
    with Image.open(ICON) as icon:
        filled = {}
        for size in icon.ico.sizes():
            left, top, right, bottom = icon.ico.getimage(size).convert("RGBA").getchannel("A").getbbox()
            filled[size[0]] = min(right - left, bottom - top) / size[0]
    assert {16, 24, 32, 40, 48, 60, 64, 80, 96, 256} <= filled.keys()
    assert min(filled.values()) > 0.95, filled
