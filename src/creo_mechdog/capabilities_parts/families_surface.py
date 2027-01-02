"""Families Surface capability families (DEV-119)."""

from __future__ import annotations

from creo_mechdog.capabilities_parts.data import UNAVAILABLE_FIELDS


def surface_families() -> dict:
    return {
        "project_curve": {
            "enabled": True,
            "scope": "One quilt or kind=surface with surface_selector {feature?,surface_filter}. "
            "Source is a curve ID or a single-curve sketch label (kind=sketch).",
            "limits": "One verified face, one simple result. Direction parallel to sketch normal.",
            "native_test": "Creo 10 freeform bumper, 11.963093 mm, endpoints and reload verified.",
        },
        "boolean_bodies": {
            "enabled": True,
            "scope": (
                "parametric multi-body union/subtract/intersect accepting either "
                "{kind:'body', id:<int>} or {kind:'body', label:'<creating_feature_label>'} "
                "(including same-plan new_body=true extrude/revolve features)"
            ),
            "native_test": "overlapping cubes: union 1500, difference 500 and intersection 500 mm3",
            "limits": "multi-target/tool lists and keep_tools require further native validation; Creo initial body ID -5778 is supported when active (other negative IDs and empty/inactive bodies are refused); sheetmetal-to-solid fusion is refused by the Creo kernel and is no longer merely unverified: a union with the sheetmetal body as target returns ProFeatureWithoptionsCreate=-1 on both Creo 10.0.0.0 (release 42, 2026-11-28, job 3298360c095d402dbfd62a7793e6ffd3, rollback verified) and Creo 12.4 (2026-11-07), and the 0.50.0 -5778 allowance covers ordinary solid bodies only",
        },
        "rib": {
            "enabled": True,
            "scope": "native profile rib driven by an open sketch",
            "limits": "sketch must intersect the solid; material side depends on sketch direction; trajectory ribs are not wrapped",
        },
        "udf": {
            "enabled": True,
            "scope": "local UDF metadata and independent native feature-group placement with reference/variable-dimension mapping",
            "limits": "part/sheetmetal only; exact reference prompts required; assembly UDFs, quadrants, variable parameters and manufacturing UDFs are not wrapped; libraries supplied by user",
        },
        "mirror": {
            "enabled": True,
            "feature_level_mirror": False,
            "feature_level_mirror_alternative": "equivalent_construction_expansion_or_whole_part_mirror",
            "native_test": "whole solid about a principal datum plane",
            "scope": "whole-part, geometry or datum references; the receipt names the native "
            "implementation path and the reference kinds",
            "limits": "mirror op has NO 'scope' field and kind='body' is NOT supported (schema "
            "refuses both with guidance): pass plane=... and references=[...]. Native mirror "
            "targets quilts, datum planes/curves/axes/coords, whole part (kind='part'), or plan "
            "feature replay. kind='quilt_feature'/'feature' resolves PRO_QUILT items of the "
            "owning feature for quilt-producing features (fill, surface extrude/sweep/revolve/"
            "loft); surface_trim re-trims its target in place and owns NO standalone PRO_QUILT "
            "geomitem, so mirroring a surface_trim label fails natively and is refused "
            "pre-submission for same-plan quilt_feature/feature refs (BUG-374). Preferred route "
            "to mirror a trimmed sheet (and C1 mirror_body for symmetric independent thicken "
            "bodies with merge_solids=False since BUG-381): mirror the upstream untrimmed source "
            "surface sheet via mirrored sketch/surface ops (or cross-stage kind='feature' mirror), then trim with "
            "mirrored tool sketch / keep_near_point, then thicken(new_body=True). Alternative in "
            "a subsequent plan stage: mirror with kind='quilt' and id=kept_quilt_id (or "
            "result_quilt_id) from the surface_trim receipt (noted on Creo 12.4 to sometimes fail "
            "with -1 on L-trimmed quilts). "
            "On Creo 12.4 (0.104.0 feedback 2026-12-24) mirroring an L-trimmed surface quilt failed "
            "natively with ProFeatureWithoptionsCreate=-1 (PRO_TK_GENERAL_ERROR, empty "
            "feature_errors) while the same quilt thickened fine; simple untrimmed surface "
            "extrude quilts mirror OK on Creo 10.0. If quilt mirror fails, do not blind-retry: "
            "read error/feature_errors, rebuild/refit the source quilt or solidify first, or use "
            "a construction-equivalent mirrored extrude (ExtrudeOp.mirror_plane / same-plan "
            "coordinate reference, auto-expanded into mirrored sketch+extrude for XY/XZ/YZ "
            "including chained mirrors). kind='feature'/'extrude' with only 'id' now resolves "
            "the plan label alias so extrude/sweep replay still fires. For whole-part mirror "
            "use kind='part'",
        },
        "surface_offset": {
            "enabled": True,
            "tool": "creo_surface_offset",
            "scope": "offset one quilt along its surface normal by a measured distance and direction",
            "native_test": "40x20 fill offset 5 mm on both sides (2026-11-05 live): the "
            "offset wall measures 3999.9999999999995 mm3 on the positive and on the negative "
            "side (area times distance, oracle 800 x 5), the measured distance volume over area "
            "is 4.999999999999999 mm against the requested 5 mm, and both jobs report "
            "saved_file_reloaded_and_verified=true",
            "limits": "one quilt, one explicit side - the receipt direction is the requested "
            "side and the z sign is not read back from the geometry; the documented "
            "normal-to-surface offset method; the result is the offset wall, not a standalone "
            "offset quilt; it can add solid volume, and target_quilt_id names the source "
            "quilt, not a new downstream quilt; a closed quilt is not required. Measured "
            "distance is available only under offset_distance_status's planar/empty-model gate",
        },
        "surface_loft": {
            "enabled": True,
            "availability": "sdk_conditional",
            "sdk_requirements": [
                "PRO_E_BNBLN_CURVES",
                "PRO_E_BNBLN_1DIR",
                "PRO_E_BNBLN_2DIR",
                "PRO_E_BNBLN_DIR_CURVES",
                "PRO_E_BNBLN_TAN_COND",
            ],
            "enabled_semantics": "registered implementation; not verification of the loaded worker SDK",
            "tool": "creo_surface_loft",
            "reference_preflight": (
                "mode='preflight_references' checks a supplied model/revision endpoint snapshot "
                "offline. Use reference_snapshot.check_guide_intersections=true with ordered "
                "polyline_mm samples to measure section/guide crossings and traversal order."
            ),
            "sdk_requirement": (
                "PRO_E_BNBLN_* boundary-blend element ids in ProElemId.h; an SDK without them "
                "returns SURFACE_LOFT_SDK_UNAVAILABLE"
            ),
            "scope": (
                "one boundary-blend quilt from 2-32 MCP-owned section sketches, in the "
                "submitted order, optionally guided by a second direction of 2-8 guide "
                "sketches: exactly two sections are ruled (interpolation=straight), three or "
                "more are one smooth blend through every section (interpolation=smooth), and "
                "guides bend the surface through their curves. FEAT-065 M3 (Creo 12.4.0.0 "
                "live-verified 2026-11-11): sections and guides may also name an existing "
                "curve or edge id, and the first or last section may be one convergence point. "
                "FEAT-065 M4: an edge section at the first or last position may be made "
                "tangent to the face next to it (boundary_conditions)"
            ),
            "limits": (
                "2-32 sections and, optionally, 2-8 guides (PRO_E_BNBLN_2DIR); straight is "
                "exact only with two sections and is refused above two (the kernel fits one "
                "smooth blend through 3+ sections: 40/60/40 mm measured 2101.25 mm2, not the "
                "2000.00 a piecewise ruled surface would give); each sketch section and each "
                "sketch guide must own exactly one non-composite curve (two curves are accepted "
                "for a closed section profile only), no sketch may be repeated across sections "
                "and guides, and one guide alone never regenerates (2DIR needs two curves; "
                "measured 2026-11-11); FEAT-101 3A: with guides, the resolved mesh is checked "
                "before the feature exists (operation precheck block: every guide must cross "
                "every open section once and all guides must cross the sections in the same "
                "order; a guide opposed to the majority is reported with blocking=false "
                "(FEAT-101 3B: the kernel aligns it, 0.0 mm measured) and a blocked "
                "mesh fails with SURFACE_LOFT_PRECHECK_REJECTED naming the curve; a guide the "
                "kernel still refuses after that fails regeneration instead of being "
                "silently dropped; no closed surface or solid output; restricted public "
                "control_points (FEAT-271) is supported on creation_route='resident_panel' "
                "only: exactly 2 open non-composite curve sections, no guides, 1-2 sets "
                "([[{section:0, t:0..1}, {section:1, t:0..1}], ...], strictly increasing t "
                "per section), and a ready resident callback (protocol 4); out-of-bounds "
                "requests fail closed pre-submission with LOFT_CP_* codes (LOFT_CP_ROUTE / "
                "LOFT_CP_SECTION_COUNT / LOFT_CP_GUIDES_UNSUPPORTED / LOFT_CP_SET_COUNT / "
                "LOFT_CP_POINT_SECTION / LOFT_CP_RANGE / LOFT_CP_DUPLICATE / LOFT_CP_ORDER); "
                "continuity is 'tangent' only (below); section order is the loft direction; "
                "closure comes from "
                "ProQuiltVolumeEval, so an open quilt is reported open instead of assumed. "
                "FEAT-065 M3 input forms, live-verified on Creo 12.4.0.0 on 2026-11-11 (40 live "
                "checks): {kind:'curve',id:N} and {kind:'edge',id:N} as one-item sections or "
                "guides (one geometry item per holder, no multi-edge chain per slot) - two "
                "strip top edges plus two sketch guides bridged at 800 mm2 with a 0 mm seam "
                "gap, a projected-curve "
                "section ruled at 1131.37 mm2, three YZ ellipse sections along X at "
                "2075.38 mm2 - and one convergence point {kind:'point',id:N} / "
                "{kind:'datum_point_feature',label} at the first or last section only (never a "
                "guide, never two points); the point is placed with "
                "PRO_CURVCOLL_ADD_POINT_INSTR, which Probbl.h does not document for a chain "
                "holder, and the same ellipses closed at x = 60 mm measured 2415.05 mm2; each "
                "source record carries live_verified=true and unverified_input_forms stays in "
                "the receipt for compatibility, always empty; a bad id fails with "
                "SURFACE_LOFT_INPUT_REJECTED and failed_loft_input; creo_inspect_model "
                "enumerates solid edges only, so read a quilt edge id from "
                "creo_measure_surface_group group.open_edge_records (FEAT-065 T1b, "
                "live-verified in the same run). FEAT-065 M4 boundary_conditions "
                "([{boundary: first_section|last_section|first_guide|last_guide, condition: "
                "free|tangent|curvature|normal}], at most 4, each boundary once): 'tangent' is "
                "published at first_section/last_section only, where that section is an edge "
                "{kind:'edge',id:N} with a single adjacent face (a quilt boundary edge); the "
                "direction is fixed - the surface leaves the boundary continuing the "
                "neighbouring face, with no flip or weight (PRO_E_BNBLN_TAN_COND_TYPE 2 and "
                "PRO_E_BNBLN_STRETCH -1 at the first / +1 at the last section, kernel-default "
                "connect chain); measured on Creo 12.4.0.0: two vertical 40x10 mm strips 20 mm "
                "apart bridged by their top edges became an arch of 982.5888 mm2 (bounding box "
                "z up to 15.12 mm) with G1 0.0 deg at both seams, where the free bridge is the "
                "800 mm2 plane at 90 deg, and reversing one strip's sketch gave the same "
                "result; 'free' is accepted on any boundary and writes nothing; 'curvature' is "
                "refused because the candidate value 3 kept a 90 deg seam (915.99 mm2), "
                "'normal' because value 4 built the same plane as free, and a non-free guide "
                "boundary because guide boundaries were not measured; these are refused before "
                "a job, and the native executor repeats the refusal "
                "(SURFACE_LOFT_BOUNDARY_CONDITION_REJECTED, reason not_available) before any "
                "feature exists"
            ),
            "unavailable_fields": {
                key.split(".", 1)[1]: reason
                for key, reason in UNAVAILABLE_FIELDS.items()
                if key.startswith("surface_loft.")
            },
        },
        "surface_round": {
            "enabled": True,
            "tool": "creo_surface_round",
            "scope": (
                "one constant, chordal (round_type='chordal', chordal_length_mm) or conic "
                "(round_type='conic', conic_rho in [0.05, 0.95]) round on the edge shared by "
                "two member faces of one quilt (PRO_FEAT_ROUND with PRO_ROUND_REF_SURF_SURF); "
                "the result stays on the same quilt and reports its measured face count, area "
                "and closure"
            ),
            "native_test": (
                "2026-11-08 Creo 12.4.0.0 constant round (4-face quilt -> 5 faces, "
                "saved_file_reloaded_and_verified=true); 2026-12-30 Creo 10.0.0.0 (release 42) "
                "FEAT-271 Task 3.3 live verification: Chordal 7.0 mm measured exact 7.000 mm "
                "chord across 3 stations (0.0 mm error, saved_reloaded=true), Conic rho=0.3 "
                "read back exact 0.3 via ProFeatureElemtreeExtract with face_count 2->3 "
                "(saved_reloaded=true), and oversize/non-adjacent/foreign-face negatives "
                "rolled back cleanly (rollback_succeeded=true, inspection_source=rollback_verified)"
            ),
            "limits": (
                "exactly two member faces of one quilt with one shared edge, one reference set "
                "(kernel decides adjacency); "
                "Chordal requires explicit chordal_length_mm in (0, 10000] mm; Conic requires "
                "conic_rho in [0.05, 0.95] (uses radius as leg length); G2 curvature-continuous "
                "(round_type='g2' / curvature_continuous / g2) remains Fail-Closed "
                "(SURFACE_ROUND_G2_UNVERIFIED) because Creo 10 live seam inspection measured "
                "0.033761 /mm max curvature jump (> 0.005 /mm tolerance); no variable radius, "
                "full/through-curve radius, edge chain, transitions, multi-set or solid target; "
                "the quilt result is open by nature, so no solid volume is expected"
            ),
        },
        "surface_curvature": {
            "enabled": True,
            "tool": "creo_measure_surface_curvature",
            "scope": (
                "read-only numerical curvature analysis of one or two member faces of one "
                "quilt: principal curvatures (1/mm), curvature radii (mm), principal "
                "directions, the aggregate max absolute curvature and min curvature radius, "
                "and, for two faces sharing an edge, the normal angle across that edge"
            ),
            "native_test": (
                "2026-11-08 Creo 12.4.0.0 live: a planar 40x20 surface_loft quilt measures "
                "0.0 1/mm max absolute curvature with 144/144 samples inside the face and "
                "min_curvature_radius_mm=null (reason zero_curvature); an R8 revolve sphere "
                "measures 0.12500000000000003 1/mm and 7.999999999999998 mm; two adjacent "
                "planar walls report g1_max_angle_deg=90.0 over 1 shared edge and 17 samples "
                "with within_g1=false; revision stays unchanged (read-only)"
            ),
            "limits": (
                "no zebra-stripe or curvature-comb image: Toolkit has no such API, and the "
                "numeric analysis is the declared equivalent; every sample is a UV cell "
                "centre checked with ProSurfaceUvpntVerify, so a trimmed face reports only "
                "samples inside its contour (outside samples are counted, not measured); a "
                "failed curvature query is a count plus a reason, never zero curvature; an "
                "unknown unit scale keeps 1/mm and mm values null; the G1 angle is the angle "
                "between the two kernel normals as returned (an opposite-wound neighbour "
                "would read near 180 degrees and must be confirmed live); the 0.5 degree "
                "threshold only sets within_g1 and never replaces the measured angle; only "
                "the dedicated read-only tool keeps the revision unchanged - the generic "
                "execute_plan entry is a write job and saves the model"
            ),
        },
        "surface_quality_inspect": {
            "enabled": True,
            "tool": "creo_inspect_surface_quality",
            "queries": "1..128 {origin, direction} forward first hit or {target_point} interior projection in mm, optional quilt_id. Read evaluations[].hit before using point_mm, normal and tangent_u/v.",
            "offline_g2_snapshot": "Sampled seam G2 on a supplied bicubic patch pair or a bilateral receipt with first and second surface derivatives in mm.",
            "scope": (
                "read-only two-edge seam inspection (bidirectional sampling for max_gap_mm, "
                "max_normal_angle_deg via inward vectors, worst positions, valid sample counts "
                "and partial-overlap coverage; seam.sampled_g1 checks both complete sampled edges) "
                "and single-face smoothness check (curvature jumps "
                "against absolute and median-relative thresholds to locate sudden ripples without "
                "flagging planes or uniform cylinders)"
            ),
            "limits": (
                "Choose one: shared_edge (two incident faces), seam_plane {origin,normal} + "
                "seam_faces (1-2) or seam_quilt (quilt_alias supported), or two explicit open boundary edges ({kind:'edge',id:N}) "
                "and/or 1-8 faces ({kind:'surface',id:N}); for edges only, double-sided edges are "
                "refused; offline C++ core verified on analytic plates, holed plates, strips and "
                "rippled faces; merged seams verified on Creo 10. Plane cuts require one open branch or one shared edge. Inspect position_samples, angle_samples, curvature_samples and side_a_valid_samples/side_b_valid_samples separately"
            ),
        },
        "spatial_curves": {
            "enabled": True,
            "tools": ["creo_curve_from_points", "creo_curve_two_projections"],
            "scope": (
                "create a 3D datum curve from ordered [x,y,z] mm points in memory via "
                "ProImportfeatCreate(PRO_INTF_NEUTRAL) with zero external .ibl file or ATB link "
                "and per-point distance readback; create an associative 3D curve from two sketches "
                "via PRO_CURVE_TYPE_TWO_PROJ with branch disclosure; prototype "
                "curve_from_surface_uv evaluates UV points into an in-memory PRO_INTF_NEUTRAL curve; "
                "plan op intersect_curve (Creo 10 live-verified, FEAT-271 Task 2.1) creates "
                "Quilt–Quilt or Quilt–datum-plane (locked to PRO_CURVE_TYPE_MULTIPLE_SEL + "
                "PRO_SURFACE) intersection curves with individual branch reporting (never merged), "
                "require_single multi-branch refusal and nearest_midpoint tie refusal; "
                "plan op surface_curve_offset (Creo 10 live-verified, restricted-public) creates "
                "explicit kernel_normal_to_surface curve offsets (PRO_CURVE_TYPE_OFFSET / "
                "PRO_OFFSET_FROM_SURFACE, fixed minimal tree) on positive/negative sides"
            ),
            "limits": (
                "creo_curve_from_points creates an imported in-memory curve without per-point "
                "parametric dimension editing and writes no temporary .ibl file (nor does it call "
                "ProDatumcurveFromfileCreate); composite_curve and helical_sweep expand into "
                "curve_from_points so they likewise use in-memory PRO_INTF_NEUTRAL with no .ibl "
                "file or ATB link (mirror replay of such curve-backed features also calls "
                "curve_from_points); creo_curve_two_projections discloses multiple_branches when "
                "more than one simple curve branch is produced; curve_from_surface_uv is an "
                "in-memory PRO_INTF_NEUTRAL prototype (no .ibl file) that is not associative to "
                "parent surface edits. surface_curve_offset is strictly limited to explicit "
                "offset_semantics='kernel_normal_to_surface' (distance_mm is kernel normal offset, "
                "NOT geodesic or on-surface arc length; PRO_CURVE_TYPE_OFFSET_IN_QUILT=52 and "
                "PRO_OFFSET_BOUNDARY=2 have no C TOOLKIT creation tree and remain Fail-Closed). "
                "FEAT-271 T2.1 unverified ops (project_curve_chain, wireframe_chain_loft) stay "
                "in UNAVAILABLE_OPERATIONS and Fail-Closed: Project has no C TOOLKIT element tree "
                "(PRO_CURVE_TYPE_PROJECTED=8 Reserved, Datum_curves.html), and wireframe_chain_loft "
                "element_tree surface completion returns -1 on Creo 10"
            ),
        },
        "sweep": {
            "enabled": True,
            "native_test": "straight and quarter-circle trajectories; solid add, straight cut, open surface followed by thicken, symmetric thin; named section edits, native ID preservation, analytic volume checks, save/erase/reload and failed-assertion rollback on 2026-10-11; the surface mode was measured on 2026-11-05 with a 40x20 profile swept 20 mm: open 2400.000 mm2 (2*(40+20)*20), capped 4000.000 mm2 (walls plus two 40x20 caps) and the capped quilt solidifies to 15999.999999999998 mm3 (40*20*20)",
            "frame_options": (
                "Default frame uses PRO_FRAME_NORM_ORIGIN + PRO_FRAME_MIN + PRO_FRAME_DEFAULT_START_X "
                "(Creo's default start X does NOT guarantee +X projection and accumulates torsion twist on 3D helices; "
                "always inspect sweep_geometry.section_frame, which is preserved in compact receipts). "
                "Pass pivot_direction (e.g. {'kind':'datum_plane','axis':'z'} or a datum_feature/datum_axis) to use "
                "PRO_FRAME_PIVOT_DIR + PRO_FRAME_CONSTANT so the section plane contains the pivot axis with zero twist; "
                "pass constant_normal_direction (FEAT-190, e.g. {'kind':'datum_plane','axis':'z'}) to use "
                "PRO_FRAME_CONST_Z_DIR + PRO_FRAME_MIN so the section plane stays perpendicular to that axis (e.g. "
                "parallel to FRONT/XY along a 3D helix); pass profile_frame={'u_axis','v_axis'} "
                "to align 2D profile axes deterministically to world vectors in the section plane."
            ),
            "limits": "constant section (ProSweep.h documents no variable or multi-section sweep), so a boundary blend through several sections is not reachable through this route; thin is total symmetric wall thickness. trajectory_start ('start'|'end') / flip_trajectory (FEAT-242) request logical chain start/end; Creo kernel fixes chain start for some sketch trajectories regardless of ProCollection order/direction — receipt reports trajectory_start_verified, and an unachieved explicit request fails fast with SWEEP_TRAJECTORY_START_NOT_ACHIEVED carrying measured section_frame (origin/normal) instead of silently sweeping from the wrong end. profile_frame aligns u/v axes in the measured section plane (check det/orthogonality to section_frame.normal); profile 2D coords are relative to section_frame.origin_mm",
        },
        "helical_sweep": {
            "enabled": True,
            "frame_mode_default": "constant_axis",
            "frame_convention": (
                "Default frame_mode='constant_axis' (0.82.0+) uses native PRO_FRAME_PIVOT_DIR + PRO_FRAME_CONSTANT "
                "along the helix axis with profile_frame aligned so u=+radial_outward (away from axis) and v=+axis "
                "in the exact axial plane (zero cumulative twist across hundreds of turns; axial thread profiles map 1:1). "
                "frame_mode='constant_normal' (FEAT-190) uses PRO_FRAME_CONST_Z_DIR + PRO_FRAME_MIN so the section stays "
                "perpendicular to the helix axis without rotating around it (pure parallel translation). "
                "frame_mode='constant_normal_follow_axis' (FEAT-205 / BUG-330) splits the helix into twist_segments "
                "phase-continuous constant_normal sub-sweeps (with tiny <=0.02 mm internal seam overlap on solid/cut "
                "modes to prevent coplanar boolean regeneration failure while keeping start/end caps exact) whose "
                "profile_frame rotates around axis to each segment's midpoint angle. For Z-parallel axes without "
                "explicit profile_frame, constant_normal and constant_normal_follow_axis default to world XY "
                "([1,0,0],[0,1,0]) relative to start_point_mm (pass explicit profile_frame={'u_axis','v_axis'} if "
                "authoring in local_u_axis/local_v_axis; receipts expose profile_frame_base_u_axis, "
                "profile_frame_base_v_axis, and profile_frame_source). "
                "Optional start_direction=[dx,dy,dz] (FEAT-206) pins 0-deg reference u_axis perpendicular to "
                "axis to avoid reverse-axis v=axis x u sign ambiguity; helical_sweep receipts expose "
                "local_u_axis, local_v_axis, axis_unit, start_point_mm, and end_point_mm. "
                "Optional trajectory=<curve_label> sweeps directly along an existing curve_from_points/composite_curve. "
                "Legacy frame_mode='normal_to_trajectory' uses PRO_FRAME_NORM_ORIGIN + PRO_FRAME_MIN (twists ~pitch/R rad per turn)."
            ),
            "sampling_and_chunking": (
                "auto_chunk=true (default) splits trajectories exceeding 2047 segments per curve_from_points "
                "(in-memory PRO_INTF_NEUTRAL, no .ibl file) into phase-continuous "
                "chunks instead of silently lowering points_per_turn. Each expanded sweep returns helical_sweep metadata "
                "(requested_points_per_turn, effective_points_per_turn, requested_segments, effective_segments, "
                "chunk_index, chunk_count, truncated, estimated_max_chord_error_mm) and sweep_geometry.section_frame. "
                "For fine-pitch high-precision threads where default points_per_turn=16 chord error (~0.0192*R) is large "
                "relative to tooth depth, pass points_per_turn=32..36 explicitly."
            ),
            "cut_tip": (
                "For mode='cut' external threads on a cylinder, extend the outer profile edge >=0.02-0.05 mm past the "
                "cylinder surface along the flank slope to avoid tangent cut regeneration failures; verify threads by "
                "outer cylindrical residual surface area and native_outline_mm, not volume alone."
            ),
        },
        "draft": {
            "enabled": True,
            "native_test": "constant unsplit planar-wall draft and Creo 10 cylindrical boss with solid-face, datum-plane and datum-axis neutral/pull references, signed angles, both flip orientations and save/reload",
            "direction": (
                "flip=false writes PRO_DIRECTION_FLIP_ALONG (direction_flip_code=1, effective_flip=false) "
                "and flip=true writes PRO_DIRECTION_FLIP_AGAINST (direction_flip_code=-1, effective_flip=true); "
                "on a +Z boss with positive angle, solid bottom surface flip=false removes material while XY datum_plane flip=false adds material on Creo 10; "
                "check material_effect ('added'/'removed'/'unchanged'/null) and material_delta_mm3"
            ),
            "limits": "variable, split and rib draft are not high-level tools",
        },
        "loft": {
            "enabled": True,
            "tool": "creo_loft",
            "scope": "direct native solid Blend from independent MCP-owned XY sketches ordered by increasing Z; create in a feature plan or append to an owned part",
            "interpolation": ["straight", "smooth"],
            "section_count_input_range": [2, 20],
            "runtime_admission": {
                "status": "requires_ready_callback",
                "check_tool": "creo_callback_status",
                "callback_free_tool": "creo_new_loft_part",
            },
            "native_test": "3/4/6 straight and smooth factory cases; append 3/smooth to an existing saved base, preserve native IDs, edit dimensions, verify all-section STL, save/erase/reload and failed-append rollback with a live refresh",
            "limits": "solid add into the default body only; no cut/surface/new_body, nonparallel sections or endpoint tangency/curvature controls; surface output belongs to creo_surface_loft (2-32 sections plus optional guides), and mode='surface' is refused before a job; native reports support Chinese/English Creo; requires explicit resident callback initialization before modeling under every loader policy, otherwise rejects before DLL load; modeling never loads DLLs or changes security policy",
            "callback_setup": "creo_capabilities.direct_blend_callback lists the generated registry_file; load/start it via Creo Auxiliary Applications and review the DLL prompt before modeling",
        },
        "loft_seed": {
            "enabled": True,
            "tool": "creo_new_loft_part",
            "target_scope": "new_part_only",
            "scope": "new native part ONLY for the Blend feature itself (new_part_only; cannot insert a Blend into an existing model, though subsequent non-loft features CAN be appended to the created part via creo_execute_plan) by rebinding an automatically selected bundled seed or explicit compatible seed to new XY/YZ/XZ sketch/airfoil sections",
            "section_count_input_range": [2, 20],
            "seed_section_count_must_match": True,
            "callback_required": False,
            "geometry_verification": "Confirms requested sketch dependencies, positive solid volume and end-plane coverage before saving and after reload. Use assertions.volume_mm3 and assertions.bbox_mm for independent numeric targets.",
            "interpolation": ["straight", "smooth"],
            "tested_section_count_mode_pairs": [
                {"section_count": 2, "interpolation": "straight"},
                {"section_count": 2, "interpolation": "smooth"},
                {"section_count": 3, "interpolation": "straight"},
                {"section_count": 3, "interpolation": "smooth"},
                {"section_count": 4, "interpolation": "straight"},
                {"section_count": 4, "interpolation": "smooth"},
                {"section_count": 5, "interpolation": "straight"},
                {"section_count": 5, "interpolation": "smooth"},
                {"section_count": 6, "interpolation": "straight"},
                {"section_count": 6, "interpolation": "smooth"},
                {"section_count": 7, "interpolation": "smooth"},
                {"section_count": 8, "interpolation": "smooth"},
            ],
            "missing_bundled_combinations": [],
            "mode_verification": "requested interpolation must match the saved seed; native PRO_FEAT_INFO checked before save, after parameter edits and after reload",
            "compatibility_evidence": (
                "external Creo 9 reported the tested seeds failing with -16; a Creo 10 "
                "three-section success is on record; the current session and the other seeds "
                "are unverified"
            ),
            "load_failure_diagnosis": (
                "a failed native load keeps the original API, error code and stage plus the seed "
                "identity, SHA256 and the session release; the error alone never names the cause"
            ),
            "native_test": "five-section smooth rectangles and NACA 0012 spline airfoils; middle sketch/plane edits; saved reload, all-section STL checks and failed-assertion rollback; two-section rectangle/circle/triangle regression",
            "limits": "new_part_only for Blend creation (cannot insert a Blend into an existing part, though non-loft features such as sketch/extrude/revolve/hole/axis_pattern/round CAN be appended to the created part via creo_execute_plan); bundled seeds cover 2/3/4/5/6 straight and 2/3/4/5/6/7/8 smooth (12 seeds total; 9-20 sections require an explicit compatible seed_file and seed_feature_id), Chinese/English Creo; parallel sketches on one principal plane family ('XY' along Z, 'YZ' along X, or 'XZ' along Y) with strictly increasing offsets and non-self-intersecting closed loops; no seed section insertion/removal, mode conversion, cut/surface or tangency controls (3-section smooth may bulge mid-span without tangent constraints; add intermediate sections or use three-point-arc revolve(mode='add') for axisymmetric spindles); use direct creo_loft for existing-target Blend insertion; seed endpoint settings and datums are inherited; input range is not proof that every count/profile is tested; free endpoints may produce identical geometry with two sections",
        },
    }
