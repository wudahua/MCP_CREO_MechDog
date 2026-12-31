"""Families Modeling capability families (DEV-119)."""

from __future__ import annotations


def modeling_families() -> dict:
    return {
        "seed_library": {
            "enabled": True,
            "scope": "MIT native seeds bundled with source; SHA256 validation, local registration and automatic count/mode selection",
            "automatic_pairs": [
                "2/straight",
                "2/smooth",
                "3/straight",
                "3/smooth",
                "4/straight",
                "4/smooth",
                "5/smooth",
                "6/straight",
                "6/smooth",
            ],
            "available_scope": (
                "available means the seed file bytes match the published SHA256; it does not mean "
                "the current Creo session can load this seed"
            ),
            "native_load_probe": (
                "not_performed; listing and validation never connect to Creo and never trial-load "
                "a seed"
            ),
            "compatibility_evidence": (
                "external Creo 9 reported the tested seeds failing with -16; a Creo 10 "
                "three-section success is on record; the current session and the other seeds "
                "are unverified"
            ),
            "production_version": (
                "seed_build_version stays null until a traceable generation record or reliable "
                "native evidence names it for the exact seed SHA256; the UGC header token is "
                "kept as an unverified clue only"
            ),
            "limits": "no automatic download, arbitrary seed generation or mode/count conversion",
        },
        "airfoil": {
            "enabled": True,
            "scope": "symmetric NACA 00xx native sketch splines; chord/thickness/twist/origin/pivot edits preserve sketch and Blend IDs",
            "native_test": "five smooth stations, two sequential middle-section edits and edit after a native group axis pattern; STL section comparison",
            "limits": "no camber; metadata driven MCP edits, not Creo relation-driven airfoil dimensions; creation-time sample count is fixed",
        },
        "sketch_dimensioning": {
            "enabled": True,
            "modes": ["auto", "autodim", "coordinates"],
            "principal_planes": {
                "XY": {"u_axis": [1, 0, 0], "v_axis": [0, 1, 0], "normal": [0, 0, 1]},
                "XZ": {"u_axis": [1, 0, 0], "v_axis": [0, 0, 1], "normal": [0, -1, 0]},
                "YZ": {"u_axis": [0, 1, 0], "v_axis": [0, 0, 1], "normal": [1, 0, 0]},
            },
            "scope": "auto selects native coordinate dimensions on any valid sketch plane for supported undimensioned profiles with at least 10 expanded entities or coordinate/radius magnitude above 1000 mm; coordinates can be requested explicitly",
            "native_test": "19-line large-coordinate profile, R40000 12-gon, large capsule on XY and rotated/translated XZ, large YZ circle and explicit-coordinate rectangle; native sketch/solid IDs, named dimension edits, STL boundaries and save/erase/reload verified",
            "limits": "auto selects coordinates for supported unconstrained profiles of any size (line/centerline/rectangle/polyline/circle) and rejects absolute deviation (including translation) above 1e-5 mm or geometry_tolerance_mm, and rejects incomplete measurement; spline uses autodim, while b_spline/arc/ellipse try autodim first in auto mode and fall back to coordinates if autodim fails on an unconstrained coordinate-supported profile; explicit dimensioning='coordinates' supports line/centerline/rectangle/polyline/circle/arc/ellipse and exact b_spline (control points, degree, optional knots; approximation_segments is not required there) on any valid sketch plane (principal string or dictionary plane), without user dimensions/constraints; an interpolating spline cannot be coordinate-dimensioned because Creo's standard point references expose no internal interpolation-point index, so submit it with dimensioning='autodim' and an explicit geometry_tolerance_mm such as 0.001 (the solved curve is still measured against every input point), and do not reuse those points as b_spline control points because that changes the curve; input u/v components are named after their dominant native section axis; actual geometry checked to 1e-5 mm when creating/replacing; centerlines are verified as infinite lines (direction and offset) and skewed centerlines carry no endpoint dimensions; no normalization or rigid solving; solid extrude/revolve admission checks multi-loop input for open, branched, self-intersecting, intersecting, tangent, zero-area and near-tolerance contours and rejects only confirmed cases; sketch results report analytic contour/entity counts plus the solved native section counts (any b_spline/spline/ellipse entity sets profile analysis='partial', so those counts are a lower bound: compare with native_section, never read the partial profile as a missing contour); geometry_deviation reports post-solve fidelity at SectionRegenerate and CompleteFeature with bounded samples (unavailable measurements stay null with a reason, never zero); coordinates rejects shape changes above 1e-5 mm and autodim warns above 1e-3 mm unless geometry_tolerance_mm forces a stricter or looser cap (finite positive number; bool/NaN/Inf/zero/negative rejected; an explicit cap also rejects unmeasurable geometry); in explicit coordinates a measured rigid-body translation (every named point moved by the same vector, shape residual <= 1e-9 mm) is a solver artefact rather than a shape change, so it is accepted up to 1e-2 mm and reported with accepted_rigid=true, beyond which it is rejected with the measured translation and the limit; deformed profiles are still rejected at the shape gate; sketch_shifted publishes the post-solve movement at the top level (detected, rigid, translation_mm, residual_mm, shape_deviation_mm, accepted_rigid, max_point_mm, bounded sample) and accepted_by_request marks a moved sketch that only an explicit tolerance let through; geometry_tolerance_mm is an acceptance threshold, not a solve precision; no coordinates_lenient mode; the native solver remains authoritative; not proof of every constraint or extreme shape",
        },
        "sketch_geometry_edit": {
            "enabled": True,
            "scope": "in-place geometry replacement; entity names/types/counts and sketch feature ID retained; dimensions rebuilt using auto/autodim/coordinates",
            "native_test": "large 19-line and capsule replacements preserve downstream extrusion IDs, geometry, saved reload; failed dimension assertions roll back and live refresh confirms restoration",
            "limits": "replaces prior dimensions/constraints and clears airfoil metadata; query new named dimension IDs after replacement; spline/ellipse retain the original autodim path (an interpolating spline cannot be coordinate-dimensioned: use geometry_tolerance_mm for the explicit fidelity bound, and do not reuse its points as b_spline control points); changing an interpolating spline's points in place is not supported because the rebuilt autodim section stays unregenerated - an identical payload is verified without re-solving, otherwise create a new sketch feature with dimensioning='autodim' and an explicit geometry_tolerance_mm such as 0.001; coordinate mode cannot be mixed with user constraints; auto on eligible replacements enforces absolute deviation including translation; geometry_deviation reports post-solve fidelity for edited sketches at SectionRegenerate and CompleteFeature under the same geometry_tolerance_mm contract as creation (an independently verified identical payload skips the re-solve and reports the deviation as explicitly unavailable); sketch_shifted reports the same rigid-translation verdict as creation, accepted_rigid marks a measured rigid move inside the 1e-2 mm limit, and accepted_by_request marks an explicit tolerance that let a moved edit through",
        },
        "feature_lifecycle": {
            "enabled": True,
            "tool": "creo_execute_plan",
            "op": "feature_state",
            "actions": ["delete", "suppress", "resume"],
            "scope": (
                "managed part/sheetmetal ordinary sketches, datums, protrusion/revolve and "
                "their cuts, group and pattern headers; explicit label/ID targets with real "
                "before/after status per target"
            ),
            "dependency_rule": (
                "every affected descendant must be listed explicitly; a missing dependency "
                "returns the dependency list and refuses the plan (native re-checks before "
                "executing; no automatic cascade). Auto-created unnamed (no_name) supporting "
                "datum planes owned by a deleted feature are automatically included in "
                "auto_included_dependencies and tombstoned together"
            ),
            "identity": (
                "deleted labels become tombstones and are never rebound unless deleted with "
                "purge_label=true (creo_delete_feature / feature_state); suppression keeps "
                "the feature identity; resume applies only to suppressed targets"
            ),
            "suppression_registry": (
                "intentional suppression is recorded per model/job and participates in health, "
                "saved-reload and rollback comparison; unrecorded suppression stays unhealthy"
            ),
            "limits": (
                "assembly components use remove_component; system-required objects (default "
                "coordinate system and template datums) and individually targeted group/pattern "
                "members are refused; unrecorded or inconsistent suppression is refused; "
                "native acceptance pending"
            ),
        },
        "placement": {
            "enabled": True,
            "scope": "native body FlexMove or quilt/geometry Move, in-place translation/rotation edits, local feature groups, reorder and axis patterns",
            "native_test": "body rotate/translate/edit with true solid bounding boxes; quilt rotate/translate/thicken/edit; five-section blade group pattern and later airfoil edit; save/erase/reload",
            "limits": (
                "rotation components are limited to -180..180 degrees and an out-of-range "
                "request is refused before submission with its equivalent angle (225 -> -135); "
                "both backends normalize into that same interval, so -135 and 225 address the "
                "same rotation; a failed transform reports failed_transform with backend, "
                "requested and normalized angles, translation, keep_original, reference "
                "count and a bounded selection block (requested body ids, selected surface "
                "count, model counts at op start), and the plan rolls back; a keep_original "
                "copy takes the whole current body and accumulates inside it, so an appended "
                "copy can fail when it overlaps the copies already there (reproduced on Creo "
                "12.4 in four independent models at operation index 4 with the same angle "
                "set, also reported on Creo 10; root cause identified as the copy selection "
                "semantics plus overlap/regeneration, no behavior fix shipped); the failure "
                "follows the model state and the angle rather than the copy count (the same "
                "five copies succeed when the first angle differs) and splitting the copies "
                "into smaller batches does not avoid it, so the former 'at most four copies "
                "per batch and re-reference the current body ID in the next batch' advice is "
                "withdrawn; keep one copy set in one plan and use a separate model when a "
                "fixed-original copy is needed; body branch can require Flexible Modeling "
                "license; copy-original, multiple bodies, custom csys, complex quilts and "
                "datum/curve combinations require local validation; axis_pattern cannot use "
                "standalone round or chamfer features as leader (Creo TOOLKIT returns -25, "
                "AXIS_PATTERN_UNSUPPORTED_LEADER) - apply one round/chamfer op with edge_filter "
                "(e.g. on_face/min_dihedral_deg/expected_count) to cover all symmetric edges"
            ),
        },
        "drawing": {
            "enabled": True,
            "scope": "native DRW sheets, general/projected views, driving dimensions, notes, tables, edits, deletion, PDF and native annotations",
            "annotations": {
                "import": "copy a saved DRW, preserving sheets, views and existing model links",
                "dimensions": "native tolerances on drawing-owned dimensions (optional label & enable_tol_display)",
                "gtol": "native single-row geometric tolerance frame, optional part-view edge leader; deletable via drawing_delete(kind='gtol')",
                "roughness": "installed Creo surface-finish symbol with editable Ra in micrometres, optional part-view edge leader; deletable via drawing_delete(kind='roughness')",
            },
            "limits": (
                "drawing tolerance edits apply to drawing-owned dimensions only and do not modify "
                "referenced part dimensions; edge leaders require a part view (no assembly-view "
                "leaders or multi-row composite GD&T frames); geometric_tolerances/surface_roughness "
                "inspection lists MCP-created annotations only; sections, detail views and automatic "
                "BOM are not created by the drawing tools"
            ),
        },
        "datums": {
            "enabled": True,
            "scope": (
                "coordinate systems and dimensioned point arrays in addition to planes "
                "and axes; datum_plane also accepts the three-point form "
                "{kind:'through_points',points:[label_a,label_b,label_c]} with three "
                "distinct single-point datum_points labels created earlier in the same "
                "plan (mutually exclusive with angle/axis/nonzero offset; external "
                "{thru_points:[...]} spellings must be converted first)"
            ),
            "native_test": "XYZ offsets 10/20/30, Z rotation 45 degrees, native origin check and offset dimension edit",
            "limits": (
                "three-point planes: offline contract and native judgment implemented "
                "(FEAT-053), live-verified on Creo 10.0.0.0 (oblique planes and cuts); "
                "Creo 12.4 live acceptance pending; no four-point fitting "
                "and no guessing a point out of a multi-point feature"
            ),
        },
        "surface_solid": {
            "enabled": True,
            "scope": (
                "surface-mode extrude and revolve (including partial angles), planar fill, "
                "thicken and solidify; surface sweep and axis pattern on surface features "
                "are available within their existing operation contracts"
            ),
            "native_test": "20 x 10 fill, symmetric thickness 2 to 3; plane cut of a cube",
            "limits": (
                "closed-quilt solidification is published (measured volume plus rollback "
                "on an open quilt); thin offset on a trimmed quilt stays gated because "
                "surface_trim offset_mm removes a band instead of moving the cut; "
                "curved-quilt thicken side options beyond the published symmetric case "
                "need further native validation"
            ),
        },
        "jpeg_focus": {
            "enabled": True,
            "tool": "creo_export_model",
            "scope": "jpeg_options.focus_box_mm=[[xmin,ymin,zmin],[xmax,ymax,zmax]], padding_ratio 0..1 (default 0.08). Restores view and pan/zoom.",
        },
        "geometry_import": {
            "enabled": True,
            "tools": ["creo_execute_plan"],
            "scope": (
                "import one STEP or IGES file into its own new part: the plan holds exactly "
                "the import_geometry operation and no model_id, and the native route calls "
                "ProIntfimportModelWithOptionsMdlnameCreate with PRO_IMPORTREP_MASTER instead "
                "of copying the part template; the imported part is what a later "
                "assemble_component places (Creo 12.4.0.0 live-verified 2026-11-13)"
            ),
            "native_test": (
                "2026-11-13 live on Creo 12.4.0.0: STEP import create_code=0, one closed "
                "quilt 440.0 mm2, feature_count=2, saved and reloaded; IGES import "
                "create_code=0, six quilts 1540.0 mm2, saved and reloaded; both in mm with "
                "profile_source=creo_default"
            ),
            "limits": (
                "one import per plan and never into an existing model, because the documented "
                "call creates the model itself and returns it as the job's model; profile is "
                "optional and defaults to Creo's own import settings (a passed profile stays "
                "valid for the whole session, so the receipt reports profile_source); the "
                "imported model must be millimetres or the existing unit gate refuses it after "
                "the import; a licence refusal keeps its own code (PRO_TK_NO_LICENSE); quilt "
                "closure is only reported when exactly one quilt exists; Creo 10 and "
                "pure-surface (non-solid) imports are not live-verified, and the operation "
                "cannot continue in the same plan with other features"
            ),
        },
        "surface_chain": {
            "enabled": True,
            "tools": [
                "creo_surface_loft",
                "creo_surface_trim",
                "creo_project_curve",
                "creo_surface_offset",
                "creo_quilt_merge",
                "creo_measure_surface_group",
                "creo_surface_round",
                "creo_measure_surface_curvature",
                "creo_inspect_surface_quality",
                "surface_extend",
                "delete_body",
                "delete_quilt",
            ],
            "scope": (
                "boundary-blend a quilt from 2-32 sketch sections (two ruled, three or more "
                "one smooth blend) with optional guides, plus curve/edge ids and one "
                "convergence point as FEAT-065 M3 inputs (Creo 12.4.0.0 live-verified) and "
                "tangency to the face next to an edge first/last section (FEAT-065 M4) "
                "(measured area and closure); extend one-sided quilt boundary edges via "
                "surface_extend (PRO_FEAT_EXTEND, extend_type='same' [2] or 'tangent' [3], "
                "edge_near / all_boundary_edges / explicit edge refs, v0.122.0); remove "
                "active solid bodies via delete_body (PRO_FEAT_REMOVEBODY) or strip all "
                "surfaces of a target quilt via delete_quilt (PRO_FEAT_RM_SURF); trim one quilt "
                "with another quilt, a datum-plane label or a curve geometry id, naming the "
                "kept side either by the one/two flag or by keep_near_point=[x,y,z] (mm, "
                "projected onto the target; a point on the cut line within 0.001 mm is "
                "refused and the post-trim receipt reports projection_kept and "
                "retained_area_mm2); "
                "project one curve geometry id onto one quilt along an explicit "
                "direction reference; offset one quilt along its surface normal; "
                "join two touching or intersecting quilts into the target quilt with a "
                "measured result area and closure; "
                "measure a group of quilts read-only (open boundary edges, seam gap "
                "against a tolerance, overlapping face area); round the edge shared by "
                "two member faces of one quilt with a constant radius; analyse the "
                "principal curvature of member faces and the normal angle across a "
                "shared edge numerically. There is no zebra-stripe or curvature-comb "
                "visualization API; the numeric analysis is the equivalent deliverable"
            ),
            "native_test": (
                "surface_trim: 800 mm2 fill cut to 600 mm2 with a measured retained side; "
                "quilt_merge: 2026-11-08 live 2x400 mm2 adjacent fills joined into the "
                "target quilt at 800.0 mm2, open, saved and reloaded, then thickened 2 mm; "
                "project_curve: 40.000 mm and 25.133 mm measured projections, saved and "
                "reloaded; surface_offset: 40x20 fill offset 5 mm on both sides, "
                "3999.9999999999995 mm3 and 4.999999999999999 mm measured distance; "
                "surface_round: 2026-11-08 live quilt 1200 mm2 R3 on adjacent faces "
                "-> 5 faces / 1187.1238898038469 mm2, open, no solid, saved and reloaded, "
                "with a non-adjacent pair failing regeneration and rolling back; "
                "surface_curvature: 2026-11-08 live planar 0.0 1/mm, R8 sphere "
                "0.125 1/mm / 8.0 mm, 90-degree G1 between adjacent planar walls, "
                "revision unchanged; "
                "v0.122.0 Creo 10.0.0.0 live: surface_extend (PRO_FEAT_EXTEND=989, "
                "R=20 quarter-cylinder 942.4778 mm2 -> same=2: 1245.6941 mm2, tangent=3: "
                "1242.4778 mm2, arc edge -> z=40 / 1256.6371 mm2); delete_body "
                "(PRO_FEAT_REMOVEBODY=1307, 2->1 bodies, 3000->2000 mm3); delete_quilt "
                "(PRO_FEAT_RM_SURF=1243, target stripped to 0 faces / 0.0 mm2); same-plan "
                "fill->trim->trim->thicken 1200->900->600 mm2->1200.0 mm3"
            ),
            "limits": (
                "quilt merge joins exactly two touching or intersecting quilts and reports "
                "the target quilt it grew in place (result_quilt_source="
                "retrimmed_target_quilt); consumed_quilt_ids names the inputs the JOIN "
                "consumed and merged_surface_ids lists the feature's own surfaces, but "
                "inspect_model still enumerates kernel residue of a consumed quilt rather "
                "than filtering it; the consumed tool quilt is no longer measurable, "
                "three or more participants, chained merges and closed shells are not "
                "published; quilt_merge mode='intersect' (one keep point per quilt) is admitted "
                "by the schema but refused at run time on Creo 10 with intersect_blocked=true "
                "and intersect_block_reason=kernel_intersect_result_unverifiable: the "
                "documented INTERSECT feature owns trimmed surfaces in no quilt that answer no "
                "area query, and trimming each quilt in turn fails because the second knife is "
                "already cut (2026-11-30 live); the refusal receipt carries both input areas "
                "and both point projections; a merge, mirror or trim result label resolves to the quilt the native operation measured and the receipt publishes its quilt_id; when no unique result quilt can be identified the reference is refused with candidate guidance instead of guessing (older builds failed resolving the merge feature label with ProFeatureGeomitemVisit -4, 2026-11-10 Creo 10 report); in-plan reuse is live-verified on Creo 10.0.0.0 (a merge result consumed by solidify at the expected volume, and same-plan fill->trim->trim->thicken at 1200.0 mm3), while a later job has no in-memory alias and must use the published quilt_id or keep referencing the original target quilt label; "
                "callback-free surface_boundary_fill stays gated "
                "(UNAVAILABLE_OPERATIONS; v0.122.0 Creo 10 live probes confirmed Route A "
                "INCOMPLETE+Extract returns create_code=0 / extract_code=-18 and Route B direct "
                "Probbl.h tree returns create_code=-2 for TAN_COND_TYPE=0/1/2 because "
                "TAN_COND_FREE is absent from Creo 10/13.4 SDK headers); resident-callback "
                "surface_loft is usable now with "
                "2-32 single-curve sections (two = ruled straight, three or more = one smooth "
                "blend through every section) with an optional second direction of 2-8 guide "
                "sketches that bend the surface; one guide alone does not regenerate; curve/"
                "edge id inputs and a first/last convergence point (FEAT-065 M3) are "
                "live-verified on Creo 12.4.0.0; boundary continuity is 'tangent' only, at a "
                "first/last edge section with one adjacent face (FEAT-065 M4; curvature, "
                "normal and guide boundaries are refused before a job); no "
                "closed or solid output; conditional on the PRO_E_BNBLN_* element ids in the "
                "worker build SDK; intersection with a trim tool does not by itself prove "
                "that it partitions a removable region (a closed loop or connections to "
                "target boundaries may be needed); intersection curves are not measured; "
                "surface_trim offset_mm stays "
                "refused; surface_offset returns the offset wall, not a standalone offset "
                "quilt; it can add solid volume, and target_quilt_id names the source quilt; "
                "surface_trim publishes result_quilt_id only after ProQuiltInit accepts the "
                "retained quilt, and result_quilt_handle separates that handle from the "
                "measurement status; consecutive trim/save-reload reuse of that handle still "
                "needs live evidence; "
                "trimmed quilt feature-label reuse and curved-quilt offset measurement "
                "have no published geometric guarantee; "
                "the closure block is the raw ProQuiltVolumeEval receipt (available / "
                "quilt_is_open / quilt_volume_eval_failed) and proves neither edge-paired "
                "topology nor solidifiability - a failed volume query did not stop a "
                "single-step solidify committing, and a single fill face can report "
                "closed=true; use creo_measure_surface_group for topology; when "
                "surface_boundary_fill is unavailable, seal an open shell with a closed "
                "double-b_spline sketch + surface_fill + quilt_merge in separate jobs "
                "(documented route, external Creo 10 evidence only); "
                "creo_measure_surface_group reports member seams (state closed/open/"
                "micro_gap/overlap) while boundary_closed tells whether the whole group "
                "boundary is a shell; its overlap area is a tessellation estimate, gaps "
                "wider than gap_search_mm are not quantified, and the join judgement is "
                "sampled boundary geometry rather than a kernel boolean; overlap sampling "
                "is bounded and can be unavailable for larger or finely tessellated groups - "
                "the status then keeps overlap_area_mm2 null while reporting the sample "
                "budget, tests required/attempted, coverage and observed containment errors; "
                "its open_edge_records (edge_id, surface_id, quilt_id, length_mm, "
                "endpoints_mm; at most 32, with open_edge_records_total and "
                "open_edge_records_truncated) are the quilt edge id channel for "
                "surface_loft {kind:'edge',id:N} (FEAT-065 T1b, live-verified on Creo "
                "12.4.0.0: the 8 open edges of two strips listed and two top edges picked by "
                "endpoint); "
                "an unknown unit scale keeps their mm values null; "
                "surface_round is one constant radius on two member faces of one quilt "
                "(no variable radius, edge chain, transitions or solid target) and the "
                "kernel decides whether the two faces share an edge; "
                "creo_measure_surface_curvature is numeric only (principal curvature, "
                "radius and direction per UV sample, plus the normal angle across a "
                "shared edge); Creo Toolkit has no zebra-stripe or curvature-comb "
                "visualization API, so no image is produced and samples outside the trimmed "
                "face are counted rather than measured; the per-sample rows are omitted from the "
                "default tool response to stay within the MCP result budget (include_samples=true "
                "returns every point, and the job record always keeps them)"
            ),
        },
    }
