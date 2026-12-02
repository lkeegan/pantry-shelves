import FreeCAD as App
import Import
import Part
import TechDraw

from design import EPS, require

V = App.Vector


def box(size, origin=(0, 0, 0)):
    return Part.makeBox(*size, V(*origin))


def wedge(piece, bevel):
    axis = bevel.axis
    other = 2 - axis
    side = [0, piece.size[1], 0]
    side[axis], side[other] = bevel.start, bevel.edge
    front = side.copy()
    front[other] += bevel.inward * bevel.size
    inside = side.copy()
    inside[1] -= bevel.size
    pts = [V(*p) for p in (side, front, inside, side)]
    along = [0, 0, 0]
    along[axis] = bevel.end - bevel.start
    return Part.Face(Part.makePolygon(pts)).extrude(V(*along))


def solid(piece):
    blank = box(piece.size)
    cutters = [box(c.size, c.origin) for c in piece.cuts]
    cutters.extend(wedge(piece, bevel) for bevel in piece.bevels)
    # This also detects intersecting housings, invalid chamfer segments and out-of-blank cuts.
    expected = blank.Volume - sum(c.Volume for c in cutters)
    result = blank.cut(cutters).removeSplitter() if cutters else blank
    require(
        result.isValid()
        and len(result.Solids) == 1
        and abs(result.Volume - expected) < 1e-3,
        f"{piece.id} invalid or overlapping machining",
    )
    for cutter in cutters:
        require(
            result.common(cutter).Volume < 1e-4, f"{piece.id} has uncleared machining"
        )
    bb = result.BoundBox
    require(
        max(
            abs(a - b) for a, b in zip((bb.XLength, bb.YLength, bb.ZLength), piece.size)
        )
        < EPS,
        f"{piece.id} blank dimensions disagree",
    )
    return result.Solids[0]


def translated(shape, offset):
    shape = shape.copy()
    shape.translate(V(*offset))
    return shape


def offset(piece, x_shift, exploded):
    return tuple(
        a + b + (x_shift if i == 0 else 0)
        for i, (a, b) in enumerate(
            zip(piece.origin, piece.explosion if exploded else (0, 0, 0))
        )
    )


def check_overlap(first, second, message):
    if first.BoundBox.intersect(second.BoundBox):
        require(first.common(second).Volume < 1e-4, message)


def validate_unit(unit, solids, config):
    assembled = {p.id: translated(solids[p.id], p.origin) for p in unit.pieces}
    exploded = {
        p.id: translated(
            solids[p.id], tuple(a + b for a, b in zip(p.origin, p.explosion))
        )
        for p in unit.pieces
    }
    for label, geometry in [("assembled", assembled), ("exploded", exploded)]:
        for i, p in enumerate(unit.pieces):
            for q in unit.pieces[:i]:
                check_overlap(
                    geometry[p.id], geometry[q.id], f"{label} collision {p.id} / {q.id}"
                )
    bounds = Part.makeCompound(list(assembled.values())).BoundBox
    bat = unit.external_batten_height
    require(
        all(
            abs(a - b) < EPS
            for a, b in zip(
                (
                    bounds.XMin,
                    bounds.YMin,
                    bounds.ZMin,
                    bounds.XMax,
                    bounds.YMax,
                    bounds.ZMax,
                ),
                (0, 0, -bat, unit.width, unit.depth, unit.height + bat),
            )
        ),
        f"{unit.id} envelope mismatch",
    )
    j = config["joinery"]
    by_id = {p.id: p for p in unit.pieces}
    joints = 0
    for receiver in unit.pieces:
        for cut in (c for c in receiver.cuts if c.name == "Housing"):
            male = by_id[cut.mate]
            axis = 0 if receiver.grain == 2 else 2
            face = 2 - axis
            narrow = male.size[face]
            expect = (
                j["depth"]
                * (unit.depth - j["front_stop"] - j["stop_clearance"])
                * narrow
            )
            global_origin = tuple(a + b for a, b in zip(receiver.origin, cut.origin))
            receiver_blank = box(receiver.size, receiver.origin)
            housing = box(cut.size, global_origin)
            male_shape = assembled[male.id]
            require(
                abs(housing.common(male_shape).Volume - expect) < 1e-4
                and abs(receiver_blank.common(male_shape).Volume - expect) < 1e-4
                and abs(cut.size[face] - narrow - j["width_clearance"]) < EPS,
                f"Incorrect housing fit {receiver.id} / {male.id}",
            )
            joints += 1

    # Square rear-open profiles have constant cross section until their front stops.
    # Sample the insertion path as a regression check on the placement directions.
    for column in unit.columns:
        for shelf in column:
            for fraction in (0.25, 0.5, 0.75, 1):
                probe = translated(assembled[shelf.id], (0, -fraction * unit.depth, 0))
                for leg in unit.uprights:
                    check_overlap(
                        probe,
                        assembled[leg.id],
                        f"{shelf.id} rear insertion hits {leg.id}",
                    )
    for cap, sign in ((unit.bottom, -1), (unit.top, 1)):
        if cap is None:
            continue
        for travel in (j["depth"] / 2, j["depth"], unit.depth):
            probe = translated(assembled[cap.id], (0, 0, sign * travel))
            for leg in unit.uprights:
                check_overlap(
                    probe, assembled[leg.id], f"{cap.id} insertion hits {leg.id}"
                )
    if unit.support == "floor":
        feet = [unit.bottom] if unit.bottom else unit.uprights
        for foot in feet:
            require(
                abs(assembled[foot.id].BoundBox.ZMin) < EPS,
                f"{foot.id} misses the floor plane",
            )
        for rail in unit.battens:
            shape = assembled[rail.id]
            top_face = next(
                face
                for face in shape.Faces
                if abs(face.BoundBox.ZMin - shape.BoundBox.ZMax) < EPS
            )
            require(
                abs(shape.BoundBox.YMin) < EPS
                and assembled[unit.top.id].common(top_face).Area > EPS,
                f"{rail.id} misses the rear plane or the top panel",
            )
    return joints


def export_models(units, solids, out, fingerprint, plan, layout_gap):
    def signature(shape):
        bb = shape.BoundBox
        return (bb.XMin, bb.YMin, bb.ZMin, bb.XMax, bb.YMax, bb.ZMax, shape.Volume)

    for exploded in (False, True):
        name = "exploded" if exploded else "assembled"
        doc = App.newDocument(name)
        doc.Label = f"Pantry shelving | {name.capitalize()}"
        info = doc.addObject("App::FeaturePython", "Project")
        info.addProperty(
            "App::PropertyString", "ParameterSHA256"
        ).ParameterSHA256 = fingerprint
        info.addProperty("App::PropertyString", "Status").Status = "Preliminary"
        shapes, features = [], []
        next_left = 0
        for unit in units:
            group = doc.addObject("App::DocumentObjectGroup", f"Unit{unit.id}")
            group.Label = f"{unit.name} unit"
            x_shift = unit.x
            if exploded:
                left = min(p.origin[0] + p.explosion[0] for p in unit.pieces)
                right = max(
                    p.origin[0] + p.explosion[0] + p.size[0] for p in unit.pieces
                )
                x_shift = next_left - left
                next_left = x_shift + right + layout_gap
            for piece in unit.pieces:
                obj = doc.addObject("Part::Feature", piece.id.replace("-", "_"))
                obj.Label = f"{piece.id}  {piece.role}"
                obj.Shape = solids[piece.id].copy()
                obj.Placement.Base = V(*offset(piece, x_shift, exploded))
                obj.addProperty("App::PropertyString", "PieceID").PieceID = piece.id
                obj.addProperty("App::PropertyString", "GrainAxis").GrainAxis = (
                    "Z" if piece.grain == 2 else "X"
                )
                obj.addProperty("App::PropertyString", "Stock").Stock = (
                    plan[piece.id].board if piece.id in plan else "Shortage"
                )
                for key, value in zip(
                    ("BlankLength", "BlankWidth", "BlankThickness"), piece.blank
                ):
                    obj.addProperty("App::PropertyLength", key)
                    setattr(obj, key, value)
                group.addObject(obj)
                features.append(obj)
                shapes.append(obj.Shape)
        for i, shape in enumerate(shapes):
            for j, peer in enumerate(shapes[:i]):
                check_overlap(
                    shape,
                    peer,
                    f"{name} layout collision {features[i].Name}/{features[j].Name}",
                )
        doc.recompute()
        doc.saveAs(str(out / f"{name}.FCStd"))
        Import.export(features, str(out / f"{name}.step"))
        object_names = [obj.Name for obj in features]
        App.closeDocument(doc.Name)

        restored = App.openDocument(str(out / f"{name}.FCStd"))
        saved = [obj for obj in restored.Objects if hasattr(obj, "PieceID")]
        require(len(saved) == len(shapes), f"{name} FCStd object count mismatch")
        for obj, object_name, shape in zip(saved, object_names, shapes):
            require(
                obj.Name == object_name
                and all(
                    abs(a - b) < 1e-4
                    for a, b in zip(signature(obj.Shape), signature(shape))
                ),
                f"{name} FCStd placement or solid mismatch",
            )
        App.closeDocument(restored.Name)
        step = Part.Shape()
        step.read(str(out / f"{name}.step"))
        candidates = [signature(s) for s in step.Solids]
        require(
            len(candidates) == len(shapes) and step.isValid(),
            f"{name} STEP solid count or validity",
        )
        for shape in shapes:
            expected = signature(shape)
            match = next(
                (
                    i
                    for i, candidate in enumerate(candidates)
                    if all(abs(a - b) < 1e-4 for a, b in zip(candidate, expected))
                ),
                None,
            )
            require(
                match is not None, f"{name} STEP round-trip bounds or volume mismatch"
            )
            candidates.pop(match)


FRONT = ((-1, 0, 0), (0, 0, 1))
SIDE = ((0, 1, 0), (0, 0, 1))
TOP = ((-1, 0, 0), (0, -1, 0))
ISO = (V(-1, -1, 0) / 2**0.5, V(1, -1, 2) / 6**0.5)


def project(shape, axes):
    """HLR edges and a matching projection for dimension and callout anchors."""
    right, up = (a if isinstance(a, V) else V(*a) for a in axes)
    normal = right.cross(up)
    matrix = App.Matrix(
        *[v for axis in (right, up, normal) for v in (*axis, 0)], 0, 0, 0, 1
    )
    visible, smooth, hidden, _ = TechDraw.project(
        shape.transformGeometry(matrix), V(0, 0, 1)
    )

    def edges(groups):
        return [
            [(v.Point.x, v.Point.y) for v in edge.Vertexes]
            for group in groups
            for edge in group.Edges
            if len(edge.Vertexes) == 2
        ]

    def project_point(point):
        p = V(*point)
        return right.dot(p), up.dot(p)

    return edges((visible, smooth)), edges((hidden,)), project_point
