from design import require


def write_structure(path, units, solids, config, fingerprint):
    j, loads = config["joinery"], config["loads"]
    g = loads["gravity_m_s2"]
    pressure = loads["all_surfaces_kg_per_m2"]
    density = loads["assumed_density_kg_m3"]
    modulus = loads["illustrative_E_MPa"]
    ratio = loads["deflection_span_ratio"]
    child = loads["child_kg"] * g
    P = child * loads["child_vertical_multiplier"]
    H = child * loads["child_outward_multiplier"]
    require(
        min(g, density, modulus, ratio) > 0 and min(pressure, child, P, H) >= 0,
        "Invalid load inputs",
    )
    d = j["depth"]
    lines = [
        f"PRELIMINARY STRUCTURAL DEMANDS  |  parameter revision {fingerprint[:12]}",
        "",
        "The results are theoretical demands and illustrative elastic responses. Capacities for",
        "timber, joints, battens, fasteners, masonry and the complete load path remain unverified.",
        "The scenario and multipliers do not establish a child-climb rating.",
        "",
        f"Storage {pressure:g} kg/m² on every shelf, bottom and top simultaneously.",
        f"Self-weight uses CAD volumes and an assumed {density:g} kg/m³. g = {g:g} m/s².",
        f"Child {loads['child_kg']:g} kg. Reference static weight {child:.1f} N. Screening actions",
        f"P = {P:.1f} N downward at the front edge and H = {H:.1f} N outward, simultaneous.",
        "These are sensitivity inputs, with no measured impact, grip or climb force history.",
        "",
        "BEAM AND JOINT METHOD",
        "Each shelf is a simply supported beam over clear span plus one housing insertion depth",
        "(support resultants at mid-insertion). For continuous caps, use upright centrelines and",
        "separate simple spans. Bottom rear bearing and continuous-cap effects are omitted.",
        "A floor-bearing bottom panel, where present, is omitted from the beam table.",
        "q includes uniform storage and plank self-weight, in N/mm. I = b t³/12 and Z = b t²/6.",
        "Moment M = qL²/8 + PL/4 for child at midspan. Stress = M/Z.",
        "Deflection = 5qL⁴/(384EI) + PL³/(48EI). Child eccentricity also creates torsion",
        "at the shelf front. Beam deflection and stress omit torsion and local plate bending.",
        f"E = {modulus:g} MPa is illustrative. E required for L/{ratio:g} is computed by scaling",
        "elastic deflection only. The ratio is an assumed serviceability screening target.",
        "Storage end reaction R = qL/2. At midspan add P/2 to each end. For an end climb,",
        "put all P at the near support as a separate envelope. Bearing = R / (d × contact length).",
        "Nominal average pressure uses the full ledge. The front eccentricity and uneven timber",
        "can substantially increase local stresses. Values omit grain-related crushing/splitting.",
        "Outward shear demand at one end is conservatively all H. Average glue shear demand",
        "on one broad face = H / (d × contact length). If the front stop engages after slip,",
        "its separate average direct bearing demand = H / (d × shelf thickness).",
        "Neither glue nor the stop is assigned a strength or credited as redundant restraint.",
        "",
    ]
    for unit in units:
        loads_by_leg = [0.0] * len(unit.uprights)
        weight, m_y, m_x, payload = 0, 0, 0, 0
        shelves = [p for column in unit.columns for p in column]
        for part in unit.pieces:
            shape = solids[part.id]
            dead = shape.Volume * 1e-9 * density * g
            weight += dead
            m_y += dead * (part.origin[1] + shape.CenterOfMass.y)
            m_x += dead * (part.origin[0] + shape.CenterOfMass.x - unit.width / 2)
        dead_m_y = m_y
        for part in shelves + unit.caps:
            length, depth, _ = part.size
            exposed = length - 2 * d if part in shelves else length
            action = exposed * depth * 1e-6 * pressure * g
            payload += action
            m_y += action * depth / 2
            m_x += action * (part.origin[0] + length / 2 - unit.width / 2)
        lines.extend(
            [
                f"{unit.name.upper()} UNIT",
                f"Carcass {unit.width:g} × {unit.height:g} × {unit.depth:g} mm.",
                "Piece or bay      L mm    q N/mm   σ MPa S/C    δ mm S/C     E req C MPa",
                "S = storage + dead load. C = S + midspan child. E req uses combined load.",
            ]
        )
        joint_rows = []
        shelf_responses = []
        contact_length = unit.depth - j["front_stop"] - j["stop_clearance"]
        max_ecc = 0
        for index, (left, right, col) in enumerate(
            zip(unit.uprights, unit.uprights[1:], unit.columns), 1
        ):
            clear = right.origin[0] - left.origin[0] - left.size[0]
            beam_caps = unit.caps if unit.support == "wall" else [unit.top]
            for part in [*col, *beam_caps]:
                is_shelf = part in col
                span = (
                    clear + d
                    if is_shelf
                    else clear + (left.size[0] + right.size[0]) / 2
                )
                b, t = part.size[1:]
                # Uniform load per unit beam length using the full blank cross-section.
                q = pressure * b * 1e-6 * g + density * b * t * 1e-9 * g
                inertia = b * t**3 / 12
                m0 = q * span**2 / 8
                m = m0 + P * span / 4
                d0 = 5 * q * span**4 / (384 * modulus * inertia)
                delta = d0 + P * span**3 / (48 * modulus * inertia)
                ze = inertia / (t / 2)
                label = part.id if is_shelf else f"{part.id} / {index:02d}"
                lines.append(
                    f"  {label:14} {span:6.1f}    {q:5.3f}    {m0 / ze:5.2f}/{m / ze:5.2f}"
                    f"    {d0:5.2f}/{delta:5.2f}     {modulus * delta * ratio / span:8.0f}"
                )
                if is_shelf or part == unit.top:
                    loads_by_leg[index - 1] += q * span / 2
                    loads_by_leg[index] += q * span / 2
                if is_shelf:
                    shelf_responses.append(
                        (delta * ratio / span, part.id, delta, span / ratio)
                    )
                    area = d * contact_length
                    R = q * span / 2
                    joint_rows.append(
                        f"  {part.id:12} {R:7.1f} {R + P / 2:8.1f} {R + P:8.1f}"
                        f"   {R / area:5.3f}/{(R + P) / area:5.3f}"
                        f"      {H / area:5.3f}      {H / (d * t):5.3f}"
                    )
                    max_ecc = max(max_ecc, P * (b - contact_length / 2))
        if shelf_responses:
            utilization, part_id, deflection, target = max(shelf_responses)
            lines.extend(
                [
                    "",
                    f"Largest shelf deflection-to-target ratio under combined load: {utilization:.2f}",
                    f"({part_id}: {deflection:.2f} mm versus illustrative {target:.2f} mm target).",
                ]
            )
        lines.extend(
            [
                "",
                "Shelf joints    R(S) N  R(mid) N  R(end) N  Bearing S/end   Glue H     Stop H",
                "                                                MPa           MPa        MPa",
                *joint_rows,
                "",
                f"Front point action produces up to {max_ecc / 1000:.1f} N·m about the shelf",
                "span axis when measured from the centroid of the seated ledge. This demand",
                "can pry the housing and is absent from the uniform bearing values above.",
                "",
                "Nominal axial bearing at the upright ends. Upper-cap storage, shelf reactions",
                "and each upright's self weight transfer down through these ends.",
                "All P is added to each leg individually to envelope a near-leg climb.",
            ]
        )
        for leg, r in zip(unit.uprights, loads_by_leg):
            r += solids[leg.id].Volume * 1e-9 * density * g
            bearing_depth = contact_length if unit.bottom else leg.size[1]
            area = leg.size[0] * bearing_depth
            bearing = "lower housing" if unit.bottom else "upright foot"
            lines.append(
                f"  {leg.id:<10} {r:7.1f} N storage   {r + P:7.1f} N climb"
                f"   {bearing} {r / area:.3f}/{(r + P) / area:.3f} MPa"
            )
        shear = weight + payload
        if unit.support == "floor":
            toe = unit.depth - (j["chamfer"] if unit.bottom else 0)
            empty_restore = weight * toe - dead_m_y
            loaded_restore = shear * toe - m_y
            child_moment = H * unit.height + P * (unit.depth - toe)
            if unit.battens:
                rail = unit.battens[0]
                seat = rail.origin[2] + rail.size[2] / 2
                restraint_position = (
                    f"At the modeled batten centreline, Z = {seat:g} mm,"
                )
            else:
                seat = unit.top.origin[2]
                restraint_position = f"For a reference restraint at Z = {seat:g} mm,"
            support_surface = "bottom panel" if unit.bottom else "upright feet"
            lines.extend(
                [
                    "",
                    "FLOOR SUPPORT AND FORWARD TIP SCREEN",
                    f"Self weight {weight:.1f} N; storage {payload:.1f} N ({payload / g:.1f} kg).",
                    f"Vertical floor reaction {shear:.1f} N loaded, {shear + P:.1f} N with climb.",
                    f"Assume level bearing at the {support_surface}, with a front pivot at Y = {toe:g} mm.",
                    "Weight acts at the CAD centre of gravity. Loaded storage is centred in the depth.",
                    "Restoring moment = Σ W × (Y_pivot − Y_weight); compare empty and loaded conditions.",
                    f"Restoring moment {empty_restore / 1000:.1f} N·m empty, "
                    f"{loaded_restore / 1000:.1f} N·m fully loaded.",
                    f"Child demand at the top front edge = H × {unit.height:g} + P × "
                    f"{unit.depth - toe:g} = {child_moment / 1000:.1f} N·m.",
                    f"Moment shortfall {max(0, child_moment - empty_restore) / 1000:.1f} N·m empty, "
                    f"{max(0, child_moment - loaded_restore) / 1000:.1f} N·m loaded.",
                    f"{restraint_position} the horizontal restraint would need at least",
                    f"{max(0, child_moment - empty_restore) / seat:.1f} N empty and "
                    f"{max(0, child_moment - loaded_restore) / seat:.1f} N loaded from moment alone.",
                    f"Check the {H:.1f} N horizontal action separately for sliding. No floor friction",
                    "is credited. Verify the floor bearing and racking of the open-backed carcass.",
                    f"An edge pull adds up to {H * unit.width / 2000:.1f} N·m yaw. Verify load",
                    "transfer through the carcass, batten and wall screw groups for eccentric pull.",
                    "Hardware, hole locations and actual capacities depend on the site.",
                    "",
                ]
            )
            continue
        bt = unit.external_batten_height
        spacing = unit.height + bt
        z0 = -bt / 2
        z_low = unit.bottom.size[2]
        z_high = unit.height
        moment_lo = m_y + P * unit.depth + H * (z_low - z0)
        moment_hi = m_y + P * unit.depth + H * (z_high - z0)
        top_lo, top_hi = moment_lo / spacing, moment_hi / spacing
        lines.extend(
            [
                "",
                "WALL AND CONNECTION GROUP DEMANDS",
                f"Self weight {weight:.1f} N; storage {payload:.1f} N ({payload / g:.1f} kg).",
                f"Vertical wall-plane shear {shear:.1f} N loaded, {shear + P:.1f} N with climb.",
                f"Rows at batten centrelines, separation {spacing:g} mm. All vertical weight",
                "acts at its Y eccentricity. Take no wall friction. Use lower row for all",
                "vertical shear as a load-path assumption. Load could redistribute.",
                f"Wall pitch moment about lower row {m_y / 1000:.1f} N·m loaded, "
                f"{moment_lo / 1000:.1f}–{moment_hi / 1000:.1f} N·m with climb.",
                "The range sweeps the outward action from the top of the bottom cap to the",
                "top of the upper cap. T_top = [Σ(W y) + P D + H(z−z_lower)] / row spacing.",
                "T_lower = H − T_top. Positive is wall pull; negative is wall compression.",
                f"Top-row axial demand {m_y / spacing:.1f} N loaded; "
                f"{top_lo:.1f} to {top_hi:.1f} N climb.",
                f"Lower-row axial demand {-m_y / spacing:.1f} N loaded; "
                f"{H - top_hi:.1f} to {H - top_lo:.1f} N climb.",
                f"Lateral edge climb adds up to {P * unit.width / 2000:.1f} N·m wall-plane roll from P "
                f"and {H * unit.width / 2000:.1f} N·m",
                f"yaw from H. Storage + dead load roll magnitude {abs(m_x) / 1000:.1f} N·m. Actual",
                "fastener group distribution depends on spacing, edges, stiffness and substrate.",
                f"Lower rear batten bearing line at Y = {bt / 2:g} mm would require the carcass",
                f"ties to resist {max(0, m_y - shear * bt / 2 + P * (unit.depth - bt / 2)) / 1000:.1f} N·m of",
                "carcass gravity moment about that line in the climb case, plus outward pull.",
                "Batten and panel bending, connection prying, screw withdrawal, cap splitting,",
                "glue durability, racking and cumulative load transfer require verification.",
                "",
            ]
        )
    lines.extend(
        [
            "VERIFICATION REQUIRED FOR CAPACITY",
            "Identify the clear grain direction, moisture range, species/grade, defects and remaining",
            "net section. Confirm load and creep criteria and verify joined samples and the complete",
            "load path under applicable actions. Timber data for clear test coupons cannot establish",
            "reclaimed-board properties. Verify a positive concealed carcass-to-batten attachment",
            "for gravity, uplift and pull-out. Verify batten bending and splitting at attachments.",
            "For masonry, identify substrate, condition, unit geometry, plaster, fixings, edge",
            "distances, embedment and the applicable assessment/design method. Include group",
            "interaction and actual load transfer into the supporting wall. Verified capacities",
            "and fastener quantities are pending qualified site-specific design.",
            "",
            "USDA Wood Handbook, Chapter 5. https://research.fs.usda.gov/treesearch/37427",
            "EOTA technical reports, including TR 054 for applicable masonry anchorages.",
            "https://www.eota.eu/technical-reports",
            "CPSC Anchor It! furniture tip-over guidance. https://www.cpsc.gov/Safety-Education/Safety-Education-Centers/AnchorItgov",
        ]
    )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
