"""Families Assembly capability families (DEV-119)."""

from __future__ import annotations


def assembly_families() -> dict:
    return {
        "sheetmetal": {
            "enabled": True,
            "scope": (
                "first flat wall (thin extrusion + native conversion), native rectangular "
                "unattached planar wall with in-place resize, attached flange, custom line-profile "
                "flange (2-32 line segments), sketched bend "
                "(bend line from a sketch or an explicit curve chain), unbend, bend-back and "
                "flat pattern"
            ),
            "native_test": "40 x 30 x 1 wall, 90 degree flange with R2/R3 bend, followed by unfolding and refolding; 100 x 60 x 1 native planar wall resized to 120 x 80 (live 2026-11-04, 6000 -> 9600 mm3, same feature id, saved reload verified)",
            "template_first_wall_matrix": {
                "conversion": {
                    "native_template_file": "mmns_part_solid_abs.prt",
                    "first_wall_route": "creo_sheetmetal_wall",
                    "supported_first_wall_ops": ["sheetmetal_wall"],
                },
                "native_planar": {
                    "native_template_file": "mmns_part_sheetmetal_abs.prt",
                    "first_wall_route": "creo_sheetmetal_planar_wall",
                    "supported_first_wall_ops": [
                        "sheetmetal_planar_wall",
                        "sheetmetal_base_flange",
                    ],
                },
            },
            "flange_semantics": (
                "height is total depth in mm from the parent wall outer reference face to the "
                "flange free edge (including the bend zone). bend_position selects native "
                "ProBendPosition: profile_on_edge (default), bend_outside (appends bend outside "
                "the attachment edge without widening the blank), offset_bend_apex, or "
                "offset_bend_start (with bend_position_offset_mm)."
            ),
            "limits": (
                "sheetmetal modeling starts from creo_new_sheetmetal; wait for its terminal "
                "state before wall/flange operations, because execute_plan without model_id "
                "creates a plain part by default and never converts an existing solid part into "
                "sheetmetal implicitly; creo_sheetmetal_wall keeps the thin-extrusion + "
                "conversion first wall; creo_sheetmetal_planar_wall is the native unattached "
                "planar wall (Fill tree with the sheetmetal branch) and therefore needs "
                "creo_new_sheetmetal(template='native_planar'), an empty model and a closed "
                "rectangle - this direct first-wall route needs the sheetmetal subtype, so a "
                "solid-template part refuses it natively; it also creates the feature "
                "<label>_sk, so both names are protected against duplicates, tombstones and "
                "same-plan collisions; direction=positive grows toward the reported sketch "
                "normal (verified on XY/XZ/YZ and negative), the gauge is read back from the "
                "wall body and re-read from the saved file before a resize, and the signed "
                "envelope plus volume must match the request; its resize drives the driving "
                "sketch's coordinate dimensions, so it keeps the feature id and gauge but "
                "refuses unknown labels, walls from other operations and walls with downstream "
                "dependencies (a flange on the wall counts); a flange attaches to a native "
                "first wall (live 2026-11-04) but non-rectangular sections remain unverified; "
                "creo_sheetmetal_flange relief is bend-end relief only (PRO_E_SMT_BEND_RELIEF per "
                "bend end, 'none' or 'rectangular' with explicit width/depth), not corner relief "
                "or a miter, and it is not proven to resolve corner overlap; a flange whose "
                "attach-edge ends abut existing bends fails to regenerate (live verified "
                "2026-10-30: a free full edge attaches, an edge shortened at even one end by a "
                "previous bend fails and rolls back), so it is refused before create by the "
                "adjacent_bend_ends guard, which is a pre-create refusal rule and not a geometry "
                "or miter proof and still applies when relief is supplied; passing miter_cuts "
                "{width, offset} is the only release - it adds the flange's native "
                "PRO_E_SMT_MTR_CUTS section (literal BLIND width/offset in model units) so "
                "Creo cuts the end overlap; the four-wall box route is live verified "
                "2026-11-06 (four walls built, saved and reloaded), while the cut amount "
                "produced by a given width/offset is not yet quantified; "
                "sheetmetal_flange.auto_relief (default true, MCP-P10-01) first builds the old "
                "no-relief tree and only when the receipt measures adjacent material loss deletes "
                "it and rebuilds once with rip/both: Creo 10 live 2026-12-05 kept the P10 notch "
                "strip (envelope 44.65 x 41 x 30, adjacent status none) while P08 lips did not "
                "trigger the rebuild and stayed byte-identical; "
                "sheetmetal_flange_profile is live verified for a two-line L section (10 mm "
                "leg + 10 mm lip) on Creo 10 (2026-12-04): created, saved/reloaded, still a "
                "sheetmetal body and flattened by sheetmetal_flat_pattern (flat envelope "
                "218.14 x 100 x 1 mm, volume 21814.159265 mm3); admission accepts line sections "
                "only (arcs refused), relief/miter on this path are not separately measured, and "
                "forms, hems and jogs are not high-level tools; "
                "attaching an arbitrary solid (louvers, grilles, hinges, door ears) to an "
                "existing sheetmetal body is still unsupported: "
                "on Creo 12.4.0.0 (2026-11-07) an extrude add and a boolean union with the "
                "sheetmetal body as target both return ProFeatureWithoptionsCreate=-1, and "
                "the reverse union builds but consumes the sheetmetal body (all wall contours "
                "answer ProSmtedgeContourGet=-8 and unbend fails), so new_body=true stays a "
                "separate solid body instead of a one-piece sheetmetal result; tested on "
                "Creo 10.0.0.0 (release 42, 2026-11-28): the boolean union with the sheetmetal "
                "body as target fails the same way (ProFeatureWithoptionsCreate=-1, job "
                "3298360c095d402dbfd62a7793e6ffd3, rollback verified) and the 0.50.0 negative-id "
                "allowance covers ordinary solid bodies only, so the kernel refusal is verified "
                "on both Creo 10 and Creo 12.4. The verified direct route for a planar pad/boss "
                "is sheetmetal_attached_wall: its Fill tree uses "
                "PRO_E_BODY_USE=PRO_BODY_USE_SELECTED + PRO_E_BODY_SELECT, keeps one body and the "
                "part gauge, and on Creo 10 (2026-12-05) added the P10 5.5 x 6.35 x 2 backfill "
                "into the existing sheetmetal body (volume +69.85 mm3, body count 1 -> 1, "
                "saved/reloaded verified, report "
                "build/p10_feedback_fixes/20261205T170009_38e0205e). "
                "It is a planar rectangle only, writes no SMT_THICKNESS, and does not convert an "
                "independent solid or a formed feature into sheetmetal; when a hybrid is delivered "
                "as an explicit fallback, its receipt and documentation must mark it "
                "non-sheetmetal. An extrude add on an empty sheetmetal template used to fail while "
                "deleting the empty base body (ProSolidBodyDelete=-1, job "
                "22f9177f52ba491f83f10c0dbc15d4ed) and now keeps that body with an "
                "empty_body_cleanup receipt instead of rolling the feature back; "
                "sheetmetal_bend builds Creo's Bend feature along a line: pass sketch (a "
                "sketch on the wall face; its straight curve becomes the bend line) or "
                "curves (an explicit straight curve chain), plus angle_deg, radius and the "
                "ProBendSide fixed_side/bend_location/direction enums, whose physical side is "
                "asserted from the measured envelope instead of assumed: each bend receipt "
                "carries envelope.before/after (tessellated solid union, min/max/size in mm) "
                "and growth_mm per axis, so a caller can tell which side folded without a "
                "second inspection. The bend line sketch must "
                "already be saved: Creo 10 creates the bend but regenerates it as "
                "unregenerated when the sketch exists only in the current job, so submit the "
                "sketch first and the bend in a follow-up job (without height the executor refuses "
                "a same-job sketch by name). Setting bend.height is the MCP-P10-02 direct route for "
                "a local line that lies on a free edge: the executor matches the single straight "
                "curve's endpoints to exactly one current model edge and creates the flange "
                "geometry directly (route=flange_on_free_edge) instead of a Bend that Creo 10 "
                "would leave unregenerated; live 2026-12-05 the P10 20 mm notch floor with "
                "height=30, 90 deg, R0.5 produced the ear, kept the adjacent strip and saved/"
                "reloaded. The native SKETCH-line element form (PRO_E_SEC_USE_SKETCH) "
                "was refused by Creo 10 with ProFeatureWithoptionsCreate=-1 and no element "
                "error list on all four face/support variants, so the sketch route is "
                "delivered through the curve form; a sketch composite curve also fails "
                "regeneration and the plain line curve is used instead. Live 2026-12-04: "
                "200 x 100 x 1 planar wall bent 90 deg R1 at mid-length, envelope "
                "99.93 x 100 x 102 mm, volume 20028.5 mm3 (+0.14%), saved and reloaded verified; "
                "the receipt measured before [0,0,0]-[200,100,1] and after "
                "[0,0,-101]-[99.93,100,1] with growth z.min=-101, x.max=-100.07 mm (live "
                "2026-12-04, job 8951dca1...). "
                "A second probe with two disjoint parallel lines in one sketch failed at "
                "ProFeatureWithoptionsCreate=-1 (execute_sheetmetal_bend), so one bend feature "
                "carries one straight line; split multiple bend lines into separate features. "
                "relief reuses the flange rectangular notch contract (type='rectangular', "
                "ends=both/side1/side2, blind width/depth in model units); the created feature is "
                "read back and must persist type=3/depth_type=-4/width/depth or the job rolls "
                "back. Live 2026-12-04: 200 x 100 x 1 wall, 90 deg R1, 2 x 2 relief on both "
                "sides, envelope 99.93 x 100 x 102 mm, volume 20028.539777 mm3, reload verified. "
                "The C2 equivalent for a folded ear is to include the ear in the flat wall "
                "profile, fold along its base with sheetmetal_bend (rectangular relief optional), "
                "then cut the transition/relief with sheetmetal cuts; a planar pad on an already "
                "folded sheetmetal body can use sheetmetal_attached_wall (live 2026-12-05), but "
                "arbitrary solid features and no API converting an independent solid body into the "
                "sheetmetal body remain unsupported. Creo 10 (2026-12-05 P10 probe): "
                "extrude add plain is refused by the schema, thin=2.0 passes admission but "
                "ProFeatureWithoptionsCreate returns -1, boolean_bodies returns "
                "ProSmtedgeContourGet=-8 and breaks unbend, and new_body=true only yields a "
                "second body; there is no ProSmtAddWall in the installed SDK, so extrude add stays "
                "hard-blocked and sheetmetal_attached_wall is the direct formed-state pad route. "
                "When a sheetmetal-plus-solid hybrid is delivered as an "
                "explicit fallback, its receipt and documentation must mark it non-sheetmetal. "
                "sheetmetal_rip builds Creo's Regular Rip (PRO_FEAT_RIP + PRO_SMT_RIP_REGULAR) "
                "from a saved sketch section so a bend can be local instead of folding every "
                "connected side of the line: sketch names a saved rip-line sketch, normal_dir is "
                "green/white (ProSmtCutNormDir), projection is one/two (ProSmtProjDir; 'both' "
                "regenerated unregenerated on Creo 10 and is refused), "
                "material_side is one/two (ProSketchRipMatSide), and body selects exactly one "
                "body (default body when omitted). A rip removes no material; submit the sketch, "
                "the rip and the bend in separate jobs so each is saved before the next consumes "
                "it. Live 2026-12-04 (Creo 10): a 120 x 80 x 2 wall, a full-width rip section "
                "(X=60, Y 0..80) regenerated, kept the volume 19200 mm3 and the envelope "
                "120 x 80 x 2 mm, and saved/reloaded; an interior-ended section (X=40, Y 40..80) "
                "created but regenerated unregenerated (status 6), so the section must reach a "
                "sheet edge at both ends; a bend submitted on the same ripped line failed "
                "unregenerated because the tear removes the material the bend needs. A regular rip "
                "therefore cannot isolate an interior tab for a local bend; use boundary-reaching "
                "cut relief (live ear route) instead. "
                "sheetmetal_split_area builds Creo's Split Area (PRO_FEAT_DEFORM_AREA) from a "
                "saved sketch section, with normal_dir green/white, projection one/two/both and "
                "material_side one/two, plus exactly one body; it is the documented route that "
                "divides one wall into separate areas and is the remaining candidate for a local "
                "bend. Its live behavior is not yet recorded."
            ),
        },
        "assembly": {
            "clearances": "creo_check_interference(pairs=[{a,b,min_ok_mm?,max_ok_mm?}]) by label, unique part name or occurrence ID path. ProFit nearest points in assembly mm.",
            "enabled": True,
            "orientation_input": (
                "XYZ Euler degrees (X then Y then Z), or exclusive nested 3x3 rotation_matrix; "
                "row vectors local to parent, translation separately in mm; finite real numbers, "
                "orthogonality and determinant +1 within rotation_tolerance (default 1e-7), "
                "without repair or transpose. rotation_convention='column' declares "
                "p_parent(column) = R * p_local(column) + T and is transposed exactly once by the "
                "native entry; the gate always measures the canonical row form, and both the "
                "request matrix and its convention are echoed unchanged. A pose table rounded "
                "to a few decimals usually fails the 1e-7 gate, so orthonormalize on the "
                "client first: x = normalize(X); y = normalize(Y - (Y.x)*x); z = cross(x, y); "
                "rows = [x, y, z]"
            ),
            "rotation_tolerance": (
                "optional positive linear tolerance on rotation_matrix orthogonality and "
                "determinant, at most 1e-7 (the measured Creo 10 boundary); a tighter value is "
                "honoured and the input is never repaired or orthonormalized. Python and the "
                "native helper apply the same effective value; a larger tolerance would admit a "
                "pose the kernel rejects with code -2 and is refused"
            ),
            "matrix_validation": "offline production helper and MCP/schema regression; live placement/save-reload unverified",
            "native_test": "part snapshots, rigid placement, removal, 3 datum-plane align constraints and 20 mm offset",
            "component_changes": (
                "jobs with component operations report a bounded manifest component_changes "
                "summary (also present in detail=compact): committed (real native feature "
                "identities; moved carries queried from/to transforms), rolled_back ONLY "
                "with native rollback_succeeded evidence (requested intents only, never "
                "reported as effective), no_effect (busy rejection/worker not started or "
                "native model_unchanged; nothing attempted or mutated) or unknown_outcome "
                "(empty; failed-after-execution without confirmed rollback, or unconfirmed "
                "outcome; protection retained)"
            ),
            "constraint_names": (
                "list_components constraints keep the numeric SDK type code and add type_name "
                "from the same mapping as inspect_session_assembly; unknown codes stay numeric "
                "with type_name unknown"
            ),
            "pipeline": "single execute_plan job inserts multiple components (distinct labels per occurrence); official rebuild pipeline: docs/ASSEMBLY_REBUILD.md with examples/assembly_rebuild_pipeline.json",
            "limits": "MCP-owned part/sheetmetal/assembly sources (drawings refused); a nested assembly is copied like a part, so its own file and components are never moved; source edits do not update snapshots (regenerate via remove + re-assemble or rebuild); mate/insert/csys/default placement need further validation",
        },
        "assembly_appearance": {
            "enabled": True,
            "tool": "creo_recolor_assembly",
            "op": "recolor_assembly",
            "modes": ["automatic", "explicit"],
            "scope": (
                "Paint managed single-level assembly components by part family at the "
                "component level (source part bytes unchanged): automatic grouping by the "
                "component binding's unique source_model_id (palette keys may be those ids or "
                "a unique component label), an explicit family table of component "
                "labels/feature IDs, or random=true for deterministic per-family colors; RGB "
                "colors are finite 0..1 triples, booleans refused; dry_run previews grouping, "
                "family counts, unmatched entries and the resolved palette from persisted "
                "registry data in 32 KiB pages without Toolkit, jobs or revision changes"
            ),
            "guarantees": (
                "one validation path for the tool and the execute_plan recolor_assembly "
                "operation; family tables refuse duplicated or omitted components and "
                "plan-created component references; writes require a complete palette and "
                "always save once with the revision advancing exactly one; job results "
                "report painted/unmatched/family counts, both per-component readbacks "
                "(write and save/erase/reload), the component appearance baseline and its "
                "source (checkpoint or adopted_live); explicit refresh_baseline adopts the "
                "live pre-job appearance as the rollback baseline for checkpoints saved "
                "before the appearance field existed, and dry_run returns next_action with "
                "that call"
            ),
            "limits": (
                "managed single-level assemblies with a verified checkpoint of at least one "
                "component only; non-assembly models, assemblies without components, stale "
                "expected_revision and ambiguous labels are refused; old checkpoints without "
                "a component appearance baseline are refused unless refresh_baseline=true is "
                "passed explicitly (that flag relaxes only the missing appearance field, "
                "never component identity); automatic grouping refuses missing or conflicting "
                "sources and demands an explicit family table; entries matching no component "
                "stay unmatched instead of being guessed; face-level painting, standalone "
                "parts, nested/external assemblies, non-RGB appearance properties and "
                "queueing/scheduling beyond the single busy-rejecting Toolkit channel are out "
                "of scope; component readback values and on-screen display are verified "
                "separately; live Creo acceptance has NOT been performed for refresh_baseline "
                "yet"
            ),
        },
    }
