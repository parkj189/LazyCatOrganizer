"""A tiny rasteriser for pixel art.

Shapes are tested once per art pixel, so edges stay hard, and `Canvas.part`
gives every shape the same one-pixel outline, lit top edge and shaded
underside. That shared finish is what makes separate drawings look like one set.
"""

import math

import numpy as np
from PIL import Image


def rgb(hex_colour):
    return tuple(int(hex_colour[i : i + 2], 16) for i in (1, 3, 5))


OUT = rgb("#2b1206")
ORANGE, LIGHT, SHADE, DEEP = rgb("#fda738"), rgb("#ffc865"), rgb("#f07f2e"), rgb("#e2591b")
CREAM, CREAM_SHADE, WHITE = rgb("#ffd9b0"), rgb("#f3b283"), rgb("#fff8ee")
PINK, ROSE = rgb("#ee948a"), rgb("#c9544c")
SEAM = rgb("#9a4012")  # a soft line where two parts of the same colour meet


class Canvas:
    """An RGBA pixel grid plus shape tests evaluated at each pixel's centre."""

    def __init__(self, width, height):
        self.px = np.zeros((height, width, 4), np.uint8)
        ys, xs = np.mgrid[0:height, 0:width]
        self.x, self.y = xs + 0.5, ys + 0.5

    def ellipse(self, cx, cy, rx, ry, power=2.0):
        return np.abs((self.x - cx) / rx) ** power + np.abs((self.y - cy) / ry) ** power <= 1

    def limb(self, points, radii):
        """A tapering tube along a quadratic (3 points) or straight (2) path."""
        return self.limb_with_progress(points, radii)[0]

    def limb_with_progress(self, points, radii):
        """The tube, plus how far along the path (0..1) each pixel is nearest to."""
        mask = np.zeros(self.x.shape, bool)
        nearest = np.full(self.x.shape, np.inf)
        progress = np.zeros(self.x.shape)
        for t in np.linspace(0, 1, 60):
            px, py = bezier(points, t)
            distance = (self.x - px) ** 2 + (self.y - py) ** 2
            mask |= distance <= (radii[0] + (radii[1] - radii[0]) * t) ** 2
            closer = distance < nearest
            nearest[closer], progress[closer] = distance[closer], t
        return mask, progress

    def triangle(self, a, b, c):
        def side(p, q):
            return (self.x - q[0]) * (p[1] - q[1]) - (p[0] - q[0]) * (self.y - q[1])

        d1, d2, d3 = side(a, b), side(b, c), side(c, a)
        return ~(((d1 < 0) | (d2 < 0) | (d3 < 0)) & ((d1 > 0) | (d2 > 0) | (d3 > 0)))

    def fill(self, mask, colour):
        self.px[mask] = (*colour, 255)

    def dots(self, colour, *points):
        height, width = self.x.shape
        for x, y in points:
            x, y = math.floor(x), math.floor(y)
            if 0 <= x < width and 0 <= y < height:
                self.px[y, x] = (*colour, 255)

    def part(self, mask, base=ORANGE, light=LIGHT, shade=SHADE, depth=2, outline=OUT):
        """Fill `mask` in the house style: outline, body colour, lit top, shaded bottom."""
        self.fill(ring(mask), outline)
        self.fill(mask, base)
        if shade:
            self.fill(mask & ~shift(mask, 0, -depth), shade)
        if light:
            self.fill(mask & ~shift(mask, 0, 1), light)

    def image(self):
        return Image.fromarray(self.px, "RGBA")


def bezier(points, t):
    if len(points) == 2:
        (x0, y0), (x1, y1) = points
        return x0 + (x1 - x0) * t, y0 + (y1 - y0) * t
    (x0, y0), (x1, y1), (x2, y2) = points
    a, b, c = (1 - t) ** 2, 2 * t * (1 - t), t * t
    return a * x0 + b * x1 + c * x2, a * y0 + b * y1 + c * y2


def shift(mask, dx, dy):
    out = np.zeros_like(mask)
    height, width = mask.shape
    out[max(dy, 0) : height + min(dy, 0), max(dx, 0) : width + min(dx, 0)] = mask[
        max(-dy, 0) : height + min(-dy, 0), max(-dx, 0) : width + min(-dx, 0)
    ]
    return out


def ring(mask):
    grown = shift(mask, 1, 0) | shift(mask, -1, 0) | shift(mask, 0, 1) | shift(mask, 0, -1)
    return grown & ~mask
