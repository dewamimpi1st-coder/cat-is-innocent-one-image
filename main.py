#!/usr/bin/env python3
"""The Cat Is Innocent -- one single-frame picture, drawn from scratch.

A very orange cat sits bolt upright in a perfect, statue-still pose,
paws together, chin up, eyes sliding as far away from the evidence as
they can go. The evidence: the Christmas tree lying on its side right
beside it, the gold star perched crooked on the cat's ear, and the
string of lights still draped around its neck like a necklace.

Python 3 standard library only. The scene is painted into a supersampled
framebuffer with hand-written shape primitives, box-downsampled to
1024x1024, and written as a PNG with a hand-written encoder to
/output/entry.png (or $MAKEFUN_OUTPUT_DIR/entry.png). No network, no
clock, no randomness: every run writes identical bytes.
"""

import math
import os
import struct
import zlib

SIZE = 1024          # final image is SIZE x SIZE
SS = 2               # supersampling factor for anti-aliased edges
W = SIZE * SS
H = SIZE * SS

# ---------------------------------------------------------------- palette
WALL_TOP = (252, 234, 199)
WALL_BOT = (244, 208, 163)
FLOOR = (150, 94, 58)
FLOOR_LINE = (124, 74, 44)
BASEBOARD = (232, 214, 182)
RUG = (23, 94, 98)
RUG_IN = (30, 112, 114)
RUG_EDGE = (240, 222, 180)
PINE_DARK = (24, 88, 58)
PINE = (35, 124, 76)
PINE_LIGHT = (72, 164, 100)
TRUNK = (110, 70, 42)
STAND = (176, 44, 44)
CAT = (240, 141, 52)
CAT_DARK = (201, 97, 31)
CAT_CREAM = (255, 239, 211)
PINK = (245, 152, 152)
INK = (58, 38, 28)
GOLD = (247, 193, 62)
GOLD_DARK = (214, 152, 34)
RED = (212, 50, 50)
BLUE = (72, 132, 214)
TEAL_BULB = (64, 196, 188)
WHITE = (255, 252, 246)
SHADOW = (90, 58, 40)


class Canvas:
    """A tiny RGB framebuffer with flat-shape painting primitives.

    All coordinates are given in final-image space (0..1024) and scaled
    by SS internally, so the drawing code reads like the picture.
    """

    def __init__(self):
        self.px = bytearray(W * H * 3)

    def _span(self, y, x0, x1, color, alpha=255):
        """Fill one horizontal run on supersampled row y."""
        if y < 0 or y >= H:
            return
        x0 = max(0, x0)
        x1 = min(W - 1, x1)
        if x1 < x0:
            return
        start = (y * W + x0) * 3
        count = x1 - x0 + 1
        if alpha >= 255:
            self.px[start:start + count * 3] = bytes(color) * count
        else:
            inv = 255 - alpha
            r, g, b = color
            buf = self.px
            for i in range(start, start + count * 3, 3):
                buf[i] = (r * alpha + buf[i] * inv) // 255
                buf[i + 1] = (g * alpha + buf[i + 1] * inv) // 255
                buf[i + 2] = (b * alpha + buf[i + 2] * inv) // 255

    def rect(self, x0, y0, x1, y1, color, alpha=255):
        for y in range(int(y0 * SS), int(y1 * SS)):
            self._span(y, int(x0 * SS), int(x1 * SS) - 1, color, alpha)

    def v_gradient(self, y0, y1, top, bottom):
        """Vertical gradient band across the full width."""
        rows = int((y1 - y0) * SS)
        for i in range(rows):
            t = i / max(1, rows - 1)
            color = tuple(int(top[c] + (bottom[c] - top[c]) * t)
                          for c in range(3))
            self._span(int(y0 * SS) + i, 0, W - 1, color)

    def ellipse(self, cx, cy, rx, ry, color, alpha=255):
        y_lo = int((cy - ry) * SS)
        y_hi = int((cy + ry) * SS)
        for y in range(y_lo, y_hi + 1):
            dy = (y / SS - cy) / ry
            if abs(dy) >= 1.0:
                continue
            half = rx * math.sqrt(1.0 - dy * dy)
            self._span(y, int((cx - half) * SS), int((cx + half) * SS),
                       color, alpha)

    def circle(self, cx, cy, r, color, alpha=255):
        self.ellipse(cx, cy, r, r, color, alpha)

    def polygon(self, points, color, alpha=255):
        """Scanline fill of a simple polygon given in image space."""
        ys = [p[1] for p in points]
        y_lo = int(min(ys) * SS)
        y_hi = int(max(ys) * SS)
        n = len(points)
        for y in range(y_lo, y_hi + 1):
            fy = y / SS
            crossings = []
            for i in range(n):
                x_a, y_a = points[i]
                x_b, y_b = points[(i + 1) % n]
                if (y_a <= fy < y_b) or (y_b <= fy < y_a):
                    t = (fy - y_a) / (y_b - y_a)
                    crossings.append(x_a + t * (x_b - x_a))
            crossings.sort()
            for i in range(0, len(crossings) - 1, 2):
                self._span(y, int(crossings[i] * SS),
                           int(crossings[i + 1] * SS), color, alpha)

    def thick_line(self, x0, y0, x1, y1, width, color, alpha=255):
        """A round-capped stroke, stamped with discs along its length."""
        dist = math.hypot(x1 - x0, y1 - y0)
        steps = max(1, int(dist / max(1.0, width * 0.22)))
        for i in range(steps + 1):
            t = i / steps
            self.circle(x0 + (x1 - x0) * t, y0 + (y1 - y0) * t,
                        width / 2.0, color, alpha)

    def polyline(self, points, width, color, alpha=255):
        for i in range(len(points) - 1):
            self.thick_line(points[i][0], points[i][1],
                            points[i + 1][0], points[i + 1][1],
                            width, color, alpha)

    def arc(self, cx, cy, rx, ry, start_deg, end_deg, width, color):
        """An elliptical arc stroke; angles in degrees, 0 = east."""
        sweep = end_deg - start_deg
        steps = max(2, int(abs(sweep) / 3))
        prev = None
        for i in range(steps + 1):
            ang = math.radians(start_deg + sweep * i / steps)
            point = (cx + rx * math.cos(ang), cy + ry * math.sin(ang))
            if prev is not None:
                self.thick_line(prev[0], prev[1], point[0], point[1],
                                width, color)
            prev = point

    def star(self, cx, cy, r_out, r_in, rotation_deg, color):
        points = []
        for i in range(10):
            radius = r_out if i % 2 == 0 else r_in
            ang = math.radians(rotation_deg + i * 36.0)
            points.append((cx + radius * math.cos(ang),
                           cy + radius * math.sin(ang)))
        self.polygon(points, color)

    def sparkle(self, cx, cy, r, color):
        """A four-point glint."""
        waist = r * 0.18
        self.polygon([(cx, cy - r), (cx + waist, cy - waist),
                      (cx + r, cy), (cx + waist, cy + waist),
                      (cx, cy + r), (cx - waist, cy + waist),
                      (cx - r, cy), (cx - waist, cy - waist)], color)


def lerp_point(a, b, t):
    return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)


def bauble(cv, cx, cy, r, color):
    """A shiny round ornament with a cap and a highlight."""
    cv.circle(cx, cy, r, color)
    cv.ellipse(cx - r * 0.34, cy - r * 0.38, r * 0.30, r * 0.20, WHITE,
               alpha=200)
    cv.rect(cx - r * 0.22, cy - r - 7, cx + r * 0.22, cy - r + 3, GOLD_DARK)


def bulb(cv, cx, cy, r, color):
    """One glowing fairy-light bulb on its little socket."""
    cv.circle(cx, cy, r * 2.1, color, alpha=70)
    cv.circle(cx, cy, r, color)
    cv.circle(cx - r * 0.3, cy - r * 0.3, r * 0.34, WHITE, alpha=220)
    cv.rect(cx - 3, cy - r - 6, cx + 3, cy - r + 2, INK)


def draw_room(cv):
    cv.v_gradient(0, 782, WALL_TOP, WALL_BOT)
    cv.rect(0, 782, SIZE, SIZE, FLOOR)
    for i, y in enumerate(range(818, SIZE, 52)):
        cv.rect(0, y, SIZE, y + 4, FLOOR_LINE)
        offset = 140 if i % 2 else 420
        cv.rect(offset, y - 48, offset + 4, y, FLOOR_LINE)
        cv.rect(offset + 430, y - 48, offset + 434, y, FLOOR_LINE)
    cv.rect(0, 752, SIZE, 782, BASEBOARD)
    cv.rect(0, 752, SIZE, 758, (214, 192, 152))
    # The rug both suspects are standing on.
    cv.ellipse(508, 892, 478, 118, RUG_EDGE)
    cv.ellipse(508, 892, 452, 104, RUG)
    cv.ellipse(508, 892, 398, 84, RUG_IN)
    # A wreath on the wall: Christmas, for anyone still wondering.
    cv.circle(196, 172, 98, PINE_DARK)
    cv.circle(196, 172, 82, PINE)
    cv.circle(196, 172, 54, (249, 226, 186))
    for ang in range(0, 360, 30):
        rad = math.radians(ang)
        cv.circle(196 + 68 * math.cos(rad), 172 + 68 * math.sin(rad),
                  11, RED if ang % 60 == 0 else GOLD)
    cv.polygon([(196, 262), (158, 232), (162, 286)], RED)
    cv.polygon([(196, 262), (234, 232), (230, 286)], RED)
    cv.circle(196, 262, 13, GOLD_DARK)


def jagged_layer(cv, base, tip, t_center, half_width, color):
    """One spiky tier of pine foliage along the fallen tree's axis."""
    axis = (tip[0] - base[0], tip[1] - base[1])
    length = math.hypot(*axis)
    unit = (axis[0] / length, axis[1] / length)
    perp = (-unit[1], unit[0])
    center = lerp_point(base, tip, t_center)
    apex = lerp_point(base, tip, t_center + 0.30)
    left = (center[0] + perp[0] * half_width,
            center[1] + perp[1] * half_width)
    right = (center[0] - perp[0] * half_width,
             center[1] - perp[1] * half_width)

    def spiky_edge(start, end, teeth):
        pts = []
        for i in range(teeth + 1):
            t = i / teeth
            p = lerp_point(start, end, t)
            if 0 < i < teeth:
                # Alternate teeth poking out and notches tucked in.
                push = 26 if i % 2 else -14
                p = (p[0] + perp[0] * push * (1 if start is left else -1),
                     p[1] + perp[1] * push * (1 if start is left else -1))
            pts.append(p)
        return pts

    outline = spiky_edge(left, apex, 6) + spiky_edge(apex, right, 6)[1:]
    outline.append(lerp_point(left, right, 0.5))
    cv.polygon(outline, color)
    return center, perp


def draw_fallen_tree(cv):
    base = (462, 792)     # where the trunk meets the foliage
    tip = (128, 308)      # the tree has gone over to the left
    # Soft shadow the tree throws on the rug and floor.
    cv.ellipse(330, 856, 330, 62, SHADOW, alpha=90)
    # Trunk and its toppled red stand, kicked up behind the foliage.
    cv.thick_line(512, 852, base[0], base[1], 44, TRUNK)
    cv.thick_line(470, 896, 566, 806, 20, STAND)
    cv.thick_line(566, 896, 470, 806, 20, STAND)
    cv.circle(518, 850, 17, STAND)
    # Foliage tiers, widest first so the tip tiers overlap them.
    tiers = [(0.02, 222, PINE_DARK), (0.20, 192, PINE),
             (0.38, 158, PINE_DARK), (0.55, 122, PINE),
             (0.71, 86, PINE_LIGHT)]
    centers = []
    for t_center, half_width, color in tiers:
        centers.append(jagged_layer(cv, base, tip, t_center, half_width,
                                    color))
    # Gold tinsel draped in shallow swags down the wreck.
    tinsel = []
    for i, (center, perp) in enumerate(centers):
        side = 1 if i % 2 == 0 else -1
        reach = (132, 112, 90, 68, 46)[i]
        tinsel.append((center[0] + perp[0] * reach * side,
                       center[1] + perp[1] * reach * side))
        if i < len(centers) - 1:
            nxt = centers[i + 1][0]
            mid = lerp_point(center, nxt, 0.5)
            tinsel.append((mid[0] + perp[0] * reach * 0.25 * side,
                           mid[1] + perp[1] * reach * 0.25 * side + 18))
    cv.polyline(tinsel, 6, GOLD)
    # Ornaments still clinging to the branches.
    ornaments = [
        (352, 742, 27, RED), (452, 646, 24, GOLD), (268, 640, 25, BLUE),
        (372, 548, 23, RED), (226, 512, 22, GOLD), (318, 452, 21, TEAL_BULB),
        (196, 402, 20, RED), (262, 352, 18, BLUE),
    ]
    for cx, cy, r, color in ornaments:
        bauble(cv, cx, cy, r, color)
    # Fairy lights along the tree, ending where the strand escapes
    # toward the cat.
    strand = [(150, 340), (238, 452), (196, 560), (300, 640),
              (398, 700), (486, 716), (566, 688)]
    cv.polyline(strand, 6, INK)
    bulb_colors = [RED, GOLD, TEAL_BULB, BLUE, RED, GOLD]
    for (cx, cy), color in zip(strand[1:], bulb_colors):
        bulb(cv, cx, cy + 12, 13, color)


def draw_scattered_baubles(cv):
    """The escapees, rolling away across the rug toward the cat."""
    cv.ellipse(512, 950, 44, 10, SHADOW, alpha=90)
    bauble(cv, 512, 926, 26, BLUE)
    cv.ellipse(952, 920, 36, 9, SHADOW, alpha=90)
    bauble(cv, 952, 896, 23, GOLD)
    cv.ellipse(150, 928, 40, 9, SHADOW, alpha=90)
    bauble(cv, 150, 904, 24, RED)


def draw_cat(cv):
    cx = 738
    # Ground shadow, then the tail curled primly around the front.
    cv.ellipse(cx, 952, 196, 34, SHADOW, alpha=100)
    tail = [(cx + 138, 852), (cx + 188, 904), (cx + 150, 948),
            (cx + 40, 962), (cx - 88, 956), (cx - 156, 928)]
    cv.polyline(tail, 46, CAT)
    for x, y in [(cx + 176, 892), (cx + 118, 940), (cx + 18, 958),
                 (cx - 96, 948)]:
        cv.thick_line(x - 8, y - 20, x + 8, y + 20, 13, CAT_DARK)
    cv.circle(cx - 156, 928, 24, CAT_CREAM)
    # Haunches and the upright, statue-still body.
    cv.ellipse(cx - 118, 856, 78, 96, CAT)
    cv.ellipse(cx + 118, 856, 78, 96, CAT)
    cv.ellipse(cx, 764, 156, 190, CAT)
    cv.ellipse(cx, 798, 84, 132, CAT_CREAM)
    # Side stripes on the body.
    for side in (-1, 1):
        for i, y in enumerate((700, 756, 812)):
            x0 = cx + side * 146
            cv.thick_line(x0, y, x0 - side * (44 - i * 6), y + 16, 13,
                          CAT_DARK)
    # Front legs pressed together, paws side by side like a choirboy.
    cv.thick_line(cx - 38, 806, cx - 38, 922, 54, CAT)
    cv.thick_line(cx + 38, 806, cx + 38, 922, 54, CAT)
    cv.ellipse(cx - 40, 934, 42, 24, CAT_CREAM)
    cv.ellipse(cx + 40, 934, 42, 24, CAT_CREAM)
    for paw_x in (cx - 40, cx + 40):
        for toe in (-15, 0, 15):
            cv.thick_line(paw_x + toe, 922, paw_x + toe, 940, 5, CAT_DARK)
    # The tail's front sweep, curled neatly in front of the paws.
    front_tail = [(cx + 168, 906), (cx + 138, 952), (cx + 30, 970),
                  (cx - 104, 964), (cx - 168, 938)]
    cv.polyline(front_tail, 45, CAT_DARK)
    cv.polyline(front_tail, 38, CAT)
    for x, y in [(cx + 128, 946), (cx + 36, 966), (cx - 62, 964)]:
        cv.thick_line(x - 6, y - 17, x + 6, y + 17, 12, CAT_DARK)
    cv.circle(cx - 168, 938, 20, CAT_CREAM)
    # Ears, tall and attentive, as if nothing at all has happened.
    cv.polygon([(cx - 118, 442), (cx - 148, 292), (cx - 34, 378)], CAT)
    cv.polygon([(cx + 118, 442), (cx + 148, 292), (cx + 34, 378)], CAT)
    cv.polygon([(cx - 104, 420), (cx - 122, 332), (cx - 56, 386)], PINK)
    cv.polygon([(cx + 104, 420), (cx + 122, 332), (cx + 56, 386)], PINK)
    # Head held high.
    cv.circle(cx, 508, 152, CAT)
    cv.ellipse(cx - 118, 566, 52, 66, CAT)
    cv.ellipse(cx + 118, 566, 52, 66, CAT)
    # Forehead and cheek stripes.
    for dx in (-46, 0, 46):
        cv.thick_line(cx + dx, 372, cx + dx, 420, 14, CAT_DARK)
    for side in (-1, 1):
        cv.thick_line(cx + side * 148, 540, cx + side * 106, 552, 12,
                      CAT_DARK)
        cv.thick_line(cx + side * 142, 588, cx + side * 104, 592, 12,
                      CAT_DARK)
    # Muzzle, nose, and the smallest possible mouth.
    cv.ellipse(cx, 578, 82, 56, CAT_CREAM)
    cv.polygon([(cx - 17, 548), (cx + 17, 548), (cx, 570)], PINK)
    cv.arc(cx - 17, 572, 17, 13, 15, 165, 6, INK)
    cv.arc(cx + 17, 572, 17, 13, 15, 165, 6, INK)
    # Whiskers, perfectly level. Nothing to see here.
    for side in (-1, 1):
        for dy, tilt in ((-16, -12), (2, 0), (20, 14)):
            cv.thick_line(cx + side * 52, 572 + dy,
                          cx + side * 196, 566 + dy + tilt, 5,
                          (214, 178, 140))
    # Blush: the portrait of innocence.
    cv.ellipse(cx - 104, 584, 30, 17, PINK, alpha=130)
    cv.ellipse(cx + 104, 584, 30, 17, PINK, alpha=130)
    # Eyes slid hard to the right, away from the fallen tree.
    for eye_x in (cx - 62, cx + 62):
        cv.ellipse(eye_x, 492, 34, 40, WHITE)
        cv.ellipse(eye_x + 17, 486, 17, 24, INK)
        cv.circle(eye_x + 22, 476, 6, WHITE)
        cv.arc(eye_x, 492, 36, 42, 195, 345, 7, CAT_DARK)
    # Raised, blameless eyebrows.
    cv.arc(cx - 62, 448, 34, 20, 200, 340, 8, CAT_DARK)
    cv.arc(cx + 62, 448, 34, 20, 200, 340, 8, CAT_DARK)


def draw_evidence_on_cat(cv):
    """The clues the cat forgot to take off."""
    # The light strand trailing from the tree to the cat's neck.
    trail = [(566, 688), (606, 696), (638, 668), (656, 632)]
    cv.polyline(trail, 6, INK)
    bulb(cv, 606, 710, 13, TEAL_BULB)
    bulb(cv, 640, 682, 13, RED)
    # ...and looped around the neck like a festive necklace, its ends
    # tucked behind the cheeks.
    necklace = [(656, 632), (672, 664), (700, 688), (738, 700),
                (776, 688), (804, 664), (820, 632)]
    cv.polyline(necklace, 6, INK)
    for (x, y), color in zip((necklace[2], necklace[3], necklace[4]),
                             (GOLD, RED, BLUE)):
        bulb(cv, x, y + 14, 14, color)
    # One bauble still dangling from the right ear, worn as an earring.
    cv.thick_line(872, 404, 884, 462, 5, INK)
    bauble(cv, 886, 494, 30, RED)
    # The tree's gold star, perched crooked on the left ear like a hat
    # the cat has decided to keep.
    cv.star(628, 300, 86, 37, -108, GOLD_DARK)
    cv.star(622, 292, 82, 35, -108, GOLD)
    cv.circle(622, 292, 17, GOLD_DARK)
    cv.circle(616, 286, 6, WHITE, alpha=200)
    for x, y, r in ((516, 196, 26), (736, 176, 20), (560, 392, 16)):
        cv.sparkle(x, y, r, (255, 226, 150))


def downsample(cv):
    """Box-average the supersampled buffer down to SIZE x SIZE."""
    out = bytearray(SIZE * SIZE * 3)
    src = cv.px
    for y in range(SIZE):
        row_a = (2 * y) * W * 3
        row_b = (2 * y + 1) * W * 3
        dst = y * SIZE * 3
        for x in range(SIZE):
            i = row_a + 6 * x
            j = row_b + 6 * x
            o = dst + 3 * x
            out[o] = (src[i] + src[i + 3] + src[j] + src[j + 3]) >> 2
            out[o + 1] = (src[i + 1] + src[i + 4] + src[j + 1]
                          + src[j + 4]) >> 2
            out[o + 2] = (src[i + 2] + src[i + 5] + src[j + 2]
                          + src[j + 5]) >> 2
    return out


def write_png(path, pixels):
    """Encode SIZE x SIZE RGB pixels as a PNG, stdlib only."""
    stride = SIZE * 3
    raw = bytearray()
    for y in range(SIZE):
        raw.append(0)  # filter type: none
        raw += pixels[y * stride:(y + 1) * stride]

    def chunk(tag, data):
        body = tag + data
        return (struct.pack(">I", len(data)) + body
                + struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF))

    header = struct.pack(">IIBBBBB", SIZE, SIZE, 8, 2, 0, 0, 0)
    png = (b"\x89PNG\r\n\x1a\n"
           + chunk(b"IHDR", header)
           + chunk(b"IDAT", zlib.compress(bytes(raw), 9))
           + chunk(b"IEND", b""))
    with open(path, "wb") as handle:
        handle.write(png)
    return len(png)


def main():
    cv = Canvas()
    draw_room(cv)
    draw_fallen_tree(cv)
    draw_scattered_baubles(cv)
    draw_cat(cv)
    draw_evidence_on_cat(cv)
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR", "/output")
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, "entry.png")
    size = write_png(path, downsample(cv))
    print(f"wrote {path} ({SIZE}x{SIZE}, {size} bytes)")


if __name__ == "__main__":
    main()
