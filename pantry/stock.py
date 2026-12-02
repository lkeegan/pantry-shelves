from dataclasses import dataclass, field

from design import EPS, require


@dataclass
class Lane:
    y: float
    width: float
    cursor: float
    parts: list = field(default_factory=list)


@dataclass
class Board:
    id: str
    length: float
    width: float
    thickness: float
    trim_x: float
    trim_y: float
    defects: list
    lanes: list = field(default_factory=list)

    def blocked(self, y, width, margin):
        return sorted(
            (max(0, x - margin), min(self.length, x + length + margin))
            for x, dy, length, damaged_width in self.defects
            if dy - margin < y + width - EPS and dy + damaged_width + margin > y + EPS
        )


@dataclass(frozen=True)
class Allocation:
    piece: object
    board: str
    x: float
    y: float
    lane: int


def inventory(config):
    stock = config["stock"]
    boards = []
    raw = []
    for batch in stock["batches"]:
        for i in range(1, batch["quantity"] + 1):
            code = f"{batch['prefix']}{i:02d}"
            raw.append({"id": code, **batch, **stock["board_overrides"].get(code, {})})
    require(
        set(stock["board_overrides"]) <= {b["id"] for b in raw},
        "An override refers to an unknown original board",
    )
    raw.extend(stock["offcuts"])
    for item in raw:
        board = Board(
            item["id"],
            item["length"],
            item["width"],
            item["thickness"],
            item.get("end_trim", stock["end_trim"]),
            item.get("edge_trim", stock["edge_trim"]),
            item.get("defects", []),
        )
        require(
            board.id.isalnum()
            and board.id not in {b.id for b in boards}
            and min(board.length, board.width, board.thickness) > 0
            and 0 <= 2 * board.trim_x < board.length
            and 0 <= 2 * board.trim_y < board.width,
            f"Invalid stock entry {board.id}",
        )
        for x, y, length, width in board.defects:
            require(
                min(x, y) >= 0
                and min(length, width) > 0
                and x + length <= board.length
                and y + width <= board.width,
                f"Invalid defect rectangle on {board.id}",
            )
        boards.append(board)
    return boards


def fit(board, lane, length, kerf, margin):
    start = lane.cursor
    for lo, hi in board.blocked(lane.y, lane.width, margin):
        if start >= hi - EPS:
            continue
        if start + length <= lo + EPS:
            break
        start = hi
    end = start + length
    if end <= board.length - board.trim_x + EPS and end + kerf <= board.length + EPS:
        return start
    return None


def cut_plan(config, pieces):
    stock = config["stock"]
    kerf, margin = stock["kerf"], stock["defect_margin"]
    require(
        kerf > 0 and min(margin, stock["minimum_saved_offcut"]) >= 0,
        "Invalid saw kerf, defect margin or offcut threshold",
    )
    boards = inventory(config)
    plan = {}
    for piece in sorted(pieces, key=lambda p: (-p.blank[1], -p.blank[0], p.id)):
        length, width, thickness = piece.blank
        best = None
        for board in boards:
            if abs(board.thickness - thickness) > EPS:
                continue
            y = (
                board.lanes[-1].y + board.lanes[-1].width + kerf
                if board.lanes
                else board.trim_y
            )
            new_lane = Lane(y, width, board.trim_x)
            options = list(enumerate(board.lanes))
            if (
                y + width <= board.width - board.trim_y + EPS
                and y + width + kerf <= board.width + EPS
            ):
                options.append((len(board.lanes), new_lane))
            for index, lane in options:
                if abs(lane.width - width) > EPS:
                    continue
                x = fit(board, lane, length, kerf, margin)
                if x is None:
                    continue
                score = (
                    lane is new_lane,
                    not board.lanes,
                    board.length - x - length,
                    board.id,
                    index,
                )
                if best is None or score < best[0]:
                    best = score, board, index, lane, x
        if best is not None:
            _, board, index, lane, x = best
            if index == len(board.lanes):
                board.lanes.append(lane)
            entry = Allocation(piece, board.id, x, lane.y, index + 1)
            plan[piece.id] = entry
            lane.parts.append(entry)
            lane.cursor = x + length + kerf
    validate_stock(boards, plan, stock)
    return boards, plan


def validate_stock(boards, plan, stock):
    seen = set()
    kerf = stock["kerf"]
    for board in boards:
        y = board.trim_y
        for index, lane in enumerate(board.lanes, 1):
            require(
                abs(lane.y - y) < EPS
                and lane.width + y <= board.width - board.trim_y + EPS
                and lane.width + y + kerf <= board.width + EPS,
                f"{board.id} rip or trim overlap",
            )
            x = board.trim_x
            for entry in lane.parts:
                length, width, thickness = entry.piece.blank
                require(
                    abs(width - lane.width) < EPS
                    and abs(thickness - board.thickness) < EPS,
                    f"{entry.piece.id} does not match the strip",
                )
                require(
                    entry.x >= x - EPS
                    and entry.x + length <= board.length - board.trim_x + EPS
                    and entry.x + length + kerf <= board.length + EPS
                    and entry.lane == index
                    and entry.board == board.id
                    and abs(entry.y - y) < EPS,
                    f"{entry.piece.id} crosses a saw cut or trim",
                )
                require(
                    all(
                        entry.x + length <= lo + EPS or entry.x >= hi - EPS
                        for lo, hi in board.blocked(y, width, stock["defect_margin"])
                    ),
                    f"{entry.piece.id} intersects a defect",
                )
                require(
                    entry.piece.id not in seen and plan[entry.piece.id] is entry,
                    f"Repeated or inconsistent stock assignment for {entry.piece.id}",
                )
                seen.add(entry.piece.id)
                x = entry.x + length + kerf
            y += lane.width + kerf
    require(seen == set(plan), "Stock assignment completeness mismatch")


def leftovers(board, lane, stock):
    """Clean full-strip rectangles with trim and separation kerf reserved."""
    min_length, kerf = stock["minimum_saved_offcut"], stock["kerf"]
    if not lane.parts:
        return
    start = board.trim_x
    for entry in lane.parts:
        end = entry.x - kerf
        yield from clean_ranges(board, lane, stock, start, end, min_length)
        start = entry.x + entry.piece.blank[0] + kerf
    yield from clean_ranges(
        board,
        lane,
        stock,
        start,
        min(board.length - board.trim_x, board.length - kerf),
        min_length,
    )


def clean_ranges(board, lane, stock, start, end, min_length):
    kerf = stock["kerf"]
    for lo, hi in board.blocked(lane.y, lane.width, stock["defect_margin"]):
        if lo > end:
            break
        clean_end = min(end, lo - kerf)
        if clean_end - start >= min_length:
            yield start, clean_end
        start = max(start, hi + kerf)
    if end - start >= min_length:
        yield start, end
