"""Bakes every pixel of the mascot scene into lazycat/assets/.

    python tools/make_sprites.py            # writes atlas.png, atlas.json, room_*.png, app.ico
    python tools/make_sprites.py --sheet x  # also writes contact sheets into folder x

Needs Pillow and numpy. The app needs neither: it only reads what this writes.
The drawing itself is in pixel_cat.py (the cat) and pixel_props.py (the rest).
"""

import argparse
import json
import math
from pathlib import Path

from PIL import Image

import pixel_cat as cat
import pixel_props as props
from pixel_canvas import Canvas, rgb

ASSETS = Path(__file__).resolve().parent.parent / "lazycat" / "assets"
ATLAS_WIDTH = 1024
# Everything Windows asks for at 100 to 400 % scaling: 16 and up for the tray, 24 and up for
# the taskbar, 32 and up for a window. A missing size is scaled from another one and looks soft.
ICON_SIZES = (16, 20, 24, 28, 30, 32, 36, 40, 48, 56, 60, 64, 72, 80, 96, 128, 256)
BALL_TURNS = 6  # frames per fifth of a turn; the ball looks the same after that


class Atlas:
    """Packs trimmed sprites into rows. Each sprite remembers its pivot, so the
    app can place it by a meaningful point (the cat's feet, a ball's centre)."""

    def __init__(self):
        self.images, self.entries, self.seen = [], [], {}

    def add(self, image, pivot):
        box = image.getbbox() or (0, 0, 1, 1)
        trimmed = image.crop(box)
        key = (trimmed.size, trimmed.tobytes(), box[0] - pivot[0], box[1] - pivot[1])
        if key not in self.seen:
            self.seen[key] = len(self.images)
            self.images.append(trimmed)
            self.entries.append([0, 0, *trimmed.size, round(box[0] - pivot[0]), round(box[1] - pivot[1])])
        return self.seen[key]

    def pack(self):
        x = y = row = 0
        for i in sorted(range(len(self.images)), key=lambda i: -self.images[i].height):
            width, height = self.images[i].size
            if x + width > ATLAS_WIDTH:
                x, y, row = 0, y + row + 1, 0
            self.entries[i][:2] = x, y
            x, row = x + width + 1, max(row, height)
        sheet = Image.new("RGBA", (ATLAS_WIDTH, y + row))
        for image, entry in zip(self.images, self.entries):
            sheet.paste(image, entry[:2])
        return sheet


def centred(atlas, *images):
    return [atlas.add(image, (image.width // 2, image.height // 2)) for image in images]


def build_props(atlas):
    names = {}
    for kind in props.FILE_KINDS:
        names[f"file_{kind}"] = centred(atlas, props.file_logo(kind))
        names[f"ball_{kind}"] = centred(atlas, *(props.ball(kind, i / BALL_TURNS) for i in range(BALL_TURNS)))
    wings = [props.wing(i) for i in (0, 1, 2)]
    names["wing_left"] = [atlas.add(w, (w.width, 5)) for w in wings]
    names["wing_right"] = [atlas.add(w.transpose(Image.FLIP_LEFT_RIGHT), (0, 5)) for w in wings]
    layers = [props.goal(bulge) for bulge in (0, 6, 4, -2, 1)]
    for index, name in enumerate(("goal_back", "goal_front")):
        names[name] = [atlas.add(pair[index], (0, props.GOAL_H)) for pair in layers]
    for name, palette in (("day", props.DAY), ("night", props.NIGHT)):
        names[f"shadow_{name}"] = centred(atlas, props.shadow(46, palette))
        names[f"ball_shadow_{name}"] = centred(atlas, props.shadow(14, palette))
    names["poof"] = centred(atlas, *(props.poof(i) for i in range(4)))
    names["sparkle"] = centred(atlas, *(props.sparkle(i) for i in range(3)))
    names["snooze"] = centred(atlas, *(props.snooze(size) for size in (3, 4, 5)))
    for name in ("alert", "sweat", "heart", "goal_banner"):
        names[name] = centred(atlas, getattr(props, name)())
    return names


def build_cat(atlas, animations):
    clips = {}
    for name, frames in animations.items():
        clips[name] = []
        for frame in frames:
            entry = {"back": atlas.add(frame["back"], (int(cat.CX), cat.BASE))}
            if frame["front"] is not None:
                entry["front"] = atlas.add(frame["front"], (int(cat.CX), cat.BASE))
            for key, value in frame["anchors"].items():
                entry[key] = [round(v) for v in value] if isinstance(value, tuple) else round(value, 3)
            clips[name].append(entry)
    return clips


def portrait(size):
    """The cat's face on a rounded sky-blue tile, for the exe, taskbar and tray.
    The tile fills the picture at every size: with a margin around it, the icon
    looks smaller than those of other apps."""
    scale = size // 42 if size >= 84 else 0  # screen pixels per art pixel; 0: too small for whole ones
    width = size // scale if scale else 44
    c = Canvas(width, width)
    middle = width / 2
    tile = c.ellipse(middle, middle, middle - 0.4, middle - 0.4, 5)
    c.fill(tile, rgb("#7ebbe4"))
    c.fill(tile & (c.y > width * 0.75), rgb("#5fa3d3"))
    cat.draw_head(c, middle, middle + 3)
    image = c.image()
    if not scale:  # average down from a large copy
        return image.resize((width * 16, width * 16), Image.NEAREST).resize((size, size), Image.BOX)
    canvas, margin = Image.new("RGBA", (size, size)), (size - width * scale) // 2
    canvas.paste(image.resize((width * scale, width * scale), Image.NEAREST), (margin, margin))
    return canvas


def contact_sheet(frames, scale=4, columns=8):
    rows = math.ceil(len(frames) / columns)
    sheet = Image.new("RGBA", (columns * cat.FRAME_W, rows * cat.FRAME_H), (126, 187, 228, 255))
    for i, frame in enumerate(frames):
        spot = ((i % columns) * cat.FRAME_W, (i // columns) * cat.FRAME_H)
        for layer in (frame["back"], frame["front"]):
            if layer is not None:
                sheet.alpha_composite(layer, spot)
    return sheet.resize((sheet.width * scale, sheet.height * scale), Image.NEAREST)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--sheet", type=Path, help="also write contact sheets into this folder")
    args = parser.parse_args()

    ASSETS.mkdir(parents=True, exist_ok=True)
    atlas = Atlas()
    animations = {name: build() for name, build in cat.ANIMATIONS.items()}
    data = {"sprites": build_props(atlas), "cat": build_cat(atlas, animations)}
    sheet = atlas.pack()
    data["frames"] = atlas.entries
    sheet.save(ASSETS / "atlas.png", optimize=True)
    (ASSETS / "atlas.json").write_text(json.dumps(data, separators=(",", ":")), encoding="utf-8")
    for name, palette in (("day", props.DAY), ("night", props.NIGHT)):
        props.room(palette).save(ASSETS / f"room_{name}.png", optimize=True)

    icons = [portrait(size) for size in ICON_SIZES]
    icons[-1].save(ASSETS / "app.ico", sizes=[(s, s) for s in ICON_SIZES], append_images=icons[:-1])
    icons[-1].save(ASSETS / "app.png", optimize=True)
    print(f"{len(atlas.images)} sprites, atlas {sheet.width}x{sheet.height}, "
          f"{(ASSETS / 'atlas.png').stat().st_size // 1024} KB")

    if args.sheet:
        args.sheet.mkdir(parents=True, exist_ok=True)
        for name, frames in animations.items():
            contact_sheet(frames).save(args.sheet / f"{name}.png")
        props_sheet = Image.new("RGBA", (340, 150), (134, 193, 232, 255))
        x = y = 4
        for name, indices in data["sprites"].items():
            for index in indices:
                image = atlas.images[index]
                if x + image.width + 4 > props_sheet.width:
                    x, y = 4, y + 22
                props_sheet.alpha_composite(image, (x, min(y, props_sheet.height - image.height)))
                x += image.width + 3
        props_sheet.resize((1360, 600), Image.NEAREST).save(args.sheet / "props.png")


if __name__ == "__main__":
    main()
