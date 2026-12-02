"""Render a dimensioned workshop walkthrough from the project's FreeCAD geometry."""

import argparse
from functools import cache
from collections import Counter
import json
import math
from pathlib import Path
import subprocess
import tempfile

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
WIDTH, HEIGHT = 1280, 720
BG = "#101c27"
CARD = "#1a2b39"
INK = "#f5f3ed"
SOFT = "#adc0cd"
CYAN = "#7de2e9"
GOLD = "#ffd483"
WOOD = (210, 164, 112)
SHELF = (231, 191, 141)
BATTEN = (110, 169, 175)
BED = (76, 98, 109)
METAL = (121, 161, 182)
DARK = (58, 75, 88)
TOOL = (52, 169, 172)
ORANGE = (245, 154, 66)
CREAM = (240, 208, 167)
FPS = 24

CHAPTERS = (
    ("Overview", 4),
    ("Track saw", 12),
    ("Square crosscuts", 17),
    ("Router · Upright", 15),
    ("Router · Panels", 7),
    ("Tall unit · Top joint", 14),
    ("Router · Shelf ends", 10),
    ("Assembly · Wall unit", 13),
    ("Assembly · Floor unit", 12),
    ("Finished units", 7),
)


def n(value):
    return f"{value:.3f}".rstrip("0").rstrip(".")


def dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def add(a, b):
    return tuple(x + y for x, y in zip(a, b))


def ease(value):
    value = min(1, max(0, value))
    return value * value * (3 - 2 * value)


@cache
def font(size, bold):
    family = "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf"
    return ImageFont.truetype(family, size)


def box(x, y, z):
    return (
        ((0, 0, -1), ((0, 0, 0), (0, y, 0), (x, y, 0), (x, 0, 0))),
        ((0, 0, 1), ((0, 0, z), (x, 0, z), (x, y, z), (0, y, z))),
        ((-1, 0, 0), ((0, 0, 0), (0, 0, z), (0, y, z), (0, y, 0))),
        ((1, 0, 0), ((x, 0, 0), (x, y, 0), (x, y, z), (x, 0, z))),
        ((0, -1, 0), ((0, 0, 0), (x, 0, 0), (x, 0, z), (0, 0, z))),
        ((0, 1, 0), ((0, y, 0), (0, y, z), (x, y, z), (x, y, 0))),
    )


def cylinder(radius, height, axis=2, sides=24):
    def orient(p):
        return p if axis == 2 else (p[0], p[2], p[1])

    rings = [
        [
            orient(
                (
                    radius * math.cos(2 * math.pi * i / sides),
                    radius * math.sin(2 * math.pi * i / sides),
                    z,
                )
            )
            for i in range(sides)
        ]
        for z in (0, height)
    ]
    faces = [(orient((0, 0, -1)), rings[0]), (orient((0, 0, 1)), rings[1])]
    for i in range(sides):
        theta = 2 * math.pi * (i + 0.5) / sides
        j = (i + 1) % sides
        faces.append(
            (
                orient((math.cos(theta), math.sin(theta), 0)),
                [rings[0][i], rings[0][j], rings[1][j], rings[1][i]],
            )
        )
    return faces


class Scene:
    def __init__(self, target, angle, elevation, scale):
        a, e = math.radians(angle), math.radians(elevation)
        self.target = target
        self.normal = (
            math.cos(a) * math.cos(e),
            math.sin(a) * math.cos(e),
            math.sin(e),
        )
        self.right = (-math.sin(a), math.cos(a), 0)
        self.up = (-math.cos(a) * math.sin(e), -math.sin(a) * math.sin(e), math.cos(e))
        self.scale = scale
        self.image = Image.new("RGB", (WIDTH, HEIGHT), BG)
        self.draw = ImageDraw.Draw(self.image)
        self.faces = []
        self.notes = []

    def project(self, point):
        local = tuple(a - b for a, b in zip(point, self.target))
        return (
            640 + dot(local, self.right) * self.scale,
            352 - dot(local, self.up) * self.scale,
        )

    def mesh(
        self,
        mesh,
        offset=(0, 0, 0),
        color=WOOD,
        axis_order=(0, 1, 2),
        outline=True,
        layer=0,
    ):
        for normal, coords in mesh:
            normal = tuple(normal[i] for i in axis_order)
            if dot(normal, self.normal) <= 1e-8:
                continue
            vertices = [add(tuple(v[i] for i in axis_order), offset) for v in coords]
            distance = sum(dot(v, self.normal) for v in vertices) / len(vertices)
            light = (
                0.78
                + 0.22 * max(0, dot(normal, (-0.40, -0.22, 0.89)))
                + 0.06 * normal[2]
            )
            fill = tuple(min(255, int(c * light)) for c in color)
            edge = tuple(int(c * 0.62) for c in fill) if outline else fill
            self.faces.append(
                (
                    layer,
                    distance,
                    [self.project(v) for v in vertices],
                    fill,
                    edge,
                )
            )

    def block(self, size, offset, color=WOOD, *, layer=0):
        if min(size) > 0.001:
            self.mesh(box(*size), offset, color, layer=layer)

    def disk(self, radius, length, offset, color, axis=2, *, layer=0):
        self.mesh(
            cylinder(radius, length, axis), offset, color, outline=False, layer=layer
        )

    def label(self, x, y, text, size=18, color=INK, bold=False, anchor="la"):
        self.draw.text((x, y), text, font=font(size, bold), fill=color, anchor=anchor)

    def dim(self, first, second, text, displacement, color=CYAN):
        self.notes.append(("dim", first, second, text, displacement, color))

    def tag(self, at, text, displacement, color=CYAN):
        self.notes.append(("tag", at, None, text, displacement, color))

    def finish(self, index, t, title, subtitle, instruction, footer):
        for _, _, polygon, fill, edge in sorted(self.faces, key=lambda f: f[:2]):
            self.draw.polygon(polygon, fill=fill)
            self.draw.line([*polygon, polygon[0]], fill=edge, width=1)
        for kind, a, b, text, (dx, dy), color in self.notes:
            x, y = self.project(a)
            if kind == "dim":
                x2, y2 = self.project(b)
                x3, y3, x4, y4 = x + dx, y + dy, x2 + dx, y2 + dy
                self.draw.line(
                    ((x, y), (x3, y3), (x4, y4), (x2, y2)), fill=color, width=2
                )
                for px, py in ((x3, y3), (x4, y4)):
                    self.draw.line(
                        ((px - 4, py + 4), (px + 4, py - 4)), fill=color, width=2
                    )
                lx, ly = (x3 + x4) / 2, (y3 + y4) / 2
            else:
                lx, ly = x + dx, y + dy
                self.draw.line(((x, y), (lx, ly)), fill=color, width=2)
                self.draw.ellipse((x - 3, y - 3, x + 3, y + 3), fill=color)
            text_width = font(17, True).getlength(text)
            self.draw.rounded_rectangle(
                (lx - text_width / 2 - 8, ly - 13, lx + text_width / 2 + 8, ly + 13),
                radius=5,
                fill=BG,
            )
            self.label(lx, ly, text, 17, color, True, "mm")
        self.draw.rectangle((0, 0, WIDTH, 111), fill=BG)
        self.label(
            43, 24, f"{index + 1:02d}  /  {CHAPTERS[index][0].upper()}", 15, CYAN, True
        )
        self.label(43, 49, title, 32, INK, True)
        self.label(
            1237, 28, "PANTRY SHELVES   /   WORKSHOP WALKTHROUGH", 14, SOFT, True, "ra"
        )
        self.label(1237, 75, subtitle, 16, SOFT, False, "ra")
        self.draw.line(((43, 109), (1237, 109)), fill="#365363", width=1)
        self.draw.rectangle((0, 589, WIDTH, HEIGHT), fill=BG)
        self.draw.rounded_rectangle((43, 598, 1237, 675), radius=10, fill=CARD)
        self.label(62, 610, instruction, 20, INK, True)
        self.label(62, 641, footer, 16, SOFT)
        start = sum(duration for _, duration in CHAPTERS[:index])
        runtime = sum(duration for _, duration in CHAPTERS)
        self.draw.line(((43, 697), (1237, 697)), fill="#365363", width=3)
        self.draw.line(
            ((43, 697), (43 + 1194 * (start + t) / runtime, 697)), fill=CYAN, width=3
        )
        return self.image


def support(scene, length, width):
    scene.block((length + 80, width + 70, 15), (-40, -35, -15), BED, layer=-1)


def track_saw(scene, length, thickness, edge, progress, onto_positive=False):
    # Schematic tool on a guide rail. The coloured trace represents the kerf.
    rail_y = edge + 5 if onto_positive else edge - 46
    scene.block((length + 76, 42, 3), (-38, rail_y, thickness), METAL)
    scene.block((length + 76, 5, 2), (-38, rail_y + 8, thickness + 3), DARK)
    x = -28 + (length + 56) * progress
    scene.block((105, 54, 6), (x - 49, rail_y - 5, thickness + 4), DARK)
    scene.disk(32, 18, (x, rail_y + 4, thickness + 35), TOOL, axis=1)
    scene.block((56, 37, 33), (x - 24, rail_y + 9, thickness + 12), TOOL)
    scene.block((46, 12, 13), (x - 23, rail_y + 17, thickness + 53), DARK)


def render_rip(data, t):
    b = data["board"]
    length, width, thick, kerf = (
        b[k] for k in ("length", "width", "thickness", "kerf")
    )
    first, second = b["lanes"][:2]
    scene = Scene(
        (length / 2, width / 2, 23), -82, 59, min(850 / length, 352 / (width + 30))
    )
    support(scene, length, width)
    stage = min(2, int(t / 3.2))
    done = t >= 9.6
    edges = [
        (0, first["y"]),
        (first["y"] + first["width"], kerf),
        (second["y"] + second["width"], kerf),
    ]
    if not done:
        scene.block((length, width, thick), (0, 0, 0), WOOD)
        progress = ease((t - stage * 3.2) / 2.8)
        edge, span = edges[stage]
        track_saw(scene, length, thick, edge + span / 2, progress, stage == 0)
        for i, (y, w) in enumerate(edges):
            if i <= stage:
                scene.block(
                    (length * (progress if i == stage else 1), w, 0.6),
                    (0, y, thick + 0.3),
                    ORANGE,
                )
    else:
        separation = ease((t - 9.6) / 1.3)
        for i, lane in enumerate((first, second)):
            y = lane["y"] + (-17 if i == 0 else 10) * separation
            scene.block((length, lane["width"], thick), (0, y, 0), SHELF)
            scene.dim(
                (length * 0.51, y, thick),
                (length * 0.51, y + lane["width"], thick),
                f"{n(lane['width'])} mm",
                (70, 4 if i else 1),
            )
        edge = edges[-1][0] + kerf
        scene.block((length, width - edge, thick), (0, edge + 32 * separation, 0), WOOD)
        scene.tag((length * 0.82, edge + 40, thick), "spare edge", (86, -31), GOLD)
    scene.dim((0, 0, thick), (length, 0, thick), f"{n(length)} mm", (0, 42))
    if not done:
        scene.dim((0, 0, 0), (0, width, 0), f"{n(width)} mm", (-46, 0))
        if stage:
            start = first["y"] if stage == 1 else second["y"]
            scene.dim(
                (length * 0.57, start, thick),
                (length * 0.57, edges[stage][0], thick),
                f"{n(edges[stage][0] - start)} mm rip",
                (128, 0),
            )
    keys = [
        f"Clean the reference edge · retain from Y = {n(first['y'])} mm",
        f"Rip strip 01 · retain Y {n(first['y'])}–{n(edges[1][0])} mm",
        f"Rip strip 02 · retain Y {n(second['y'])}–{n(edges[2][0])} mm",
    ]
    return scene.finish(
        1,
        t,
        "Break down the full board",
        f"{b['id']}   /   {n(thick)} mm thick",
        f"Two {n(first['width'])} mm strips · {n(kerf)} mm planned kerf"
        if done
        else keys[stage],
        "Support the board and offcuts on a sacrificial bed. Secure the rail and check actual kerf.",
    )


def miter_saw(scene, cut, width, thickness, lowered, slide=0.5):
    scene.block((300, width + 135, 16), (cut - 150, -52, -16), DARK, layer=-1)
    scene.block((300, 10, 45), (cut - 150, width, 0), METAL)
    scene.block((45, 55, 110), (cut + 33, width + 19, 0), DARK)
    z = thickness + 98 - (36 + thickness) * lowered
    head = width * slide
    scene.block((39, width + 56, 28), (cut - 19, 18, z + 29), METAL)
    # Blade and guard face the cut plane, with the exposed line marked on the workpiece.
    for height, radius, color in ((z + 16, 66, DARK), (z + 30, 62, TOOL)):
        scene.mesh(
            cylinder(radius, 14, axis=1),
            (cut - 7, head, height),
            color,
            axis_order=(1, 0, 2),
            outline=False,
        )
    scene.block((42, 52, 28), (cut + 9, head - 12, z + 25), TOOL)
    scene.block((16, 38, 12), (cut + 20, head - 36, z + 76), DARK)


def batten_crosscut(data, t):
    battens = [
        piece
        for u in data["units"]
        for piece in u["pieces"]
        if "batten" in piece["role"]
    ]
    longest = max(battens, key=lambda p: p["size"][0])
    length, width, thick = longest["size"]
    kerf = data["board"]["kerf"]
    scene = Scene(
        ((length + 150) / 2, width / 2, 42), -79, 44, min(925 / (length + 150), 1.4)
    )
    progress = t - 12
    lower = ease((progress - 0.5) / 1.4) * (1 - ease((progress - 3.5) / 0.7))
    miter_saw(scene, length + kerf / 2, width, thick, lower)
    if progress < 2.8:
        scene.block((length + 140, width, thick), (0, 0, 0), BATTEN)
        scene.block((kerf, width, 0.5), (length, 0, thick + 0.4), ORANGE)
    else:
        scene.mesh(longest["mesh"], color=BATTEN)
        scene.block((140 - kerf, width, thick), (length + kerf, 0, 0), BATTEN)
    for x in (45, length - 330):
        scene.block((150, width + 14, 14), (x, -7, -14), BED, layer=-1)
    scene.block((32, 22, 6), (length - 99, width - 25, thick), METAL)
    scene.dim((0, 0, thick), (length, 0, thick), f"{n(length)} mm", (0, 49))
    counts = Counter(p["size"][0] for p in battens)
    lengths = "  ·  ".join(
        f"{count} × {n(s)} mm" for s, count in sorted(counts.items(), reverse=True)
    )
    return scene.finish(
        2,
        t,
        "Mitre saw · Square-cut the battens",
        longest["id"],
        f"{n(width)} × {n(thick)} mm section   /   {lengths}",
        "Check the saw's capacity for the section. Support long stock and clamp it against the fence.",
    )


def render_crosscut(data, t):
    if t >= 12:
        return batten_crosscut(data, t)
    b = data["board"]
    lane = b["lanes"][0]
    first, second = lane["parts"][:2]
    length, thick, kerf = (b[k] for k in ("length", "thickness", "kerf"))
    width = lane["width"]
    end1, end2 = first["x"] + first["length"], second["x"] + second["length"]
    scene = Scene((length / 2, width / 2, 35), -74, 42, min(1000 / length, 2.2))
    if t < 6.5:
        drop = ease((t - 0.9) / 1.05) * (1 - ease((t - 5.0) / 0.8))
        slide = 0.04 + 0.9 * ease((t - 2.0) / 2.15)
        miter_saw(scene, end1 + kerf / 2, width, thick, drop, slide)
        left = first["x"]
        if t < 4.2:
            scene.block((length - left, width, thick), (left, 0, 0), SHELF)
            scene.block((kerf, width, 0.5), (end1, 0, thick + 0.5), ORANGE)
        else:
            scene.block((first["length"], width, thick), (left, 0, 0), SHELF)
            scene.block(
                (length - second["x"], width, thick), (second["x"], 0, 0), SHELF
            )
        for x in (30, length - 118):
            scene.block((112, width + 15, 12), (x, -7, -12), BED, layer=-1)
        # Diagrammatic clamp shoe on the retained stock, outside the cut zone.
        scene.block((16, 20, 35), (end1 - 115, width - 23, thick), METAL)
        scene.block((35, 25, 6), (end1 - 122, width - 28, thick), DARK)
        scene.dim(
            (first["x"], 0, thick),
            (end1, 0, thick),
            f"{n(first['length'])} mm",
            (0, 43),
        )
        scene.tag((end1 + kerf / 2, 0, thick), f"{n(kerf)} mm kerf", (101, 45), GOLD)
        title = "Mitre saw · Crosscut the ripped strip"
        instruction = (
            f"Strip 01, first blank · X {n(first['x'])}–{n(end1)} mm · {first['id']}"
        )
        footer = f"Use the mitre saw only if it can crosscut {n(width)} mm at 90° with secure clamping and support."
    else:
        support(scene, length, width)
        scene.block((first["length"], width, thick), (first["x"], 0, 0), SHELF)
        progress = ease((t - 7.9) / 2.1)
        if t < 10.3:
            scene.block(
                (length - second["x"], width, thick), (second["x"], 0, 0), SHELF
            )
            scene.block((kerf, width * progress, 0.5), (end2, 0, thick + 0.5), ORANGE)
            # The crosscut guide is perpendicular to the grain, drawn schematically.
            scene.block((43, width + 74, 3), (end2 - 47, -37, thick), METAL)
            y = -22 + (width + 44) * progress
            scene.block((57, 88, 6), (end2 - 55, y - 40, thick + 3), DARK)
            scene.mesh(
                cylinder(26, 15, axis=1),
                (end2 - 17, y, thick + 31),
                TOOL,
                axis_order=(1, 0, 2),
                outline=False,
            )
            scene.block((27, 46, 28), (end2 - 38, y - 20, thick + 12), TOOL)
        else:
            scene.block((second["length"], width, thick), (second["x"], 0, 0), SHELF)
        scene.dim(
            (second["x"], 0, thick),
            (end2, 0, thick),
            f"{n(second['length'])} mm",
            (0, 43),
        )
        scene.tag(
            (end2 + kerf / 2, 4, thick), f"Finish at X {n(end2)}", (32, -83), GOLD
        )
        title = "Track saw · Alternate crosscut for the second blank"
        instruction = f"Clean X 0–{n(first['x'])} on a supported setup, then finish {second['id']} at X {n(end2)}."
        footer = "Use the track saw for cuts that exceed the mitre saw's capacity or cannot be clamped safely."
    return scene.finish(
        2, t, title, f"{b['id']}   /   {n(width)} mm strip", instruction, footer
    )


def router(scene, x, y, z):
    scene.disk(34, 4, (x, y, z), METAL, layer=2)
    for dx in (-20, 20):
        scene.disk(4, 27, (x + dx, y, z + 4), METAL, layer=2)
        scene.disk(10, 9, (x + dx * 1.9, y, z + 20), DARK, layer=2)
    scene.disk(19, 34, (x, y, z + 13), TOOL, layer=2)
    scene.disk(16, 5, (x, y, z + 47), DARK, layer=2)


def render_dado(data, t):
    upright = data["upright"]
    cut = upright["dado"]
    depth, run, width = cut["size"]
    x = cut["origin"][2]
    y_front = upright["size"][1]
    z = upright["size"][0]
    datum = t < 3.5
    if datum:
        scene = Scene(
            (upright["size"][2] / 2, y_front / 2, 16), -76, 60, 970 / upright["size"][2]
        )
        scene.mesh(upright["mesh"], color=WOOD, axis_order=(2, 1, 0))
        scene.dim((0, 0, z), (x, 0, z), f"{n(x)} mm from datum Z = 0", (0, 66))
        scene.tag(
            (x + width / 2, run / 2, z - depth),
            f"{upright['id']} · example housing",
            (96, -54),
        )
        return scene.finish(
            3,
            t,
            "Lay out the dado from the end datum",
            f"{upright['id']}   /   X+ face",
            f"Start the sample housing at {n(x)} mm along the blank.",
            "Use the machining drawing for every groove on each marked face.",
        )
    scene = Scene((x + width / 2, y_front / 2, z + 12), -63, 58, 2.55)
    if t < 11.7:
        stage = int(t >= 7.5)
        fraction = ease((t - (7.5 if stage else 3.5)) / 3.3)
        snapshot = 13 * stage + round(fraction * 12)
        scene.mesh(upright["passes"][snapshot], color=WOOD, axis_order=(2, 1, 0))
        scene.block((13, run + 28, 4), (x - 52, -26, z + 0.2), METAL, layer=1)
        scene.block((19, 14, 8), (x - 54, run - 14, z + 4), ORANGE, layer=1)
        router(scene, x + width / 2, 3 + (run - 10) * fraction, z + 2)
        info = "Guide the router from the rear and stop before the front edge."
        detail = "Secure the work and guide. Test the fit in scrap and use shallow passes as your router requires."
    else:
        scene.mesh(upright["mesh"], color=WOOD, axis_order=(2, 1, 0))
        info = "Square the stopped corners by hand and dry-fit the shelf tongue."
        detail = "The tool path illustrates the layout. Cutter choice, guide offsets and pass depth depend on the setup."
        scene.tag(
            (x + width / 2, run * 0.6, z - depth),
            f"{n(depth)} mm deep",
            (-143, -5),
            GOLD,
        )
    scene.dim(
        (x, run * 0.34, z), (x + width, run * 0.34, z), f"{n(width)} mm wide", (120, 50)
    )
    scene.dim(
        (x + width, run, z),
        (x + width, y_front, z),
        f"{n(y_front - run)} mm front stop",
        (126, -34),
    )
    return scene.finish(
        3,
        t,
        "Route the rear-open stopped housing",
        f"{upright['id']}   /   {cut['mate']}",
        info,
        detail,
    )


def upturned_panel(scene, cap):
    z = cap["size"][2]
    for normal, points in cap["mesh"]:
        scene.mesh(
            [
                (
                    (normal[0], -normal[1], -normal[2]),
                    [(a, -b, z - c) for a, b, c in points],
                )
            ],
            color=CREAM,
        )


def render_cap(data, t):
    cap = data["cap"]
    x, y, _ = cap["size"]
    scene = Scene((x / 2, -y / 2, 0), -78 + 8 * ease(t / 7), 55, 990 / x)
    upturned_panel(scene, cap)
    z = cap["size"][2]
    for i, cut in enumerate(cap["cuts"]):
        u = cut["origin"][0]
        w = cut["size"][0]
        scene.tag(
            (u + w / 2, -40, z - cut["size"][2]), f"X {n(u)}", (20, -54 - 15 * (i % 2))
        )
    cut = cap["cuts"][0]
    width, run, depth = cut["size"]
    return scene.finish(
        4,
        t,
        "Route the top and bottom panel housings",
        f"{cap['id']}   /   mating face up",
        f"{n(width)} mm wide · {n(depth)} mm deep · {n(y - run)} mm short of the front",
        "Use each panel's own X offsets. The outside housings open at the panel ends.",
    )


def render_top_joint(data, t):
    joint = data["top_joint"]
    unit = next(
        u
        for u in data["units"]
        if any(p["id"] == joint["panel_id"] for p in u["pieces"])
    )
    by_id = {p["id"]: p for p in unit["pieces"]}
    cap, leg = by_id[joint["panel_id"]], by_id[joint["leg_id"]]
    housing = next(c for c in cap["cuts"] if c["mate"] == leg["id"])
    notch = next(c for c in leg["cuts"] if c["mate"] == cap["id"])
    x, y, thickness = cap["size"]
    width, run, depth = housing["size"]
    if t < 4.7:
        scene = Scene((x / 2, -y / 2, 0), -84, 61, min(880 / x, 1.55))
        upturned_panel(scene, cap)
        for c in cap["cuts"]:
            u, v, _ = c["origin"]
            w, length, cut_depth = c["size"]
            scene.block(
                (w, length, 0.6), (u, -v - length, thickness - cut_depth), TOOL, layer=1
            )
        scene.tag(
            (width / 2, -run * 0.42, thickness - depth),
            "Open to rear and outside end",
            (100, -91),
        )
        scene.tag(
            (x - width / 2, -run * 0.42, thickness - depth),
            "Matching recess",
            (12, -80),
        )
        scene.dim(
            (x - width / 2, -run, thickness),
            (x - width / 2, -y, thickness),
            f"{n(y - run)} mm full-thickness front",
            (-112, 51),
        )
        return scene.finish(
            5,
            t,
            "Machine the underside of the tall top panel",
            cap["id"],
            f"Each outside recess is {n(width)} mm wide and {n(depth)} mm deep.",
            f"Start at the rear and run {n(run)} mm toward the front. Keep the front strip full thickness.",
        )

    x_end = cap["origin"][0] + x
    z_seat = cap["origin"][2]
    offset = 40 * (1 - ease((t - 8.7) / 2.7))
    oblique = 1 - ease((t - 9) / 2.4)
    scene = Scene(
        (x_end - 28, y / 2, z_seat + 10),
        19 * oblique,
        17 * oblique,
        min(3.25, 498 / y),
    )
    scene.mesh(joint["leg_tip"], leg["origin"], WOOD)
    scene.mesh(joint["panel_end"], add(cap["origin"], (0, 0, offset)), CREAM)
    if t < 8.7:
        scene.tag(
            (x_end, run * 0.53, z_seat + depth + offset),
            f"{cap['id']} underside recess",
            (-50, -70),
        )
        scene.tag(
            (x_end, run * 0.40, z_seat + depth),
            "Rear tongue stays at full height",
            (-98, 62),
        )
        scene.dim(
            (x_end, notch["origin"][1], z_seat),
            (x_end, y, z_seat),
            f"{n(notch['size'][1])} mm from front",
            (11, 63),
        )
        scene.dim(
            (x_end, y, z_seat),
            (x_end, y, z_seat + notch["size"][2]),
            f"{n(notch['size'][2])} mm down",
            (125, -9),
            GOLD,
        )
        info = "On each upright, remove the top front corner across the full board thickness."
        detail = "The raised rear tongue matches the cap recess. The lowered front forms the shoulder."
    else:
        scene.tag((x_end, y, z_seat), "Front edges finish flush", (115, 32))
        scene.tag(
            (x_end, run * 0.42, z_seat + depth),
            "Rear tongue seats in the recess",
            (-84, 70),
        )
        info = "Lower the top panel straight down over the two upright tongues."
        detail = "The full-thickness front strip rests on the shoulders. The opposite end fits the same way."
    return scene.finish(
        5,
        t,
        "Fit the tall top panel onto the uprights",
        f"{cap['id']}   /   {leg['id']}",
        info,
        detail,
    )


def render_notch(data, t):
    shelf = data["shelf"]
    x, y, z = shelf["size"]
    first = shelf["cuts"][0]
    length, setback, cut_thickness = first["size"]
    if t < 3:
        scene = Scene((x / 2, y / 2, 17), 72, 63, min(920 / x, 2.15))
        scene.mesh(shelf["mesh"], color=SHELF)
        for at, dx in ((0, 75), (x, -75)):
            scene.tag((at, y - setback, z), "front corner", (dx, -53))
        info = (
            "The two front corner notches are mirrored. Keep the rear tongues intact."
        )
        footer = "A supported router jig can remove the waste. Square the inside corners by hand."
    else:
        scene = Scene((25, y - 24, 13), 133, 52, 5.6)
        scene.mesh(shelf["mesh"], color=SHELF)
        shift = ease((t - 4.15) / 1.4)
        if shift < 0.99:
            scene.block(
                (length, setback, cut_thickness),
                (-17 * shift, y - setback + 28 * shift, 7 * shift),
                ORANGE,
            )
        scene.dim((0, y, z), (length, y, z), f"{n(length)} mm along length", (39, 67))
        scene.dim(
            (0, y - setback, z), (0, y, z), f"{n(setback)} mm from front", (138, -20)
        )
        scene.tag(
            (length, y - setback, z / 2),
            f"Through {n(cut_thickness)} mm",
            (123, 67),
            GOLD,
        )
        info = "Cut this corner and mirror it at the other end."
        footer = f"Break the exposed front arrises with the {n(data['chamfer'])} mm chamfer. Keep mating faces square."
    return scene.finish(
        6,
        t,
        "Machine the shelf end notches",
        f"{shelf['id']}   /   front edge",
        info,
        footer,
    )


def material(piece):
    return (
        BATTEN
        if "batten" in piece["role"]
        else SHELF
        if piece["role"] == "Shelf"
        else WOOD
    )


def render_assembly(data, i, t):
    unit = data["units"][i - 7]
    tall = unit["support"] == "floor"
    w, h, d = (unit[k] for k in ("width", "height", "depth"))
    scene = Scene(
        (w / 2, d / 2 - 30, h * 0.51), -49 - 23 * ease(t / 9), 13, min(750 / w, 385 / h)
    )
    if tall:
        scene.block((w + 260, d + 270, 10), (-130, -130, -10), BED, layer=-1)
    levels = sorted({p["origin"][2] for p in unit["pieces"] if p["role"] == "Shelf"})
    slide_span = 5.15 / max(1, len(levels) - 1)
    for p in unit["pieces"]:
        role = p["role"]
        x, y, z = p["origin"]
        if role == "Shelf":
            move = ease((t - 0.9 - levels.index(z) * slide_span) / 1.6)
            y -= (1 - move) * (d + 85)
        elif role in ("Top panel", "Bottom panel"):
            if t < 7.65:
                continue
            z += (1 - ease((t - 7.65) / 1.9)) * (110 if role == "Top panel" else -110)
        elif "batten" in role:
            if t < 9.9:
                continue
            y -= (1 - ease((t - 9.9) / 1.45)) * 135
        scene.mesh(p["mesh"], (x, y, z), material(p))
    if t >= 10.9 and tall:
        bottom_shelf = levels[0]
        scene.dim(
            (w, d, 0),
            (w, d, bottom_shelf),
            f"{n(bottom_shelf)} mm under first shelf",
            (76, 0),
        )
        rail = next((p for p in unit["pieces"] if "batten" in p["role"]), None)
        if rail:
            x, y, z = rail["origin"]
            scene.tag(
                (x + rail["size"][0] * 0.63, 0, z + rail["size"][2] / 2),
                "rear anti-tip batten",
                (123, -23),
            )
    if t >= 10.9 and not tall:
        scene.tag((w * 0.78, 0, 0), "lower mounting batten", (72, 21))
        scene.tag((w * 0.78, 0, h + 30), "upper mounting batten", (82, -9))
    if t < 7.65:
        instruction = "With the uprights supported and spaced, slide the shelves in from the open rear."
        detail = "Dry-fit first. Check shoulders and square the carcass before gluing and clamping the housings."
    elif t < 9.9:
        instruction = (
            "Seat the top panel over the upright ends."
            if tall
            else "Fit the continuous top and bottom over the upright ends."
        )
        detail = "Keep the rear datum faces aligned. The moving parts show the joint engagement order."
    else:
        instruction = (
            "The upright feet bear on the floor. The rear top batten restrains tipping."
            if tall
            else "The carcass connects positively to both rear wall battens."
        )
        detail = "Batten-to-carcass fixings and wall anchors depend on the site. Verify both connections before use."
    return scene.finish(
        i,
        t,
        "Dry-fit the tall unit" if tall else "Dry-fit the wall unit",
        f"{n(w)} × {n(h)} × {n(d)} mm   /   view from rear",
        instruction,
        detail,
    )


def render_overview(data, i, t):
    units = data["units"]
    width = units[-1]["x"] + units[-1]["width"]
    height = max(u["height"] for u in units)
    scene = Scene(
        (width / 2, 60, height * 0.46),
        68 - 21 * ease(t / CHAPTERS[i][1]),
        15,
        min(965 / width, 410 / height),
    )
    for unit in units:
        for p in unit["pieces"]:
            scene.mesh(p["mesh"], add(p["origin"], (unit["x"], 0, 0)), material(p))
        scene.tag(
            (unit["x"] + unit["width"] / 2, 0, unit["height"]),
            "Floor-standing" if unit["support"] == "floor" else "Wall-mounted",
            (11, -28),
        )
    return scene.finish(
        i,
        t,
        "From reclaimed boards to fitted shelves"
        if i == 0
        else "Both assemblies, ready for review",
        f"Parameter revision {data['revision']}",
        "Track saw for rips · mitre saw for supported square crosscuts · router for joinery"
        if i == 0
        else "Match each physical part ID to the cutting plan and shared machining sheet.",
        "Workshop sequence shown schematically. Dimensions are in millimetres."
        if i == 0
        else "Check the timber, hardware and wall capacities before installation or loading.",
    )


def frame(data, index, t):
    if index in (0, 9):
        return render_overview(data, index, t)
    if index in (7, 8):
        return render_assembly(data, index, t)
    return (
        render_rip,
        render_crosscut,
        render_dado,
        render_cap,
        render_top_joint,
        render_notch,
    )[index - 1](data, t)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--params", type=Path, default=ROOT / "parameters.json")
    parser.add_argument(
        "--output", type=Path, default=ROOT / "output" / "workshop-animation.mp4"
    )
    parser.add_argument(
        "--preview-dir",
        type=Path,
        help="Write one representative frame per chapter instead of video",
    )
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="pantry-animation-") as temporary:
        mesh_file = Path(temporary) / "geometry.json"
        subprocess.run(
            [
                str(ROOT / "generate.sh"),
                "--animation-data",
                "--params",
                str(args.params.resolve()),
                "--output",
                str(mesh_file),
            ],
            check=True,
        )
        data = json.loads(mesh_file.read_text())
        if args.preview_dir:
            args.preview_dir.mkdir(parents=True, exist_ok=True)
            for i, t in enumerate((3, 6, 3, 13, 4, 12, 7, 12, 11, 6)):
                frame(data, i, t).save(args.preview_dir / f"{i + 1:02d}.png")
            for i, t, name in (
                (1, 11, "rips-separated"),
                (2, 9, "track-crosscut"),
                (3, 7, "router-in-motion"),
                (5, 3, "tall-cap-underside"),
                (5, 7, "tall-upright-notch"),
                (8, 3, "rear-insertion"),
            ):
                frame(data, i, t).save(args.preview_dir / f"{name}.png")
            return
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(
        prefix=".pantry-video-", dir=args.output.parent
    ) as temporary:
        movie = Path(temporary) / "workshop.mp4"
        chapter_file = Path(temporary) / "chapters.txt"
        chapters = [";FFMETADATA1", "title=Pantry shelving workshop walkthrough"]
        start = 0
        for name, duration in CHAPTERS:
            end = start + 1000 * duration
            chapters.extend(
                [
                    "[CHAPTER]",
                    "TIMEBASE=1/1000",
                    f"START={start}",
                    f"END={end}",
                    f"title={name}",
                ]
            )
            start = end
        chapter_file.write_text("\n".join(chapters) + "\n", encoding="utf-8")
        encoder = subprocess.Popen(
            [
                "ffmpeg",
                "-hide_banner",
                "-loglevel",
                "error",
                "-f",
                "rawvideo",
                "-pix_fmt",
                "rgb24",
                "-s",
                f"{WIDTH}x{HEIGHT}",
                "-r",
                str(FPS),
                "-i",
                "-",
                "-f",
                "ffmetadata",
                "-i",
                str(chapter_file),
                "-map",
                "0:v",
                "-map_metadata",
                "1",
                "-map_chapters",
                "1",
                "-c:v",
                "libx264",
                "-preset",
                "fast",
                "-crf",
                "19",
                "-pix_fmt",
                "yuv420p",
                "-movflags",
                "+faststart",
                str(movie),
            ],
            stdin=subprocess.PIPE,
        )
        try:
            with encoder.stdin as pipe:
                for index, (chapter, seconds) in enumerate(CHAPTERS):
                    print(f"Rendering {chapter}", flush=True)
                    for i in range(seconds * FPS):
                        pipe.write(frame(data, index, i / FPS).tobytes())
        finally:
            code = encoder.wait()
        if code:
            raise RuntimeError(f"Video encoding failed with code {code}")
        movie.replace(args.output)
    print(f"Generated {args.output}")


if __name__ == "__main__":
    main()
