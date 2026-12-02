from collections import defaultdict
from html import escape
import math

import Part

from cad import FRONT, ISO, SIDE, TOP, project, translated
from design import EPS, require
from stock import leftovers


def f(value):
    return f"{value:.3f}".rstrip("0").rstrip(".") if abs(value) >= 0.0005 else "0"


class Sheet:
    def __init__(self, title, subtitle, code, fingerprint, size=(297, 210)):
        self.width, self.height = size
        w, h = size
        self.elements = [
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}mm" height="{h}mm" '
            f'viewBox="0 0 {w} {h}">',
            """<style>
text {font-family: DejaVu Sans, sans-serif; fill: #17262e}
line, path, rect, circle, polygon {stroke: #21343e; stroke-width: .23; fill: none}
.title {font-weight: 700}
.label {font-weight: 700; fill: #17485b}
.note {fill: #4a606a}
.edge {stroke-width: .24}
.hidden {stroke: #8497a0; stroke-width: .16; stroke-dasharray: 1.1 .65}
.dim {stroke: #30657c; stroke-width: .17}
.guide {stroke: #a0b2b8; stroke-width: .18}
.wall {stroke: #496e7c; stroke-dasharray: 2 1}
.blank {fill: #faf7ed}
.trim {fill: #ddd8cf; stroke: none}
.part {fill: #dcebe7; stroke: #306457}
.kerf {fill: #334852; stroke: none}
.defect {fill: #f3cac0; fill-opacity: .64; stroke: #a54531; stroke-dasharray: .9 .6}
.saved {fill: #fff3c9; stroke: #98763a; stroke-dasharray: 1 .65}
.tag {fill: #fff; stroke: #30657c}
.removed {fill: #f3ded4; stroke: #a54531; stroke-dasharray: .8 .6}
</style>""",
        ]
        self.rect(5, 5, w - 10, h - 10, "guide")
        self.text(11, 15.5, title, 6, "title")
        self.text(11, 22, subtitle, 3.05, "note")
        self.text(w - 11, 15.2, code, 4, "label", "end")
        self.line(10, 25.5, w - 10, 25.5, "guide")
        self.line(10, h - 14, w - 10, h - 14, "guide")
        self.text(
            11,
            h - 9,
            "PRELIMINARY • REVIEW BEFORE CUTTING OR INSTALLATION",
            2.65,
            "label",
        )
        self.text(
            w - 11,
            h - 9,
            f"mm  |  Use written dimensions  |  {fingerprint[:12]}",
            2.65,
            "note",
            "end",
        )

    def text(self, x, y, value, size=3, style="", anchor="start", rotation=0):
        transform = f' transform="rotate({rotation} {x} {y})"' if rotation else ""
        self.elements.append(
            f'<text x="{x:.4f}" y="{y:.4f}" font-size="{size}" class="{style}" '
            f'text-anchor="{anchor}"{transform}>{escape(str(value))}</text>'
        )

    def line(self, x1, y1, x2, y2, style="edge"):
        self.elements.append(
            f'<line x1="{x1:.4f}" y1="{y1:.4f}" x2="{x2:.4f}" '
            f'y2="{y2:.4f}" class="{style}"/>'
        )

    def rect(self, x, y, w, h, style):
        self.elements.append(
            f'<rect x="{x:.4f}" y="{y:.4f}" width="{w:.4f}" '
            f'height="{h:.4f}" class="{style}"/>'
        )

    def polygon(self, points, style):
        vertices = " ".join(f"{x:.4f},{y:.4f}" for x, y in points)
        self.elements.append(f'<polygon points="{vertices}" class="{style}"/>')

    def dot(self, x, y):
        self.elements.append(f'<circle cx="{x:.4f}" cy="{y:.4f}" r=".58" class="tag"/>')

    def dimension(self, first, second, delta, label, vertical=False):
        (a, b), (c, d) = first, second
        if vertical:
            x = (max(a, c) if delta > 0 else min(a, c)) + delta
            self.line(a, b, x, b, "dim")
            self.line(c, d, x, d, "dim")
            self.line(x, b, x, d, "dim")
            for y in (b, d):
                self.line(x - 0.8, y + 0.8, x + 0.8, y - 0.8, "dim")
            self.text(x - 1.25, (b + d) / 2, label, 2.8, "label", "middle", -90)
        else:
            y = (max(b, d) if delta > 0 else min(b, d)) + delta
            self.line(a, b, a, y, "dim")
            self.line(c, d, c, y, "dim")
            self.line(a, y, c, y, "dim")
            for x in (a, c):
                self.line(x - 0.8, y + 0.8, x + 0.8, y - 0.8, "dim")
            self.text((a + c) / 2, y - 1.25, label, 2.8, "label", "middle")

    def diagonal_dimension(self, first, second, offset, label):
        x1, y1 = first
        x2, y2 = second
        dx, dy = x2 - x1, y2 - y1
        length = math.hypot(dx, dy)
        nx, ny = -dy / length, dx / length
        a, b = x1 + offset * nx, y1 + offset * ny
        c, d = x2 + offset * nx, y2 + offset * ny
        self.line(x1, y1, a, b, "dim")
        self.line(x2, y2, c, d, "dim")
        self.line(a, b, c, d, "dim")
        for x, y in ((a, b), (c, d)):
            self.line(x - 0.75 * nx, y - 0.75 * ny, x + 0.75 * nx, y + 0.75 * ny, "dim")
        angle = math.degrees(math.atan2(dy, dx))
        angle = (angle + 90) % 180 - 90
        self.text(
            (a + c) / 2 + 1.3 * nx,
            (b + d) / 2 + 1.3 * ny,
            label,
            2.8,
            "label",
            "middle",
            angle,
        )

    def write(self, path):
        path.write_text("\n".join([*self.elements, "</svg>"]) + "\n", encoding="utf-8")


def projection(sheet, shape, axes, area, *, hidden=False, scale=None):
    shown, obscured, project_point = project(shape, axes)
    require(shown, "Empty CAD drawing projection")
    x, y, w, h = area
    points = [p for edge in shown for p in edge]
    lo_x, hi_x = min(p[0] for p in points), max(p[0] for p in points)
    lo_y, hi_y = min(p[1] for p in points), max(p[1] for p in points)
    width, height = hi_x - lo_x, hi_y - lo_y
    scale = min(w / width, h / height) if scale is None else scale
    require(
        width * scale <= w + EPS and height * scale <= h + EPS,
        "CAD view exceeds drawing area",
    )
    left, top = x + (w - width * scale) / 2, y + (h - height * scale) / 2

    def transform(point):
        a, b = point
        return left + (a - lo_x) * scale, top + (hi_y - b) * scale

    if hidden:
        for a, b in obscured:
            sheet.line(*transform(a), *transform(b), "hidden")
    for a, b in shown:
        sheet.line(*transform(a), *transform(b))

    def locate(point):
        return transform(project_point(point))

    return locate, (left, top, left + width * scale, top + height * scale)


def assembly_sheet(unit, solids, fingerprint, folder):
    w, h, d = unit.width, unit.height, unit.depth
    bt = unit.external_batten_height
    wall_supported = unit.support == "wall"
    restraints = unit.battens if not wall_supported else []
    support_label = "Wall-mounted" if wall_supported else "Floor-standing"
    shape = Part.makeCompound([translated(solids[p.id], p.origin) for p in unit.pieces])
    sheet = Sheet(
        f"{unit.name} unit · Assembly",
        f"{support_label}  |  Front viewed from the room  |  Open back at rear datum Y = 0",
        f"{unit.id}-A",
        fingerprint,
        (420, 297),
    )
    scale = min(156 / w, 151 / (h + 2 * bt), 48 / d)
    for x, label in ((20, "FRONT"), (205, "SIDE · X+"), (277, "ISOMETRIC · FRONT")):
        sheet.text(x, 34, label, 3.3, "label")
    front, bounds = projection(sheet, shape, FRONT, (22, 46, 156, 151), scale=scale)
    left, top, right, bottom = bounds
    require(
        abs((right - left) / scale - w) < EPS
        and abs((bottom - top) / scale - h - 2 * bt) < EPS,
        f"{unit.id} drawing front envelope mismatch",
    )
    sheet.dimension(front((0, d, 0)), front((w, d, 0)), bt * scale + 6, f(w))
    sheet.dimension(front((w, d, 0)), front((w, d, h)), -5, f(h), True)
    if wall_supported:
        sheet.dimension((left, top), (left, bottom), -12, f(h + 2 * bt), True)
    for n, (leg, nxt) in enumerate(zip(unit.uprights, unit.uprights[1:]), 1):
        a = leg.origin[0] + leg.size[0]
        b = nxt.origin[0]
        sheet.dimension(front((a, d, h)), front((b, d, h)), -(bt * scale + 4), f(b - a))
        opening_top = restraints[n - 1].origin[2] if restraints else unit.top.origin[2]
        x, y = front(((a + b) / 2, d, opening_top))
        sheet.text(x, y + 5, f"C{n:02d}", 2.6, "note", "middle")
    if not wall_supported and unit.bottom is None and unit.columns[0]:
        z = unit.columns[0][0].origin[2]
        x = unit.uprights[0].size[0]
        sheet.dimension(front((x, d, 0)), front((x, d, z)), 9, f(z), True)

    side, _ = projection(sheet, shape, SIDE, (207, 46, 48, 151), scale=scale)
    sheet.line(*side((w, 0, -bt)), *side((w, 0, h + bt)), "wall")
    sheet.dimension(side((w, 0, 0)), side((w, d, 0)), bt * scale + 6, f(d))
    if wall_supported:
        for z in (-bt, h):
            sheet.dimension(side((w, bt, z)), side((w, bt, z + bt)), 12, f(bt), True)
    else:
        # Floor reference extends past the underside without obscuring the depth dimension.
        rear_x, floor_y = side((w, 0, 0))
        front_x, _ = side((w, d, 0))
        sheet.line(rear_x - 7, floor_y, rear_x - 1, floor_y, "wall")
        sheet.line(front_x + 1, floor_y, front_x + 7, floor_y, "wall")
        sheet.text(front_x + 8, floor_y + 1, "FLOOR", 2.7, "label")
        if restraints:
            rail = restraints[0]
            z = rail.origin[2]
            rail_depth, rail_height = rail.size[1:]
            top_corner, bottom_corner = (
                side((w, rail_depth, z + rail_height)),
                side((w, rail_depth, z)),
            )
            hidden_rear = side((w, 0, z))
            sheet.line(*top_corner, *bottom_corner, "hidden")
            sheet.line(*hidden_rear, *bottom_corner, "hidden")
            px, py = bottom_corner
            sheet.line(px, py, px + 8, py + 7, "dim")
            sheet.text(px + 9, py + 8, "REAR BATTEN", 2.55, "label")
    sheet.text(206, 212, "Y = 0  /  wall plane", 2.7, "note")
    iso, _ = projection(sheet, shape, ISO, (275, 46, 128, 151))
    sheet.diagonal_dimension(iso((w, d, 0)), iso((0, d, 0)), 7, f(w))
    sheet.diagonal_dimension(iso((0, d, h)), iso((0, 0, h)), -9, f(d))
    x, y = iso((0, 0, h))
    sheet.dimension((x, y), iso((0, 0, 0)), 8, f(h), True)
    sheet.text(20, 216, "TOP", 3.3, "label")
    locate, _ = projection(
        sheet, shape, TOP, (22, 222, 156, 32), scale=scale, hidden=True
    )
    sheet.dimension(locate((w, 0, h)), locate((w, d, h)), -5, f(d), True)
    base = (
        f"Battens  {f(unit.battens[0].size[0])} × {f(bt)} × {f(bt)}"
        if wall_supported
        else "Bottom panel bears on the floor at Z = 0."
        if unit.bottom
        else "Both uprights bear on the floor at Z = 0."
    )
    sheet.text(20, 266, base, 3.05)
    if restraints:
        section = restraints[0].size[2]
        z = restraints[0].origin[2]
        lengths = " / ".join(f(rail.size[0]) for rail in restraints)
        sheet.text(
            20,
            273,
            f"Rear anti-tip batten · {lengths} × {f(section)} × {f(section)}"
            f" · Z {f(z)}–{f(z + section)}",
            2.7,
            "note",
        )
    else:
        sheet.text(20, 273, "Broken lines show edges below the top view.", 2.7, "note")

    sheet.text(205, 220, "SHELF UNDERSIDES FROM CARCASS BASE · Z = 0", 3.2, "label")
    for n, col in enumerate(unit.columns, 1):
        pairs = [f"{p.id.split('-')[-1]} / {f(p.origin[2])}" for p in col]
        line = "    ".join(pairs) or "—"
        sheet.text(205, 220 + n * 5, f"C{n:02d}     {line}", 2.8)
    if len(unit.columns) <= 3:
        sheet.text(205, 242, "CLEAR OPENINGS · BOTTOM TO TOP", 3.2, "label")
        for n, column in enumerate(unit.columns, 1):
            lower = [unit.bottom, *column]
            upper = [*column, unit.top]
            gaps = "  /  ".join(
                f(b.origin[2] - (a.origin[2] + a.size[2] if a else 0))
                for a, b in zip(lower, upper)
            )
            sheet.text(205, 242 + n * 5, f"C{n:02d}     {gaps}", 2.8)
    if len(restraints) == 1:
        column = unit.columns[0]
        lower = column[-1] if column else unit.bottom
        z = restraints[0].origin[2]
        clear = z - (lower.origin[2] + lower.size[2] if lower else 0)
        sheet.text(
            205, 254, f"Top opening at rear batten   {f(clear)} mm clear", 2.8, "note"
        )
    sheet.text(
        205,
        264,
        "Column numbers follow increasing X, right to left in the front view.",
        2.7,
        "note",
    )
    sheet.text(
        205,
        272,
        "Batten fixing and wall anchor holes are pending structural review."
        if wall_supported
        else "Fix batten to wall and carcass. Screw layout pending site review."
        if restraints
        else "Provide an upper anti-tip restraint. Fixing details pending site review.",
        2.7,
        "note",
    )
    sheet.write(folder / f"{unit.id}-assembly.svg")


def explosion_sheet(unit, solids, fingerprint, folder):
    sheet = Sheet(
        f"{unit.name} unit · Exploded assembly",
        "Part IDs match the machining drawings and cut list.",
        f"{unit.id}-E",
        fingerprint,
        (420, 297),
    )
    shapes = [
        translated(solids[p.id], tuple(a + b for a, b in zip(p.origin, p.explosion)))
        for p in unit.pieces
    ]
    locate, _ = projection(sheet, Part.makeCompound(shapes), ISO, (92, 37, 235, 232))
    sides = [[], []]
    for piece in unit.pieces:
        sx, sy, sz = piece.size
        local = (sx / 2, sy / 2, sz)
        if piece.grain == 2:
            local = (sx / 2, sy, sz * 0.88)
        elif piece.role == "Lower mounting batten":
            local = (sx * 0.08, sy, sz / 2)
        point = tuple(
            o + e + p for o, e, p in zip(piece.origin, piece.explosion, local)
        )
        x, y = locate(point)
        sides[x >= 210].append((x, y, piece.id))
    for i, entries in enumerate(sides):
        next_y = 43
        positions = []
        for x, y, code in sorted(entries, key=lambda entry: entry[1]):
            next_y = max(next_y, y)
            positions.append((x, y, code, next_y))
            next_y += 7
        shift = max(0, next_y - 272)
        for x, y, code, by in positions:
            by -= shift
            elbow, text_x = (333, 353) if i else (87, 67)
            sheet.dot(x, y)
            sheet.line(x, y, elbow, by, "dim")
            sheet.line(elbow, by, text_x + (-3 if i else 3), by, "dim")
            sheet.text(text_x, by + 1, code, 3, "label", "start" if i else "end")
    sheet.write(folder / f"{unit.id}-exploded.svg")


PLUS_X = ((0, 0, 1), (0, -1, 0))
MINUS_X = ((0, 0, 1), (0, 1, 0))
PLUS_Z = ((1, 0, 0), (0, 1, 0))
MINUS_Z = ((1, 0, 0), (0, -1, 0))


def face(piece, cut):
    if cut.name == "End notch":
        return "Front"
    axis = 0 if piece.grain == 2 else 2
    return ("X" if axis == 0 else "Z") + ("−" if cut.origin[axis] == 0 else "+")


def dado_offsets(sheet, locate, piece, cuts, rear, rear_above):
    axis = piece.grain
    stops = sorted({cut.origin[axis] for cut in cuts} | {0})
    sign = -1 if rear_above else 1
    labels = []
    for offset in stops:
        point = [0, 0, 0]
        point[axis] = offset
        x, _ = locate(point)
        label = f(offset) if offset else f"{'Z' if axis == 2 else 'X'}=0"
        labels.append((x, label))
    coords = []
    end = 18
    for x, label in labels:
        half = len(label) * 0.87 + 0.6
        center = max(x, end + half)
        coords.append((center, half))
        end = center + half
    edge = 206
    for i in reversed(range(len(coords))):
        center, half = coords[i]
        center = min(center, edge - half)
        coords[i] = (center, half)
        edge = center - half
    for (x, label), (center, _) in zip(labels, coords):
        sheet.line(x, rear, x, rear + sign * 1.55, "dim")
        sheet.line(x, rear + sign * 1.55, center, rear + sign * 2.65, "dim")
        sheet.text(
            center,
            rear + (-3.15 if rear_above else 5.25),
            label,
            2.65,
            "label",
            "middle",
        )


def dado_detail(sheet, piece, cut):
    axis = piece.grain
    width, depth = cut.size[axis], cut.size[2 - axis]
    stop = piece.size[1] - cut.origin[1] - cut.size[1]
    rear, end, front = 227, 263, 282
    high, low = 49, 59
    sheet.text(215, 33, "DADO DETAIL · NTS", 3, "label")
    sheet.rect(rear, 43, front - rear, 23, "blank")
    sheet.rect(rear, high, end - rear, low - high, "part")
    sheet.dimension((rear, high), (rear, low), -5, f(width), True)
    sheet.text(216, (high + low) / 2, "WIDTH", 2.35, "note", "middle", -90)
    sheet.dimension((end, high), (front, high), -10, f"{f(stop)} STOP")
    sheet.text(rear, 70, "REAR", 2.45, "note")
    sheet.text(front, 70, "FRONT", 2.45, "note", "end")
    sheet.text(215, 76, "SECTION ALONG DADO", 2.65, "label")
    outline = [
        (rear, 89),
        (end, 89),
        (end, 81),
        (front, 81),
        (front, 96),
        (rear, 96),
        (rear, 89),
    ]
    for a, b in zip(outline, outline[1:]):
        sheet.line(*a, *b)
    sheet.line(rear, 81, end, 81, "hidden")
    sheet.dimension((rear, 81), (rear, 89), -5, f(depth), True)
    sheet.text(rear + 3, 86.3, "CUT DEPTH", 2.45, "note")
    sheet.text(215, 100, "Square the stopped end. See table for all cuts.", 2.4, "note")


def notch_detail(sheet, piece, cut):
    # Enlarged plan of the shelf's X-min front corner, with both limits taken from the CAD cut.
    left, notch, right = 227, 246, 283
    front, shoulder, rear = 49, 67, 84
    sheet.text(215, 33, "FRONT CORNER DETAIL · TOP VIEW", 2.9, "label")
    outline = [
        (left, rear),
        (right, rear),
        (right, front),
        (notch, front),
        (notch, shoulder),
        (left, shoulder),
        (left, rear),
    ]
    for a, b in zip(outline, outline[1:]):
        sheet.line(*a, *b)
    sheet.line(left, shoulder, left, front, "hidden")
    sheet.line(left, front, notch, front, "hidden")
    sheet.text(left + 9, 59, "REMOVE", 2.45, "note", "middle")
    sheet.text(right - 4, 53.5, "FRONT EDGE", 2.4, "note", "end")
    sheet.dimension((left, front), (notch, front), -7, f(cut.size[0]))
    sheet.dimension((left, shoulder), (left, front), -7, f(cut.size[1]), True)
    sheet.text(215, 92, f"Cut through {f(piece.size[2])} mm thickness.", 2.65, "label")
    sheet.text(215, 97, "Op 01 shown. Mirror for op 02. Detail NTS.", 2.5, "note")


def cap_end_detail(sheet, panel, cut, leg, notch):
    width, run, depth = cut.size
    front_stop = panel.size[1] - run
    x0, x1, x2 = 230, 252, 278
    rear, shoulder, front = 47, 75, 85
    sheet.text(215, 33, "OP 01 · UNDERSIDE AT OUTSIDE END", 2.62, "label")
    sheet.rect(x0, rear, x2 - x0, front - rear, "blank")
    sheet.rect(x0, rear, x1 - x0, shoulder - rear, "part")
    sheet.dimension((x0, rear), (x1, rear), -7, f(width))
    sheet.dimension((x0, rear), (x0, shoulder), -5, f(run), True)
    sheet.dimension((x2, shoulder), (x2, front), 7, f(front_stop), True)
    sheet.text(x0 + 2, 54, "REAR", 2.35, "note")
    sheet.text(x0 + 2, 64, "REMOVE", 2.35, "label")
    sheet.text(x0 + 2, 69, f"{f(depth)} DEEP", 2.35, "label")
    sheet.text(x0 + 2, 82, "FULL-THICKNESS FRONT", 2.35, "note")
    sheet.text(215, 92, "Open at both rear and outside end.", 2.52, "note")
    sheet.text(215, 97, "Mirror at the opposite end. Detail NTS.", 2.52, "note")

    # Side section through an upright, with vertical scale enlarged to show the fit.
    x0, x2 = 199, 283
    x1 = x0 + (x2 - x0) * run / panel.size[1]
    step = x0 + (x2 - x0) * notch.origin[1] / panel.size[1]
    top, lip, seat, bottom = 153, 168, 161, 181
    sheet.text(198, 139, f"SEATED END JOINT · SIDE SECTION · {leg.id}", 2.75, "label")
    sheet.text(x0, 150, "REAR", 2.55, "note")
    sheet.text(x2, 150, "FRONT", 2.55, "note", "end")
    sheet.polygon(
        [(x0, top), (x2, top), (x2, lip), (x1, lip), (x1, seat), (x0, seat)], "part"
    )
    sheet.polygon(
        [(x0, seat), (step, seat), (step, lip), (x2, lip), (x2, bottom), (x0, bottom)],
        "blank",
    )
    sheet.text(x0 + 3, 158.4, panel.id, 2.6, "label")
    sheet.text(x0 + 3, 175, "UPRIGHT", 2.5, "label")
    sheet.text(
        198, 188, "Lower the cap straight down onto both uprights.", 2.55, "note"
    )
    sheet.text(198, 193, "The two front edges finish flush. Section NTS.", 2.55, "note")


def upright_top_detail(sheet, piece, cut):
    rear, shoulder, front = 203, 250, 280
    top, notch, end = 176, 182.5, 187
    sheet.text(202, 166, "OP 01 · UPRIGHT TOP · SIDE VIEW", 2.8, "label")
    sheet.polygon(
        [
            (rear, top),
            (shoulder, top),
            (shoulder, notch),
            (front, notch),
            (front, end),
            (rear, end),
        ],
        "blank",
    )
    sheet.rect(shoulder, top, front - shoulder, notch - top, "removed")
    sheet.dimension((shoulder, top), (front, top), -4, f(cut.size[1]))
    sheet.dimension((front, top), (front, notch), 6, f(cut.size[2]), True)
    sheet.text((shoulder + front) / 2, 180.4, "REMOVE", 2.4, "label", "middle")
    sheet.text(rear + 2, 180.6, "REAR TONGUE", 2.4, "note")
    sheet.text(front - 2, 186, "FRONT", 2.25, "note", "end")
    sheet.text(
        202,
        193,
        f"Across the full {f(piece.size[0])} thickness · fits {cut.mate} · NTS",
        2.42,
        "note",
    )


def machining_sheet(group, shape, fingerprint, folder, assignment, floor_joint=None):
    piece = group[0]
    quantity = len(group)
    dimensions = " × ".join(f(a) for a in piece.blank)
    upright = piece.grain == 2
    batten = "batten" in piece.role
    primary_axes = (
        PLUS_X if upright else MINUS_Z if piece.role == "Top panel" else PLUS_Z
    )
    secondary_axes = MINUS_X if upright else FRONT
    primary_face = "X+" if upright else "Z−" if piece.role == "Top panel" else "Z+"
    secondary_face = "X−" if upright else "Front"
    views = ((primary_axes, primary_face), (secondary_axes, secondary_face))
    rows = list(enumerate(piece.cuts, 1))
    housings = [c for _, c in rows if c.name == "Housing"]
    chamfers = defaultdict(list)
    for b in piece.bevels:
        chamfers[b.axis, b.edge, b.inward, b.size].append(f"{f(b.start)}–{f(b.end)}")
    notes = []
    for (axis, edge, sign, amount), runs in chamfers.items():
        along, across = ("X", "Z") if axis == 0 else ("Z", "X")
        for i in range(0, len(runs), 7):
            notes.append(
                f"{f(amount)} × 45°  •  Y+ / {across}={f(edge)}"
                f" ({'+' if sign > 0 else '−'}{across} inward), along {along}    "
                + "    ".join(runs[i : i + 7])
            )
    if not rows:
        notes.insert(
            0,
            "Square stock. Final hardware layout is pending wall and connection design."
            if batten
            else "No dado or notch operations.",
        )
    chunks = max(1, math.ceil(len(rows) / 10), math.ceil(len(notes) / 6))
    for i in range(chunks):
        code = piece.id if i == 0 else f"{piece.id}-{i + 1}"
        sheet = Sheet(
            f"{quantity}× {piece.role} · {piece.id}"
            if quantity > 1
            else f"{piece.id} · {piece.role}",
            f"Blank {dimensions}  |  Grain along {'Z' if upright else 'X'}  |  "
            f"{'Shared machining drawing' if quantity > 1 else assignment}  |  Sheet {i + 1}/{chunks}",
            code,
            fingerprint,
        )
        for k, (axes, label) in enumerate(views):
            y = 32 + k * 34
            heading = (
                "UNDERSIDE · Z−"
                if k == 0 and floor_joint and piece is floor_joint[0]
                else label.upper()
            )
            sheet.text(11, y, heading, 3, "label")
            locate, (left, top, right, bottom) = projection(
                sheet, shape, axes, (24, y + 2, 179, 23)
            )
            length, width, thick = piece.blank
            origin = locate((0, 0, 0))
            rear_above = abs(origin[1] - top) < EPS
            view_housings = [
                cut
                for _, cut in rows[10 * i : 10 * i + 10]
                if cut.name == "Housing" and face(piece, cut) == label
            ]
            dim_above = bool(view_housings) and not rear_above
            edge = top if dim_above else bottom
            sheet.dimension(
                (left, edge), (right, edge), -3 if dim_above else 4, f(length)
            )
            sheet.dimension(
                (left, top),
                (left, bottom),
                -5,
                f(width if k == 0 or upright else thick),
                True,
            )
            sheet.dot(*origin)
            if view_housings:
                dado_offsets(sheet, locate, piece, view_housings, origin[1], rear_above)
            else:
                sheet.text(origin[0] + 1.8, origin[1] - 1.1, "0", 2.5, "label")
            for num, cut in rows[10 * i : 10 * i + 10]:
                cut_face = face(piece, cut)
                if cut_face != label and not (cut_face == "Front" and k == 0):
                    continue
                point = tuple(a + b / 2 for a, b in zip(cut.origin, cut.size))
                x, y_tag = locate(point)
                sheet.text(x, y_tag - 1, f"{num:02d}", 2.45, "label", "middle")
        if floor_joint and piece is floor_joint[0]:
            panel, leg = floor_joint
            notch = next(c for c in leg.cuts if c.mate == panel.id)
            cap_end_detail(sheet, panel, housings[0], leg, notch)
        elif housings:
            dado_detail(sheet, piece, housings[0])
        elif piece.role == "Shelf" and rows:
            notch_detail(sheet, piece, rows[0][1])
        else:
            projection(sheet, shape, ISO, (218, 34, 67, 60))
            sheet.text(217, 99, f"Blank thickness  {f(piece.blank[2])}", 2.8, "label")
        sheet.text(
            11,
            105,
            "DATUM 0 • X min, rear Y = 0, lower Z min of the uncut blank.",
            2.8,
            "label",
        )
        sheet.text(
            11,
            110,
            f"Front Y = {f(piece.size[1])}. "
            + (
                "Offsets along the rear edge are measured from datum 0 to the start of each dado."
                if housings
                else "Offsets below are local to the blank. Square stopped corners required."
            ),
            2.65,
            "note",
        )
        columns = (11, 24, 57, 73, 108, 148, 170, 197, 219, 246, 275)
        headers = (
            "Op",
            "Operation",
            "Face",
            "End" if quantity > 1 else "Mate",
            "X / Y / Z start",
            "ΔX",
            "ΔY",
            "ΔZ",
            "Width",
            "Cut depth",
            "Stop",
        )
        for x, label in zip(columns, headers):
            sheet.text(x, 118, label, 2.6, "label")
        sheet.line(11, 119.4, 286, 119.4, "guide")
        for n, (num, cut) in enumerate(rows[10 * i : 10 * i + 10]):
            axis = 0 if upright else 2
            housing = cut.name == "Housing"
            notch_axis = 2 if upright else 0
            width = cut.size[2 - axis] if housing else cut.size[2 - notch_axis]
            depth = cut.size[axis] if housing else cut.size[notch_axis]
            stop = piece.size[1] - cut.size[1] if housing else cut.size[1]
            values = (
                f"{num:02d}",
                cut.name,
                face(piece, cut),
                (
                    ("X-min end" if cut.origin[0] == 0 else "X-max end")
                    if quantity > 1
                    else cut.mate
                ),
                " / ".join(f(v) for v in cut.origin),
                *(f(v) for v in cut.size),
                f(width),
                f(depth),
                f(stop),
            )
            for x, value in zip(columns, values):
                sheet.text(x, 124 + n * 3.65, value, 2.55)
        if rows:
            sheet.text(
                11,
                161,
                "Stop = distance from front to end of housing, or notch length from front.",
                2.65,
                "note",
            )
        for n, note in enumerate(notes[6 * i : 6 * i + 6]):
            sheet.text(11, 168 + n * 4.2, note, 2.55)
        if i == 0 and floor_joint and upright:
            notch = next(c for c in piece.cuts if c.mate == floor_joint[0].id)
            upright_top_detail(sheet, piece, notch)
        if quantity > 1:
            id_list = "   ".join(p.id for p in group)
            message = (
                "Pieces   " + id_list
                if len(id_list) <= 145
                else f"{quantity} pieces. See the cut list for all matching part IDs."
            )
            sheet.text(11, 187, message, 2.55, "label")
        sheet.write(folder / f"{code}.svg")


def rip_dimensions(sheet, board, kerf, ox, oy, scale):
    first = board.lanes[0]
    spans = [(0, first.y, "trim")]
    for lane in board.lanes:
        edge = lane.y + lane.width
        spans.extend([(lane.y, edge, ""), (edge, edge + kerf, "kerf")])
    last_cut = spans[-1][1]
    trim_start = max(last_cut, board.width - board.trim_y)
    spans.extend([(last_cut, trim_start, "spare"), (trim_start, board.width, "trim")])
    spans = [(a, b, name) for a, b, name in spans if b - a > EPS]
    require(
        abs(sum(b - a for a, b, _ in spans) - board.width) < EPS,
        f"{board.id} rip dimension chain does not match the stock width",
    )

    axis = ox - 8
    sheet.text(axis, 43, "RIP WIDTHS", 2.8, "label", "end")
    sheet.line(axis, oy, axis, oy + board.width * scale, "dim")
    for edge in [0, *(b for _, b, _ in spans)]:
        y = oy + edge * scale
        sheet.line(axis - 1, y, ox, y, "dim")

    centers = [oy + (a + b) * scale / 2 for a, b, _ in spans]
    # Keep trim and kerf labels clear of the overall-width dimension's extension lines.
    first_label, last_label = oy + 3, min(143, oy + board.width * scale - 3)
    intervals = max(1, len(centers) - 1)
    if last_label - first_label < intervals * 5.2:
        first_label, last_label = 49, 143
    gap = min(5.2, (last_label - first_label) / intervals)
    labels = []
    for center in centers:
        labels.append(max(center, labels[-1] + gap if labels else first_label))
    bottom = last_label
    for i in reversed(range(len(labels))):
        labels[i] = min(labels[i], bottom)
        bottom = labels[i] - gap

    for (a, b, name), center, label_y in zip(spans, centers, labels):
        label = f(b - a)
        if name:
            label = f"{label} {name}"
            sheet.line(axis, center, axis - 3, label_y, "dim")
        elif abs(label_y - center) > EPS:
            sheet.line(axis, center, axis - 3, label_y, "dim")
        sheet.text(
            axis - 4.1, label_y + 1, label, 2.85 if name else 3.5, "label", "end"
        )


def crosscut_dimensions(sheet, board, lane, lane_number, kerf, ox, axis, scale):
    spans = [(0, board.trim_x, "trim")]
    cursor = board.trim_x
    for entry in lane.parts:
        start = entry.x
        end = start + entry.piece.blank[0]
        spans.extend(
            [(cursor, start, "skip"), (start, end, ""), (end, end + kerf, "kerf")]
        )
        cursor = end + kerf
    trim_start = max(cursor, board.length - board.trim_x)
    spans.extend([(cursor, trim_start, "spare"), (trim_start, board.length, "trim")])
    spans = [(a, b, name) for a, b, name in spans if b - a > EPS]
    require(
        abs(sum(b - a for a, b, _ in spans) - board.length) < EPS,
        f"{board.id} strip {lane_number} crosscut dimension chain does not match the stock length",
    )

    sheet.text(ox - 9, axis + 0.9, f"STRIP {lane_number:02d}", 2.75, "label", "end")
    sheet.line(ox, axis, ox + board.length * scale, axis, "dim")
    for edge in [0, *(b for _, b, _ in spans)]:
        x = ox + edge * scale
        sheet.line(x, axis - 2, x, axis + 1.1, "dim")

    labels = []
    right_of_label = ox - 6
    for a, b, name in spans:
        center = ox + (a + b) * scale / 2
        label = f"{f(b - a)} {name}" if name else f(b - a)
        font = 2.8 if name else 3.5
        half_width = 0.31 * font * len(label) + 1.45
        label_x = max(center, right_of_label + half_width)
        labels.append((center, label_x, half_width, label, font))
        right_of_label = label_x + half_width
    right_edge = sheet.width - 10
    for center, label_x, half_width, label, font in reversed(labels):
        label_x = min(label_x, right_edge - half_width)
        right_edge = label_x - half_width
        if abs(label_x - center) > EPS:
            sheet.line(center, axis, label_x, axis + 2.6, "dim")
        sheet.text(label_x, axis + 5.7, label, font, "label", "middle")


def board_sheet(board, stock, fingerprint, folder):
    sheet = Sheet(
        f"{board.id} · Board cutting plan",
        "Grain runs along the original board length.",
        board.id,
        fingerprint,
        (420, 297),
    )
    kerf = stock["kerf"]
    ox, oy = (62 if board.lanes else 26), 52
    diagram_height = max(26, 92 - 18 * max(0, len(board.lanes) - 2))
    scale = min((394 - ox) / board.length, diagram_height / board.width)

    def rect(x, y, w, h, style):
        sheet.rect(ox + x * scale, oy + y * scale, w * scale, h * scale, style)

    def sizes(x, y, w, h, thickness, name, max_font):
        dimensions = f"{f(w)} × {f(h)} × {f(thickness)}"
        x_center, y_center = ox + (x + w / 2) * scale, oy + (y + h / 2) * scale
        font = min(
            max_font,
            (w * scale - 2) / (0.67 * max(len(dimensions), len(name))),
            h * scale / 2.7,
        )
        if font >= 2:
            sheet.text(
                x_center, y_center - font * 0.45, name, font * 0.87, "label", "middle"
            )
            sheet.text(
                x_center, y_center + font * 0.8, dimensions, font, "title", "middle"
            )

    length, width, thickness = board.length, board.width, board.thickness
    sheet.text(
        ox,
        36,
        f"ORIGINAL  {f(length)} × {f(width)} × {f(thickness)}"
        f"     KERF  {f(kerf)}     TRIM  X {f(board.trim_x)} / Y {f(board.trim_y)}",
        3.2,
        "label",
    )
    sheet.text(
        ox,
        43,
        "X = 0 at left end  /  Y = 0 at upper long edge  /  grain →"
        "     Blank sizes shown as length × width × thickness (mm)",
        3,
        "note",
    )
    rect(0, 0, length, width, "blank")
    if board.lanes:
        rect(0, 0, length, board.trim_y, "trim")
        rect(0, width - board.trim_y, length, board.trim_y, "trim")
        rect(0, 0, board.trim_x, width, "trim")
        rect(length - board.trim_x, 0, board.trim_x, width, "trim")
    reusable = []
    for lane_num, lane in enumerate(board.lanes, 1):
        y = lane.y
        rect(0, y + lane.width, length, kerf, "kerf")
        for entry in lane.parts:
            x = entry.x
            blank_length, blank_width, blank_thickness = entry.piece.blank
            rect(x, y, blank_length, blank_width, "part")
            rect(x + blank_length, y, kerf, blank_width, "kerf")
            sizes(x, y, blank_length, blank_width, blank_thickness, entry.piece.id, 4.6)
        for a, b in leftovers(board, lane, stock):
            rect(a, y, b - a, lane.width, "saved")
            sizes(a, y, b - a, lane.width, thickness, "OFFCUT", 3.65)
            reusable.append(
                f"Strip {lane_num:02d}  X {f(a)}–{f(b)}  "
                f"({f(b - a)} × {f(lane.width)} × {f(thickness)})"
            )
    for x, y, damaged_length, damaged_width in board.defects:
        rect(x, y, damaged_length, damaged_width, "defect")
    sheet.dimension((ox, oy), (ox + length * scale, oy), -5, f(length))
    sheet.dimension((ox, oy), (ox, oy + width * scale), 19 - ox, f(width), True)
    top = 151
    if board.lanes:
        rip_dimensions(sheet, board, kerf, ox, oy, scale)
        board_bottom = oy + width * scale
        sheet.text(18, board_bottom + 6, "CROSSCUT LENGTHS", 2.8, "label")
        for i, lane in enumerate(board.lanes, 1):
            cut_axis = board_bottom + 12 + (i - 1) * 12
            crosscut_dimensions(sheet, board, lane, i, kerf, ox, cut_axis, scale)
        top = max(top, cut_axis + 16)

    sheet.text(18, top, "RIP FIRST · FROM ORIGINAL Y DATUM", 3.2, "label")
    sheet.text(176, top, "CROSSCUT EACH STRIP · FROM ORIGINAL X DATUM", 3.2, "label")
    sheet.text(
        18, top + 6, "Retained strip edges. Rip kerf goes after the upper value.", 2.85
    )
    sheet.text(
        176, top + 6, "Cut to both listed edges. Keep kerf outside each blank.", 2.85
    )
    for i, lane in enumerate(board.lanes, 1):
        sheet.text(
            18,
            top + 6 + i * 5,
            f"Strip {i:02d}   Y {f(lane.y)}–{f(lane.y + lane.width)}",
            2.9,
        )
        entries = [
            f"{a.piece.id}  {f(a.x)}–{f(a.x + a.piece.blank[0])}" for a in lane.parts
        ]
        sheet.text(
            176, top + 6 + i * 5, f"Strip {i:02d}   " + "     /     ".join(entries), 2.9
        )
    if not board.lanes:
        sheet.text(18, top + 13, "Reserve board whole. No cuts assigned.", 3)
    offcut_top = max(191, top + 16 + len(board.lanes) * 5)
    sheet.text(18, offcut_top, "RETAINABLE FULL-WIDTH OFFCUTS", 3.2, "label")
    if not reusable:
        sheet.text(18, offcut_top + 6, "No separate strip offcut listed.", 2.9)
    for i, item in enumerate(reusable):
        sheet.text(18 + (i // 5) * 175, offcut_top + 6 + (i % 5) * 4.5, item, 2.8)
    if board.lanes:
        lane = board.lanes[-1]
        edge = lane.y + lane.width + kerf
        if width - board.trim_y - edge > EPS:
            sheet.text(
                18,
                235,
                f"Unallocated edge strip after last rip   Y {f(edge)}–{f(width - board.trim_y)}."
                " Inspect before reusing.",
                2.85,
            )
    sheet.text(
        18,
        247,
        "Green = required blank    Yellow = clean offcut candidate    Gray = trim"
        "    Dark = kerf    Red = mapped damage",
        2.9,
    )
    sheet.text(
        18,
        255,
        f"Blank placement reserves {f(stock['defect_margin'])} around mapped defects. "
        "Inspect cut paths for embedded metal before cutting.",
        2.9,
    )
    sheet.text(
        18,
        263,
        "Defect survey marked complete."
        if stock["survey_complete"]
        else "Defect survey pending. Blank locations use nominal stock measurements.",
        3,
        "label",
    )
    sheet.write(folder / f"{board.id}.svg")
