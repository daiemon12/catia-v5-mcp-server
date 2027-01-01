# Changelog

All notable changes to this project are documented here.

## [Unreleased]

### Added
- `catia_screenshot` takes `inline_image` (JPEG only) to return the view as a
  native MCP image, with `file_path` optional in that case. The capture goes
  through a temporary file, so an empty capture is an error and never leaves
  an outdated image. Live-verified on V5R19 SP2 before that last change.
  Contributed by @997899594 in #35, tested by @Fl0x23.
- Every tool exposes MCP `ToolAnnotations` (`readOnlyHint`, `destructiveHint`,
  `idempotentHint`, `openWorldHint`), so clients can choose when to ask for
  confirmation. Contributed by @997899594 in #42.
- `catia_hole` takes `reverse` (default `false`) to drill in the opposite
  direction through `Hole.Reverse()`. If CATIA rejects the reversal, the tool
  reports an error instead of leaving a hole that drills the wrong way.
  `Reverse()` is a documented method of `Hole` in the V5R19 type library and
  automation help.
- **`catia_get_element_info`** (read-only): area, centre and plane normal of
  a face, length and line direction or circle centre/radius/normal of an
  edge, point of a vertex, by `Face.N` / `Edge.N` / `Vertex.N`. Edge
  lengths are unit-checked against the curve's own points. Live-verified
  on V5R20 SP0 against hand values (planar 1699.04 mm2, hole wall
  251.327 mm2, 240-degree R10 arc 41.8879 mm). Contributed by @herrallein
  in #23.

### Fixed
- **Measuring a body without a solid locked it for the session** (found on
  V5R19 SP2): `SPAWorkbench.GetMeasurable` on such a body (empty, sketches
  or surfaces only, or only deactivated or failed features) made later
  volume, area and CoG measurements of it fail, even after features were
  added. `catia_get_inertia`, the pocket and pattern volume checks,
  `catia_measure_distance` and `catia_diagnose` now check for a solid through
  `SPAWorkbench.Inertias` first; a body without one measures volume 0.
  If the check itself cannot run, the volume is reported as unavailable
  instead of 0. Live-verified on V5R19 SP2 and V5 R34 SP3. Contributed by
  @Fl0x23 in #28.
- **Topology was enumerated on the last feature, not on the solid** (V5R20
  field test): after a fillet or pocket, `catia_list_faces` /
  `catia_list_edges`, `Face.N` / `Edge.N` resolution and the bounding box
  only saw the cells that feature owns (a filleted, pocketed box: 1 face,
  0 vertices). **`Face.N` and `Edge.N` are now body-level indices**: they
  count over the active body, so on a part with more than one feature the
  same number can mean another cell than before. List again instead of
  reusing stored indices. Only cells of a known solid type are counted, the
  sketch wires a body search also returns are skipped, and an unknown type
  is an error instead of a silent index shift. Live-verified on V5R20 SP0:
  box 6/12/8, box with four R2 vertical fillets 10 faces / 24 edges / 16
  vertices. Also verified on V5-6R2020 SP6 by @vigneshwarvignesh0-commits,
  including conical, spherical and toroidal faces.
- **`catia_get_bounding_box` missed curved extents**: the vertex sweep is
  completed with the exact axis extremes of circular edges (centre,
  normal and points read through Measurable, nothing created in the
  model). A boss crossing a box face now reports x = 65 instead of a
  0 x 17.3 x 10 box. Other curves are sampled and the result carries an
  `exact` flag. The sweep reads up to 200 vertices and 400 edges and says
  so when a body has more.
- **`catia_get_inertia` reported the inertia matrix as all zeros**: terms of
  a hand-sized part (~1e-6 kg.m2) were rounded to 4 decimals. Values now
  keep 6 significant digits, are also given in kg.mm2 (50 x 30 x 10 mm box
  at 1000 kg/m3: 1.25 / 3.25 / 4.25 kg.mm2, matching m(b2+c2)/12), and are
  rescaled when a density is passed. The SPAWorkbench Inertia measure
  object the call appends is removed again; if CATIA refuses that, the
  values are kept and the result says so.
- **`catia_measure_distance` failed on sketches and bodies** (`The method
  GetMinimumDistance failed` on V5R20): when SPA rejects a whole object,
  the distance is the minimum over its topology cells (faces, else
  edges, else vertices), up to 500 pairs, and the result says so and
  reports how many pairs could not be measured. `Vertex.N` is accepted.
- **`catia_open_document` on a missing file** returns `INVALID_ARGUMENT`
  before `Documents.Open` is called, which on V5R20 stalled the COM worker
  past the client timeout. A relative path is resolved against the server's working
  directory, not CATIA's.
- **`catia_hole` ignored `depth`** (#43): on V5 R34 every hole was 10 mm deep
  while the tool reported the requested value. The depth is now set on
  `BottomLimit.Dimension` after creation. Live-verified on V5 R34 SP3 with
  15 and 40 mm holes, and on V5-6R2020 SP6. Contributed by @Fl0x23 in #44.
- **`catia_new_part` ignored its `name`**: CATIA V5 rejects `Part.Name`, so
  every new part kept its default name. The name is now applied through the
  root product's `PartNumber`, which also names the document. If an open part
  already uses it, the default name is kept and reported. Live-verified on
  V5R19 SP2. Contributed by @Fl0x23 in #30.
- **Moving a component wrote a zero rotation matrix** (found on V5-6R2020
  during the v0.3.0 validation, #22): `Position.GetComponents` fills an
  in/out array that late-bound pywin32 leaves untouched, so
  `catia_list_components` always reported (0, 0, 0) and
  `catia_move_component` wrote back a zero rotation, which broke later
  constraints. Positions are now read through `SystemService.Evaluate`,
  rotations are applied to each axis vector, and a zero read-back is refused
  instead of written. `catia_list_components` also reports the rotation.
- **`catia_measure_distance` was 1000 times too large** (field report on
  V5-6R2020, #22): `GetMinimumDistance` returns the document length unit,
  like `GetCOG`, not metres. Faces 35 mm apart are now reported as 35 mm.
- **Assembly element constraints failed in `AddBiEltCst`** on V5-6R2020
  (#22): references are now resolved from the root `ReferenceProduct`, the
  route already verified for DMU joints. Awaiting live confirmation.
- `catia_diagnose` no longer warns that the bounding box and inertia tools
  will fail when `Measurable.GetBoundingBox`/`GetInertia` are absent: those
  tools never call them.
- **Features were always created in PartBody**: `get_active_part_body`
  now returns the body that is in work, whether the in-work object is a
  body, a feature or a sketch inside it; a geometrical set still falls back
  to PartBody. Live-verified on V5-6R2020 (B30): a pad lands in `Body.2`
  when it is in work. Contributed by @vigneshwarvignesh0-commits in #17.
- **Assembly constraints ignored their geometry elements** (field report on
  V5R21, #18): `catia_coincidence_constraint` accepted `element1`/`element2`
  but passed the whole components, locking them together, and used wrong
  CatConstraintType codes for coincidence and angle. Coincidence, offset and
  angle now resolve one named element on each component through
  `CreateReferenceFromName("<Root>/<Instance>/!<element>")`, use the On (2),
  Distance (1) and Angle (6) codes, require both elements, and report a
  failed assembly update. A hinge can now be assembled as two coincident
  axis lines. Awaiting live confirmation.
- **Sketch constraints could not target line end points** (#18):
  `catia_sketch_constraint` gains `endpoint_1`/`endpoint_2` (`start`/`end`),
  resolved through `StartPoint`/`EndPoint`, so two line ends can be joined
  and closed linkage loops become expressible. Awaiting live confirmation.
- Part Design, field evidence on V5-6R2020 (B30), signatures checked against
  the B30 type libraries:
  - Shaft/Groove set `RevoluteAxis` from the sketch's `AbsoluteAxis.VDirection`
    (a drawn-line axis raises E_FAIL; wrapping the sketch raises
    DISP_E_BADTYPE) and assign `FirstAngle` through the parameter object,
    because direct property PUTs fail on factory-returned objects under
    dynamic dispatch.
  - Hole threading is applied AFTER the hole materializes, with
    `ThreadingMode = 0` (B30 type libraries: 0 = threaded, 1 = smooth;
    threading before the first update breaks the rebuild).
  - Pad/Pocket/Hole/Shaft/Groove force the sketch's owning body in-work when
    the in-work object is a Geometrical Set (fresh documents fail with
    E_FAIL otherwise).
  - Pocket gains a `symmetric` option (`IsSymmetric`, mirrored extent).
  - SPA `Measurable` scalars are re-dispatched through
    `win32com.client.Dispatch`: on B30, late-bound dynamic dispatch reads
    `Volume`/`Area` as 0 (verified against exact primitive volumes, e.g. a
    sphere at 4/3*pi*R^3); the re-wrap is a no-op where the dispatch already
    carries type info.
- Sketcher: dimensional constraints set driving mode (`Mode = 0`) before
  `Dimension.Value`; `fix` sets `ReferenceType = 1` (fix in space);
  `OpenEdition()` returning `None` is retried once.

### Changed
- **Existing files are no longer replaced silently**: `catia_save_document`
  (with a path) and `catia_export` refuse an existing target unless
  `overwrite=true`, and `catia_close_document` refuses a document with unsaved
  changes unless `save=true` or `discard=true`. CATIA file dialogs
  (`DisplayFileAlerts`) are suppressed during each tool call and the setting is
  restored afterwards, so they no longer block the server. Live-verified on
  V5R19 SP2. Contributed by @997899594 in #33, tested by @Fl0x23.
- CATIA calls and connection cleanup run serially on one STA worker. Ordinary
  errors and client cancellations do not lock the server; queued calls run after
  the current operation completes. Cancellation does not cancel a COM call.
- Server-boundary errors for all 98 existing tools now return a structured envelope
  and MCP `isError=true`; successful text outputs and tool schemas are unchanged.
  `UNSUPPORTED_CAPABILITY` retains cache, release and workbench guidance.
- Require `mcp>=1.27.0,<2` for structured handler results and transport-close
  cancellation support; declare the directly imported `jsonschema>=4.20,<5`.
- Windows CI installs development dependencies and runs pytest regression tests.

### Runtime limits
- A CATIA modal dialog can block the worker and shutdown. Client cancellation
  does not prove model rollback or stop an in-flight COM call. Close the blocking
  dialog; if CATIA cannot recover, terminate CNEXT and restart the MCP process.

### Added
- Experimental `catia_caa_demo_create_point` (112 tools total): optional B30 CAA
  adapter with a configured local runtime. The bridge uses an explicit shared
  job directory, Unicode file APIs and structural JSON parsing.
- **Solid split tool (111 tools total)**: added `catia_split_solid`
  (`ShapeFactory.AddNewSplit`, supporting origin planes and GSD planes/surfaces
  with `keep_side` mapped to `catPositiveSide` 0 / `catNegativeSide` 1 while
  restoring `InWorkObject` to the active body).
- **Part Design Body management and Boolean tools (110 tools total)**:
  added `catia_create_body`, `catia_set_active_body`, `catia_list_bodies`
  (also exposed in read-only mode), and `catia_boolean_add`,
  `catia_boolean_remove`, `catia_boolean_intersect`, `catia_boolean_assemble`,
  `catia_boolean_union_trim` targeting the specified or active body.
- **Prismatic joint support in DMU Kinematics (102 tools total)**:
  re-enabled `catia_kin_create_prismatic_joint` with the live-verified
  `[Line1, Line2, Plane1, Plane2]` reference order (axis line lying in the
  paired origin plane), optional `command_length_mm` (`CATKinLengthCmd`), and
  length/value support (`value` / `length_mm`) in `catia_kin_drive_mechanism`.
- **DMU Kinematics module (101 tools total)**: `catia_kin_create_revolute_joint`
  (with an optional angle command), `catia_kin_get_mechanism_info` and
  `catia_kin_drive_mechanism`, through `GetTechnologicalObject("Mechanisms")`.
  Live-verified on V5-6R2020 (B30): joint creation, inspection, driving at
  0, 45 and 90 degrees with read-back, idempotent repeat, and a clear
  rejection of sketch-embedded axis lines. Requires the DMU Kinematics
  license. Axis lines must be standalone wireframe in a geometrical set with
  the same path in both parts. A prismatic joint tool is implemented but not
  exposed: `AddJoint` rejects its references on B30. Contributed by
  @vigneshwarvignesh0-commits in #15.
- **Read-only mode** (`--read-only` or `CATIA_MCP_READ_ONLY=1`): exposes
  only the inspection and measurement tools (20); every other tool is hidden
  and refused with `READ_ONLY_MODE`. Meant for evaluations, audits and data
  extraction on models that must not change.
- `SECURITY.md` describing network behaviour, data flows, files written and
  the trust model, and `requirements-lock.txt`, the Windows dependency set
  pinned with SHA-256 hashes.
- **Remote access over Streamable HTTP**: `catia-mcp --http` serves the tools
  at `/mcp` so the agent can run on a Mac or another machine while CATIA runs
  on a Windows PC or a cloud workstation. Loopback-only by default; binding
  any other address requires a bearer token (`--token` or `CATIA_MCP_TOKEN`,
  `--new-token` generates one), compared in constant time, with DNS-rebinding
  protection on loopback. stdio stays the default and is unchanged. Setup for
  Claude Code, Cursor, VS Code and Claude Desktop in docs/remote-access.md.
- **Knowledgeware module (5 tools)**: `catia_create_parameter`
  (lengths and angles valuated with explicit units), `catia_set_formula`
  (create or modify in place), `catia_list_relations`,
  `catia_delete_relation` and `catia_create_design_table` with column
  associations, through the documented Parameters/Relations interfaces.
  Derived from the knowledge module proposed in PR #3.
- **Drafting views and annotations (93 tools total)**:
  `catia_drawing_projection_view` (right/left/top/bottom/rear via
  DefineProjectionView with the documented CatProjViewType values),
  `catia_drawing_section_view` (section view or cut along a polyline
  profile via DefineSectionView), `catia_drawing_detail_view`
  (DefineCircularDetailView), `catia_drawing_add_text` (DrawingTexts.Add)
  and `catia_drawing_add_table` (DrawingTables.Add with cell filling and
  column widths, the building block for title blocks and BOMs). Signatures
  taken from the V5 automation reference; derived from the drafting work
  proposed in PR #3, rewritten to the project's conventions. Awaiting live
  validation.
- `catia_delete_feature`: delete a feature by name through the selection
  (from PR #2's proposal).
- **Dimensioning generative views the way CATIA actually allows it** (87
  tools total). A V5R20 live lab established that generated projection
  curves are never exposed to Automation (GeometricElements shows only
  the axis and manual 2D items), so `catia_drawing_generate_dimensions`
  implements the proven route: one associative dimension per supported 3D
  sketch constraint via DrawingSheet.GenerateDimensions, with the drawing
  activated first (otherwise CATIA silently does nothing) and a dimension
  count postcondition. `catia_drawing_list_dimensions` reports values and
  status (basic_2d vs 3d_driven). The manual tools are rescoped to
  Factory2D geometry and CatDimType codes corrected to the 0-based enum
  (radius = 5 verified live).
- `catia_drawing_add_view` gains face-driven projection (`face`: the view
  is projected on a planar face's own plane via Measurable.GetPlane and
  SetProjectionPlane with the two in-plane vectors, orientation-independent)
  and `angle` for in-plane rotation. Field-proven on a real industrial part.
- Shared `read_measurable_array` helper: array-filling Measurable methods
  (GetCOG, GetPoint, GetPlane) run inside CATIA via SystemService.Evaluate
  and return the array directly; coordinates come back in the document's
  length unit (mm), so center of gravity and bounding-box vertices are no
  longer scaled.
- **`catia_user_pattern`** (85 tools total): copies of a feature placed on
  the points of a sketch, via AddNewUserPattern + AddFeatureToLocatePositions.
  Field-validated on V5R20 (4 copies measured on their sketch points plus the seed).
- `catia_circ_pattern` takes `axis` (x/y/z) and `center`; the rotation axis
  Reference is minted from a GSD line in a throwaway donor document, the
  only route accepted on V5R20 (an in-document GSD line makes the call
  fail with 0x80020009). Validated: 4 bosses at radius 40 mm, 0/90/180/270.
- `catia_rect_pattern` defaults its directions to the origin planes
  (PlaneYZ -> X, PlaneZX -> Y), validated on a measured 2x2 grid; explicit
  edges remain available.
- `catia_drawing_add_view` takes `body_name` to draw a single body
  (validated with a control view on V5R20).
- `catia_close_sketch` reports the closed sketch's name so later tools can
  address it reliably.
- `catia_rect_pattern` accepts optional `dir1_edge`/`dir2_edge` ('Edge.N')
  to pin the pattern directions on real topology edges. Field-proven on
  V5R20: edge references from the selection are accepted as directions,
  and CATIA rejects two parallel directions, so two adjacent edges
  sharing a corner are required.
- **Drafting module (experimental, 84 tools total)**: `catia_new_drawing`
  creates a CATDrawing and `catia_drawing_add_view` projects an open Part
  as a generative front view (xy/yz/zx) on the active sheet, built from
  automation probes field-validated on CATIA V5R20 by contributor
  ESE3X. `catia_drawing_list_view_geometry` lists a view's manually drawn
  2D geometry and `catia_drawing_add_dimension` places dimensions between
  such elements via DrawingDimensions.Add (generated curves are not
  addressable, see the generate_dimensions entry above). Section views,
  text and tables followed (see the entry above).
- README repositioned as agent-agnostic: per-client MCP setup for Claude
  Desktop/Code, Cursor, Windsurf, Cline, VS Code and generic stdio hosts,
  plus release/CI/license badges.

### Fixed
- **Center of gravity and bounding-box coordinates were scaled by 1000**:
  GetCOG/GetPoint/GetPlane return coordinates in the document's length
  unit (mm, field-observed on V5R20 via GetPlane on a real part), unlike
  Area/Volume which are MKS. The 0.2.2 conversion multiplied them by
  1000; removed.

## [0.2.2] — 2026-10-04

### Added
- **`catia_diagnose` tool** (79 tools total): reports the exact CATIA
  version/release/service pack, the Python/pywin32 environment, and probes
  which automation APIs the installation resolves (ShapeFactory and
  HybridShapeFactory methods matching exactly what the real tools call,
  SPAWorkbench availability), with guidance notes. Motivated by a V5R20
  field report where Part Design feature creation was intermittently
  unavailable (root cause later identified: stale pywin32 cache).
- Compatibility notes section in the README (V5R20 and V5-6 2020 field
  reports).

- **`catia_list_faces` tool** (80 tools total) and canonical indexed names
  (`Edge.N` / `Face.N`) from `catia_list_edges`, feeding the new topology
  path of `catia_measure_distance`.

### Fixed
- **Part Design overhaul after an adversarial API audit (30 confirmed
  findings)**: fillet, chamfer, draft and thickness now target real
  Face.N/Edge.N references and honor their schema arguments (previously
  silently ignored); shell anchors on the face to remove per the
  documented 3-parameter signature; rectangular and circular patterns use
  the full 12-parameter signatures (they failed with
  DISP_E_BADPARAMCOUNT on every call, and circular counts now go in the
  angular slot); holes use AddNewHoleFromSketch, set Diameter.Value
  correctly and honor the type argument; mirror drops its dead
  feature_name argument. Center of gravity and the inertia matrix are
  now computed through SystemService.Evaluate because in/out safearrays
  do not marshal through late-bound COM (previous COG output was the
  caller's unmodified zeros), with inertia data from the SPAWorkbench
  Inertia object (Measurable.GetInertia does not exist); mass from the
  CATIA material is reported. The bounding box is computed from a vertex
  sweep (Measurable.GetBoundingBox does not exist in any V5 release) and
  states its exactness. Pocket honors an explicitly requested direction
  instead of silently flipping it. Arc sweeps crossing 0 degrees are
  normalized. HSO selection and sketch state are cleaned up on all error
  paths.
- **`catia_measure_distance` can now target faces and edges**: topology
  resolves via the final shape's HSO enumeration and the selection's
  Reference property (`CreateReferenceFromObject` rejects HSO topology
  cells, field-verified E_INVALIDARG). Awaiting live field confirmation.
- **`catia_sketch_constraint` never worked**: it passed raw geometry elements
  where the API requires Reference objects (DISP_E_TYPEMISMATCH on every
  call), and most CatConstraintType enum codes were wrong (only tangent was
  correct). Both fixed; constraint names are now returned for verification.
  Root-caused and validated on live CATIA by a V5R20 field test campaign.
- **`catia_sketch_arc` called a method that does not exist**: Factory2D has
  no CreateArc in any V5 release. Arcs are now created as open circles via
  CreateCircle with start/end parameters (field-validated fix).
- **`catia_pocket` could report success while removing no material**: the cut
  side was never established. Orientation is now set explicitly, the body
  volume is measured before/after, the direction is flipped automatically
  when nothing was removed, and the result message states the measured
  effect (or FEATURE_NO_EFFECT honestly). Field-validated: 10x10x5 pocket
  removes exactly 500 mm3.
- **`catia_close_sketch` lost track of open sketches across server
  restarts**: it now re-adopts the document's in-work sketch instead of
  failing while CATIA visibly holds a sketch open.
- Missing COM APIs now return a clear `UNSUPPORTED_CAPABILITY` message
  naming the likely causes instead of a raw AttributeError. Field testing
  on V5R20 identified a stale pywin32 `gen_py` cache as the most common
  cause (methods that exist stop resolving); the error message, the
  diagnostics notes and a new Troubleshooting entry now point to clearing
  it first. V5R20 is confirmed running the full core workflow (part,
  sketch, pad) once the cache is cleared.
- Measurement tools obtain SPAWorkbench from the active document first:
  `GetWorkbench` is a Document method in the V5 automation model, not an
  Application method.

## [0.2.1] — 2026-10-02

### Fixed
- **All measurement tools returned MKS values mislabeled as mm**: CATIA V5's
  SPAWorkbench Measurable API returns meters/m2/m3 regardless of display
  units, so `catia_get_inertia`, `catia_get_bounding_box` and
  `catia_measure_distance` were off by factors of 1 000 to 1 000 000 000
  (volume), and the derived mass was wrong by 1e9. All measurement results
  are now converted to mm-based units at the server boundary; the inertia
  matrix is explicitly labeled `inertia_matrix_kg_m2`. Feature creation
  (pads, sketches, holes) was always genuinely in mm and is unchanged.
  Reported by a user via LinkedIn after real-model testing.

## [0.2.0] — 2026-08-20

### Added
- **Generative Shape Design (GSD) module** — 24 new wireframe/surface tools
  (geometrical sets, 3D points/lines/planes/splines/circles, multi-sections
  surface, sweep, extrude, revolve, fill, blend, offset, join, split, trim,
  symmetry, ThickSurface/CloseSurface), bringing the server to **78 tools**.
  Contributed by @gaoflow in #4, runtime-tested against a live CATIA V5
  instance (30/30 smoke tests).
- GSD smoke test script (`scripts/gsd_smoke_test.py`).
- CI workflow running the offline test suite on Windows (Python 3.10/3.12).

### Fixed
- **All 14 Part Design tools raised `AttributeError`**: `Body` has no
  `ShapeFactory` in the CATIA V5 automation model — now uses
  `part.ShapeFactory`. Reported in #1 by @wuqing8577-netizen, fixed via #4
  (also proposed in #2 by @amirhossein199741).
- `Application.ActiveEditor` does not exist in CATIA V5 — view refresh,
  screenshot, set-view and fit-all now go through `ActiveWindow.ActiveViewer`
  (#4).
- Screenshots: CATIA V5 cannot capture PNG; the format is now chosen from the
  file extension (JPEG/BMP/TIFF) with a JPEG fallback for `.png` paths (#4).
- `pip install -e .` failed: invalid `build-backend` replaced with
  `setuptools.build_meta` (#4, also proposed in #2 and #5).
- Log file is written next to the package instead of the process working
  directory (which is `System32` when launched by Claude Desktop) (#4).
- `catia_new_part` / `catia_new_product` no longer crash when CATIA rejects
  the requested name (read-only `Part.Name` on some versions); the actual
  outcome is reported honestly. Contributed by @ewhenbula-svg in #5.
- **mcp SDK pinned to `<2`**: mcp 2.0.0 removed the low-level
  `Server.list_tools`/`call_tool` decorator API, breaking the server at
  startup on fresh installs.

## [0.1.0] — 2026-02-25

Initial release: 54 tools covering documents, 2D sketching, Part Design,
assembly, measurement, export and view control over CATIA V5 COM automation.
