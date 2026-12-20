# ruff: noqa: E501  (long SVG strings and coordinate formulas read better on one line)
"""OpenLex identity drawings: grapevine, tree of life, wheat ear and martisor cord, as SVG.

Run `python src/identity/generate.py` from `ui/` to write the SVG files next to this script.


The leaf outline is computed: five lobes, the notch at the stalk, a toothed edge. Grapes are shaded
berries packed into a tapering cluster, tendrils are tapering spirals, the cane is a woody stem that
narrows. Everything is original, generated here.
"""

import math
import random
from pathlib import Path

OUT = Path(__file__).parent

DAY = {
    "leaf": ("#8DB84A", "#4E7F2A", "#2F5219"),  # light, dark, edge
    "vein": "#C9E09A",
    "berry": ("#A97BBE", "#5A2E6B", "#22102C"),
    "cane": ("#5E3F24", "#8C6239"),
    "tendril": "#7C9A3C",
}
NIGHT = {
    "leaf": ("#A9D46A", "#5E9636", "#3C6A22"),
    "vein": "#DDEDB4",
    "berry": ("#E2B4EF", "#9A4FB2", "#4A1E5A"),
    "cane": ("#8A6440", "#B58757"),
    "tendril": "#B7D46B",
}


def defs(p: dict, uid: str) -> str:
    l1, l2, _ = p["leaf"]
    b1, b2, b3 = p["berry"]
    c1, c2 = p["cane"]
    return (
        "<defs>"
        f'<linearGradient id="{uid}leaf" x1="0" y1="0" x2="1" y2="1">'
        f'<stop offset="0" stop-color="{l1}"/><stop offset="1" stop-color="{l2}"/></linearGradient>'
        f'<radialGradient id="{uid}berry" cx="0.38" cy="0.34" r="0.75">'
        f'<stop offset="0" stop-color="{b1}"/><stop offset="0.45" stop-color="{b2}"/>'
        f'<stop offset="1" stop-color="{b3}"/></radialGradient>'
        f'<linearGradient id="{uid}cane" x1="0" y1="0" x2="0" y2="1">'
        f'<stop offset="0" stop-color="{c2}"/><stop offset="1" stop-color="{c1}"/></linearGradient>'
        "</defs>"
    )


def path_of(points: list[tuple[float, float]], close: bool = True) -> str:
    head = f"M{points[0][0]:.1f} {points[0][1]:.1f}"
    body = "".join(f"L{x:.1f} {y:.1f}" for x, y in points[1:])
    return head + body + ("Z" if close else "")


def leaf(cx: float, cy: float, size: float, rot: float, p: dict, uid: str, line: bool = False) -> str:
    """A grape leaf: (cx, cy) is where the stalk meets the blade, rot turns its tip (0 = up)."""
    lobes = [(-122, 0.80), (-58, 0.96), (0, 1.0), (58, 0.96), (122, 0.80)]
    floor, teeth = 0.72, 52
    n = 520 if size >= 40 else 260  # small leaves need fewer outline points
    # the blade's centre sits above the stalk point
    ox = cx + size * 0.22 * math.sin(math.radians(rot))
    oy = cy - size * 0.22 * math.cos(math.radians(rot))
    pts = []
    for i in range(n):
        t = -180 + 360 * i / n
        r = floor + sum((big - floor) * math.exp(-(((t - a) / 21) ** 2)) for a, big in lobes)
        r *= 1 - 0.66 * math.exp(-(((180 - abs(t)) / 13) ** 2))  # the notch at the stalk
        k = (i * teeth / n) % 1
        r *= 1 + 0.028 * k**2.2  # fine teeth, pointing forward
        th = math.radians(t + rot)
        pts.append((ox + size * r * math.sin(th), oy - size * r * math.cos(th)))
    out = []
    if line:
        out.append(f'<path d="{path_of(pts)}" fill="none" stroke="{p}" stroke-width="1.4"/>')
    else:
        edge = p["leaf"][2]
        out.append(f'<path d="{path_of(pts)}" fill="url(#{uid}leaf)" stroke="{edge}" stroke-width="0.8"/>')
        half = [pts[i] for i in range(n // 2, n)] + [(cx, cy)]  # one side of the midrib, a shade darker
        out.append(f'<path d="{path_of(half)}" fill="#0B2A06" opacity="0.10"/>')
    veins, side_veins = [], []
    for a, big in lobes:  # main veins, gently curved, to each lobe tip
        th = math.radians(a + rot)
        tip = (ox + size * big * 0.86 * math.sin(th), oy - size * big * 0.86 * math.cos(th))
        mid_th = math.radians(a * 0.85 + rot)
        mid = (ox + size * big * 0.42 * math.sin(mid_th), oy - size * big * 0.42 * math.cos(mid_th))
        veins.append(f"M{cx:.1f} {cy:.1f}Q{mid[0]:.1f} {mid[1]:.1f} {tip[0]:.1f} {tip[1]:.1f}")
        for f in (0.32, 0.52, 0.7):  # side veins, branching to both sides and bending forward
            bx = cx + (tip[0] - cx) * f
            by = cy + (tip[1] - cy) * f
            ln = size * big * 0.3 * (1.12 - f)
            for side in (1, -1):
                sth = math.radians(a + rot + side * 42)
                eth = math.radians(a + rot + side * 22)
                mx, my = bx + ln * 0.55 * math.sin(sth), by - ln * 0.55 * math.cos(sth)
                ex, ey = (
                    bx + ln * math.sin(eth) + ln * 0.35 * math.sin(sth),
                    by - ln * math.cos(eth) - ln * 0.35 * math.cos(sth),
                )
                side_veins.append(f"M{bx:.1f} {by:.1f}Q{mx:.1f} {my:.1f} {ex:.1f} {ey:.1f}")
    color = p if line else p["vein"]
    width = 1.0 if line else max(0.7, size / 38)
    for d, w, o in (
        ("".join(veins), width, 1 if line else 0.8),
        ("".join(side_veins), width * 0.5, 0.7 if line else 0.35),
    ):
        out.append(
            f'<path d="{d}" fill="none" stroke="{color}" stroke-width="{w:.2f}" stroke-linecap="round" opacity="{o}"/>'
        )
    return "".join(out)


def cluster(
    cx: float,
    top: float,
    width: float,
    height: float,
    berry: float,
    seed: int,
    p,
    uid: str,
    line: bool = False,
) -> str:
    """A bunch hanging from (cx, top): berries in rows, wide at the shoulders, narrow at the tip."""
    rnd = random.Random(seed)

    def half_width(u: float, w: float) -> float:
        return w / 2 * (1 - u) ** 0.85 * min(1.0, (u + 0.06) / 0.22) ** 0.5

    def pack(x0: float, y0: float, w: float, h: float, r0: float, tries: int) -> list:
        placed = []
        for _ in range(tries):
            y = y0 + rnd.uniform(0, h)
            u = (y - y0) / h
            hw = half_width(u, w)
            x = x0 + rnd.uniform(-hw, hw)
            r = r0 * rnd.uniform(0.84, 1.06) * (1 - 0.18 * u)
            if all((x - a) ** 2 + (y - b) ** 2 >= ((r + c) * 0.8) ** 2 for a, b, c in placed):
                placed.append((x, y, r))
        return placed

    berries = pack(cx - width * 0.42, top + height * 0.08, width * 0.42, height * 0.36, berry * 0.9, 900)
    berries += pack(cx, top + berry * 0.6, width, height - berry, berry, 6000)
    berries.sort(key=lambda b: b[1])
    out = []
    for x, y, r in berries:
        if line:
            out.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{r:.1f}"/>')
            out.append(  # engraved shading: a crescent of hatching on the lower right
                f'<path d="M{x + r * 0.15:.1f} {y + r * 0.72:.1f}A{r * 0.78:.1f} {r * 0.78:.1f} 0 0 0 '
                f'{x + r * 0.72:.1f} {y + r * 0.1:.1f}"/>'
            )
        else:
            out.append(
                f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{r:.1f}" fill="url(#{uid}berry)" '
                f'stroke="{p["berry"][2]}" stroke-width="0.6"/>'
            )
            out.append(
                f'<ellipse cx="{x - r * 0.36:.1f}" cy="{y - r * 0.38:.1f}" rx="{r * 0.24:.1f}" '
                f'ry="{r * 0.16:.1f}" fill="#FFFFFF" opacity="0.6" '
                f'transform="rotate(-35 {x - r * 0.36:.1f} {y - r * 0.38:.1f})"/>'
            )
    return "".join(out)


def tendril(
    x: float,
    y: float,
    angle: float,
    reach: float,
    turns: float,
    r0: float,
    flip: int,
    color: str,
    width: float = 1.6,
) -> str:
    """A tendril: a short reach, then a spiral that tightens, drawn as one tapering stroke."""
    pts = []
    a = math.radians(angle)
    for i in range(12):
        t = i / 11
        pts.append(
            (x + reach * t * math.cos(a) + flip * 4 * math.sin(t * math.pi), y + reach * t * math.sin(a))
        )
    ex, ey = pts[-1]
    # the spiral turns around a centre beside the end of the reach, tightening as it goes
    cx = ex + flip * r0 * -math.sin(a)
    cy = ey + flip * r0 * math.cos(a)
    phi0 = math.atan2(ey - cy, ex - cx)
    steps = int(70 * turns)
    for i in range(1, steps):
        t = i / steps
        r = r0 * (1 - 0.85 * t)
        phi = phi0 + flip * t * turns * 2 * math.pi
        pts.append((cx + r * math.cos(phi), cy + r * math.sin(phi)))
    d = path_of(pts, close=False)
    return f'<path d="{d}" fill="none" stroke="{color}" stroke-width="{width}" stroke-linecap="round"/>'


def cane(points: list[tuple[float, float]], w0: float, w1: float, uid: str, p: dict) -> str:
    """A woody cane along a polyline, narrowing from w0 to w1."""
    left, right = [], []
    n = len(points)
    for i, (x, y) in enumerate(points):
        px, py = points[max(0, i - 1)]
        nx, ny = points[min(n - 1, i + 1)]
        dx, dy = nx - px, ny - py
        ln = math.hypot(dx, dy) or 1
        w = (w0 + (w1 - w0) * i / (n - 1)) / 2
        left.append((x - dy / ln * w, y + dx / ln * w))
        right.append((x + dy / ln * w, y - dx / ln * w))
    shape = path_of(left + right[::-1])
    return f'<path d="{shape}" fill="url(#{uid}cane)" stroke="{p["cane"][0]}" stroke-width="0.6"/>'


def curve(x0, y0, x1, y1, bend, n=60):
    pts = []
    for i in range(n):
        t = i / (n - 1)
        pts.append(
            (x0 + (x1 - x0) * t, y0 + (y1 - y0) * t + bend * math.sin(t * math.pi * 1.0) * math.sin(t * 6.3))
        )
    return pts


def svg(w: int, h: int, body: str, extra: str = "") -> str:
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}"{extra}>{body}</svg>'


def garland(seed: int = 21) -> str:
    """Behind the menu row: one vine across the full width, with side branches that go up or down
    at random and end in a leaf, a bunch or a tendril."""
    p, uid = NIGHT, "g"
    w, h = 1600, 120
    rnd = random.Random(seed)

    # taller arches where the menu's pills sit (logo and links on the left, buttons on the right),
    # so the vine climbs over and dips under them; calmer in the open middle
    def near_buttons(x):
        return min(1.0, math.exp(-(((x - 390) / 330) ** 2)) + math.exp(-(((x - 1360) / 210) ** 2)))

    def amp(x):
        return 15 + 31 * near_buttons(x)

    def wave(x):
        return 62 + amp(x) * math.sin(x * 0.0158 + 0.67) + 3 * math.sin(x * 0.037 + 1.3)

    xs = [-10 + (w + 20) * i / 319 for i in range(320)]
    under, over = [defs(p, uid)], []
    # branch points along the vine, unevenly spaced
    x, last_up = 30.0, None
    points = []
    while x < w - 30:
        up = rnd.random() < (0.35 if last_up else 0.65)  # leans towards alternating, never strictly
        points.append((x, up))
        last_up = up
        x += rnd.uniform(48, 92)
    for i, (x0, up) in enumerate(points):
        y0 = wave(x0)
        lean = rnd.choice((-1, 1)) * rnd.uniform(10, 34)
        if up:
            x1, y1 = x0 + lean, max(18, y0 - rnd.uniform(20, 28)) if y0 > 44 else y0 - rnd.uniform(6, 10)
        else:
            x1, y1 = x0 + lean, min(100, y0 + rnd.uniform(20, 28)) if y0 < 80 else y0 + rnd.uniform(6, 10)
        cx, cy = (x0 + x1) / 2 + lean * 0.6, (y0 + y1) / 2
        stem = [
            (
                (1 - t) ** 2 * x0 + 2 * (1 - t) * t * cx + t * t * x1,
                (1 - t) ** 2 * y0 + 2 * (1 - t) * t * cy + t * t * y1,
            )
            for t in (j / 24 for j in range(25))
        ]
        under.append(cane(stem, 3.6, 2.2, uid, p))
        ang = math.degrees(math.atan2(x1 - cx, -(y1 - cy)))  # direction at the tip, 0 = up
        kind = rnd.random()
        if up:
            over.append(
                leaf(
                    x1,
                    y1,
                    rnd.uniform(21, 24) if y1 > 38 else rnd.uniform(15, 17),
                    ang + rnd.uniform(-15, 15),
                    p,
                    uid,
                )
            )
            if kind < 0.45:
                under.append(
                    tendril(
                        x1 - lean * 0.3,
                        y1 + 6,
                        -90 + rnd.uniform(-30, 30),
                        6,
                        1.6,
                        6,
                        rnd.choice((-1, 1)),
                        p["tendril"],
                        1.3,
                    )
                )
        elif kind < 0.5 and y1 < 86:
            over.append(cluster(x1, y1 - 2, 30, min(36, 116 - y1), 4.3, 100 + i, p, uid))
        elif kind < 0.85:
            over.append(
                leaf(
                    x1,
                    y1,
                    rnd.uniform(19, 22) if y1 < 86 else rnd.uniform(14, 16),
                    ang + rnd.uniform(-15, 15),
                    p,
                    uid,
                )
            )
        else:
            under.append(
                tendril(x1, y1, 90 + rnd.uniform(-25, 25), 4, 1.8, 6, rnd.choice((-1, 1)), p["tendril"], 1.3)
            )
    main = cane([(x, wave(x)) for x in xs], 6.5, 5, uid, p)
    # small leaves straight on the vine, between the branches
    for x0 in (points[j][0] + 30 for j in range(0, len(points) - 1, 2)):
        y0 = wave(x0)
        size = 18 if 36 < y0 < 88 else 13
        over.append(leaf(x0, y0, size, rnd.choice((-60, 60, 120, -120)), p, uid))
    return svg(w, h, "".join(under) + main + "".join(over))


def wheat_mark(dark: bool = False) -> str:
    """Logo: an ear of wheat, grains in pairs up a curved stem, fine awns, one blade at the foot."""
    gold1, gold2, line = ("#F0C766", "#C7902A", "#7A5212")
    w, h = 64, 96
    parts = [
        "<defs>"
        f'<linearGradient id="wg" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="{gold1}"/>'
        f'<stop offset="1" stop-color="{gold2}"/></linearGradient>'
        "</defs>"
    ]

    def stem(t):
        return (32 + 3.5 * math.sin(t * 2.4), 92 - 78 * t)  # t: 0 at the foot, 1 at the tip

    sx = [stem(i / 30) for i in range(31)]
    parts.append(
        f'<path d="{path_of(sx, close=False)}" fill="none" stroke="{line}" stroke-width="2" stroke-linecap="round"/>'
    )
    parts.append(  # the blade at the foot
        f'<path d="M32 80C24 74 15 70 9 58C18 62 26 66 32 74Z" fill="url(#wg)" stroke="{line}" stroke-width="0.9"/>'
    )
    grain = "M0 0C-3.2 -3 -3.6 -9 0 -14C3.6 -9 3.2 -3 0 0Z"
    awns = []
    for i in range(6):
        t = 0.38 + i * 0.105
        x, y = stem(t)
        for side in (-1, 1):
            ang = side * (34 - i * 2)
            gx, gy = x + side * 1.2, y + 2
            parts.append(
                f'<path d="{grain}" transform="translate({gx:.1f} {gy:.1f}) rotate({ang})" '
                f'fill="url(#wg)" stroke="{line}" stroke-width="0.8"/>'
            )
            tip_x = gx + 14 * math.sin(math.radians(ang))
            tip_y = gy - 14 * math.cos(math.radians(ang))
            awns.append(
                f"M{tip_x:.1f} {tip_y:.1f}L{tip_x + 10 * math.sin(math.radians(ang * 0.7)):.1f} "
                f"{tip_y - 10 * math.cos(math.radians(ang * 0.7)):.1f}"
            )
    x, y = stem(1)
    parts.append(
        f'<path d="{grain}" transform="translate({x:.1f} {y + 3:.1f})" fill="url(#wg)" stroke="{line}" stroke-width="0.8"/>'
    )
    awns.append(f"M{x:.1f} {y - 11:.1f}L{x:.1f} {y - 13:.1f}")
    parts.append(
        f'<path d="{"".join(awns)}" fill="none" stroke="{gold2}" stroke-width="0.9" stroke-linecap="round"/>'
    )
    return svg(w, h, "".join(parts))


def branch() -> str:
    """Full colour sprig: cane from the top right, three leaves, one large bunch, two tendrils."""
    p, uid = DAY, "b"
    w, h = 560, 520
    line = [(560 - 520 * t, 40 + 120 * math.sin(t * 2.2) + 30 * t) for t in (i / 79 for i in range(80))]
    parts = [defs(p, uid), cane(line, 16, 7, uid, p)]
    parts.append(leaf(420, 120, 105, -25, p, uid))
    parts.append(leaf(150, 170, 92, 20, p, uid))
    parts.append(
        f'<path d="M300 168Q312 200 300 232" stroke="{p["cane"][0]}" stroke-width="5" fill="none" stroke-linecap="round"/>'
    )
    parts.append(cluster(300, 222, 200, 260, 15, 11, p, uid))
    parts.append(leaf(470, 330, 70, 150, p, uid))
    parts.append(tendril(58, 168, -150, 26, 2.0, 16, -1, p["tendril"], 2.2))
    parts.append(tendril(500, 70, -80, 24, 1.8, 15, 1, p["tendril"], 2.2))
    return svg(w, h, "".join(parts))


def watermark() -> str:
    """Line drawing for faint use: leaf outline with veins, engraved bunch, tendril."""
    color = "#020D80"
    w, h = 420, 440
    parts = [f'<g fill="none" stroke="{color}" stroke-width="1.3" stroke-linecap="round">']
    parts.append(leaf(140, 150, 95, -15, color, "w", line=True))
    parts.append('<path d="M140 150Q200 150 250 176"/>')
    parts.append('<path d="M250 176Q262 196 256 214"/>')
    parts.append(cluster(256, 206, 150, 220, 13, 5, color, "w", line=True))
    parts.append(tendril(250, 176, -40, 30, 2.0, 16, 1, color, 1.3))
    parts.append("</g>")
    return svg(w, h, "".join(parts))


def tree_of_life() -> str:
    """The tree of life drawn as a vine, in line: a trunk that rises and sways, branches in pairs
    that end in a leaf, a bunch or a curled tendril, a young shoot at the top."""
    color = "#020D80"
    w, h = 260, 340
    cx = w / 2

    def trunk(t):
        return (cx + 9 * math.sin(t * 7.5), 326 - 300 * t)  # t: 0 root, 1 top

    pts = [trunk(i / 60) for i in range(61)]
    parts = [
        f'<g fill="none" stroke="{color}" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round">'
    ]
    # the trunk as a double line, wider at the root
    left = [(x - 5 * (1 - i / 60) - 1, y) for i, (x, y) in enumerate(pts)]
    right = [(x + 5 * (1 - i / 60) + 1, y) for i, (x, y) in enumerate(pts)]
    parts.append(f'<path d="{path_of(left, close=False)}"/><path d="{path_of(right, close=False)}"/>')
    parts.append(
        f'<path d="M{cx - 30} 330Q{cx} 318 {cx + 30} 330M{cx - 18} 336Q{cx} 328 {cx + 18} 336"/>'
    )  # roots
    tiers = [  # (height along the trunk, reach, what hangs at the tip)
        (0.2, 92, "bunch"),
        (0.38, 82, "leaf"),
        (0.55, 70, "bunch"),
        (0.7, 58, "leaf"),
        (0.83, 42, "tendril"),
    ]
    for i, (t, reach, tip) in enumerate(tiers):
        x0, y0 = trunk(t)
        for side in (-1, 1):
            x1, y1 = x0 + side * reach, y0 - reach * 0.42
            c1x, c1y = x0 + side * reach * 0.45, y0 + 6
            parts.append(f'<path d="M{x0:.1f} {y0:.1f}Q{c1x:.1f} {c1y:.1f} {x1:.1f} {y1:.1f}"/>')
            if tip == "leaf":
                parts.append(leaf(x1, y1, 26 - i * 1.5, side * 60, color, "t", line=True))
            elif tip == "bunch":
                parts.append(
                    f'<path d="M{x1:.1f} {y1:.1f}Q{x1 + side * 4:.1f} {y1 + 5:.1f} {x1:.1f} {y1 + 9:.1f}"/>'
                )
                parts.append(
                    cluster(x1, y1 + 7, 34 - i * 3, 52 - i * 6, 5.2, 40 + i * 2 + side, color, "t", line=True)
                )
                parts.append(leaf(x1 - side * 26, y1 - 2, 17, side * 40 - 10 * side, color, "t", line=True))
            else:
                parts.append(tendril(x1, y1, -90 - side * 30, 6, 1.8, 8, side, color, 1.3))
            mx, my = x0 + side * reach * 0.5, y0 - reach * 0.05  # a curl off each branch
            parts.append(tendril(mx, my, 90 + side * 20, 4, 1.4, 5, -side, color, 1.1))
    tx, ty = trunk(1)  # the young shoot: a small leaf and two curls
    parts.append(leaf(tx, ty, 18, 0, color, "t", line=True))
    parts.append(tendril(tx, ty + 10, -150, 6, 1.6, 6, -1, color, 1.1))
    parts.append(tendril(tx, ty + 10, -30, 6, 1.6, 6, 1, color, 1.1))
    parts.append("</g>")
    return svg(w, h, "".join(parts))


def accent_leaf() -> str:
    p, uid = DAY, "a"
    return svg(
        140,
        166,
        defs(p, uid)
        + leaf(70, 128, 62, 0, p, uid)
        + f'<path d="M70 128L75 152" stroke="{p["cane"][0]}" stroke-width="3" stroke-linecap="round"/>',
    )


def accent_bunch() -> str:
    p, uid = DAY, "c"
    return svg(
        120,
        170,
        defs(p, uid)
        + f'<path d="M60 4Q66 14 60 22" stroke="{p["cane"][0]}" stroke-width="3" fill="none"/>'
        + cluster(60, 18, 84, 120, 8, 2, p, uid),
    )


STITCH = {"R": "#B42D16", "K": "#1C1B1A", "Y": "#B8801F"}


def cross_stitch(rows: list[str], cell: int, stroke: float) -> str:
    """Counted cross-stitch: one small X per filled cell, as on linen."""
    marks = []
    for y, row in enumerate(rows):
        for x, ch in enumerate(row):
            if ch != ".":
                x0, y0, x1, y1 = x * cell + 2, y * cell + 2, (x + 1) * cell - 2, (y + 1) * cell - 2
                marks.append(f'<path d="M{x0} {y0}L{x1} {y1}M{x1} {y0}L{x0} {y1}" stroke="{STITCH[ch]}"/>')
    body = f'<g fill="none" stroke-width="{stroke}" stroke-linecap="round">{"".join(marks)}</g>'
    return svg(len(rows[0]) * cell, len(rows) * cell, body)


def border_tile() -> list[str]:
    """One repeat of the footer border (chenar): a red rhomb with a black heart, a small black cross."""
    rows = []
    for y in range(-3, 4):
        row = ""
        for x in range(12):
            d = abs(x - 6) + abs(y)
            if d == 3:
                row += "R"
            elif d == 0 or (x == 0 and abs(y) <= 1) or (y == 0 and x in (11, 1)):
                row += "K"
            else:
                row += "."
        rows.append(row)
    return rows


STITCHED_WHEAT = [
    "....Y....",
    "...YKY...",
    "..Y.K.Y..",
    "...YKY...",
    "..Y.K.Y..",
    "...YKY...",
    "..Y.K.Y..",
    "...YKY...",
    "..Y.K.Y..",
    "...YKY...",
    "....K....",
    "....K....",
    "...K.K...",
    "..K...K..",
    "....K....",
    "....K....",
]


def cord_tile() -> str:
    """Martisor cord: red and white threads twisted together, one repeat."""
    return svg(
        16,
        8,
        '<rect width="16" height="8" fill="#FFFFFF"/>'
        '<path d="M-4 8L4 0M4 8L12 0M12 8L20 0" stroke="#B42D16" stroke-width="3.4"/>',
    )


# Carpet ornaments (scoarta): soft rhombs, a medallion with ram's horns, beadwork for the footer.


def _rhomb(cx: float, cy: float, rx: float, ry: float) -> str:
    return f"M{cx:.2f} {cy - ry:.2f}L{cx + rx:.2f} {cy:.2f}L{cx:.2f} {cy + ry:.2f}L{cx - rx:.2f} {cy:.2f}Z"


def soft_rhomb(cx: float, cy: float, r: float, fill: str, round_: float) -> str:
    """A rhomb with rounded corners: the same shape filled and stroked with round joins."""
    inner = max(r - round_ / 2, 0.1)
    return (
        f'<path d="{_rhomb(cx, cy, inner, inner)}" fill="{fill}" stroke="{fill}" '
        f'stroke-width="{round_:.2f}" stroke-linejoin="round"/>'
    )


GRADIENTS = (
    '<linearGradient id="red" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#D2482C"/><stop offset="1" stop-color="#9A2612"/></linearGradient>'
    '<linearGradient id="blk" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#3A3633"/><stop offset="1" stop-color="#16140F"/></linearGradient>'
    '<linearGradient id="gld" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#F0C766"/><stop offset="1" stop-color="#B8801F"/></linearGradient>'
)
SHADOW = (
    '<filter id="soft" x="-10%" y="-10%" width="120%" height="120%"><feGaussianBlur in="SourceAlpha" stdDeviation="{b}"/>'
    '<feOffset dx="{o}" dy="{o2}"/><feComponentTransfer><feFuncA type="linear" slope="0.22"/></feComponentTransfer>'
    '<feMerge><feMergeNode/><feMergeNode in="SourceGraphic"/></feMerge></filter>'
)


GRADIENTS = (
    '<linearGradient id="red" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#D2482C"/><stop offset="1" stop-color="#9A2612"/></linearGradient>'
    '<linearGradient id="blk" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#3A3633"/><stop offset="1" stop-color="#16140F"/></linearGradient>'
    '<linearGradient id="gld" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#F0C766"/><stop offset="1" stop-color="#B8801F"/></linearGradient>'
)
SHADOW = (
    '<filter id="soft" x="-10%" y="-10%" width="120%" height="120%"><feGaussianBlur in="SourceAlpha" stdDeviation="{b}"/>'
    '<feOffset dx="{o}" dy="{o2}"/><feComponentTransfer><feFuncA type="linear" slope="0.22"/></feComponentTransfer>'
    '<feMerge><feMergeNode/><feMergeNode in="SourceGraphic"/></feMerge></filter>'
)


def _horn_shape(tx: float, ty: float, dx: int, dy: int, side: int, size: float, w0: float) -> str:
    """A ram's horn as a filled, tapering ribbon: a short neck out of the rhomb's tip, then a spiral that
    curls away to one side and narrows to a rounded end with a gold bead in its eye."""
    import math

    px, py = -dy * side, dx * side
    neck = size * 0.35
    nx, ny = tx + dx * neck, ty + dy * neck
    r0 = size * 0.42
    cx, cy = nx + px * r0, ny + py * r0
    v0 = (nx - cx, ny - cy)
    theta_max = 1.75 * math.pi
    centre = [(tx + dx * neck * t, ty + dy * neck * t) for t in (0, 0.5)]
    for i in range(61):
        th = theta_max * i / 60
        r = 1 - 0.62 * i / 60
        a = side * th
        vx = (v0[0] * math.cos(a) - v0[1] * math.sin(a)) * r
        vy = (v0[0] * math.sin(a) + v0[1] * math.cos(a)) * r
        centre.append((cx + vx, cy + vy))
    n = len(centre)
    left, right = [], []
    for i, (x, y) in enumerate(centre):
        a, b = centre[max(i - 1, 0)], centre[min(i + 1, n - 1)]
        tx_, ty_ = b[0] - a[0], b[1] - a[1]
        ln = math.hypot(tx_, ty_) or 1
        nx_, ny_ = -ty_ / ln, tx_ / ln
        w = w0 * (1 - 0.55 * i / (n - 1)) / 2
        left.append((x + nx_ * w, y + ny_ * w))
        right.append((x - nx_ * w, y - ny_ * w))
    ex, ey = centre[-1]
    we = w0 * 0.45 / 2
    pts = left + right[::-1]
    d = "M" + "L".join(f"{x:.1f} {y:.1f}" for x, y in pts) + "Z"
    return (
        f'<path d="{d}" fill="url(#red)" stroke="url(#red)" stroke-width="{w0 * 0.25:.1f}" stroke-linejoin="round"/>'
        f'<circle cx="{ex:.1f}" cy="{ey:.1f}" r="{we * 1.1:.1f}" fill="url(#red)"/>'
        f'<circle cx="{cx + (ex - cx) * 0.0:.1f}" cy="{cy + (ey - cy) * 0.0:.1f}" r="{w0 * 0.42:.1f}" fill="url(#gld)"/>'
    )


def carpet_medallion(size: int = 320) -> str:
    """Folk rhomb as on a Moldovan scoarta: nested soft rhombs in red, black and gold, four pairs of
    ram's horns curling from the tips, small gold rhombs between them, running stitches along the edges."""
    c = size / 2
    R = size * 0.3
    rnd = size * 0.03
    body = ['<g filter="url(#soft)">']
    for dx, dy in ((0, -1), (0, 1), (-1, 0), (1, 0)):
        for side in (-1, 1):
            body.append(
                _horn_shape(c + dx * R * 0.96, c + dy * R * 0.96, dx, dy, side, size * 0.16, size * 0.034)
            )
    for dx, dy in ((1, 1), (1, -1), (-1, 1), (-1, -1)):
        body.append(soft_rhomb(c + dx * R * 0.8, c + dy * R * 0.8, size * 0.04, "url(#gld)", rnd * 0.8))
    layers = (
        (1.0, "url(#red)"),
        (0.78, "#FBF7F0"),
        (0.66, "url(#blk)"),
        (0.5, "#FBF7F0"),
        (0.4, "url(#red)"),
        (0.24, "url(#gld)"),
        (0.11, "url(#blk)"),
    )
    for k, fill in layers:
        body.append(soft_rhomb(c, c, R * k, fill, rnd * k + rnd * 0.4))
    for k, color in ((0.89, "#F6C9BC"), (0.58, "#8C857C"), (0.32, "#F6C9BC")):
        r = R * k
        body.append(
            f'<path d="{_rhomb(c, c, r, r)}" fill="none" stroke="{color}" stroke-width="{size * 0.007:.1f}" '
            f'stroke-dasharray="{size * 0.016:.1f} {size * 0.013:.1f}" stroke-linecap="round" stroke-linejoin="round"/>'
        )
    body.append("</g>")
    return svg(size, size, "<defs>" + GRADIENTS + SHADOW.format(b=2, o=1.2, o2=2) + "</defs>" + "".join(body))


def bead_border_tile() -> str:
    """One repeat of the footer border as beadwork: a rhomb outlined in red beads around gold beads and a
    black heart, then a gold bead between small black and red ones, on a faint dotted thread."""
    w, h, cy = 84, 44, 22
    defs = (
        "<defs>"
        '<radialGradient id="bR" cx="0.35" cy="0.3" r="0.8"><stop offset="0" stop-color="#E77A5E"/><stop offset="1" stop-color="#A3290F"/></radialGradient>'
        '<radialGradient id="bK" cx="0.35" cy="0.3" r="0.8"><stop offset="0" stop-color="#6B6560"/><stop offset="1" stop-color="#1C1B1A"/></radialGradient>'
        '<radialGradient id="bY" cx="0.35" cy="0.3" r="0.8"><stop offset="0" stop-color="#F6D98C"/><stop offset="1" stop-color="#B8801F"/></radialGradient>'
        "</defs>"
    )
    body = [
        f'<path d="M0 {cy}H{w}" stroke="#C9BBA6" stroke-width="1.2" stroke-dasharray="1.5 5" stroke-linecap="round"/>'
    ]

    def bead(x: float, y: float, r: float, c: str) -> None:
        body.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{r:.2f}" fill="url(#b{c})"/>')

    x, r_, k = 21, 15, 5
    corners = [(0, -r_), (r_, 0), (0, r_), (-r_, 0)]
    for side in range(4):
        (ax, ay), (bx, by) = corners[side], corners[(side + 1) % 4]
        for j in range(k):
            t = j / k
            bead(x + ax + (bx - ax) * t, cy + ay + (by - ay) * t, 2.1, "R")
    for dx, dy in ((0, -6), (6, 0), (0, 6), (-6, 0)):
        bead(x + dx, cy + dy, 1.7, "Y")
    bead(x, cy, 2.6, "K")
    mx = x + w / 2
    bead(mx, cy, 2.4, "Y")
    for d in (-7, 7):
        bead(mx + d, cy, 1.5, "K")
    for d in (-5, 5):
        bead(mx, cy + d, 1.4, "R")
    return svg(w, h, defs + "".join(body))


FILES = {
    "vita-meniu.svg": garland(),
    "vita-filigran.svg": watermark(),
    "pomul-vietii-filigran.svg": tree_of_life(),
    "mark-spic.svg": wheat_mark(),
    "snur-martisor.svg": cord_tile(),
    "chenar.svg": cross_stitch(border_tile(), 6, 1.7),
    "spic-cusut.svg": cross_stitch(STITCHED_WHEAT, 10, 2.6),
    "romb-covor.svg": carpet_medallion(),
    "chenar-margele.svg": bead_border_tile(),
}

if __name__ == "__main__":
    for name, text in FILES.items():
        (OUT / name).write_text(text, encoding="utf-8")
        print(name, len(text))
