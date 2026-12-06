# Floating pantry shelves

This project generates two open-backed shelving carcasses, workshop drawings, and a reclaimed-stock cut plan. The 1202 × 1200 × 160 large unit hangs on solid-wood rear battens. The 580 × 1700 × 160 small unit stands on its two uprights, with 205 mm clear under the lowest shelf and an anti-tip batten tucked under the top at the rear. All fabrication dimensions are in millimetres.

After generating the package, open the [assembly plans](output/assembly.pdf) for front, side, top, isometric and exploded views. The large unit is on pages 1–2 and the floor-standing unit is on pages 3–4.

## Assumptions to resolve before fabrication

| Item | Current design basis | Confirm before release |
|---|---|---|
| Carcass vs. installed height | The large carcass is 1200 high, with two external 60 × 60 battens giving a 1320 installed envelope. The small carcass is 1700 high and bears directly on the two upright feet. | Confirm large-unit mounting height, available wall width and obstructions, floor flatness and skirting clearance at the small unit, and rear access during assembly. |
| Face and layout | In each unit X=0 is the right end seen from the room. Rear Y=0 contacts the nominal wall plane, and Z=0 is the carcass underside. Shelf elevations are underside offsets from that base. | Confirm bay order, shelf spacing, finished wall flatness, and any scribe or shim allowance. |
| Reclaimed stock | Four nominal 23 mm boards supply six uprights and two large caps, with two 160-wide strips per board. One 1700-long board yields both 1689-long small uprights, with the top joint making up the rest of the 1700 height. The 16 mm stock is for the shelves and the small top. | Check the two-rip yield and near-full-length pieces against actual dimensions, trim, kerf, grain, cleanup and defects. Mark embedded metal and inventory the loose offcuts. The plan assumes the stated thickness is usable after cleanup. |
| Joinery | Rear-open, square-ended housings stop 15 short of the front. The mating end notches extend 15.15 back from the front. Cap housings at the outside ends open laterally at the edges. The 0.15 width and stop clearances are nominal trial-fit values. | Confirm cutter, squaring method, actual fit after acclimation, adhesive and clamping approach. Verify remaining wood and grain around the cuts. |
| Edge finish | Stopped 1.5 × 45° front bevels leave a 2 mm end margin. Upright arrises skip shelf shoulder heights. Matching end features have square bearing faces. | Confirm the desired finish and shoulder fit on a sample. |
| Wood and use | Species, grade, defects, moisture and mechanical properties are unknown. The structural report uses an assumed all-surface payload, illustrative stiffness and simultaneous child screening forces. | Establish real pantry loads, credible climb actions, allowable deflection, long-term creep, and verified timber, joint and assembly capacities. |
| Wall and mounts | Two rectangular battens are modeled for the large unit. The small unit uses a separate 534 × 60 × 60 batten behind the top compartment. The wall screws pass through the batten toward the rear. The batten also needs a positive connection to the carcass. | Verify both screw groups, local timber stresses, floor bearing, skirting clearance and the load path into the wall. Fixing details and capacities require a site-specific check. |

## Reproduce the package

Linux with FreeCAD 1.1 (including the Python Part, Import and TechDraw modules), Inkscape and Poppler `pdfunite` was used. A FreeCAD AppImage can run the generator headlessly through its bundled Python.

```bash
FREECAD_APPIMAGE="$HOME/.local/bin/freecad" ./generate.sh --output output-new
```

Set `FREECAD_APPIMAGE` to the path of your AppImage. For a previously extracted AppImage set `FREECAD_BUNDLE` to its `squashfs-root/usr` directory. For a system installation with importable FreeCAD modules use `./generate.sh --output output-new`, optionally setting `FREECAD_PYTHON` and `PYTHONPATH` for the installed interpreter and modules.

Edit [parameters.json](parameters.json) and regenerate, or pass `--params /path/to/variant.json`. Each unit's `support` is `wall` or `floor`. Floor-standing units can set `bottom_panel` and `upper_restraint_batten` independently. The output directory must be new. The launcher defaults to `output`. Each successful generation preserves the exact input JSON and records its SHA-256 in the validation report and the FreeCAD files, with a short revision on every sheet. The native documents contain individually selectable FreeCAD solids with stable part IDs and blank dimensions. The JSON and Python generator are the parameter source for changing geometry and regenerating all revisions together.

## Included files

Generate these files locally using the commands in this README. The repository tracks the inputs and scripts.

| File | Contents |
|---|---|
| [Assembled FCStd](output/assembled.FCStd) and [exploded FCStd](output/exploded.FCStd) | Both units grouped by unit, with one solid per piece. Use axonometric view and fit all when opening. |
| [Assembled STEP](output/assembled.step) and [exploded STEP](output/exploded.step) | Exchange models with the same geometry. |
| [Assembly PDF](output/assembly.pdf) | A3 front, side, top and isometric views, shelf elevation schedules, and exploded views with piece IDs. |
| [Machining PDF](output/machining.pdf) | A4 drawings with datum-to-dado-start dimensions, enlarged cut details, and XYZ operation tables. The tall top panel shows its underside recesses and the seated joint. Both tall upright sheets show the matching front notches. Identical shelves share a drawing with the quantity in its title. Use the cut list's `machining_sheet` column to find the drawing for each physical piece. |
| [Cutting PDF](output/cutting.pdf) | A3 sequence and diagrams for every original board. The vertical dimension chain shows rip widths. A matching lengthwise chain for each strip shows crosscut lengths. Both show kerfs, trims and spare material. Each blank also shows its ID and length × width × thickness. |
| [SVG sheets](output/svg) | Individual vector sheets for the three drawing sets. |
| [BOM](output/bom.csv), [cut list](output/cut-list.csv), [shortages](output/stock-shortages.csv), [offcuts](output/offcuts.csv) | Piece inventory, grain-aligned blank sizes and allocations, procurement gaps and reusable stock. Adhesive and concealed hardware specifications and quantities are pending. |
| [Structural calculations](output/structural-calculations.txt) and [validation](output/validation.txt) | Theoretical bending, connection and wall demands, and the checks performed on the geometry and outputs. |
| [Workshop animation](output/workshop-animation.mp4) | Captioned 3D walkthrough of the cutting, machining and assembly stages. |

## Workshop animation

The video uses board B06 and the L-U02, L-CT, L-S01-01 and S-CT machining examples. Follow the cutting and machining drawings for the coordinates of every other part. The tools are schematic. The workshop choices assume supported and secured stock, and the mitre saw needs capacity for a 160 mm square crosscut. Follow the instructions for the saws and router in your shop. [Track saw manual](https://www.festoolusa.com/-/media/tts/fcp/festool-usa/downloads/manuals/703959_003_ts_55_req_usa.pdf) · [Mitre saw manual](https://assets.dewalt.com/GLOBALBOM/GB/DWS780/12/Instruction_Manual/EN/DWS780-TYP12_GB_XE.pdf) · [Router manual](https://ocsmedia.boschtools.com/binary/manualsmedia/o201782v2_2610051825_1617_0518.pdf)

| Start | Stage |
|---|---|
| 0:04 | Reference-edge trim and lengthwise track-saw rips |
| 0:16 | Mitre-saw crosscut and alternate track-saw crosscut |
| 0:28 | Square crosscuts on the mounting battens |
| 0:33 | Upright datum, router passes, dado width, depth and stop |
| 0:48 | Panel housings and their X offsets |
| 0:55 | Tall top panel recesses, matching upright notches, and cap seating |
| 1:09 | Mirrored shelf notches and the front chamfer |
| 1:19 | Wall-unit dry fit and battens |
| 1:32 | Floor-unit dry fit and anti-tip batten |

To regenerate the MP4, install Pillow for the system Python, FFmpeg with H.264 encoding, and DejaVu Sans. Use the same FreeCAD environment as the drawing generator.

```bash
FREECAD_APPIMAGE="$HOME/.local/bin/freecad" python3 pantry/animate.py
```

The video renderer accepts `--params` and `--output`. It reads the same parameters and cut allocation as the drawing generator and takes the finished component geometry from FreeCAD.

## Survey and machining datums

Use the original board end as stock X=0 and one long edge as stock Y=0. X follows the grain. `stock.board_overrides` is keyed by board ID, such as `A01`. Overrides accept measured `length`, `width`, `thickness`, optional per-side `end_trim` and `edge_trim`, and `defects` as rectangles `[x, y, length, width]`. Thickness is the usable finished thickness. For surveyed oddments use `stock.offcuts` with the same fields and an explicit unique alphanumeric `id`. Mark `survey_complete` after inspection and regenerate. Review declared shortages after every change.

The cut planner places width-preserving strips from the reference long edge and crosscuts blanks in original X coordinates. Trailing strip and blank kerfs are reserved and stock edges cleaned up to the stated retained coordinates. Already-open strips can supply multiple blanks and clean tails are listed for inventory. The planner uses a deterministic rip-first heuristic, and a reported shortage can warrant a different rip reference, revised stock preparation or purchased timber. Defect rectangles plus clearance exclude blanks. Inspect actual stock and cut paths for hardware and damage before machining.

The machining drawing datum is the minimum X, rear Y=0 and minimum Z corner of each part's uncut blank in its modeled orientation. Upright grain follows Z, while shelf, cap and batten grain follows X. Machine the housings and square their stopped ends, then cut matching front notches. Dry assemble the uprights and shelves with the shelves feeding from the rear. Fit the continuous top panels over the upper ends and the large bottom panel over the lower ends. Use the stopped bevel runs on the drawing to leave the seating surfaces intact. The mounting drawings show batten positions and the wall plane. Connection drilling depends on the approved hardware layout.

For the wide carcass, 1250 mm of jaw opening leaves 48 mm total for pads across the width and 50 mm along the height. Dry-fit with the actual pads and cauls, and check that both joints on all twelve shelves seat fully and the diagonals match. Clamp across the uprights for the shelf glue-up, then reuse the clamps along the height to seat the top and bottom panels. Fit the mounting battens after the carcass glue-up.

For the tall carcass, 600 mm clamps leave 8 mm of clearance across the 580 mm width with a 6 mm pad on each jaw. Dry-fit with the clamps near the top, middle and bottom. Once the shelf joints have cured, clamp the cap against the highest shelf with the jaws close to the uprights.

The generator validates solid geometry, seated housing fits and offsets, assembled and exploded interference, sampled insertion paths, dimensions, stock placement and export round trips. The structural report uses theoretical demands and illustrative deflections. Verified capacities still depend on the surveyed timber, connections, wall and installed assembly.
