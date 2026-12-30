"""Release scope. Registered tools are not a claim that every Creo operation works."""

from __future__ import annotations

import math

from creo_mechdog.capabilities_parts import (
    families_assembly,
    families_modeling,
    families_service,
    families_surface,
)
from creo_mechdog.capabilities_parts.data import UNAVAILABLE_FIELDS
from version import VERSION

REGISTERED_OPERATIONS = (
    "airfoil_sketch",
    "update_airfoil",
    "update_sketch_geometry",
    "feature_group",
    "reorder_features",
    "axis_pattern",
    "linear_pattern",
    "curve_pattern",
    "curve_array_extrude",
    "body_pattern",
    "composite_curve",
    "geometry_transform",
    "set_geometry_transform",
    "sketch",
    "extrude",
    "revolve",
    "hole",
    "round",
    "chamfer",
    "datum_plane",
    "datum_axis",
    "shell",
    "dimension_pattern",
    "mirror",
    "sweep",
    "helical_sweep",
    "cosmetic_thread",
    "loft",
    "draft",
    "sheetmetal_wall",
    "sheetmetal_planar_wall",
    "sheetmetal_attached_wall",
    "sheetmetal_base_flange",
    "resize_sheetmetal_planar_wall",
    "sheetmetal_flange",
    "sheetmetal_flange_profile",
    "sheetmetal_corner_relief",
    "sheetmetal_quilt_form",
    "sheetmetal_unbend",
    "sheetmetal_flat_pattern",
    "sheetmetal_bend_back",
    "sheetmetal_bend",
    "sheetmetal_rip",
    "sheetmetal_split_area",
    "assemble_component",
    "assembly_pattern",
    "replace_component",
    "check_interference",
    "set_material",
    "component_placement",
    "component_constraints",
    "remove_component",
    "recolor_assembly",
    "recolor_part",
    "feature_state",
    "set_dimensions",
    "set_sketch_dimensions",
    "set_parameters",
    "set_relations",
    "feature_tree",
    "regenerate",
    "save",
    "export",
    "import_geometry",
    "dump_tree",
    "mass_properties",
    "udf_inspect",
    "udf_create",
    "datum_csys",
    "datum_points",
    "surface_fill",
    "thicken",
    "surface_offset",
    "solidify",
    "redefine_solidify_body",
    "surface_trim",
    "surface_extend",
    "delete_body",
    "delete_quilt",
    "surface_loft",
    "surface_boundary_fill",
    "surface_round",
    "surface_group_measure",
    "surface_curvature",
    "surface_quality_inspect",
    "edge_nearest",
    "probe_points",
    "export_ir_source",
    "quilt_merge",
    "project_curve",
    "curve_from_points",
    "curve_two_projections",
    "curve_from_surface_uv",
    "boolean_bodies",
    "rib",
    "drawing_model",
    "drawing_sheet",
    "drawing_view",
    "drawing_projection",
    "drawing_view_update",
    "drawing_note",
    "drawing_note_update",
    "drawing_table",
    "drawing_table_cell",
    "drawing_dimension",
    "drawing_import",
    "drawing_dimension_tolerance",
    "drawing_gtol",
    "drawing_roughness",
    "drawing_delete",
    "intersect_curve",
    "surface_curve_offset",
    "project_curve_chain",
    "wireframe_chain_loft",
)

# FEAT-039: an operation whose native route is not proved on hardware stays out
# of the published surface chain. surface_trim left this table in 0.12.1 after
# its live retained-side evidence, and project_curve left it after the live
# swept-surface route produced measured projections (line and arc, saved and
# reloaded). The entries below are still waiting for a route that produces
# measurable geometry, so no client receives a success the release cannot back
# up.

# The single copy of the reason a thin offset trim is refused. References publish
# the same text so the contract and the admission gate cannot drift apart.
SURFACE_TRIM_OFFSET_LIMIT = (
    "surface_trim offset_mm is not published: the documented Thin tree "
    "(PRO_SURF_TRIM_THIN with PRO_E_THICKNESS/PRO_E_SRF_OFFS_METHOD) only "
    "removes a band of that thickness when the tool is a quilt, keeps both "
    "sides instead of the requested keep_side, and offset_side has no "
    "observable effect (2026-11-06 six direction variants all produced the "
    "same band; negative thickness fails regeneration)"
)

UNAVAILABLE_OPERATIONS: dict[str, str] = {
    "curve_pattern": (
        "FEAT-032 native PRO_GENPAT_CRV_DRIVEN stays unregenerated without a GUI reference tree; "
        "use curve_array_extrude for arc-length tangent-aligned curve arrays with skip_instances"
    ),
    "sheetmetal_corner_relief": (
        "DEV-078 independent three-surface corner relief is an offline candidate only; "
        "a real ripped edge and intersecting bends are prerequisites, not verified inputs"
    ),
    "sheetmetal_quilt_form": (
        "DEV-078 quilt form is an offline candidate only; native forming, gauge retention "
        "and flatten/unflatten behavior require hardware evidence"
    ),
    # quilt_merge is published again in 0.19.0 (FEAT-039/H03 resolved the joined
    # target quilt); the old global gate is deliberately not carried forward.
    # BUG-124/C1 left this table on 2026-11-13: STEP and IGES imports ran on Creo
    # 12.4.0.0 (create_code=0, one closed 440.0 mm2 quilt and six quilts at
    # 1540.0 mm2, both saved and reloaded), so the gate is gone. It goes back here
    # if a later release cannot repeat that; Creo 10 is still unverified.
    "surface_boundary_fill": (
        "Callback-free four-boundary two-direction blend is kernel-blocked on Creo 10.0.0.0 "
        "(v0.122.0 live probes): Route A (INCOMPLETE + ProFeatureElemtreeExtract) creates with "
        "create_code=0 / 0 element errors but ProFeatureElemtreeExtract returns -18; Route B "
        "(direct complete Probbl.h tree without Extract) returns create_code=-2 "
        "(PRO_TK_BAD_INPUTS) for TAN_COND_TYPE=0/1/2 because TAN_COND_FREE enum value is absent "
        "from Creo 10/13.4 SDK headers. Earlier single-direction candidate also failed regen "
        "(feature_status=6, quilt_count=0). Use resident-callback surface_loft (usable_now=true) "
        "or closed double-b_spline sketch + surface_fill + quilt_merge instead."
    ),
    # FEAT-271 Task 2.1 offline-only drafts: plan operation schemas and probe native
    # branches exist, never standalone MCP tools, and stay blocked until Creo 10 --live
    # evidence promotes a specific route. SDK citations are in surface_ops docstrings.
    "intersect_curve": (
        "FEAT-271 T2.1 intersect_curve is an offline/live-probe draft: ProDtmCrv.h INTERSECT tree is "
        "documented but branch set, datum-plane PRO_DATUM_PLANE vs MULTIPLE_SEL(PRO_SURFACE) ref and "
        "reload behavior are unverified by this task; run live_tests/test_feat271_task21_wireframe_live.py --live"
    ),
    "surface_curve_offset": (
        "FEAT-271 T2.1 surface_curve_offset is probe-only: PRO_CURVE_TYPE_OFFSET is kernel normal-to-surface "
        "offset (not geodesic), while OFFSET_IN_QUILT/PRO_OFFSET_BOUNDARY are unsupported by C TOOLKIT; "
        "requires Creo 10 --live tree-variant and distance probe"
    ),
    "project_curve_chain": (
        "FEAT-271 T2.1 project_curve_chain stays Fail-Closed: PRO_CURVE_TYPE_PROJECTED is Reserved in "
        "ProDtmCrv.h and Project has no C TOOLKIT element tree (Datum_curves.html); public project_curve "
        "remains single-curve/single-quilt via the swept-surface route"
    ),
    "wireframe_chain_loft": (
        "FEAT-271 T2.1 wireframe_chain_loft (two multi-segment chain sections) is probe-only: multi-instruction "
        "ADD_ONE collection start/direction semantics and Creo 10 quilt regeneration require --live proof; "
        "public surface_loft with kind=curve_chain remains offline-preflight only"
    ),
}

# FEAT-271 Task 2.1: op names that may run natively ONLY inside an isolated new-model
# probe job admitted through general.submit(allow_unavailable_probe_ops=...).
PROBE_ONLY_OPERATIONS: frozenset[str] = frozenset(
    {
        "intersect_curve",
        "surface_curve_offset",
        "project_curve_chain",
        "wireframe_chain_loft",
    }
)


def probe_permit_for_operations(
    operations: list[dict],
    allow_probe_ops: object,
    *,
    new: bool,
) -> list[str]:
    """Validate a non-MCP Python probe permit and bind it exactly to plan op names.

    Plan JSON never carries this permit: it is injected only into top-level
    ``request.json`` (not into operation dicts), and native code re-checks both
    fresh-model snapshot fields (``model.status == "new"``, ``part_file is None``,
    ``revision == 0``) and ``native_probe_permit_ops``. Any mismatch raises
    before model reservation or job creation.
    """
    if isinstance(allow_probe_ops, (str, bytes)) or not isinstance(
        allow_probe_ops, (list, tuple, set, frozenset)
    ):
        raise ValueError("allow_unavailable_probe_ops must be a sequence/set of probe op names")
    requested = list(allow_probe_ops)
    if any(not isinstance(name, str) for name in requested):
        raise ValueError("allow_unavailable_probe_ops entries must be strings")
    if len(set(requested)) != len(requested):
        raise ValueError("allow_unavailable_probe_ops must not repeat an op name")
    requested_set = set(requested)
    unknown = requested_set - PROBE_ONLY_OPERATIONS
    if unknown:
        raise ValueError(
            f"allow_unavailable_probe_ops contains non-probe operations {sorted(unknown)}; "
            f"permitted set is {sorted(PROBE_ONLY_OPERATIONS)}"
        )
    if not requested_set:
        return []
    if not new:
        raise ValueError(
            "Task 2.1 live-probe operations only run on a new isolated model (model_id=None); "
            "refusing to run probe branches on an existing model"
        )
    present_probe = {op["op"] for op in operations if op.get("op") in PROBE_ONLY_OPERATIONS}
    if requested_set != present_probe:
        raise ValueError(
            "allow_unavailable_probe_ops must equal the exact set of probe operations in the plan "
            f"(requested {sorted(requested_set)}, plan probe ops {sorted(present_probe)}); "
            "partial or blanket permits are refused"
        )
    return sorted(requested_set)


# FEAT-065/M4: see capabilities_parts.data.UNAVAILABLE_FIELDS (same dict object).


def require_available(
    operations: list[dict], *, allow_probe_ops: frozenset[str] = frozenset()
) -> None:
    if allow_probe_ops - PROBE_ONLY_OPERATIONS:
        raise ValueError("allow_probe_ops may only contain PROBE_ONLY_OPERATIONS names")
    unavailable = [
        op["op"]
        for op in operations
        if op["op"] in UNAVAILABLE_OPERATIONS and op["op"] not in allow_probe_ops
    ]
    if unavailable:
        details = "; ".join(
            f"{name}: {UNAVAILABLE_OPERATIONS[name]}" for name in dict.fromkeys(unavailable)
        )
        raise ValueError(
            f"Not available in the {VERSION} release; no native job was queued. {details}"
        )
    for op in operations:
        for key, reason in UNAVAILABLE_FIELDS.items():
            name, field = key.split(".", 1)
            if op["op"] == name and op.get(field):
                raise ValueError(
                    f"Not available in the {VERSION} release; no native job was queued. "
                    f"{key}: {reason}"
                )
    for op in operations:
        if op["op"] == "loft" and (op.get("mode", "add") != "add" or op.get("new_body", False)):
            raise ValueError(
                "Direct Blend supports solid add into the default body only; cut, surface and new_body are not accepted - the 2026-11-05 measurement on the seed reference part shows the blend feature has no extractable element tree (ProFeatureElemtreeExtract returned -18), so the panel route is the only route for a blend"
            )
        if (
            op["op"] in ("sketch", "airfoil_sketch", "update_sketch_geometry")
            and op.get("endpoint_policy") == "weld"
        ):
            # BUG-283 (P2-2): default omitted max_endpoint_move_mm to a
            # conservative 0.01 mm bound instead of rejecting the entire plan;
            # still reject explicit invalid bounds (<= 0, bool, non-finite).
            bound = op.get("max_endpoint_move_mm")
            if bound is None:
                op["max_endpoint_move_mm"] = 0.01
            elif (
                not isinstance(bound, (int, float))
                or isinstance(bound, bool)
                or not math.isfinite(float(bound))
                or float(bound) <= 0.0
            ):
                raise ValueError(
                    "endpoint_policy weld max_endpoint_move_mm must be a finite positive "
                    "number in mm (omit to use the conservative 0.01 mm default; typical "
                    "0.01-0.05 mm for endpoints rounded to a few decimals)"
                )
        if op["op"] == "surface_trim" and op.get("offset_mm") is not None:
            # FEAT-039/S07: a distance here is not the published "keep one side"
            # semantics. The documented Thin tree does honour PRO_E_THICKNESS on a
            # quilt tool (2026-11-06: 40x20 target -> 700 mm2 at 5 mm), but it
            # removes a band instead of moving the cut, the direction elements are
            # inert, and a datum-plane tool ignores the thickness.
            raise ValueError(SURFACE_TRIM_OFFSET_LIMIT)


# H13: operations whose native implementation is compiled only when the worker's
# Toolkit SDK carries a specific header. The running worker's own build-info is
# the only authority; Python must not inspect this machine's SDK or guess from
# release_numeric. BUG-120/D1: the entry covers the element_tree route only; the
# resident_panel route is a separate backend with its own worker declaration.
WORKER_CONDITIONAL_OPERATIONS = ("surface_loft",)

#: BUG-120/D1: the worker build-info key the resident panel backend declares. The
#: panel route reuses ``op="surface_loft"`` with ``creation_route="resident_panel"``
#: instead of adding a public tool, so its readiness is a separate fact.
PANEL_FEATURE = "surface_loft_panel"


def is_panel_route(op: dict) -> bool:
    """True when this operation asks for the resident panel creation route."""
    return op.get("op") == "surface_loft" and op.get("creation_route") == "resident_panel"


def _tree_route_operations(operations: list[dict]) -> list[dict]:
    return [
        op
        for op in operations
        if op.get("op") in WORKER_CONDITIONAL_OPERATIONS and not is_panel_route(op)
    ]


def _verified_worker_feature(identity: object, name: str) -> dict | None:
    if not isinstance(identity, dict) or identity.get("identity_status") != "verified":
        return None
    features = identity.get("features")
    feature = features.get(name) if isinstance(features, dict) else None
    if not isinstance(feature, dict) or not isinstance(feature.get("available"), bool):
        return None
    return feature


def _missing_requirements(feature: dict) -> list[str]:
    missing = feature.get("missing_sdk_requirements")
    if isinstance(missing, list) and missing:
        return [str(item) for item in missing]
    requirements = feature.get("sdk_requirements")
    if isinstance(requirements, list) and requirements:
        return [str(item) for item in requirements]
    return ["PRO_E_BNBLN_CURVES"]


def require_worker_availability(operations: list[dict], identity: object) -> None:
    """Reject a conditional operation before a job exists when the worker lacks it.

    Only a verified worker self-report can reject. A missing or invalid identity
    stays unknown: the runtime error remains the authority, and Python never
    substitutes its own SDK inspection for the loaded executor. BUG-120/D1: this
    gate is about the element_tree route only, so a resident_panel request never
    inherits a missing boundary-blend element id from it.
    """
    for op in _tree_route_operations(operations):
        name = op.get("op")
        feature = _verified_worker_feature(identity, name)
        if feature is None or feature["available"]:
            continue
        missing = ", ".join(_missing_requirements(feature))
        digest = identity.get("source_digest") if isinstance(identity, dict) else None
        raise ValueError(
            f"{name} is compiled out of the current worker: its Toolkit SDK is missing the "
            f"boundary-blend element ids {missing} (worker source_digest={digest}, "
            f"state={feature.get('state')}). No native job was queued. Rebuild the worker "
            "against an SDK whose ProElemId.h declares the boundary-blend tree or use a route "
            "that does not need it; availability is taken from the executor's own build "
            "identity, not from the Python environment's SDK headers or release_numeric."
        )


# BUG-205: both reports reproduced -18 followed by a blend with zero geometry.
_ELEMENT_TREE_UNSUPPORTED_RELEASES = {
    41: (
        "Creo 9",
        "creo9_element_tree_extract_unsupported",
        "Check creo_capabilities for a resident_panel profile certified for release 41 and "
        "confirm creo_callback_status readiness='ready', or use a host that can complete "
        "the element_tree route.",
    ),
    42: (
        "Creo 10",
        "creo10_element_tree_extract_unsupported",
        "Use creation_route='resident_panel' with sections=[{'label':'<name>','open_confirmed':true}, ...] or [{'feature_id':<id>,'open_confirmed':true}, ...] after confirming creo_callback_status readiness='ready'.",
    ),
}


def require_kernel_completion(operations: list[dict], identity: object) -> None:
    """Refuse element_tree surface_loft before a job when the host cannot complete it."""
    tree_operations = _tree_route_operations(operations)
    if not tree_operations:
        return
    from creo_mechdog import panel_profiles

    feature = _verified_worker_feature(identity, "surface_loft")
    host_rel = panel_profiles.host_release(identity)
    if (
        host_rel in _ELEMENT_TREE_UNSUPPORTED_RELEASES
        and isinstance(identity, dict)
        and identity.get("identity_status") == "verified"
        and (feature is None or feature.get("kernel_completion") != "supported")
    ):
        release_name, _, next_step = _ELEMENT_TREE_UNSUPPORTED_RELEASES[host_rel]
        raise ValueError(
            "surface_loft creation_route='element_tree' is refused before a job on "
            f"{release_name} (release_numeric={host_rel}): this Creo release refuses "
            "ProFeatureElemtreeExtract (-18) and leaves the blend incomplete with zero geometry "
            "(SURFACE_LOFT_ACCEPT_INCOMPLETE) even with accept_unverified_completion=true. "
            f"No native job was queued. {next_step} Callback-free solid alternatives on Creo 10: "
            "creo_new_loft_part (seed-based new part + assembly), extrude with draft_angle, or "
            "revolve(new_body=true) + extrude(new_body=true) + boolean_bodies(method='intersect') "
            "using {kind:'body', label:'...'}."
        )
    # On other hosts an explicit geometry-only request may bypass an earlier extract refusal.
    if all(op.get("accept_unverified_completion") for op in tree_operations):
        return
    if feature is None or feature.get("kernel_completion") != "unsupported":
        return
    evidence = feature.get("evidence")
    if not isinstance(evidence, dict):
        return
    if evidence.get("create_code") != 0 or evidence.get("extract_code") != -18:
        return
    raise ValueError(
        "surface_loft is refused before a job on this executor: the last run created the "
        "boundary blend (create_code=0) but the host kernel refused to hand back its element "
        f"tree (extract_code=-18, release_numeric={evidence.get('release_numeric')}, "
        f"worker_sha256={identity.get('worker_sha256')}, job_id={feature.get('job_id')}). "
        "No native job was queued and no feature would be created. This creation path still "
        "needs element-tree extraction when a template XML is supplied. Use a host that can "
        "complete that path, or a separately verified route that does not need extraction. "
        "The observation is keyed by worker SHA256: a new worker build invalidates the "
        "record, but does not prove that this host can complete the feature. Read "
        "creo_capabilities for the recorded evidence."
    )


def require_panel_route(identity: object, *, root=None, environ=None) -> dict:
    """BUG-120/D1: admit a resident_panel request, or refuse before a job exists.

    Three facts must hold, in this order: the loaded worker declares a panel
    backend, that backend is available, and an admitted UI profile exists for this
    request (certified for normal clients, ticket-bound for the development
    driver). A missing declaration is a refusal, never a reason to run the element
    tree instead; a compiled backend alone is not readiness either.

    Returns the admission record so the job can carry which profile and mode ran.
    """
    from creo_mechdog import panel_profiles

    feature = _verified_worker_feature(identity, PANEL_FEATURE)
    digest = identity.get("source_digest") if isinstance(identity, dict) else None
    if feature is None:
        raise ValueError(
            "creation_route='resident_panel' is not available on this executor: the current "
            "worker does not declare a surface_loft_panel backend (worker "
            f"source_digest={digest}). No native job was queued and the request is not retried "
            "on the element_tree route. Rebuild the worker with the panel backend, or ask for "
            "creation_route='element_tree' explicitly on a host that supports it."
        )
    if not feature["available"]:
        raise ValueError(
            "creation_route='resident_panel' is not available on this executor: the worker "
            f"declares surface_loft_panel state={feature.get('state')!r} (worker "
            f"source_digest={digest}). No native job was queued; compiled and runtime-ready are "
            "separate facts, so read creo_capabilities before retrying."
        )
    return panel_profiles.admit_for_request(identity, root=root, environ=environ)


def require_panel_directions(operations: list[dict], admission: dict) -> None:
    """Refuse a second-direction request the admitted profile cannot select.

    The native worker refuses the same request, but only after the job exists and
    the panel session guard is written. That projects an unknown_outcome onto a
    model for a request that was never executable. Admission is the last point that
    can still say "nothing was attempted" and keep that statement true.
    """
    needs_second = any(op.get("guides") for op in operations if is_panel_route(op))
    if not needs_second or str(admission.get("second_direction_macro") or ""):
        return
    raise ValueError(
        "the resident_panel request selects second-direction guides but the admitted profile "
        f"{admission.get('profile_id')!r} freezes no second_direction_macro; no job was created "
        "and the dialog was not opened. Use a certified profile that records the second "
        "direction, or send a first-direction-only request."
    )


def _kernel_observation(identity: object, runtime: object) -> dict:
    """The runtime observation that belongs to this exact worker, else unknown."""
    worker_sha = identity.get("worker_sha256") if isinstance(identity, dict) else None
    if (
        not isinstance(runtime, dict)
        or not worker_sha
        or runtime.get("worker_sha256") != worker_sha
        or runtime.get("kernel_completion") not in ("supported", "unsupported")
    ):
        return {"kernel_completion": "unknown"}
    return runtime


def _panel_route_document(identity: object, callback_runtime: object = None) -> dict:
    """BUG-120/D1 + BUG-193: what the resident_panel route needs, and what is missing.

    ``compiled`` describes the loaded worker; ``runtime_ready`` additionally needs a
    certified UI profile for this release and (when ``callback_runtime`` is supplied)
    a verified ready resident callback. Neither one promises geometry, and the
    fields are reported separately so a compiled backend never reads as usable.
    """
    from creo_mechdog import panel_profiles

    feature = _verified_worker_feature(identity, PANEL_FEATURE)
    document: dict = {
        "default": False,
        "request_field": {"creation_route": "resident_panel"},
        "limits": (
            "2-8 first-direction positions, each written as {label, open_confirmed:true} or "
            "{feature_id, open_confirmed:true} (integer or digit-string feature id) for one "
            "MCP-owned sketch, datum curve or curve-only import with one open non-composite curve "
            "(bare labels, bare feature IDs, and curve geometry IDs {kind:'curve',id:N} are refused "
            "before a job exists because this build cannot read a standalone curve's openness and "
            "a curve geometry id is not a feature id), "
            "plus optionally one end position that is an MCP-owned datum point (first or last "
            "only, at most one per run); optional second direction of 2-8 guide curves in the "
            "same form; at most 11 positions per run (7 curves + 1 point + 3 guides is the "
            "accepted maximum); no boundary conditions or template. A single feature cannot hold "
            "both the end point and guides: Creo 10 rejects that combination at regeneration, so "
            "build the point-converged tip as a second loft that shares the last section. Two "
            "sections are ruled and three or more are one smooth blend. Before the dialog opens "
            "the worker reports a per-pair section/guide fit block (21 pairs for 7+3) and runs "
            "the FEAT-101 3A mesh precheck (every guide must cross every open section once and "
            "in the same order as the other guides; a missed, double or opposed guide fails "
            "with SURFACE_LOFT_PRECHECK_REJECTED naming the curve - except reversed, which is "
            "reported with blocking=false because FEAT-101 3B measured that the kernel aligns "
            "it) and, after "
            "a successful saved/reloaded run, the created feature/quilt association with area, "
            "openness and boundary records; geometry_check.verified is true only when every one "
            "of those readings exists"
        ),
        "capabilities": {
            "precheck": True,
            "auto_reverse": False,
            "guide_tangent": False,
        },
        "unsupported": {
            "boundary_conditions": (
                "FEAT-101 3C: no admitted profile records a Constraints-page step, so a "
                "tangency would be dropped and a free-boundary surface built; a panel request "
                "that asks for one is refused before a job exists (surface_ops refuses the "
                "field, the native route refuses it again)"
            ),
            "template": (
                "the panel route replays the direction curves only; a template tree is not part "
                "of its recorded command sequence"
            ),
            "auto_reverse": (
                "not needed: FEAT-101 3B measured that the kernel aligns an opposed guide by "
                "itself (0.0 mm over 400 UV samples under eight orientations); the finding is "
                "reported with blocking=false"
            ),
        },
        "compiled": None,
        "state": None,
        "runtime_ready": False,
        "reason": None,
    }
    if feature is None:
        document["state"] = "not_declared"
        document["reason"] = "the loaded worker does not declare a surface_loft_panel backend"
    else:
        document["compiled"] = feature["available"]
        document["state"] = feature.get("state")
        if not feature["available"]:
            document["reason"] = "the panel backend is compiled out of this worker"
    try:
        profile = panel_profiles.certified_profile(
            release_numeric=panel_profiles.host_release(identity)
        )
    except (ValueError, OSError, TypeError, KeyError) as exc:
        # Disclosure fails closed: a manifest this release cannot read must not turn
        # creo_capabilities into an error while the route is closed anyway.
        profile = None
        document["profile"] = {"status": "uncertified", "reason": str(exc)}
    else:
        document["profile"] = {"status": "certified", **profile.document()}
    # A certified profile is bound to the release it was measured on. Until a
    # connected job on this worker recorded that release, admission cannot match
    # it either, so disclosure must not call the route ready.
    release = panel_profiles.host_release(identity)
    profile_ready = bool(profile is not None and release == profile.release_numeric)
    document["profile"]["matches_host_release"] = None if release is None else profile_ready
    callback_ready = True
    if callback_runtime is not None:
        cb_readiness = (
            callback_runtime.get("readiness")
            if isinstance(callback_runtime, dict) and callback_runtime.get("readiness")
            else "unknown"
        )
        document["callback_readiness"] = cb_readiness
        if isinstance(callback_runtime, dict) and callback_runtime.get("next_action"):
            document["callback_next_action"] = callback_runtime["next_action"]
        callback_ready = cb_readiness == "ready"
    document["runtime_ready"] = bool(
        feature and feature["available"] and profile_ready and callback_ready
    )
    if not document["runtime_ready"] and document["reason"] is None:
        if profile is None:
            document["reason"] = "no certified panel UI profile for this release"
        elif release is None:
            document["reason"] = (
                "the host Creo release is not recorded yet: run one native job on this worker "
                "(a new part or a sketch) so the certified profile can be matched to it"
            )
        elif not profile_ready:
            document["reason"] = (
                f"the certified profile {profile.profile_id!r} was measured on "
                f"release_numeric={profile.release_numeric}, but this host reports {release}"
            )
        else:
            next_action = document.get("callback_next_action") or "query creo_callback_status"
            document["reason"] = (
                f"resident callback readiness is {document.get('callback_readiness', 'unknown')!r}; "
                f"{next_action}"
            )
    return document


def _attach_usable_now(families_doc: dict) -> dict:
    """FEAT-162 (P0-1): publish a single boolean usable_now verdict on every family."""
    for name, fam in families_doc.items():
        if isinstance(fam, dict):
            usable = bool(fam.get("enabled") is not False and fam.get("runtime_ready") is not False)
            fam["usable_now"] = usable
            if not usable and "unusable_reason" not in fam:
                if name == "surface_loft":
                    fam["unusable_reason"] = (
                        "Creo 10 element_tree route is unsupported (-18); requires verified "
                        "resident_panel callback (see creo_callback_status) or use "
                        "creo_new_loft_part / extrude / sweep."
                    )
                elif name == "loft":
                    fam["unusable_reason"] = (
                        "Standalone loft tool requires resident_panel callback; use "
                        "creo_new_loft_part (seed-based) or multi-feature solid ops."
                    )
                elif fam.get("enabled") is False:
                    fam["unusable_reason"] = "Disabled in current worker/server configuration."
                else:
                    fam["unusable_reason"] = "Runtime prerequisite not ready in current session."
    return families_doc


def project_worker_availability(
    families_doc: dict,
    identity: object,
    runtime: object = None,
    callback_runtime: object = None,
) -> dict:
    """Show the verified worker's compiled feature state in capability families.

    ``runtime`` is the last kernel-completion observation for this worker. It never
    changes ``available`` or ``enabled`` (those describe the build), is ignored when
    it came from another worker, and adds ``runtime_admission`` / ``runtime_ready``
    so callers distinguish compiled availability from live session readiness
    (BUG-122, BUG-193).
    """
    from creo_mechdog import panel_profiles

    cb_readiness = None
    if callback_runtime is not None:
        cb_readiness = (
            callback_runtime.get("readiness")
            if isinstance(callback_runtime, dict) and callback_runtime.get("readiness")
            else "unknown"
        )
        loft_entry = families_doc.get("loft")
        if isinstance(loft_entry, dict):
            loft_ready = cb_readiness == "ready"
            loft_entry["runtime_ready"] = loft_ready
            admission = dict(loft_entry.get("runtime_admission") or {})
            admission["status"] = "ready" if loft_ready else "requires_ready_callback"
            admission["callback_readiness"] = cb_readiness
            if isinstance(callback_runtime, dict) and callback_runtime.get("reason"):
                admission["reason"] = callback_runtime["reason"]
            loft_entry["runtime_admission"] = admission
    feature = _verified_worker_feature(identity, "surface_loft")
    entry = families_doc.get("surface_loft")
    if not isinstance(entry, dict):
        return _attach_usable_now(families_doc)
    panel_doc = _panel_route_document(identity, callback_runtime=callback_runtime)
    if feature is None:
        # No verified tree declaration: the top-level fields keep their published
        # meaning, and the routes block still reports both routes by name so a
        # missing tree feature cannot hide a declared panel backend.
        entry["routes"] = {
            "element_tree": {
                "default": True,
                "available": None,
                "state": "not_declared",
                "runtime_ready": False,
                "request_field": "creation_route omitted or 'element_tree'",
                "scope": "keeps 2-32 sections, guides, boundary conditions and template trees",
                "reason": "the loaded worker did not declare a verified surface_loft feature",
            },
            "resident_panel": panel_doc,
        }
        entry["runtime_ready"] = bool(panel_doc.get("runtime_ready"))
        return _attach_usable_now(families_doc)
    available = feature["available"]
    entry["available"] = available
    entry["availability"] = "available" if available else "unavailable"
    entry["worker_build_identity"] = {
        "identity_status": identity.get("identity_status"),
        "identity_source": identity.get("identity_source"),
        "source_digest": identity.get("source_digest"),
        "worker_sha256": identity.get("worker_sha256"),
        "feature_state": feature.get("state"),
        "probe": "creo_worker.exe build-info",
    }
    observation = _kernel_observation(identity, runtime)
    entry["worker_build_identity"]["kernel_completion"] = observation["kernel_completion"]
    for key in ("release_numeric", "observed_at", "job_id", "evidence"):
        if key in observation:
            entry["worker_build_identity"][key] = observation[key]
    host_rel = panel_profiles.host_release(identity)
    known_failure = _ELEMENT_TREE_UNSUPPORTED_RELEASES.get(host_rel)
    tree_admission: dict = {"status": "unknown"}
    tree_ready = bool(available)
    if available:
        entry["enabled_semantics"] = (
            "compiled into the current worker; a live run is still required for geometry, "
            "and compiled availability does not prove this host kernel can complete the "
            "feature tree extraction"
        )
        evidence = observation.get("evidence")
        if (
            observation["kernel_completion"] == "unsupported"
            and isinstance(evidence, dict)
            and evidence.get("create_code") == 0
            and evidence.get("extract_code") == -18
        ):
            # BUG-122: the same signature requires admission to refuse before a job,
            # so the projection must not read as "ready to call".
            tree_admission = {
                "status": "refused_before_job",
                "reason": "host_kernel_extract_unsupported",
                "create_code": evidence.get("create_code"),
                "extract_code": evidence.get("extract_code"),
                "release_numeric": evidence.get("release_numeric"),
                "job_id": observation.get("job_id"),
                "observed_at": observation.get("observed_at"),
                "effect": (
                    "creo_surface_loft is refused before a native job on this worker; no "
                    "incomplete feature is created. "
                    + (
                        known_failure[2]
                        if known_failure
                        else "A new worker build clears the record."
                    )
                ),
            }
            entry["runtime_admission"] = tree_admission
            tree_ready = False
        elif known_failure and observation["kernel_completion"] != "supported":
            release_name, reason, next_step = known_failure
            tree_admission = {
                "status": "known_release_extract_unsupported",
                "reason": reason,
                "release_numeric": host_rel,
                "effect": f"{release_name} refuses element_tree extraction (-18). {next_step}",
            }
            tree_ready = False
    else:
        missing = ", ".join(_missing_requirements(feature))
        entry["enabled"] = False
        entry["unavailable_reason"] = f"bnbln_element_ids_missing: {missing}"
        entry["enabled_semantics"] = (
            "compiled out of the current worker; the SDK requirement is not satisfied"
        )
        tree_ready = False
    entry["routes"] = {
        "element_tree": {
            "default": True,
            "available": available,
            "state": feature.get("state"),
            "runtime_ready": tree_ready,
            "request_field": "creation_route omitted or 'element_tree'",
            "scope": "keeps 2-32 sections, guides, boundary conditions and template trees",
            "runtime_admission": tree_admission,
        },
        "resident_panel": panel_doc,
    }
    entry["runtime_ready"] = bool(tree_ready or panel_doc.get("runtime_ready"))
    if not entry["runtime_ready"] and "runtime_admission" not in entry:
        entry["runtime_admission"] = {
            "status": "not_ready",
            "element_tree_status": tree_admission.get("status"),
            "resident_panel_callback_readiness": panel_doc.get("callback_readiness", "unknown"),
            "resident_panel_profile_matches": panel_doc["profile"]["matches_host_release"],
            "check_tool": "creo_callback_status",
            "reason": panel_doc.get("reason") or tree_admission.get("reason"),
        }
    elif entry["runtime_ready"] and "runtime_admission" not in entry:
        entry["runtime_admission_note"] = (
            "runtime_admission is null or omitted when all runtime admission checks passed; "
            "query creo_callback_status to confirm readiness='ready' and reason='live_identity_verified'"
        )
    return _attach_usable_now(families_doc)


KNOWN_LIMITATIONS = (
    {
        "id": "add_volume_check",
        "condition": "solid add via extrude, revolve, sweep or loft",
        "release": "all Toolkit releases supported by this worker",
        "evidence": "BUG-191",
        "configurable": False,
        "effect": "The worker measures total solid volume before and after each add. A decrease above tolerance or an unverified measurement fails the job before save and invokes checkpoint rollback. The operation reports add_volume_check and the measured volumes in mm3.",
    },
    {
        "id": "cut_scope",
        "condition": "extrude cut scope requested for several bodies, a revolve cut, or with new_body",
        "release": "Creo 10/12.4 native body branch exposes one PRO_E_BODY_SELECT (blind and through_all cuts supported)",
        "evidence": "B4/F08 2026-11-10; BUG-150 2026-11-22; FEAT-075 through_all+scope 2026-11-23",
        "configurable": False,
        "effect": "scope.body_ids accepts up to 100 existing, non-duplicated, material-bearing bodies and the same cut applies to every listed body (blind and through_all); cuts still apply at body granularity and cannot reach a single merged feature without separating it via new_body=true first (then boolean_bodies union); a missing/empty body id or a created feature that does not carry the requested scope fails with F08_SCOPE_RESOLVE_FAILED and rolls back; a non-target body that changed fails with F08_SCOPE_NON_TARGET_CHANGED",
    },
    {
        "id": "surface_loft_sdk_header",
        "condition": (
            "worker built against a Toolkit SDK whose ProElemId.h omits the boundary-blend "
            "element ids"
        ),
        "release": "external Creo 10 report; local Creo 12.4 declares every element id",
        "evidence": "DEV-076 H13 worker build-info; missing-element-id C++ fixture",
        "configurable": False,
        "effect": "creo_surface_loft is unavailable and refused before a job",
    },
    {
        "id": "surface_trim_open_tool",
        "condition": "the tool intersects the target as an open arc or does not partition a region",
        "release": "Creo 12.4 and external Creo 10 evidence",
        "evidence": "DEV-075 H14 / surface_trim_regeneration feature_status=6",
        "configurable": False,
        "effect": "trim fails and rolls back; intersection curves are not measured",
    },
    {
        "id": "surface_trim_offset_semantics",
        "condition": "surface_trim offset_mm/offset_side requested",
        "release": "Creo 12.4",
        "evidence": "FEAT-039 S07 / six direction variants",
        "configurable": False,
        "effect": "refused; the documented thin tree removes a band and ignores direction",
    },
    {
        "id": "surface_offset_result",
        "condition": "caller expects a standalone offset quilt",
        "release": "Creo 12.4",
        "evidence": "FEAT-039 H07",
        "configurable": False,
        "effect": "returns the offset wall; target_quilt_id names the source quilt",
    },
    {
        "id": "quilt_merge_scope",
        "condition": "INTERSECT, more than two quilts in one call, closed-shell merge or non-mm units",
        "release": "Creo 12.4",
        "evidence": "FEAT-039 H03 / 0.19.0 two-quilt JOIN",
        "configurable": False,
        "effect": "only two-quilt JOIN is published; other modes are unverified; the "
        "receipt names consumed_quilt_ids and merged_surface_ids, but inspect_model "
        "still enumerates any kernel residue of a consumed tool quilt",
    },
    {
        "id": "cut_profile_area_basis",
        "condition": "caller compares profile.material_area_mm2 with material_removed_mm3",
        "release": "Creo 12.4 and external Creo 10 evidence",
        "evidence": "2026-11-08 multi-contour arc cut feedback; profile.method=analytic-input",
        "configurable": False,
        "effect": "material_area_mm2 is the analytic input-sketch area, not a kernel section; "
        "partly circular multi-contour cuts can differ by about 2% from the removed volume",
    },
    {
        "id": "sketch_profile_partial_counts",
        "condition": "caller compares sketch profile counts with native_section on a b_spline/spline/ellipse profile",
        "release": "FEAT-066 b_spline, all releases with analytic profile diagnostics",
        "evidence": "DEV-098; profile_diagnostics._expand lists those types as unsupported",
        "configurable": False,
        "effect": "analysis='partial' makes profile entity/contour counts a lower bound (two closed "
        "b_splines can report 0 entities while native_section reports 2); closure and counts come "
        "from native_section or creo_measure_surface_group, and diagnostic_semantics returns "
        "consistent=null instead of true/false",
    },
    {
        "id": "quilt_closure_not_solidifiable",
        "condition": "caller uses the quilt closure block to predict topological closure or solidify",
        "release": "Creo 12.4 and external Creo 10 evidence",
        "evidence": "DEV-098 / 0.32.0 feedback; native/surface_measure.h quilt_closed_native",
        "configurable": False,
        "effect": "closure is only ProQuiltVolumeEval: available (a volume), quilt_is_open or "
        "quilt_volume_eval_failed. A failed query (-62 on a 3-face shell) does not prove an open "
        "boundary and did not stop a single-step solidify committing; a single fill face can report "
        "closed=true. Topology needs creo_measure_surface_group; solidifiability needs the solidify "
        "effect_status; unknown stays null",
    },
    {
        "id": "hidden_hung_window_scope",
        "condition": "creo_process_snapshot reports state hidden_only with hung_window_observed=true",
        "release": "all releases with window observations",
        "evidence": "DEV-098 / 0.32.0 feedback; window_observations.connection_guidance",
        "configurable": False,
        "effect": "only a hidden top-level window (for example a launcher) failed to respond; "
        "visible_hung_window_observed stays false, hung_implies_modal is always false, and the "
        "snapshot neither proves the Creo session is stuck nor authorizes ending a process or "
        "clearing protection",
    },
    {
        "id": "sketch_tangent_or_intersecting_contours",
        "condition": "a single sketch contains multi-boss loops that share an edge, touch at a point, cross, or branch (>2 curves at a vertex)",
        "release": "all Creo releases supported by this worker",
        "evidence": "BUG-209 / profile_diagnostics.validate_solid_profile",
        "configurable": False,
        "effect": "solid extrude/revolve rejects branched, self-intersecting, intersecting, and tangent contours before queuing a job and names the conflicting entity pair(s). Combine adjacent/tangent multi-boss regions into a single non-self-intersecting outer boundary, or split overlapping bosses into separate extrude operations that union onto the solid body; disjoint or nested closed loops remain supported in one sketch.",
    },
    {
        "id": "edge_selector_nearest_scope",
        "condition": "a geometry_selector edge reference matches zero or several edges",
        "release": "DEV-098 nearest list; FEAT-085 optional edge disambiguation",
        "evidence": "native/geometry_selectors.cpp measured edge candidates",
        "configurable": True,
        "effect": "zero matches refuse the job and may include up to five candidates in "
        "geometry_selector_diagnostic.nearest_edges. For model-space anchors, on_face can "
        "restrict the current surface and a "
        "point_mm-only anchor can opt into ambiguity:'nearest'. Only a unique minimum distance "
        "inside tolerance is selected. A tie within 1e-6 mm requires a face or a current edge ID.",
    },
    {
        "id": "surface_selector_nearest_scope",
        "condition": "a geometry_selector surface reference matches zero or several faces",
        "release": "DEV-098 nearest surface list",
        "evidence": "DEV-098 native/geometry_selectors.cpp zero-match diagnostic",
        "configurable": False,
        "effect": "a zero-match geometry_selector surface refuses the job but reports "
        "geometry_selector_diagnostic.nearest_surfaces (at most 5 planar/cylindrical faces, "
        "ordered by error then id, with type/origin_mm/normal-or-axis/error_mm and the applied "
        "axis/radius/center/points errors); wrong-type candidates stay in type_rejected_ids; "
        "several matches still report only candidate_count and matched_ids; a nearest face is "
        "never selected automatically, and callers must re-read creo_inspect_model surfaces or "
        "pass {kind:'surface',id:N}. An assembly-space selector additionally reports "
        "requested_coordinate_space='assembly' while its measurements stay in the component frame",
    },
    {
        "id": "surface_round_scope",
        "condition": "edge-chain, variable radius, full/transition or non-adjacent faces",
        "release": "Creo 12.4",
        "evidence": "FEAT-055 H08",
        "configurable": False,
        "effect": "constant radius on two adjacent faces only; no edge-chain input",
    },
    {
        "id": "sheetmetal_forming_unavailable",
        "condition": "corner relief beyond miter cuts, louver/form, hem/jog, grille cut, boss/hinge/ear",
        "release": "Creo 12.4 counter-evidence",
        "evidence": "FEAT-014 forming survey; 0.19.0 release notes",
        "configurable": False,
        "effect": "features are unavailable or unproven; gates remain",
    },
    {
        "id": "quilt_offset_unavailable",
        "condition": "standalone offset quilt",
        "release": "Creo 12.4 counter-evidence",
        "evidence": "FEAT-039 H07",
        "configurable": False,
        "effect": "no public quilt_offset tool; surface_offset produces a wall",
    },
    {
        "id": "surface_boundary_fill_unavailable",
        "condition": "callback-free four-boundary two-direction boundary fill",
        "release": "Creo 10.0.0.0 & Creo 12.4 live probes",
        "evidence": "FEAT-039 H09 / v0.122.0 Route A extract=-18, Route B create=-2 (tc=0/1/2)",
        "configurable": False,
        "effect": (
            "callback-free surface_boundary_fill stays gated; resident-callback surface_loft "
            "and planar surface_fill remain available"
        ),
    },
    {
        "id": "creo9_10_unverified",
        "condition": "Creo 9 or Creo 10 runtime behavior",
        "release": "external reports only; local baseline is Creo 12.4",
        "evidence": "DEV-074/075/076 handoffs",
        "configurable": False,
        "effect": "do not infer Creo 9/10 support from Creo 12.4 results",
    },
    {
        "id": "long_poll_limit",
        "condition": "creo_get_job wait_seconds above the published maximum",
        "release": "0.19.1+ maximum 300 seconds",
        "evidence": "FEAT-007",
        "configurable": True,
        "effect": "values above 300 are rejected before reading the job",
    },
    {
        "id": "chamfer_d1_d2_direction",
        "condition": "chamfer_type='d1_d2' per-face leg direction",
        "release": "FEAT-071",
        "evidence": "ProChamfer.h PRO_CHM_D1_X_D2 = 603 requires LEG1/LEG2/REFERENCE_SURFACE; "
        "2026-11-21 Creo 10 block probe: D1 lands on the adjacent face not named by "
        "reference_surface and D2 on the reference face (2/5 and 5/2 swapped, both 250 mm3)",
        "configurable": False,
        "effect": "distance_1/distance_2 and reference_surface are explicit and no face direction "
        "is inferred from reference order; on the tested Creo 10 block D1 went to the non-reference "
        "adjacent face and D2 to reference_surface, but other reference combinations, curved edges "
        "and other Creo versions stay unverified. FEAT-177: with reference_mode='sequential' each "
        "reference set may carry its own 'reference_surface' so one op can chamfer edges on "
        "different faces (set value wins, the operation-level value is the per-set fallback; "
        "outside 'sequential' set-level keys are refused). FEAT-180: a "
        "{kind:'plane',normal,offset} reference_surface is matched against the chamfered edge's "
        "two adjacent faces, so one face split into several coplanar patches (for example a "
        "C-slot front face separated by a cavity) resolves per edge inside one op instead of "
        "refusing with 'N candidate surface(s) match'; zero or two adjacent matches still refuse "
        "and name the adjacent face ids and normals, and explicit {kind:'surface',id:N} keeps "
        "its meaning",
    },
)


PLAN_EXAMPLES = (
    {
        "name": "rectangle_extrude",
        "goal": "new part: 40x20 sketch extruded 10 mm",
        "operations": [
            {
                "op": "sketch",
                "label": "profile",
                "entities": [
                    {
                        "type": "rectangle",
                        "name": "rect",
                        "min": [0, 0],
                        "max": [40, 20],
                    }
                ],
            },
            {"op": "extrude", "label": "body", "sketch": "profile", "depth": 10},
        ],
    },
    {
        "name": "surface_fill_and_trim",
        "goal": "planar 40x20 fill trimmed at x=5 by a datum plane",
        "operations": [
            {
                "op": "sketch",
                "label": "fill_profile",
                "entities": [
                    {
                        "type": "rectangle",
                        "name": "rect",
                        "min": [0, 0],
                        "max": [40, 20],
                    }
                ],
            },
            {"op": "surface_fill", "label": "patch", "sketch": "fill_profile"},
            {
                "op": "datum_plane",
                "label": "cut_plane",
                "reference": {"kind": "datum_plane", "axis": "x", "offset": 0},
                "offset": 5,
            },
            {
                "op": "surface_trim",
                "label": "trimmed",
                "target": {"kind": "quilt_feature", "label": "patch"},
                "tool": {"kind": "datum_plane", "label": "cut_plane"},
                "keep_side": "one",
            },
        ],
    },
    {
        "name": "thicken_existing_quilt",
        "goal": "thicken an existing quilt by 2 mm on an owned model",
        "operations": [
            {
                "op": "thicken",
                "label": "wall",
                "reference": {"kind": "quilt", "id": 12},
                "thickness": 2.0,
            }
        ],
    },
    {
        "name": "through_hole",
        "goal": "6 mm hole through an existing solid on a planar face",
        "operations": [
            {
                "op": "hole",
                "label": "h6",
                "placement": {
                    "kind": "point_on_face",
                    "point_mm": [10.0, 10.0, 0.0],
                    "normal": [0, 0, 1],
                },
                "reference1": {"kind": "datum_plane", "axis": "x"},
                "reference2": {"kind": "datum_plane", "axis": "y"},
                "offset1": 10.0,
                "offset2": 10.0,
                "diameter": 6.0,
                "depth": 20.0,
            }
        ],
    },
    {
        "name": "edit_dimension",
        "goal": "change one existing dimension and regenerate",
        "operations": [{"op": "set_dimensions", "values": [{"id": 12, "value": 30}]}],
    },
    {
        "name": "assemble_component",
        "goal": "place an existing managed part with a translation only",
        "operations": [
            {
                "op": "assemble_component",
                "label": "i001",
                "source_model_id": "00000000000000000000000000000000",
                "translation": [50, 0, 0],
            }
        ],
    },
)


def families() -> dict:
    return {
        **families_service.service_families(),
        **families_modeling.modeling_families(),
        **families_surface.surface_families(),
        **families_assembly.assembly_families(),
    }
