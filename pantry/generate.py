import argparse
import csv
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import xml.etree.ElementTree as ET

from cad import App, export_models, solid, validate_unit
from design import design, require
from drawings import assembly_sheet, board_sheet, explosion_sheet, machining_sheet
from stock import cut_plan, leftovers
from structure import write_structure

ROOT = Path(__file__).resolve().parents[1]


def csv_file(path, fields, records):
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(fields)
        writer.writerows(records)


def supply_label(piece):
    return (
        "Purchase batten stock"
        if "batten" in piece.role
        else "Reclaimed stock shortage"
    )


def shelf_key(piece):
    def dimensions(values):
        return tuple(round(value, 6) for value in values)

    return (
        piece.grain,
        dimensions(piece.size),
        tuple(
            sorted(
                (cut.name, dimensions(cut.origin), dimensions(cut.size))
                for cut in piece.cuts
            )
        ),
        tuple(
            sorted(
                (b.axis, b.inward, dimensions((b.start, b.end, b.edge, b.size)))
                for b in piece.bevels
            )
        ),
    )


def write_tables(path, units, pieces, boards, plan, config, fingerprint, drawing_ids):
    def row(p):
        allocation = plan.get(p.id)
        status = "Reclaimed allocation" if allocation else supply_label(p)
        stock = (
            [allocation.board, allocation.lane, allocation.x, allocation.y]
            if allocation
            else [""] * 4
        )
        return (
            p.id,
            p.role,
            *(round(x, 6) for x in p.blank),
            *stock,
            status,
            drawing_ids[p.id],
            fingerprint[:12],
        )

    csv_file(
        path / "cut-list.csv",
        (
            "piece_id",
            "description",
            "grain_length_mm",
            "width_mm",
            "thickness_mm",
            "board_id",
            "rip_strip",
            "stock_x_mm",
            "stock_y_mm",
            "status",
            "machining_sheet",
            "revision",
        ),
        (row(p) for p in pieces),
    )
    rows = [
        (
            p.id,
            p.role,
            1,
            "×".join(f"{v:g}" for v in p.blank),
            plan[p.id].board if p.id in plan else supply_label(p),
        )
        for p in pieces
    ]
    rows.extend(
        [
            (
                "GLUE",
                "Wood adhesive for housings",
                "TBD",
                "Per verified adhesive system",
                "Select after timber survey",
            ),
        ]
    )
    if any(unit.support == "wall" for unit in units):
        rows.extend(
            [
                (
                    "CASE-TO-BAT",
                    "Concealed carcass-to-batten fixings",
                    "TBD",
                    "Pending connection design",
                    "Not specified",
                ),
                (
                    "WALL",
                    "Batten-to-wall anchors",
                    "TBD",
                    "Pending substrate verification",
                    "Not specified",
                ),
            ]
        )
    for unit in units:
        if unit.support == "floor":
            if unit.battens:
                rows.extend(
                    [
                        (
                            f"{unit.id}-CASE-TO-BAT",
                            "Concealed carcass-to-anti-tip-batten fixings",
                            "TBD",
                            "Pending connection design",
                            "Specification pending",
                        ),
                        (
                            f"{unit.id}-BAT-TO-WALL",
                            "Anti-tip batten wall screws and anchors",
                            "TBD",
                            "Pending substrate verification",
                            "Specification pending",
                        ),
                    ]
                )
            else:
                rows.append(
                    (
                        f"{unit.id}-RESTRAINT",
                        "Concealed upper anti-tip restraint and fixing",
                        "TBD",
                        "Pending connection and substrate design",
                        "Specification pending",
                    )
                )
    csv_file(
        path / "bom.csv",
        (
            "item_id",
            "description",
            "quantity",
            "dimensions_mm_or_specification",
            "supply",
        ),
        rows,
    )
    csv_file(
        path / "stock-shortages.csv",
        (
            "piece_id",
            "description",
            "grain_length_mm",
            "width_mm",
            "thickness_mm",
            "supply",
        ),
        ((p.id, p.role, *p.blank, supply_label(p)) for p in pieces if p.id not in plan),
    )
    stock = config["stock"]
    csv_file(
        path / "offcuts.csv",
        (
            "source",
            "strip",
            "x_start_mm",
            "y_start_mm",
            "grain_length_mm",
            "width_mm",
            "thickness_mm",
            "classification",
        ),
        [
            (
                b.id,
                i,
                round(lo, 6),
                lane.y,
                round(hi - lo, 6),
                lane.width,
                b.thickness,
                "strip offcut",
            )
            for b in boards
            for i, lane in enumerate(b.lanes, 1)
            for lo, hi in leftovers(b, lane, stock)
        ]
        + [
            (b.id, "", 0, 0, b.length, b.width, b.thickness, "whole reserve board")
            for b in boards
            if not b.lanes
        ],
    )
    with (path / "cut-list.csv").open(newline="", encoding="utf-8") as file:
        entries = list(csv.DictReader(file))
    require(len(entries) == len(pieces), "Cut-list count mismatch")
    for item, p in zip(entries, pieces):
        require(
            item["piece_id"] == p.id
            and item["machining_sheet"] == drawing_ids[p.id]
            and tuple(
                float(item[k]) for k in ("grain_length_mm", "width_mm", "thickness_mm")
            )
            == tuple(round(v, 6) for v in p.blank)
            and item["board_id"] == (plan[p.id].board if p.id in plan else ""),
            f"Cut list differs from CAD or the stock assignment for {p.id}",
        )


def printable(out, folder, sheets):
    files = sorted(folder.glob("*.svg"))
    require(files, f"No drawings for {folder.name}")
    for svg in files:
        require(ET.parse(svg).getroot().tag.endswith("}svg"), f"Invalid SVG {svg.name}")
        result = subprocess.run(
            [
                "inkscape",
                str(svg),
                "--export-type=pdf",
                f"--export-filename={sheets / (svg.stem + '.pdf')}",
            ],
            env={**os.environ, "XDG_CONFIG_HOME": str(sheets)},
            capture_output=True,
            text=True,
        )
        require(
            result.returncode == 0, f"PDF export failed for {svg.name}\n{result.stderr}"
        )
    pdfs = [str(sheets / (svg.stem + ".pdf")) for svg in files]
    if len(pdfs) == 1:
        shutil.copyfile(pdfs[0], out)
    else:
        subprocess.run(["pdfunite", *pdfs, str(out)], check=True)


def generate(config_file, out):
    raw = config_file.read_bytes()
    checksum = hashlib.sha256(raw).hexdigest()
    config = json.loads(raw)
    units = design(config)
    pieces = [p for u in units for p in u.pieces]
    require(
        len(set(p.id for p in pieces)) == len(pieces), "Duplicate physical piece ID"
    )
    solids = {piece.id: solid(piece) for piece in pieces}
    machining = {}
    for piece in pieces:
        key = shelf_key(piece) if piece.role == "Shelf" else piece.id
        machining.setdefault(key, []).append(piece)
    drawing_ids = {
        piece.id: group[0].id for group in machining.values() for piece in group
    }
    joints = sum(validate_unit(unit, solids, config) for unit in units)
    boards, plan = cut_plan(config, pieces)
    out.mkdir(parents=True, exist_ok=False)
    groups = {name: out / "svg" / name for name in ("assembly", "machining", "cutting")}
    for directory in groups.values():
        directory.mkdir(parents=True)
    export_models(units, solids, out, checksum, plan, config["layout_gap"])
    for u in units:
        assembly_sheet(u, solids, checksum, groups["assembly"])
        explosion_sheet(u, solids, checksum, groups["assembly"])
    floor_joints = {
        p.id: (u.top, u.uprights[0])
        for u in units
        if u.support == "floor" and len(u.uprights) == 2
        for p in [u.top, *u.uprights]
    }
    for group in machining.values():
        p = group[0]
        name = plan[p.id].board if p.id in plan else supply_label(p)
        machining_sheet(
            group,
            solids[p.id],
            checksum,
            groups["machining"],
            name,
            floor_joints.get(p.id),
        )
    for b in boards:
        board_sheet(b, config["stock"], checksum, groups["cutting"])
    require(
        all(
            (groups["machining"] / f"{key}.svg").exists()
            for key in set(drawing_ids.values())
        )
        and all((groups["cutting"] / f"{b.id}.svg").exists() for b in boards),
        "Missing part machining drawing or stock diagram",
    )
    write_tables(out, units, pieces, boards, plan, config, checksum, drawing_ids)
    write_structure(
        out / "structural-calculations.txt", units, solids, config, checksum
    )
    with tempfile.TemporaryDirectory(prefix="pantry-pdf-") as temp:
        for name, folder in groups.items():
            printable(out / f"{name}.pdf", folder, Path(temp))
    (out / "parameters.json").write_bytes(raw)
    missing = [p.id for p in pieces if p.id not in plan]
    (out / "validation.txt").write_text(
        "\n".join(
            [
                "PRELIMINARY | Geometric and document validation passed.",
                f"Parameter SHA256 {checksum}",
                f"FreeCAD {'.'.join(App.Version()[:3])}",
                f"{len(pieces)} unique physical pieces; {joints} solid housing fits.",
                f"{len(machining)} machining drawings. Identical shelves share one drawing ID.",
                "CAD validity, blank extents, removed volumes, seated joint volumes and width clearance.",
                "Interference checks for installed and exploded layouts; sampled rear shelf / vertical cap paths.",
                "Assembled envelope and front projection extent for both support configurations.",
                "Floor-plane bearing and rear restraint batten contact with top panel.",
                "Native and STEP round trips checked object counts, solid volumes and bounds.",
                "Cut-list dimensions, drawing IDs, board assignment, grain, trim, kerf and mapped defect clearance.",
                f"{len(boards)} stock sheets, including reserves. {len(plan)} blanks assigned.",
                f"Unallocated pieces ({len(missing)})  " + ", ".join(missing),
                f"Board survey complete  {config['stock']['survey_complete']}",
                "Structural capacities, installation and real material remain unverified.",
            ]
        )
        + "\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Generate the complete preliminary FreeCAD project."
    )
    parser.add_argument("--params", type=Path, default=ROOT / "parameters.json")
    parser.add_argument("--output", type=Path, default=ROOT / "output")
    args = parser.parse_args()
    args.params, args.output = args.params.resolve(), args.output.resolve()
    require(
        not args.output.exists(),
        f"Output already exists: {args.output}. Choose a new directory.",
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(
        prefix=".pantry-build-", dir=args.output.parent
    ) as temp:
        stage = Path(temp) / "package"
        generate(args.params, stage)
        stage.rename(args.output)
    print(f"Generated {args.output}")
