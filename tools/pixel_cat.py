"""The mascot: a "paper doll" that turns pose parameters into pixels.

`sit()` and `lie()` draw one frame from a handful of numbers (where the paws
are, how squashed the body is, which way the eyes look). The `anim_*` functions
string those into the clips the app plays.
"""

import math

import numpy as np

from pixel_canvas import (
    CREAM, CREAM_SHADE, DEEP, LIGHT, ORANGE, OUT, PINK, ROSE, SEAM, SHADE, WHITE, Canvas, ring, shift,
)

# One frame of the cat. The feet rest on row BASE-1; CX is the cat's middle.
FRAME_W, FRAME_H = 84, 62
CX, BASE = 42.0, 58


def draw_head(c, hx, hy, eyes="open", look=(0, 0), ears=(0, 0), mouth="w"):
    """`ears` lowers each ear tip (left, right); `look` moves the pupils."""
    hx, hy = round(hx), round(hy)

    for side, droop in ((-1, ears[0]), (1, ears[1])):
        tip = (hx + side * (12.5 + droop * 0.8), hy - 16.5 + droop)
        c.part(c.triangle((hx + side * 15.5, hy - 2), tip, (hx + side * 3, hy - 8)), shade=None)
        inner = c.triangle(
            (hx + side * 13.5, hy - 4), (tip[0] - side * 0.3, tip[1] + 3.5), (hx + side * 6.5, hy - 8)
        )
        c.fill(inner, PINK)
        c.fill(inner & ~shift(inner, side, 0), ROSE)

    head = c.ellipse(hx, hy, 15.6, 10.6, 2.5) | c.ellipse(hx, hy + 2.5, 16.8, 8.4, 2.3)
    c.part(head, depth=2)
    muzzle = c.ellipse(hx, hy + 9.5, 12.5, 6.6, 2.2) | c.ellipse(hx, hy + 4.5, 5.4, 4)
    muzzle &= head & shift(head, 0, -1)
    c.fill(muzzle, CREAM)

    # Tabby markings: three on the forehead, two on each cheek.
    for x, length in ((-5, 3), (-1, 4), (3, 3)):
        for step in range(length):
            c.dots(DEEP, (hx + x, hy - 9 + step), (hx + x + 1, hy - 9 + step))
    for side in (-1, 1):
        for y, length in ((0, 4), (3, 3)):
            edge = 15 if y == 0 else 15.6
            c.dots(DEEP, *[(hx + side * (edge - i) - (side < 0), hy + y) for i in range(length)])
        for y in (1, 4):
            c.dots(OUT, *[(hx + side * (18 + i) - (side < 0), hy + y - (i > 1) * (y == 1)) for i in range(3)])

    draw_eyes(c, hx, hy, eyes, look)

    c.dots(PINK, (hx - 2, hy + 3), (hx - 1, hy + 3), (hx, hy + 3), (hx + 1, hy + 3))
    c.dots(ROSE, (hx - 1, hy + 4), (hx, hy + 4))
    if mouth == "w":
        c.dots(OUT, *[(hx + x, hy + y) for x, y in
                      ((-4, 5), (-3, 6), (-2, 6), (-1, 5), (0, 5), (1, 6), (2, 6), (3, 5))])
    elif mouth == "open":
        c.dots(OUT, *[(hx + x, hy + y) for x, y in
                      ((-4, 5), (-3, 5), (-2, 5), (-1, 5), (0, 5), (1, 5), (2, 5), (3, 5),
                       (-3, 6), (2, 6), (-2, 7), (1, 7), (-1, 8), (0, 8))])
        c.dots(ROSE, *[(hx + x, hy + y) for x, y in ((-2, 6), (-1, 6), (0, 6), (1, 6), (-1, 7), (0, 7))])
    elif mouth == "worry":
        c.dots(OUT, *[(hx + x, hy + y) for x, y in
                      ((-3, 7), (-2, 6), (-1, 6), (0, 6), (1, 6), (2, 7))])


def draw_eyes(c, hx, hy, eyes, look):
    for side in (-1, 1):
        # Leftmost column of a 3-wide eye, mirrored exactly around the nose.
        ex = hx - 9 if side < 0 else hx + 6
        if eyes == "closed":
            tilt = (0, 0, 1, 1) if side < 0 else (1, 1, 0, 0)
            c.dots(OUT, *[(ex - (side < 0) + i, hy + t) for i, t in enumerate(tilt)])
        elif eyes == "happy":
            c.dots(OUT, (ex - 1, hy + 1), (ex, hy), (ex + 1, hy - 1), (ex + 2, hy), (ex + 3, hy + 1))
        elif eyes == "half":
            c.dots(OUT, *[(ex + i, hy) for i in range(3)], (ex + 1, hy + 1))
        else:
            tall = 5 if eyes == "wide" else 4
            top = hy - 2 + min(look[1], 0)
            x = ex + look[0]
            c.dots(OUT, *[(x + i, top + j) for i in range(3) for j in range(tall)])
            c.dots(WHITE, (x, top), (x + 1, top), (x, top + 1))
            if eyes == "worry":
                c.dots(OUT, *[(ex + i, hy - 5 + (i if side < 0 else 2 - i) * -1 + 2) for i in range(3)])


def draw_paw(c, x, y, rx=3.8, ry=3.4):
    x, y = round(x * 2) / 2, round(y * 2) / 2  # keeps the toes from jittering between frames
    c.part(c.ellipse(x, y, rx, ry), CREAM, WHITE, CREAM_SHADE, 1)
    c.dots(OUT, (x - 1.5, y + ry - 1), (x + 1.5, y + ry - 1))


def draw_tail(c, path, radii, bands):
    tail, progress = c.limb_with_progress(path, radii)
    c.part(tail, depth=2)
    for start, end in bands:
        c.fill(tail & (progress > start) & (progress < end), DEEP)
    return tail, progress


# -- the sitting body --------------------------------------------------------
# Drawn by hand, one letter per pixel: the half on the right, from the neck
# down to the floor, with the cat's middle on the left. The other half is the
# mirror image. A haunch, a hind paw peeping out below it and, in the first
# drawing, a front leg.

COLOURS = {"#": OUT, "i": SEAM, "o": ORANGE, "l": LIGHT, "s": SHADE, "d": DEEP,
           "c": CREAM, "w": WHITE, "p": CREAM_SHADE}

NECK = """
    ccccc ooooo #
    cccccc oooo #
    ccccccc oooo #
"""
LEG_DOWN = NECK + """
    ccccccc oodd #
    cccccc oooool #
    cccccc oooooo l #
    ccccc oooooooo l #
    cccc oooooo iii ol #
    cc oooooo ii lll dd #
    o oooooo i ll oooooo #
    o o oooo i l oooooooo #
    s s oooo i ooooooo ddd #
    d s oooo i oooooooooo #
    d s oooo i oooooooooo #
    i s oooo i oooooooo dd #
    i s oooo i oooooooo ss #
    i cwwwc i o iiiii sss #
    i cccccc # pccccc p #
    # cccccc # c i cc i c p #
    # c i cc i c # ######
    . ######
"""
LEG_UP = NECK + """
    ccccccc oooo #
    ccccccc oooo l #
    ccccccc ooooo l #
    ccccccc oooooo l #
    ccccccc ooo iii ol #
    ccccccc o ii lll dd #
    cccccc o i ll oooooo #
    cccccc i l oooooooo #
    cccccc i ooooooo ddd #
    cccccc i oooooooooo #
    cccccc i oooooooooo #
    cccccc i oooooooo dd #
    cccccc iiiiii oo sss #
    ccccc # wwwww ii ss s #
    ccccc # cccccccc p #
    ppppp # cc i cc i cc p #
    ###############
    .
"""
KICKING = NECK + """
    ccccccc oooo #
    ccccccc oooo l #
    ccccccc oooo l #
    ccccccc ooo dd #
    ccccccc ooooo #
    ccccccc ooooo l #
    ccccccc oo dddd #
    ccccccc oooooo #
    ccccccc oooooo #
    ccccccc oooooo #
    ccccccc oooooo #
    ccccccc oooooo #
    ccccccc oooooo #
    ccccccc oooos s #
    cccccc ooosss #
    pppppp ssss #
    ###########
    .
"""
HEAD_UP = 10  # the middle of the head is this far above the neck
# Which rows go first when the cat crouches, and which are doubled when it
# stretches. Breathing only takes one from the chest, so the legs stay put.
CROUCH, STRETCH = (2, 13, 5, 12, 1, 10, 14, 4), (2, 12, 1, 13)


def drawing(text, squash):
    """The rows of one half of the body, crouching or stretched."""
    rows = [row.replace(" ", "") for row in text.splitlines() if row.strip()]
    for top in range(6, 6 + 2 * round(1.3 * squash - 0.3), 2):  # the haunches spread
        for i in range(top, len(rows)):
            if len(rows[i]) > 12:
                rows[i] = rows[i][:11] + rows[i][10:]
    change = round(4 * squash)
    if change > 0:
        return [row for i, row in enumerate(rows) if i not in CROUCH[:change]]
    return [row for i, row in enumerate(rows) for _ in range(1 + (i in STRETCH[:-change]))]


def draw_body(c, cx, base, squash, lean, left, right):
    """Returns the mask of the body and its height."""
    halves = drawing(left, squash), drawing(right, squash)
    height = len(halves[0])
    body = np.zeros(c.x.shape, bool)
    for rows, side in zip(halves, (-1, 1)):
        for i, row in enumerate(rows):
            up = height - i
            x = round(cx + lean * up / (height + HEAD_UP)) - (side < 0)
            for step, letter in enumerate(row):
                if letter != ".":
                    c.dots(COLOURS[letter], (x + side * step, base - up))
                    body[base - up, x + side * step] = True
    c.fill(rim(body), OUT)  # closes the gaps where rows were dropped, doubled or shifted
    return body, height


def rim(mask):
    """The outermost pixels of a shape."""
    return mask & ~(shift(mask, 1, 0) & shift(mask, -1, 0) & shift(mask, 0, 1) & shift(mask, 0, -1))


def draw_brush_tail(c, points, bands, tip):
    """A tail of even width: a round brush, pulled along a curve."""
    brush = np.array([[0, 1, 1, 1, 0], [1] * 5, [1] * 5, [1] * 5, [0, 1, 1, 1, 0]], bool)
    path = [curve(points, t) for t in np.linspace(0, 1, 160)]
    tail = np.zeros(c.x.shape, bool)
    nearest, progress = np.full(c.x.shape, np.inf), np.zeros(c.x.shape)
    for i, (x, y) in enumerate(path):
        left, top = math.floor(x) - 2, math.floor(y) - 2
        tail[top:top + 5, left:left + 5] |= brush
        distance = (c.x - x) ** 2 + (c.y - y) ** 2
        closer = distance < nearest
        nearest[closer], progress[closer] = distance[closer], i / (len(path) - 1)
    c.part(tail, depth=2)
    for start, end in bands:
        c.fill(tail & (progress > start) & (progress < end), DEEP)
    end = tail & (progress > tip)
    c.fill(end, CREAM)
    c.fill(end & ~shift(end, 0, 1), WHITE)


def curve(points, t):
    """A smooth line through all the points (Catmull-Rom)."""
    spot = t * (len(points) - 1)
    i = min(int(spot), len(points) - 2)
    t = spot - i
    ends = [2 * np.array(points[0]) - points[1], *map(np.array, points), 2 * np.array(points[-1]) - points[-2]]
    a, b, c, d = ends[i:i + 4]
    return 0.5 * (2 * b + (c - a) * t + (2 * a - 5 * b + 4 * c - d) * t ** 2 + (3 * b - a - 3 * c + d) * t ** 3)


def draw_arm(c, body, shoulder, elbow, paw):
    """A raised front leg. On the body it only gets a soft line, and none at
    the shoulder, so it grows out of the chest. Returns the body with the arm."""
    arm = c.limb((shoulder, elbow, paw), (3.3, 2.7))
    edge = ring(arm)
    c.fill(edge & ~body, OUT)
    c.fill(edge & body & ~c.ellipse(*shoulder, 3.6, 4.2), SEAM)
    c.fill(arm, ORANGE)
    c.fill(arm & ~shift(arm, 0, -1), SHADE)
    c.fill(arm & ~shift(arm, 0, 1) & ~c.ellipse(*shoulder, 4, 4), LIGHT)
    whole = body | arm | edge
    c.fill(rim(whole) & (arm | edge), OUT)
    return whole


def sit(*, dx=0, lift=0, squash=0.0, lean=0.0, head=(0, 0), eyes="open", look=(0, 0), ears=(0, 0),
        mouth="w", left=None, right=None, leg=None, sway=0.0, tail_side=1, front=()):
    """Front-facing cat. `left`/`right` are paw targets relative to (CX, BASE),
    or None to stand on that paw. `leg` swings the screen-right hind foot to a
    target. Paws named in `front` go on a separate layer drawn over the ball.

    Returns (back layer, front layer or None)."""
    c, over = Canvas(FRAME_W, FRAME_H), Canvas(FRAME_W, FRAME_H)
    cx, base = CX + dx, BASE - lift

    def at(x, y):
        return cx + x, base + y

    # The tail comes from behind one hip, along the floor and up.
    s = tail_side
    draw_brush_tail(c, [at(s * 10, -5), at(s * 17, -3.5), at(s * 22, -6), at(s * 24.5 + 0.3 * sway, -12),
                        at(s * 24.4 + 1.4 * sway, -18), at(s * 25.4 + 2.6 * sway, -23.5)],
                    ((0.40, 0.47), (0.55, 0.62), (0.70, 0.77)), 0.88)

    halves = [LEG_DOWN if left is None else LEG_UP,
              KICKING if leg is not None else LEG_DOWN if right is None else LEG_UP]
    body, height = draw_body(c, cx, base, squash, lean, *halves)
    if leg is not None:
        hip, foot = at(9, -8), at(*leg)
        thigh = c.limb((hip, foot), (5.0, 3.2))
        c.part(thigh, depth=2)
        draw_paw(c, *foot, rx=4.4, ry=3.6)

    for name, side, target in (("left", -1, left), ("right", 1, right)):
        if target is not None:
            up = height - 3
            shoulder = (cx + side * 7 + lean * up / (height + HEAD_UP), base - up)
            paw = at(*target)
            if abs(target[0]) < 6:  # reaching across the chest, the elbow rests on the haunch
                elbow = at(side * 12, -8)
            else:
                bend = side * (5 if target[1] > -12 else 3)
                elbow = ((shoulder[0] + paw[0]) / 2 + bend, (shoulder[1] + paw[1]) / 2)
            body = draw_arm(c, body, shoulder, elbow, paw)
            draw_paw(over if name in front else c, *paw)

    hx, hy = cx + lean + head[0], base - height - HEAD_UP + head[1]
    chin = shift(c.ellipse(hx, hy + 2, 16, 9.5), 0, 3) & body & (c.y > hy + 8)
    colour = c.px[..., :3]
    pale, line = ((colour == np.array(shade)).all(-1) for shade in (CREAM, OUT))
    c.fill(chin & ~pale & ~line, SHADE)
    c.fill(chin & pale, CREAM_SHADE)
    draw_head(c, hx, hy, eyes, look, ears, mouth)
    return c.image(), over.image() if front else None


def lie(*, breath=0.0, tail=0.0, ears=(0, 0), eyes="closed", head=(0, 0), squash=0.0, look=(0, 0)):
    """The resting pose from the reference art: loaf on the left, chin on paws."""
    c = Canvas(FRAME_W, FRAME_H)
    base = BASE
    bx = CX - 9

    rise = 14.4 + breath * 0.5 - squash * 3
    body = c.ellipse(bx, base - rise, 23 + squash, rise, 2.4) & (c.y < base - 1)
    c.part(body, depth=3)
    for i, (x, top, length) in enumerate(((-15, 7, 7), (-9, 3, 9), (-3, 1, 11), (3, 1, 9))):
        for step in range(length):
            px = bx + x - step * 0.42
            py = base - rise * 2 + top + step
            for w in range(2):
                spot = (np.floor(c.x) == math.floor(px + w)) & (np.floor(c.y) == math.floor(py))
                c.fill(spot & body & shift(body, 0, 1), DEEP)

    # Tail curled round the front of the body.
    path = ((bx - 20, base - 11), (bx - 30, base - 2 - tail), (bx - 5, base - 4.5 - tail * 0.5))
    curl, progress = draw_tail(c, path, (3.8, 3.6), ((0.16, 0.24), (0.40, 0.47), (0.62, 0.69)))
    tip = curl & (progress > 0.86)
    c.fill(tip, CREAM)
    c.fill(tip & ~shift(tip, 0, 1), WHITE)

    hx, hy = bx + 25 + head[0], base - 16 + head[1]
    for x, side in ((hx - 8, 1), (hx + 8.5, -1)):
        arm = c.ellipse(x, base - 4.2, 9, 3.9, 2.4)
        c.part(arm, depth=1)
        paw = arm & ((c.x > x + 1.5) if side > 0 else (c.x < x - 1.5))
        c.fill(paw, CREAM)
        c.fill(paw & ~shift(paw, 0, 1), WHITE)
        c.fill(paw & ~shift(paw, 0, -1), CREAM_SHADE)
        c.dots(OUT, (x + side * 4.5, base - 3), (x + side * 4.5, base - 2))
    draw_head(c, hx, hy, eyes, look, ears)
    return c.image(), None


# -- animations -------------------------------------------------------------
# Every frame is (images, anchors). Anchors are where the stage should put the
# file icon or the ball for that frame, relative to (CX, BASE).

BALL_REST = (0, -7)
CATCH_AT = (19, -49)


def frame(layers, **anchors):
    return {"back": layers[0], "front": layers[1], "anchors": anchors}


def wave(i, count, phase=0.0):
    return math.sin(2 * math.pi * (i / count + phase))


def anim_lie():
    frames = []
    for i in range(36):
        breath = 0.5 + 0.5 * wave(i, 18, -0.25)
        flick = {20: 1, 21: 2, 22: 2, 23: 1}.get(i, 0)
        twitch = {28: 3, 29: 1}.get(i, 0)
        frames.append(frame(lie(breath=round(breath), tail=flick, ears=(twitch, 0),
                                head=(0, round(-breath * 0.6)))))
    return frames


def anim_sit():
    """Sitting and watching the files drift past overhead."""
    gaze = [(-1, -1)] * 14 + [(0, -1)] * 5 + [(1, -1)] * 16 + [(0, 0)] * 13
    frames = []
    for i, look in enumerate(gaze):
        eyes = "closed" if i in (17, 40, 41) else "open"
        frames.append(frame(sit(eyes=eyes, look=look, sway=wave(i, 24), head=(look[0], 0),
                                squash=0.35 * (0.5 + 0.5 * wave(i, 24)))))
    return frames


def anim_sit_up():
    return [
        frame(lie(squash=1.0, eyes="half", ears=(1, 1))),
        frame(lie(squash=1.6, eyes="open", head=(-2, 1), look=(0, -1))),
        frame(sit(squash=1.9, eyes="wide", sway=0.5)),
        frame(sit(squash=0.7, eyes="wide", look=(0, -1), sway=0.8)),
    ]


def anim_catch():
    """Crouch, swipe a paw up, hook the file and drag it down to the floor."""
    x, y = CATCH_AT
    wind_up = [
        sit(squash=0.6, eyes="wide", look=(1, -1), sway=0.4),
        sit(squash=1.3, eyes="wide", look=(1, -1), sway=-0.4, right=(16, -12)),
        sit(squash=1.8, eyes="wide", look=(1, -1), sway=-0.8, right=(17, -9)),
    ]
    frames = [frame(pose) for pose in wind_up]
    reach = dict(eyes="wide", look=(1, -1), front=("right",))
    frames.append(frame(sit(squash=-0.6, right=(20, -34), lean=1.5, sway=0.6, **reach)))
    grab = sit(squash=-1.1, right=(x, y + 3), lean=2, sway=1, mouth="open", **reach)
    frames += [frame(grab, item=(x, y))] * 2
    for px, py, squash, lean in ((21, -38, -0.5, 2), (20, -25, 0.2, 1.5), (14, -13, 1.0, 0.5)):
        frames.append(frame(sit(squash=squash, right=(px, py + 3), lean=lean, sway=0.3, eyes="wide",
                                look=(1, 0 if py > -30 else -1), front=("right",)), item=(px, py)))
    frames.append(frame(sit(squash=1.4, left=(-7, -6), right=(8, -6), eyes="wide", head=(0, 2),
                            front=("left", "right")), item=(0, -7)))
    return frames


def anim_swipe(side):
    """Bored: crouch, swing a paw at a file that flies by, once more, and miss it both times."""
    def pose(squash, paw=None, lean=0.0, **more):
        paws = {} if paw is None else {"right" if side > 0 else "left": (side * paw[0], paw[1])}
        return frame(sit(squash=squash, lean=side * lean, **{"eyes": "wide", "look": (side, -1), **paws, **more}))

    def swing(reach):
        return [
            pose(-0.5, (20, -29), 1.5, sway=0.6),
            pose(-1.1, (24, -reach), 2.5, sway=1, mouth="open"),
            pose(-0.9, (29, -reach + 5), 3, sway=1, mouth="open"),
            pose(0.1, (28, -20), 2, sway=0.4, look=(side, 0)),
        ]

    after = dict(ears=(3, 3), sway=-0.3)
    return [
        pose(0.6, sway=0.4), pose(1.3, sway=-0.4), pose(1.8, lean=-1, sway=0.8), pose(1.8, lean=1, sway=-0.8),
        *swing(34),
        pose(1.3, (17, -11), sway=-0.6), pose(1.6, (16, -9), sway=0.4),
        *swing(36),
        pose(1.0, (17, -10)),
        *[pose(0.8, eyes="open", **after)] * 6,  # there it goes
        *[pose(0.9, eyes="closed", look=(0, 0), head=(0, 1), **after)] * 3,
        pose(0.5, eyes="open", look=(0, 0), ears=(1, 1)),
    ]


def anim_crumple():
    """Pat, pat, pat: the file gets scrunched into a ball."""
    frames = []
    for i in range(6):
        up = i % 2 == 0
        frames.append(frame(sit(squash=1.0 if up else 1.4, head=(0, 1 + (not up)), eyes="happy",
                                left=(-8, -13 if up else -7), right=(8, -7 if up else -13),
                                front=("left", "right"), sway=wave(i, 6)), item=BALL_REST))
    return frames


ROLL_REACH = 14


def anim_roll():
    """Bat the ball from one paw to the other and back."""
    frames = []
    for i in range(16):
        ball = ROLL_REACH * math.sin(2 * math.pi * i / 16)
        speed = math.cos(2 * math.pi * i / 16)
        # The paw on the ball's side meets it and pushes; the other one resets.
        left = (min(ball - 7, -7), -7 - max(0, speed) * 2.5)
        right = (max(ball + 7, 7), -7 - max(0, -speed) * 2.5)
        frames.append(frame(sit(squash=0.8 + 0.25 * abs(speed), lean=ball * 0.12, head=(ball * 0.12, 2),
                                look=(1 if ball > 5 else -1 if ball < -5 else 0, 0), eyes="open",
                                left=left, right=right, front=("left", "right"), sway=-ball / ROLL_REACH),
                            ball=(ball, -7), spin=ball / 6))
    return frames


def anim_hold():
    """One paw planted on the ball, looking at you for an answer."""
    frames = []
    for i in range(40):
        eyes = "closed" if i in (14, 15, 33) else "open"
        tap = {24: 2, 25: 3, 26: 0, 27: 2, 28: 0}.get(i, 0)
        twitch = {6: 3, 7: 1}.get(i, 0)
        frames.append(frame(sit(squash=0.35 + 0.25 * wave(i, 20), eyes=eyes, sway=wave(i, 20),
                                ears=(0, twitch), right=(1.5, -14 - tap), front=("right",)),
                            ball=BALL_REST, spin=0))
    return frames


def anim_kick():
    """Lean back, swing, connect. The ball leaves on frame index `hit`."""
    ball = dict(ball=BALL_REST, spin=0)
    return [
        frame(sit(squash=1.2, lean=-2, eyes="open", look=(1, 0), sway=-0.5, right=(12, -14)), **ball),
        frame(sit(lift=1, squash=0.2, lean=-5, eyes="wide", look=(1, 0), leg=(6, -5), sway=-1, tail_side=-1,
                  left=(-17, -13), right=(13, -26)), **ball),
        frame(sit(lift=1, squash=0.1, lean=-6, eyes="wide", look=(1, 0), leg=(4, -7), sway=-1, tail_side=-1,
                  left=(-18, -14), right=(12, -28)), **ball),
        frame(sit(lift=2, squash=-0.4, lean=-4, eyes="wide", look=(1, 0), leg=(20, -8), sway=1, tail_side=-1,
                  left=(-18, -14), right=(15, -27), mouth="open")),
        frame(sit(lift=3, squash=-0.6, lean=-3, eyes="wide", look=(1, -1), leg=(25, -15), sway=1, tail_side=-1,
                  left=(-18, -13), right=(16, -29), mouth="open")),
        frame(sit(lift=2, squash=-0.3, lean=-2, eyes="wide", look=(1, -1), leg=(23, -11), sway=0.6, tail_side=-1,
                  left=(-17, -15), right=(16, -27), mouth="open")),
        frame(sit(squash=0.9, eyes="wide", look=(1, 0), sway=0)),
    ]


def anim_cheer():
    frames = []
    for lift in (0, 4, 7, 8, 7, 4, 0, 0):
        squash = {0: 1.6, 4: -0.6}.get(lift, -0.3)  # any taller and the ears leave the picture
        up = -40 - lift * 0.3
        arms = {} if lift == 0 else dict(left=(-20, up), right=(20, up))
        frames.append(frame(sit(lift=lift, squash=squash, eyes="happy", mouth="open", sway=lift / 8, **arms)))
    return frames


def anim_worry():
    frames = []
    for i in range(24):
        shake = (-1, 0, 1, 0)[i % 4] if i < 8 else 0
        frames.append(frame(sit(squash=0.9, eyes="worry", mouth="worry", ears=(5, 5), sway=0.2 * wave(i, 24),
                                head=(shake, 1))))
    return frames


ANIMATIONS = {
    "lie": anim_lie, "sit": anim_sit, "sit_up": anim_sit_up, "catch": anim_catch,
    "crumple": anim_crumple, "roll": anim_roll, "hold": anim_hold, "kick": anim_kick,
    "cheer": anim_cheer, "worry": anim_worry,
    "swipe_left": lambda: anim_swipe(-1), "swipe_right": lambda: anim_swipe(1),
}
