"""Everything in the scene that isn't the cat: file logos, ball, goal, room, effects."""

import math

import numpy as np
from PIL import Image, ImageDraw

from pixel_canvas import OUT, PINK, WHITE, Canvas, rgb, ring, shift

# Keep these names in step with backend/lazycat/core/filetypes.py and app/shared/protocol.ts.
FILE_KINDS = {
    "pdf": ("PDF", "#dc4438"), "doc": ("DOC", "#2f6fd0"), "sheet": ("XLS", "#2b9457"),
    "slides": ("PPT", "#dd6226"), "image": ("IMG", "#8a56c9"), "archive": ("ZIP", "#c98f12"),
    "text": ("TXT", "#6b7686"), "code": ("</>", "#33475f"), "audio": ("MP3", "#cf3f88"),
    "video": ("MP4", "#1c8f9d"), "app": ("EXE", "#4d5666"), "other": ("???", "#8c7663"),
}

FONT = {  # 3x5
    "A": "010 101 111 101 101", "C": "011 100 100 100 011", "D": "110 101 101 101 110",
    "E": "111 100 110 100 111", "F": "111 100 110 100 100", "G": "011 100 101 101 011",
    "I": "111 010 010 010 111", "L": "100 100 100 100 111", "M": "101 111 111 101 101",
    "O": "010 101 101 101 010", "P": "110 101 110 100 100", "S": "011 100 010 001 110",
    "T": "111 010 010 010 010", "X": "101 101 010 101 101", "Z": "111 001 010 100 111",
    "3": "110 001 010 001 110", "4": "101 101 111 001 001", "<": "001 010 100 010 001",
    "/": "001 001 010 100 100", ">": "100 010 001 010 100", "?": "110 001 010 000 010",
}

PICTURES = {  # 9x5, sits on the page above the label
    "pdf": "111100000 000000000 111111111 000000000 111111100",
    "doc": "111100000 000000000 111111111 000000000 111111100",
    "text": "111100000 000000000 111111111 000000000 111111100",
    "sheet": "111111111 100010001 111111111 100010001 111111111",
    "slides": "000000110 000110110 000110110 110110110 111111111",
    "image": "011000000 011000100 000001110 001011111 111111111",
    "archive": "000100000 000010000 000100000 000010000 000111000",
    "code": "001000100 010000010 100000001 010000010 001000100",
    "audio": "000111110 000100010 000100010 011100110 011001100",
    "video": "001000000 001110000 001111100 001110000 001000000",
    "app": "111111111 100000001 101110001 100000001 111111111",
    "other": "001111100 000000100 000111100 000000000 000100000",
}

BIG_FONT = {  # 5x7, for GOAL!
    "G": "01110 11011 11000 11011 11011 11011 01110", "O": "01110 11011 11011 11011 11011 11011 01110",
    "A": "01110 11011 11011 11111 11011 11011 11011", "L": "11000 11000 11000 11000 11000 11111 11111",
    "!": "110 110 110 110 000 110 110",
}


def bitmap(c, rows, x, y, colour):
    for j, row in enumerate(rows.split()):
        c.dots(colour, *[(x + i, y + j) for i, bit in enumerate(row) if bit == "1"])


def tint(colour, amount):
    """Lighten (amount > 0) or darken (amount < 0) a colour."""
    target = 255 if amount > 0 else 0
    return tuple(round(v + (target - v) * abs(amount)) for v in colour)


# -- file logos and the ball they become ------------------------------------


def file_logo(kind):
    label, colour = FILE_KINDS[kind][0], rgb(FILE_KINDS[kind][1])
    c = Canvas(17, 19)
    page = (c.x > 1) & (c.x < 16) & (c.y > 1) & (c.y < 18)
    corner = (c.x - c.y) > 10
    page &= ~corner
    c.fill(ring(page), OUT)
    c.fill(page, WHITE)
    fold = (c.x > 11) & (c.y < 6) & page
    c.fill(fold, rgb("#d9cbb8"))
    c.fill(ring(fold) & page & (c.y < 7) & (c.x > 10), rgb("#bba992"))
    bitmap(c, PICTURES[kind], 3, 3, tint(colour, 0.35))
    c.fill(page & (c.y > 9), colour)
    c.fill(page & (c.y > 17), tint(colour, -0.25))
    if kind == "other":
        label = "?"
    bitmap(c, " ".join("0".join(FONT[ch].split()[r] for ch in label) for r in range(5)),
           3 if len(label) == 3 else 7, 11, WHITE)
    return c.image()


def wing(flap):
    """Left wing; the stage mirrors it for the right. flap: 0 up, 1 level, 2 down."""
    c = Canvas(9, 11)
    tip_y = (1.5, 4.5, 9.0)[flap]
    mask = c.limb(((7.5, 5.5), (4.5, (5.5 + tip_y) / 2 - 0.8), (2.4, tip_y)), (2.5, 1.0)) & (c.x < 8)
    c.part(mask, WHITE, None, rgb("#cfe3f2"), 1)
    return c.image()


def ball(kind, turn):
    """The file, scrunched into a football. Patches keep the file type's colour."""
    colour = rgb(FILE_KINDS[kind][1])
    c = Canvas(15, 15)
    mid = 7.5
    mask = c.ellipse(mid, mid, 6.2, 6.2)
    c.part(mask, WHITE, None, rgb("#e2d3c1"), 2)
    c.fill(mask & c.ellipse(mid, mid, 2.3, 2.3), colour)
    for i in range(5):
        angle = 2 * math.pi * (i + turn) / 5 - math.pi / 2
        c.fill(mask & c.ellipse(mid + 5.6 * math.cos(angle), mid + 5.6 * math.sin(angle), 2.0, 2.0), colour)
    return c.image()


# -- the goal ---------------------------------------------------------------

GOAL_W, GOAL_H = 42, 38
NEAR_TOP, NEAR_FOOT = (6, 6), (6, 36)
FAR_TOP, FAR_FOOT = (27, 2), (27, 30)
BACK_NEAR, BACK_FAR = (17, 36), (38, 30)


def goal(bulge):
    """(back, front) layers; the ball is drawn between them. `bulge` pushes the net out."""
    back, front = Image.new("RGBA", (GOAL_W, GOAL_H)), Image.new("RGBA", (GOAL_W, GOAL_H))
    net = (*rgb("#f4f1ea"), 255)

    def lerp(a, b, t):
        return a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t

    def back_panel(u, v):
        x, y = lerp(lerp(NEAR_TOP, FAR_TOP, u), lerp(BACK_NEAR, BACK_FAR, u), v)
        push = bulge * math.exp(-((u - 0.5) ** 2 + (v - 0.5) ** 2) * 9)
        return x + push, y + push * 0.25

    def side_panel(u, v):
        return lerp(lerp(NEAR_TOP, NEAR_FOOT, v), lerp(NEAR_TOP, BACK_NEAR, v), u)

    def mesh(image, panel, columns, rows):
        draw = ImageDraw.Draw(image)
        steps = [i / 10 for i in range(11)]
        for u in (i / columns for i in range(columns + 1)):
            draw.line([tuple(map(round, panel(u, t))) for t in steps], fill=net)
        for v in (i / rows for i in range(1, rows + 1)):
            draw.line([tuple(map(round, panel(t, v))) for t in steps], fill=net)

    def bar(image, a, b, radius):
        c = Canvas(GOAL_W, GOAL_H)
        c.part(c.limb(((a[0] + 0.5, a[1] + 0.5), (b[0] + 0.5, b[1] + 0.5)), (radius, radius)),
               WHITE, None, rgb("#d5cdc2"), 1)
        image.alpha_composite(c.image())

    mesh(back, back_panel, 6, 7)
    bar(back, FAR_TOP, FAR_FOOT, 1.0)
    mesh(front, side_panel, 3, 7)
    bar(front, NEAR_TOP, FAR_TOP, 1.4)
    bar(front, NEAR_TOP, NEAR_FOOT, 1.4)
    return back, front


# -- the room ---------------------------------------------------------------

ROOM_W, ROOM_H = 268, 104  # more than is usually visible; odd display scalings show more
FLOOR_TOP, STAGE_FRONT = ROOM_H - 19, ROOM_H - 11

DAY = {
    "wall": "#86c1e8", "wall_dot": "#98cdef", "skirting": "#fbeed8", "skirting_low": "#e0c9a6",
    "floor": "#e8bd8b", "floor_line": "#d6a26d", "rug": "#4f9d96", "rug_edge": "#d8efe6",
    "apron": "#5a3421", "apron_top": "#93603d", "apron_grain": "#4d2b1a", "frame": "#fbeed8",
    "frame_low": "#d9bf9a", "sky": "#d6effc", "cloud": "#ffffff", "wood": "#d9a970", "wood_low": "#b98549",
    "plush": "#f3e2c8", "plush_low": "#d9c19c", "shadow": "#00000038",
}
NIGHT = {
    "wall": "#2f3f63", "wall_dot": "#37496f", "skirting": "#6d6f88", "skirting_low": "#4d4f68",
    "floor": "#5b4a51", "floor_line": "#493a43", "rug": "#2c6266", "rug_edge": "#7ea3a6",
    "apron": "#271a17", "apron_top": "#4a332a", "apron_grain": "#1f1412", "frame": "#7a7c95",
    "frame_low": "#55576f", "sky": "#141c38", "cloud": "#f6e9b8", "wood": "#7a604f", "wood_low": "#5c4638",
    "plush": "#87808a", "plush_low": "#655f6b", "shadow": "#00000055",
}


def room(palette):
    p = {name: rgb(value) for name, value in palette.items() if name != "shadow"}
    c = Canvas(ROOM_W, ROOM_H)
    mid = ROOM_W / 2
    box = lambda x0, y0, x1, y1: (c.x > x0) & (c.x < x1) & (c.y > y0) & (c.y < y1)

    c.fill(c.x > -1, p["wall"])
    for j, y in enumerate(range(4, FLOOR_TOP - 6, 9)):
        for x in range(4 + (j % 2) * 8, ROOM_W, 16):
            c.dots(p["wall_dot"], (x, y), (x - 1, y + 1), (x + 1, y + 1), (x, y + 2))

    # Window: clouds by day, a moon and stars by night.
    left, top = mid - 60, ROOM_H - 68
    pane = box(left, top, left + 24, top + 26)
    c.fill(pane | ring(pane) | shift(ring(pane), 0, 1), p["frame"])
    c.fill(box(left - 2, top + 26, left + 26, top + 28), p["frame_low"])
    c.fill(box(left - 1, top - 1, left + 25, top + 26), p["frame"])
    glass = box(left + 1, top + 1, left + 23, top + 24)
    c.fill(glass, p["sky"])
    if palette is DAY:
        puff = c.ellipse(left + 7, top + 9, 4, 2) | c.ellipse(left + 9, top + 8, 2.6, 2.4)
        puff |= c.ellipse(left + 17, top + 17, 4, 1.8) | c.ellipse(left + 16, top + 16, 2.2, 2)
        c.fill(puff & glass, p["cloud"])
    else:
        moon = c.ellipse(left + 16, top + 7, 4, 4) & ~c.ellipse(left + 14, top + 6, 3.6, 3.6)
        c.fill(moon & glass, p["cloud"])
        c.dots(p["cloud"], (left + 4, top + 5), (left + 8, top + 16), (left + 19, top + 18), (left + 5, top + 20))
    c.fill(box(left + 11, top, left + 13, top + 25) | box(left, top + 12, left + 24, top + 13), p["frame"])

    # A framed fish on the other side.
    left, top = mid + 58, ROOM_H - 62
    c.fill(box(left - 1, top - 1, left + 19, top + 14), p["frame_low"])
    c.fill(box(left, top, left + 18, top + 13), p["frame"])
    c.fill(box(left + 2, top + 2, left + 16, top + 11), p["wall_dot"])
    fish = c.ellipse(left + 8, top + 6.5, 4, 2.4) | c.triangle(
        (left + 11, top + 6.5), (left + 15, top + 3.5), (left + 15, top + 9.5))
    c.fill(fish, p["rug"])
    c.dots(p["frame"], (left + 6, top + 6))

    c.fill(c.y > FLOOR_TOP - 3, p["skirting"])
    c.fill(c.y > FLOOR_TOP - 1, p["skirting_low"])
    c.fill(c.y > FLOOR_TOP, p["floor"])
    for j, y in enumerate(range(FLOOR_TOP + 3, STAGE_FRONT, 4)):
        c.fill(box(-1, y, ROOM_W, y + 1), p["floor_line"])
        c.dots(p["floor_line"], *[(x, y - k) for x in range(10 + j * 17, ROOM_W, 38) for k in (1, 2)])

    # Cat tower: two platforms on a rope post, against the left wall.
    post = mid - 79
    c.fill(box(post - 2, ROOM_H - 57, post + 2, FLOOR_TOP + 4), p["wood"])
    for y in range(ROOM_H - 55, FLOOR_TOP + 3, 2):
        c.fill(box(post - 2, y, post + 2, y + 1), p["wood_low"])
    for x0, x1, y in ((-11, 11, ROOM_H - 60), (-3, 14, ROOM_H - 39), (-12, 13, FLOOR_TOP + 2)):
        shelf = box(post + x0, y, post + x1, y + 4)
        c.fill(shelf, p["plush"])
        c.fill(shelf & (c.y > y + 2), p["plush_low"])

    rug = c.ellipse(mid, STAGE_FRONT - 3.5, 52, 4.2, 2.3)
    c.fill(rug, p["rug_edge"])
    c.fill(c.ellipse(mid, STAGE_FRONT - 3.5, 49.5, 3.1, 2.3), p["rug"])

    # The front edge of the stage, where the status line is written.
    c.fill(c.y > STAGE_FRONT, p["apron"])
    c.fill(box(-1, STAGE_FRONT, ROOM_W, STAGE_FRONT + 1), p["apron_top"])
    for j, y in enumerate((STAGE_FRONT + 4, STAGE_FRONT + 8)):
        for x in range(j * 23 - 10, ROOM_W, 57):
            c.fill(box(x, y, x + 34, y + 1), p["apron_grain"])
    return c.image()


# -- effects ----------------------------------------------------------------


def shadow(width, palette):
    c = Canvas(width, 5)
    alpha = int(palette["shadow"][7:9], 16)
    c.px[c.ellipse(width / 2, 2.5, width / 2, 2.2)] = (20, 10, 30, alpha)
    return c.image()


def poof(step):
    c = Canvas(30, 24)
    spread, size = (3, 5.5, 8, 9.5)[step], (5.0, 4.6, 3.2, 1.7)[step]
    mask = np.zeros(c.x.shape, bool)
    for i in range(7):
        angle = 2 * math.pi * i / 7 + step * 0.3
        mask |= c.ellipse(15 + spread * math.cos(angle), 12 + spread * 0.75 * math.sin(angle), size, size)
    c.part(mask, WHITE, None, rgb("#e6dccd"), 1, outline=rgb("#b8a48f"))
    return c.image()


def alert():
    c = Canvas(9, 13)
    c.part(c.limb(((4.5, 2.5), (4.5, 7)), (2.0, 1.2)), rgb("#ffd34d"), WHITE, None)
    c.part(c.ellipse(4.5, 10.6, 1.6, 1.4), rgb("#ffd34d"), WHITE, None)
    return c.image()


def snooze(size):
    c = Canvas(size + 2, size + 2)
    dots = [(1 + i, 1) for i in range(size)] + [(1 + i, size) for i in range(size)]
    dots += [(size - i, 1 + i) for i in range(size)]
    mask = np.zeros(c.x.shape, bool)
    for x, y in dots:
        mask[y, x] = True
    c.fill(ring(mask), rgb("#4d5f8a"))
    c.fill(mask, WHITE)
    return c.image()


def sweat():
    c = Canvas(6, 8)
    c.part(c.ellipse(3, 5, 1.8, 2) | c.triangle((3, 0.6), (1.3, 5), (4.7, 5)), rgb("#8fd3f7"), WHITE, None)
    return c.image()


def sparkle(step):
    c = Canvas(9, 9)
    reach = (1, 3, 4)[step]
    gold = rgb("#fff1b8")
    for i in range(reach + 1):
        if step < 2 or i > 1:
            c.dots(gold, (4 + i, 4), (4 - i, 4), (4, 4 + i), (4, 4 - i))
    return c.image()


def goal_banner():
    word = "GOAL!"
    rows = " ".join("0".join(BIG_FONT[ch].split()[r] for ch in word) for r in range(7))
    width = len(rows.split()[0])
    c = Canvas(width + 4, 12)
    bitmap(c, rows, 2, 2, WHITE)
    mask = c.px[..., 3] > 0
    around = ring(mask) | shift(ring(mask), 0, 1)
    c.fill(around & ~mask, OUT)
    c.fill(mask, rgb("#ffd34d"))
    c.fill(mask & (c.y < 5), WHITE)
    return c.image()


def heart():
    c = Canvas(9, 9)
    mask = c.ellipse(3.1, 3.3, 2.0, 1.9) | c.ellipse(5.9, 3.3, 2.0, 1.9) | c.triangle((1.1, 4), (7.9, 4), (4.5, 7.6))
    c.part(mask, PINK, WHITE, None)
    return c.image()
