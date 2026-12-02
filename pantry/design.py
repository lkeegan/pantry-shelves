from dataclasses import dataclass, field
import math
import re

EPS = 1e-6


def require(condition, message):
    if not condition:
        raise ValueError(message)


@dataclass(frozen=True)
class Cut:
    name: str
    origin: tuple
    size: tuple
    mate: str


@dataclass(frozen=True)
class Bevel:
    axis: int
    start: float
    end: float
    edge: float
    inward: int
    size: float


@dataclass
class Piece:
    id: str
    role: str
    size: tuple
    origin: tuple
    explosion: tuple
    grain: int = 0
    cuts: list = field(default_factory=list)
    bevels: list = field(default_factory=list)

    @property
    def blank(self):
        x, y, z = self.size
        return (z, y, x) if self.grain == 2 else (x, y, z)


@dataclass
class Unit:
    id: str
    name: str
    support: str
    width: float
    height: float
    depth: float
    x: float
    uprights: list
    bottom: Piece | None
    top: Piece
    columns: list
    battens: list

    @property
    def caps(self):
        return [self.bottom, self.top] if self.bottom else [self.top]

    @property
    def external_batten_height(self):
        if self.support != "wall":
            return 0
        return self.battens[0].size[2] if self.battens else 0

    @property
    def pieces(self):
        return (
            self.uprights
            + self.caps
            + [p for col in self.columns for p in col]
            + self.battens
        )


def front_bevel(piece, axis, edge, inward, spans, config):
    amount, margin = config["chamfer"], config["chamfer_end_margin"]
    if amount == 0:
        return
    for lo, hi in spans:
        if hi - lo > 2 * margin + EPS:
            piece.bevels.append(
                Bevel(axis, lo + margin, hi - margin, edge, inward, amount)
            )


def spaces(start, end, occupied):
    for lo, hi in sorted(occupied):
        if lo > start:
            yield start, lo
        start = max(start, hi)
    if end > start:
        yield start, end


def design(config):
    depth = config["depth"]
    j, exp = config["joinery"], config["exploded"]
    d, stop = j["depth"], j["front_stop"]
    wgap, sgap = j["width_clearance"], j["stop_clearance"]
    ch, margin = j["chamfer"], j["chamfer_end_margin"]
    bat = config["batten"]["section"]
    inset = config["batten"]["end_inset"]
    require(
        0 < d and 0 <= wgap < d and 0 <= sgap < d, "Invalid housing depth or clearances"
    )
    require(
        0 <= ch < stop < depth - sgap and margin >= ch, "Invalid front stop or chamfer"
    )
    require(0 < bat <= depth and inset >= 0, "Invalid batten dimensions")
    require(
        config["layout_gap"] >= 0 and min(exp.values()) > 0,
        "Invalid model layout offsets",
    )

    units, layout_x = [], 0
    for u in config["units"]:
        code, width, height = u["id"], u["width"], u["height"]
        support = u.get("support", "wall")
        require(support in ("wall", "floor"), f"{code}: support must be wall or floor")
        restraint = u.get("upper_restraint_batten", False)
        require(
            isinstance(restraint, bool) and (not restraint or support == "floor"),
            f"{code}: upper_restraint_batten applies to floor support",
        )
        has_bottom = u.get("bottom_panel", True)
        require(
            isinstance(has_bottom, bool) and (has_bottom or support == "floor"),
            f"{code}: a wall-supported unit requires a bottom_panel",
        )
        require(
            re.fullmatch(r"[A-Z][A-Z0-9]*", code) and code not in {p.id for p in units},
            f"Invalid or repeated unit ID {code}",
        )
        upright, cap, shelf = (
            u[name]
            for name in ("upright_thickness", "cap_thickness", "shelf_thickness")
        )
        weights, levels = u["column_weights"], u["shelf_bottoms"]
        n = len(levels)
        clear = width - (n + 1) * upright
        require(
            n == len(weights) and n >= 1 and min(weights) > 0 and clear > 0,
            f"{code} has invalid column widths",
        )
        require(
            upright > 2 * d
            and cap > d
            and min(cap, shelf, upright) > 2 * ch
            and height > 2 * cap,
            f"{code} has invalid thicknesses",
        )
        require(
            support == "floor" or 2 * inset < width, f"{code} has invalid batten inset"
        )
        x_positions = [0]
        for weight in weights:
            x_positions.append(
                x_positions[-1] + upright + clear * weight / sum(weights)
            )
        x_positions[-1] = width - upright
        x_shift = [(i - n / 2) * exp["horizontal"] for i in range(n + 1)]
        leg_start = cap - d if has_bottom else 0
        leg_length = height - (cap - d) - leg_start
        rear_stop = depth - stop
        notch_start = rear_stop - sgap
        legs = [
            Piece(
                f"{code}-U{i + 1:02d}",
                "Upright",
                (upright, depth, leg_length),
                (x, 0, leg_start),
                (shift, 0, 0),
                grain=2,
            )
            for i, (x, shift) in enumerate(zip(x_positions, x_shift))
        ]
        bottom = (
            Piece(
                f"{code}-CB",
                "Bottom panel",
                (width, depth, cap),
                (0, 0, 0),
                (0, 0, -exp["vertical"]),
            )
            if has_bottom
            else None
        )
        top = Piece(
            f"{code}-CT",
            "Top panel",
            (width, depth, cap),
            (0, 0, height - cap),
            (0, 0, exp["vertical"]),
        )
        for leg in legs:
            x = leg.origin[0]
            # End housings are flush outboard. All width clearance lies inboard there.
            lo = max(0, min(x - wgap / 2, width - upright - wgap))
            for panel, cut_z, notch_z in [
                (bottom, cap - d, 0),
                (top, 0, leg_length - d),
            ]:
                if panel is None:
                    continue
                panel.cuts.append(
                    Cut(
                        "Housing",
                        (lo, 0, cut_z),
                        (upright + wgap, rear_stop, d),
                        leg.id,
                    )
                )
                leg.cuts.append(
                    Cut(
                        "End notch",
                        (0, notch_start, notch_z),
                        (upright, depth - notch_start, d),
                        panel.id,
                    )
                )

        columns = []
        for i, shelves_at in enumerate(levels):
            a, b = x_positions[i] + upright, x_positions[i + 1]
            require(b - a > 2 * margin + EPS, f"{code} column {i + 1} is too narrow")
            previous = cap if bottom else 0
            column = []
            for k, z in enumerate(shelves_at, 1):
                require(
                    previous < z - EPS and z + shelf + wgap < height - cap - EPS,
                    f"{code} column {i + 1} shelf {k} overlaps a shelf or cap",
                )
                previous = z + shelf + wgap
                length = b - a + 2 * d
                item = Piece(
                    f"{code}-S{i + 1:02d}-{k:02d}",
                    "Shelf",
                    (length, depth, shelf),
                    (a - d, 0, z),
                    ((x_shift[i] + x_shift[i + 1]) / 2, exp["shelf_forward"], 0),
                )
                for leg, cut_x, notch_x in [
                    (legs[i], upright - d, 0),
                    (legs[i + 1], 0, length - d),
                ]:
                    leg.cuts.append(
                        Cut(
                            "Housing",
                            (cut_x, 0, z - leg_start),
                            (d, rear_stop, shelf + wgap),
                            item.id,
                        )
                    )
                    item.cuts.append(
                        Cut(
                            "End notch",
                            (notch_x, notch_start, 0),
                            (d, depth - notch_start, shelf),
                            leg.id,
                        )
                    )
                for edge, inward in [(0, 1), (shelf, -1)]:
                    front_bevel(item, 0, edge, inward, [(d, length - d)], j)
                column.append(item)
            columns.append(column)
        for leg in legs:
            for edge, inward in [(0, 1), (upright, -1)]:
                occupied = [
                    (c.origin[2], c.origin[2] + c.size[2])
                    for c in leg.cuts
                    if c.name == "Housing"
                    and abs(
                        (c.origin[0] if edge == 0 else c.origin[0] + c.size[0]) - edge
                    )
                    < EPS
                ]
                front_bevel(
                    leg,
                    2,
                    edge,
                    inward,
                    spaces(d if bottom else 0, leg_length - d, occupied),
                    j,
                )
        openings = [(a + upright, b) for a, b in zip(x_positions, x_positions[1:])]
        for panel, outer, sign in [(bottom, 0, 1), (top, cap, -1)]:
            if panel is None:
                continue
            front_bevel(panel, 0, outer, sign, [(0, width)], j)
            front_bevel(panel, 0, cap - outer, -sign, openings, j)
        battens = []
        if support == "wall":
            battens = [
                Piece(
                    f"{code}-MB",
                    "Lower mounting batten",
                    (width - 2 * inset, bat, bat),
                    (inset, 0, -bat),
                    (0, -exp["batten_back"], -2 * exp["vertical"]),
                ),
                Piece(
                    f"{code}-MT",
                    "Upper mounting batten",
                    (width - 2 * inset, bat, bat),
                    (inset, 0, height),
                    (0, -exp["batten_back"], 2 * exp["vertical"]),
                ),
            ]
        elif restraint:
            batten_bottom = height - cap - bat
            for i, ((left, right), column) in enumerate(zip(openings, columns), 1):
                below = column[-1] if column else bottom
                clearance_base = below.origin[2] + below.size[2] if below else 0
                require(
                    clearance_base <= batten_bottom + EPS,
                    f"{code} bay {i} lacks room for its upper restraint batten",
                )
                part_id = f"{code}-MT" if n == 1 else f"{code}-MT{i:02d}"
                battens.append(
                    Piece(
                        part_id,
                        "Upper anti-tip batten",
                        (right - left, bat, bat),
                        (left, 0, batten_bottom),
                        (
                            (x_shift[i - 1] + x_shift[i]) / 2,
                            -exp["batten_back"],
                            cap + bat + 2 * exp["vertical"],
                        ),
                    )
                )
        units.append(
            Unit(
                code,
                u["name"],
                support,
                width,
                height,
                depth,
                layout_x,
                legs,
                bottom,
                top,
                columns,
                battens,
            )
        )
        layout_x += width + config["layout_gap"]
    require(bool(units), "At least one unit is required")
    for unit in units:
        for piece in unit.pieces:
            require(
                all(
                    math.isfinite(v)
                    for v in (*piece.size, *piece.origin, *piece.explosion)
                ),
                f"Non-finite geometry in {piece.id}",
            )
    return units
