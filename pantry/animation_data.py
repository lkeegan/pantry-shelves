"""Export the exact part faces and cut coordinates for the workshop video."""

import argparse
from dataclasses import asdict
import hashlib
import json
from pathlib import Path

from cad import box, solid
from design import design, require
from stock import cut_plan


def mesh(shape):
    faces = []
    for face in shape.Faces:
        require(len(face.Wires) == 1, "Workshop mesh expects single-boundary faces")
        u1, u2, v1, v2 = face.ParameterRange
        normal = face.normalAt((u1 + u2) / 2, (v1 + v2) / 2)
        vertices = [tuple(vertex.Point) for vertex in face.OuterWire.OrderedVertexes]
        faces.append((tuple(normal), vertices))
    return faces


def serialize(piece):
    return {**asdict(piece), "mesh": mesh(solid(piece))}


def slices(upright, cut):
    """Two illustrative sweeps of the nominal housing envelope, from shallow to final."""
    frames = []
    for pass_index in range(2):
        for index in range(13):
            housing_depth, run, width = cut.size
            depth = housing_depth * (pass_index + 1) / 2
            cut_length = run * index / 12
            work = box(upright.size)
            x, y, z = cut.origin
            if pass_index:
                work = work.cut(
                    box((housing_depth / 2, run, width), (x + housing_depth / 2, y, z))
                )
            if cut_length:
                work = work.cut(
                    box((depth, cut_length, width), (x + housing_depth - depth, y, z))
                )
            frames.append(mesh(work.removeSplitter()))
    return frames


def animation_data(config_file):
    raw = config_file.read_bytes()
    config = json.loads(raw)
    units = design(config)
    pieces = [p for unit in units for p in unit.pieces]
    boards, _ = cut_plan(config, pieces)
    board = next(
        (
            b
            for b in boards
            if b.id == "B06" and len(b.lanes) >= 2 and len(b.lanes[0].parts) >= 2
        ),
        None,
    )
    if board is None:
        board = next(
            (b for b in boards if len(b.lanes) >= 2 and len(b.lanes[0].parts) >= 2),
            None,
        )
    require(
        board is not None,
        "The video needs a board with two rip strips and two crosscuts on the first strip",
    )
    upright, dado = next(
        (p, c)
        for p in pieces
        if p.grain == 2
        for c in p.cuts
        if c.name == "Housing" and c.origin[0] > 0
    )
    shelf = next(p for p in pieces if p.role == "Shelf")
    # Select the first housing near the middle of the upright face if the outermost
    # upright is on the same face. Match the sample's identified cut in the drawings.
    requested = next((p for p in pieces if p.id == "L-U02"), None)
    if requested:
        chosen = next(
            (c for c in requested.cuts if c.name == "Housing" and c.origin[0] > 0), None
        )
        if chosen:
            upright, dado = requested, chosen
    cap = units[0].top
    tall = next((unit for unit in units if unit.support == "floor"), units[-1])
    end_leg = tall.uprights[-1]
    leg_box = min(56, end_leg.size[2])
    cap_box = min(86, tall.top.size[0])
    end_panel_mesh = solid(tall.top).common(
        box((cap_box, tall.depth, tall.top.size[2]), (tall.width - cap_box, 0, 0))
    )
    end_leg_mesh = solid(end_leg).common(
        box((end_leg.size[0], tall.depth, leg_box), (0, 0, end_leg.size[2] - leg_box))
    )
    return {
        "revision": hashlib.sha256(raw).hexdigest()[:12],
        "units": [
            {
                "id": u.id,
                "name": u.name,
                "support": u.support,
                "width": u.width,
                "height": u.height,
                "depth": u.depth,
                "x": u.x,
                "pieces": [serialize(piece) for piece in u.pieces],
            }
            for u in units
        ],
        "board": {
            "id": board.id,
            "length": board.length,
            "width": board.width,
            "thickness": board.thickness,
            "trim_x": board.trim_x,
            "trim_y": board.trim_y,
            "kerf": config["stock"]["kerf"],
            "lanes": [
                {
                    "y": lane.y,
                    "width": lane.width,
                    "parts": [
                        {"id": a.piece.id, "x": a.x, "length": a.piece.blank[0]}
                        for a in lane.parts
                    ],
                }
                for lane in board.lanes
            ],
        },
        "upright": {
            **serialize(upright),
            "dado": asdict(dado),
            "passes": slices(upright, dado),
        },
        "shelf": serialize(shelf),
        "cap": serialize(cap),
        "top_joint": {
            "panel_id": tall.top.id,
            "leg_id": end_leg.id,
            "panel_end": mesh(end_panel_mesh),
            "leg_tip": mesh(end_leg_mesh),
        },
        "chamfer": config["joinery"]["chamfer"],
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--params", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.write_text(
        json.dumps(animation_data(args.params), separators=(",", ":"))
    )
