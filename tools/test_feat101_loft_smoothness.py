"""FEAT-101 driver: 3A section/guide mesh precheck and 3B direction prototype.

Default mode is offline: it checks the wiring without any Creo session - the
schema admits the four inputs below, the capability and tool text name the
rejection code, the panel route runs the precheck before its macro and the tree
route before ProFeatureCreate, the compact projection trims the per-pair table,
and the reference documents the block.

``--live --confirm-session-usable`` submits four inputs to the local Creo
session. All use three 40 mm sections 20 mm apart (z = 0 / 20 / 40) and two
straight guides at x = 0 and x = 40 unless stated:

* clean - both guides drawn in section order: the panel loft builds the
  40 x 40 mm rectangle (1600.0 mm2); precheck.summary.ok_pairs = 6 with no
  finding, every order is forward through sections [1, 2, 3], the compact poll
  carries the block without ``pairs`` while the full read carries 6 ok pairs,
  and the result is saved, reloaded and verified;
* reversed - guide 2 drawn from the last section back to the first: the
  precheck reports one ``reversed`` finding naming guide 2 against guide 1
  (suggested_reverse = [{index: 1, number: 2}]) without blocking - FEAT-101 3B
  measured that the kernel aligns an opposed guide by itself (see --step 3B) -
  so the job succeeds, is saved, reloaded and verified, and the receipt keeps
  order 2 as reverse through sections [3, 2, 1];
* missed - guide 2 moved to x = 55 (15 mm past the section ends): three
  ``missed`` findings, one per section, each reporting the 15.00 mm gap;
* multi_crossing - guide 2 is a 290 degree arc that crosses section 2 twice
  (at x = 40 and again at x = 0): one ``multi_crossing`` finding names guide 2
  and section 2 with two crossings.
Every blocked group also proves the refusal happened before the panel
(panel_never_opened with the dialog/macro attestation) and that the model holds
no loft: no quilt exists.

Usage (PowerShell, repo root):
  .venv\\Scripts\\python.exe tools\\test_feat101_loft_smoothness.py
  .venv\\Scripts\\python.exe tools\\test_feat101_loft_smoothness.py --live --confirm-session-usable
  .venv\\Scripts\\python.exe tools\\test_feat101_loft_smoothness.py --live --confirm-session-usable --step 3B

``--step 3B`` replaces the four groups above with the direction prototype of
the panel route, judged on the same UV raster (creo_measure_surface_curvature
points[].xyz_mm) under the eight UV re-parameterisations and on the interior Z
planes - never by area or by "the macro ran":

* lines (decisive): clean_plan() and reversed_plan() are the same 40 x 40 mm
  rectangle. A line is stored in its drawing order, so guide 2 is stored forward
  in the first and reverse in the second; the panel route reports the reversed
  verdict without blocking, so both run. If the kernel aligns an opposed guide by
  itself the two faces coincide under one orientation (kernel_aligns_reversed_guide),
  a twist fails all eight (reversed_guide_changes_the_surface). The element-tree
  route shares the core's policy but cannot be exercised on this host (BUG-135:
  the kernel leaves a tree-route blend incomplete on Creo 10);
* splines: three straight sections are joined by two splined guides bulging to
  opposite sides. The baseline A is repeated five times (every run must consume
  five tickets with code 0, report guide 2 as reverse and reproduce the same
  face). A spline's stored direction is fixed by its geometry - the sketcher
  ignores the point order - so B draws guide 2 from the last section back to the
  first, must report the same stored direction as A and reproduce A's face.

The step passes when both verdicts are recorded and unambiguous, whichever way
the lines verdict goes.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
TOOLS = Path(__file__).resolve().parent
for entry in (str(ROOT), str(TOOLS)):
    if entry not in sys.path:
        sys.path.insert(0, entry)

from tools.live_tests import test_surface_loft_multisection as harness  # noqa: E402

SECTION_LENGTH_MM = 40.0
SECTION_GAP_MM = 20.0
#: Three coplanar 40 mm sections 20 mm apart with straight guides: the only
#: surface through all of them is the 40 x 40 mm rectangle.
THREE_SECTION_AREA_MM2 = 1600.0
AREA_TOLERANCE_MM2 = 5.0
#: The missed guide sits this far past the section ends (x = 40).
MISSED_GUIDE_X_MM = 55.0
MISSED_GAP_MM = MISSED_GUIDE_X_MM - SECTION_LENGTH_MM
#: The loop guide: a 290 degree arc, centre (20, 0, 20) radius 20, from (20, 0, 0)
#: through (40, 0, 20) and (20, 0, 40) back to (0, 0, 20).
LOOP_RADIUS_MM = 20.0
LOOP_SWEEP_DEG = 290.0
REJECTION = "SURFACE_LOFT_PRECHECK_REJECTED"


def line_sketch(label: str, plane: str, offset: float, start, end) -> dict:
    return {
        "op": "sketch",
        "label": label,
        "plane": plane,
        "offset": offset,
        "entities": [{"type": "line", "name": "c", "start": start, "end": end}],
    }


def sections() -> list[dict]:
    return [
        line_sketch("sec_a", "XY", 0.0, [0.0, 0.0], [SECTION_LENGTH_MM, 0.0]),
        line_sketch("sec_b", "XY", SECTION_GAP_MM, [0.0, 0.0], [SECTION_LENGTH_MM, 0.0]),
        line_sketch("sec_c", "XY", 2 * SECTION_GAP_MM, [0.0, 0.0], [SECTION_LENGTH_MM, 0.0]),
    ]


def left_guide() -> dict:
    return line_sketch("guide_left", "XZ", 0.0, [0.0, 0.0], [0.0, 2 * SECTION_GAP_MM])


def right_guide(start, end) -> dict:
    return line_sketch("guide_right", "XZ", 0.0, start, end)


def panel_positions(labels: list[str]) -> list[dict]:
    """The panel route takes each sketch as {label, open_confirmed} (BUG-120/D1)."""
    return [{"label": label, "open_confirmed": True} for label in labels]


def loft() -> dict:
    return {
        "op": "surface_loft",
        "label": "guided_loft",
        "creation_route": "resident_panel",
        "sections": panel_positions(["sec_a", "sec_b", "sec_c"]),
        "interpolation": "smooth",
        "guides": panel_positions(["guide_left", "guide_right"]),
    }


def clean_plan() -> list[dict]:
    return [
        *sections(),
        left_guide(),
        right_guide([SECTION_LENGTH_MM, 0.0], [SECTION_LENGTH_MM, 2 * SECTION_GAP_MM]),
        loft(),
    ]


def reversed_plan() -> list[dict]:
    """Guide 2 drawn from the last section back to the first."""
    return [
        *sections(),
        left_guide(),
        right_guide([SECTION_LENGTH_MM, 2 * SECTION_GAP_MM], [SECTION_LENGTH_MM, 0.0]),
        loft(),
    ]


def missed_plan() -> list[dict]:
    """Guide 2 parallel to the others, 15 mm past the section ends."""
    return [
        *sections(),
        left_guide(),
        right_guide([MISSED_GUIDE_X_MM, 0.0], [MISSED_GUIDE_X_MM, 2 * SECTION_GAP_MM]),
        loft(),
    ]


def multi_plan() -> list[dict]:
    """Guide 2 loops: section 2 is crossed at x = 40 and again at x = 0."""
    loop = {
        "op": "sketch",
        "label": "guide_right",
        "plane": "XZ",
        "offset": 0.0,
        "entities": [
            {
                "type": "arc",
                "name": "g",
                "center": [LOOP_RADIUS_MM, SECTION_GAP_MM],
                "radius": LOOP_RADIUS_MM,
                "start_angle": 270.0,
                "sweep_deg": LOOP_SWEEP_DEG,
                "dir": 1,
            }
        ],
    }
    return [*sections(), left_guide(), loop, loft()]


def case_offline() -> dict:
    from creo_mechdog import capabilities, operation_results
    from creo_mechdog.job_projection import SURFACE_LOFT_KEYS
    from creo_mechdog.schema import validate_operations

    checks: list[dict[str, Any]] = []

    def check(name: str, ok: bool, detail: dict | None = None) -> None:
        checks.append({"check": name, "ok": bool(ok), **({"detail": detail} if detail else {})})

    for name, plan in (
        ("clean", clean_plan()),
        ("reversed", reversed_plan()),
        ("missed", missed_plan()),
        ("multi_crossing", multi_plan()),
    ):
        try:
            validated = validate_operations(plan)
            check(
                f"schema_admits_{name}",
                validated[-1]["op"] == "surface_loft"
                and len(validated[-1]["guides"]) == 2
                and len(validated[-1]["sections"]) == 3,
            )
        except ValueError as error:
            check(f"schema_admits_{name}", False, {"error": str(error)[:200]})

    families = capabilities.families()
    published_text = json.dumps(families.get("surface_loft"), ensure_ascii=False)
    check("capability_names_the_rejection_code", REJECTION in published_text)
    server = (ROOT / "src" / "creo_mechdog" / "server.py").read_text(encoding="utf-8")
    check("tool_description_names_the_rejection_code", REJECTION in server)

    panel = (ROOT / "native" / "panel_run.h").read_text(encoding="utf-8")
    precheck_at = panel.find("mechdog_loft_precheck_sdk::run")
    macro_at = panel.find('"submitting_macro"')
    check(
        "panel_route_prechecks_before_the_macro",
        0 <= precheck_at < macro_at,
        {"precheck_at": precheck_at, "macro_at": macro_at},
    )
    check(
        "panel_route_stages_the_rejection",
        f'"{REJECTION}: "' in panel and 'detail["precheck"] = precheck_json' in panel,
    )

    tree = (ROOT / "native" / "surface_loft.cpp").read_text(encoding="utf-8")
    check(
        "tree_route_prechecks_before_the_feature",
        0 <= tree.find("mechdog_loft_precheck_sdk::run") < tree.find("ProFeatureCreate"),
    )
    check("tree_route_stages_the_rejection", f'"{REJECTION}: "' in tree)

    sample = {
        "contract": "loft-precheck-v1",
        "status": "checked",
        "blocking": True,
        "summary": {"ok_pairs": 0, "findings": 1},
        "findings": [{"kind": "missed"}],
        "orders": [{"direction": "forward"}],
        "suggested_reverse": [],
        "closed_unchecked": [],
        "unverified": [],
        "pairs": [{"kind": "ok"}] * 6,
    }
    compact = operation_results.compact_loft_precheck(sample)
    check(
        "compact_projection_keeps_the_verdict_without_pairs",
        "pairs" not in compact and compact.get("summary") == sample["summary"],
    )
    check("compact_operation_keeps_precheck", "precheck" in SURFACE_LOFT_KEYS)
    check("failed_evidence_keeps_precheck", "precheck" in operation_results.FAILED_EVIDENCE_KEYS)

    reference = (ROOT / "docs" / "REFERENCE_SYNTAX.md").read_text(encoding="utf-8")
    check(
        "reference_documents_the_block",
        REJECTION in reference and "suggested_reverse" in reference,
    )
    backlog = (ROOT / "docs" / "BACKLOG.md").read_text(encoding="utf-8")
    check(
        "work_item_registered",
        "FEAT-101" in backlog and (ROOT / "docs" / "work-items" / "FEAT-101.md").exists(),
    )

    return {"mode": "offline", "passed": all(item["ok"] for item in checks), "checks": checks}


async def job_view(client, job_id: str, detail: str = "compact", sections=None) -> dict:
    arguments: dict[str, Any] = {"job_id": job_id, "detail": detail}
    if sections:
        arguments["sections"] = sections
    return await harness.call_tool(client, "creo_get_job", arguments)


async def blocked_evidence(client, state: dict, name: str, check) -> dict:
    """Common proof for the three blocked groups; returns the compact precheck."""
    job_id = state.get("job_id")
    loft_record = harness.operation_of(state, "surface_loft")
    check(f"{name}_job_failed", state.get("status") == "failed", {"status": state.get("status")})
    check(
        f"{name}_rejection_code_reported",
        REJECTION in json.dumps(state, ensure_ascii=False),
        {"message": str(state.get("message"))[:300]},
    )
    precheck = loft_record.get("precheck")
    check(
        f"{name}_compact_block_carries_the_verdict_not_the_pairs",
        isinstance(precheck, dict)
        and precheck.get("blocking") is True
        and precheck.get("status") == "checked"
        and "pairs" not in precheck,
        None if isinstance(precheck, dict) else {"precheck": precheck},
    )
    if not job_id:
        check(f"{name}_receipt_available", False, {"job_id": job_id})
        return precheck if isinstance(precheck, dict) else {}

    # panel_receipt is not a selectable block name: naming any section filters every
    # other result key out, so the receipt is read from the plain compact view.
    receipt_view = await job_view(client, job_id, "compact")
    receipt = (receipt_view.get("result") or {}).get("panel_receipt") or {}
    preopen = receipt.get("panel_preopen") or {}
    check(
        f"{name}_panel_never_opened",
        receipt.get("panel_never_opened") is True
        and preopen.get("no_dialog_opened") is True
        and preopen.get("macro_submitted") is False,
        {"phase": preopen.get("phase"), "receipt_status": receipt.get("status")},
    )
    check(
        f"{name}_receipt_carries_the_block",
        isinstance(receipt.get("precheck"), dict) and receipt["precheck"].get("blocking") is True,
    )

    model_id = state.get("model_id")
    if model_id:
        quilts = await harness.model_section(client, model_id, "quilts")
        features = await harness.model_section(client, model_id, "features")
        loft_features = [
            feature
            for feature in features
            if "guided_loft" in json.dumps(feature, ensure_ascii=False)
            or "LOFT" in str(feature.get("type_name", "")).upper()
        ]
        check(
            f"{name}_model_holds_no_loft",
            not quilts and not loft_features,
            {"quilts": len(quilts), "loft_features": len(loft_features), "features": len(features)},
        )
    else:
        check(f"{name}_model_holds_no_loft", True, {"note": "the failed job named no model"})
    return precheck if isinstance(precheck, dict) else {}


# ------------------------------------------------------------------ 3B
# FEAT-101 3B: the panel route's direction control. The baseline A is asymmetric
# (three straight sections, two splined guides bulging to opposite sides); B draws
# guide 2 from the last section back to the first and leaves it alone. Geometry is
# compared on the same UV raster (creo_measure_surface_curvature points[].xyz_mm),
# never by area or by "the macro ran".
GUIDE_LEFT_YZ = [[0.0, 0.0], [6.0, 10.0], [0.0, 20.0], [-4.0, 30.0], [0.0, 40.0]]
GUIDE_RIGHT_YZ = [[0.0, 0.0], [-5.0, 10.0], [0.0, 20.0], [5.0, 30.0], [0.0, 40.0]]
BASELINE_REPEATS = 5
RASTER_DENSITY = 20
GEOMETRY_TOLERANCE_MM = 1e-3
INTERIOR_PLANES_Z = (10.0, 30.0)


def spline_sketch(label: str, plane: str, offset: float, points: list[list[float]]) -> dict:
    return {
        "op": "sketch",
        "label": label,
        "plane": plane,
        "offset": offset,
        "entities": [{"type": "spline", "name": "g", "points": [list(p) for p in points]}],
    }


def asym_plan(reverse_right: bool = False) -> list[dict]:
    right = GUIDE_RIGHT_YZ[::-1] if reverse_right else GUIDE_RIGHT_YZ
    return [
        *sections(),
        spline_sketch("guide_left", "YZ", 0.0, GUIDE_LEFT_YZ),
        spline_sketch("guide_right", "YZ", SECTION_LENGTH_MM, right),
        loft(),
    ]


def callback_result_of(job_id: str | None) -> dict:
    """The payload's own ticket record for a panel job (jobs/<id>/MechDogPanel_*).

    The receipt publishes no selection record (BUG-120 known gap), so the
    developer driver reads the per-run callback_result.json the worker's receipt
    is built from: ``selected``, one ProSelectionRecord code per ticket and the
    last ticket's collector (``panel.direction``).
    """
    if not job_id:
        return {}
    for path in sorted((ROOT / "jobs" / job_id).glob("MechDogPanel_*/callback_result.json")):
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
    return {}


def raster_grid(points: list[dict]) -> dict[tuple[int, int], list[float]]:
    """Index the samples by cell: the receipt gives u/v cell centres, not indices."""
    us = sorted({round(float(p["u"]), 9) for p in points})
    vs = sorted({round(float(p["v"]), 9) for p in points})
    grid: dict[tuple[int, int], list[float]] = {}
    for point in points:
        xyz = point.get("xyz_mm")
        if not isinstance(xyz, list) or len(xyz) != 3:
            continue
        grid[(us.index(round(float(point["u"]), 9)), vs.index(round(float(point["v"]), 9)))] = [
            float(v) for v in xyz
        ]
    return {"grid": grid, "u_count": len(us), "v_count": len(vs)}


def compare_rasters(a: dict, b: dict) -> dict:
    """Worst point distance under the eight UV re-parameterisations.

    A surface that only re-parameterises (u or v running the other way, or the two
    swapped) still matches cell for cell under one orientation; a twisted or
    re-shaped one fails all eight. A nearest-neighbour distance is reported beside
    them so a reader can tell "same geometry, different parameterisation" from
    "different geometry"; the verdict uses the exact-coincidence score only.
    """
    shape_a = [a["u_count"], a["v_count"]]
    shape_b = [b["u_count"], b["v_count"]]
    if shape_a != shape_b:
        return {
            "comparable": False,
            "reason": "different raster shapes",
            "a_shape": shape_a,
            "b_shape": shape_b,
        }
    n, m = shape_a
    orientations = []
    for swap in (False, True):
        for flip_u in (False, True):
            for flip_v in (False, True):
                worst = 0.0
                pairs = 0
                for (iu, iv), pa in a["grid"].items():
                    ju, jv = (iv, iu) if swap else (iu, iv)
                    if flip_u:
                        ju = n - 1 - ju
                    if flip_v:
                        jv = m - 1 - jv
                    pb = b["grid"].get((ju, jv))
                    if pb is None:
                        continue
                    worst = max(worst, math.dist(pa, pb))
                    pairs += 1
                orientations.append(
                    {
                        "swap": swap,
                        "flip_u": flip_u,
                        "flip_v": flip_v,
                        "max_deviation_mm": worst,
                        "pairs": pairs,
                    }
                )
    best = min(orientations, key=lambda o: (o["max_deviation_mm"], -o["pairs"]))
    return {
        "comparable": True,
        "best": best,
        "orientations": orientations,
        "nearest_max_mm": max(
            nearest_distance(a["grid"], b["grid"]), nearest_distance(b["grid"], a["grid"])
        ),
    }


def nearest_distance(source: dict, targets: dict) -> float:
    """Worst nearest-neighbour distance from every source point to the target set."""
    values = list(targets.values())
    return max((min(math.dist(p, q) for q in values) for p in source.values()), default=0.0)


def z_axis_of(raster: dict) -> str:
    """Which raster axis carries the model Z span: the section planes are Z=const."""
    grid = raster["grid"]
    span_u = span_v = 0.0
    for (iu, iv), p in grid.items():
        q = grid.get((iu + 1, iv))
        if q:
            span_u = max(span_u, abs(q[2] - p[2]))
        q = grid.get((iu, iv + 1))
        if q:
            span_v = max(span_v, abs(q[2] - p[2]))
    return "u" if span_u >= span_v else "v"


def section_curve(raster: dict, z_plane: float) -> tuple[str, dict[int, list[float]]]:
    """Points where the raster crosses Z=z_plane, one per column, linear in between.

    Returns the across-axis name ("u" or "v") and the points keyed by that axis'
    cell index. The interpolation error is identical for two faces sampled on the
    same grid, so an A-vs-B deviation below tolerance still means the same curve.
    """
    axis = z_axis_of(raster)
    across_axis = "v" if axis == "u" else "u"
    grid = raster["grid"]
    columns: dict[int, list[tuple[int, list[float]]]] = {}
    for (iu, iv), p in grid.items():
        along, across = (iv, iu) if axis == "v" else (iu, iv)
        columns.setdefault(across, []).append((along, p))
    out: dict[int, list[float]] = {}
    for across, column in columns.items():
        column.sort()
        for (_, p0), (_, p1) in zip(column, column[1:]):
            if (p0[2] - z_plane) * (p1[2] - z_plane) > 0 or p1[2] == p0[2]:
                continue
            t = (z_plane - p0[2]) / (p1[2] - p0[2])
            out[across] = [p0[j] + t * (p1[j] - p0[j]) for j in range(3)]
            break
    return across_axis, out


def compare_sections(a: dict, b: dict) -> dict:
    """Interpolate both faces on the interior Z planes and compare the curves.

    The curves are compared as point sets (worst nearest-neighbour distance over
    both directions), so a face that came back with another UV orientation is
    still judged on its geometry, not on its parameterisation.
    """
    axis_a, _ = section_curve(a, INTERIOR_PLANES_Z[0])  # the across axis of each face
    axis_b, _ = section_curve(b, INTERIOR_PLANES_Z[0])
    results = []
    for z_plane in INTERIOR_PLANES_Z:
        sa = section_curve(a, z_plane)[1]
        sb = section_curve(b, z_plane)[1]
        deviation = None
        if sa and sb:
            deviation = max(nearest_distance(sa, sb), nearest_distance(sb, sa))
        results.append(
            {
                "z_mm": z_plane,
                "points": [len(sa), len(sb)],
                "max_deviation_mm": deviation,
            }
        )
    known = [r["max_deviation_mm"] for r in results if r["max_deviation_mm"] is not None]
    return {
        "across_axis": [axis_a, axis_b],
        "planes": results,
        "max_deviation_mm": max(known) if known else None,
    }


async def submit_with_wait(client, plan: list[dict], budget_seconds: int = 180) -> dict:
    """Submit after a measurement, waiting out a busy channel.

    The surface measurement is a job too: its finalization can overlap the next
    submission by a moment, and the channel refuses (``status="busy"``) instead of
    queueing. A refused submission is retried until the channel is free; any other
    refusal is returned at once.
    """
    deadline = time.monotonic() + budget_seconds
    while True:
        state = await harness.submit(client, plan)
        if state.get("status") != "refused":
            return state
        if "busy" not in str(state.get("message")) or time.monotonic() >= deadline:
            return state
        await asyncio.sleep(2)


async def panel_receipt_of(client, state: dict) -> dict:
    view = (await job_view(client, state["job_id"], "compact")).get("result") or {}
    return view.get("panel_receipt") or {}


async def face_raster(client, check, state: dict, name: str) -> dict:
    """Sample the loft's single face on the UV raster; {} when there is no face."""
    receipt = await panel_receipt_of(client, state)
    groups = ((receipt.get("geometry_check") or {}).get("face_groups")) or []
    faces = [face for group in groups for face in (group or [])]
    check(
        f"{name}_single_face_quilt",
        len(groups) == 1 and len(faces) == 1 and isinstance(receipt.get("quilt_id"), int),
        {"face_groups": groups, "quilt_id": receipt.get("quilt_id")},
    )
    if len(faces) != 1 or not isinstance(receipt.get("quilt_id"), int):
        return {}
    reply = await harness.call_tool(
        client,
        "creo_measure_surface_curvature",
        {
            "model_id": state.get("model_id"),
            "target": {"kind": "quilt", "id": receipt["quilt_id"]},
            "faces": [{"kind": "surface", "id": faces[0]}],
            "samples_per_direction": RASTER_DENSITY,
            "include_samples": True,
        },
    )
    measured = (reply.get("faces") or [{}])[0]
    check(
        f"{name}_raster_has_positions",
        bool((measured.get("points") or []))
        and all(isinstance(p.get("xyz_mm"), list) for p in measured.get("points") or []),
        {"points": len(measured.get("points") or []), "status": measured.get("status")},
    )
    raster = raster_grid(measured.get("points") or [])
    raster["bbox"] = (receipt.get("geometry_check") or {}).get("bbox")
    return raster


async def case_live(step: str = "3A") -> dict:
    from mcp import Client
    from mcp.client.stdio import StdioServerParameters

    checks: list[dict[str, Any]] = []
    jobs: list[dict[str, Any]] = []

    def check(name: str, ok: bool, detail: dict | None = None) -> None:
        checks.append({"check": name, "ok": bool(ok), **({"detail": detail} if detail else {})})

    def remember(state: dict) -> None:
        jobs.append(
            {
                "job_id": state.get("job_id"),
                "status": state.get("status"),
                "model_id": state.get("model_id"),
                "revision": state.get("revision"),
                "message": str(state.get("message"))[:300],
            }
        )

    async with Client(
        StdioServerParameters(command=sys.executable, args=[str(ROOT / "server.py")], cwd=str(ROOT))
    ) as client:
        started = await harness.wait_ready(client)
        check("session_ready", bool(started.get("connected")), {"state": started.get("state")})
        if not started.get("connected"):
            return {"mode": "live", "passed": False, "checks": checks, "jobs": jobs}

        capabilities = await harness.call_tool(client, "creo_capabilities", {})
        check("surface_loft_published", "surface_loft" in (capabilities.get("operations") or []))

        # The panel route is admitted only while the resident callback carries the
        # deployed payload; a version mismatch is refused before any job exists.
        callback = await harness.call_tool(client, "creo_callback_status", {})
        callback_detail = {
            key: callback.get(key)
            for key in ("readiness", "reason", "registration_status", "next_action", "dll_sha256")
        }
        check(
            "callback_payload_ready",
            callback.get("readiness") == "ready",
            callback_detail,
        )
        if callback.get("readiness") != "ready":
            return {
                "mode": "live",
                "passed": False,
                "checks": checks,
                "jobs": jobs,
                "callback": callback,
            }

        if step in ("3A", "all"):
            # 1) Clean mesh: the loft builds and the block is trimmed only in compact views.
            clean = await harness.submit(client, clean_plan())
            remember(clean)
            check(
                "clean_job_succeeded",
                clean.get("status") == "succeeded",
                {"status": clean.get("status"), "message": str(clean.get("message"))[:400]},
            )
            clean_loft = harness.operation_of(clean, "surface_loft")
            # The panel route reports the measured area on the receipt's geometry check;
            # the tree route's surface_area_mm2 is accepted when present.
            receipt = (await job_view(client, clean["job_id"], "compact")).get("result") or {}
            receipt = receipt.get("panel_receipt") or {}
            area = clean_loft.get("surface_area_mm2") or (receipt.get("geometry_check") or {}).get(
                "area_mm2"
            )
            check(
                "clean_area_is_the_rectangle",
                isinstance(area, (int, float))
                and abs(area - THREE_SECTION_AREA_MM2) <= AREA_TOLERANCE_MM2,
                {"area_mm2": area, "source": "panel_receipt.geometry_check"},
            )
            check("clean_saved_reloaded_and_verified", harness.saved_verified(clean))
            compact_block = clean_loft.get("precheck") or {}
            summary = compact_block.get("summary") or {}
            check(
                "clean_compact_block",
                compact_block.get("status") == "checked"
                and compact_block.get("blocking") is False
                and summary.get("ok_pairs") == 6
                and summary.get("findings") == 0
                and compact_block.get("findings") == []
                and "pairs" not in compact_block,
                {"summary": summary, "status": compact_block.get("status")},
            )
            orders = compact_block.get("orders") or []
            check(
                "clean_orders_forward",
                len(orders) == 2
                and all(order.get("direction") == "forward" for order in orders)
                and all(order.get("section_order") == [1, 2, 3] for order in orders),
                {
                    "orders": [
                        {k: o.get(k) for k in ("guide_number", "direction", "section_order")}
                        for o in orders
                    ]
                },
            )
            pairs = (receipt.get("precheck") or {}).get("pairs") or []
            check(
                "clean_full_block_lists_six_ok_pairs",
                len(pairs) == 6
                and all(pair.get("kind") == "ok" and pair.get("crossings") == 1 for pair in pairs)
                and {(p.get("guide_number"), p.get("section_number")) for p in pairs}
                == {(guide, section) for guide in (1, 2) for section in (1, 2, 3)},
                {
                    "pairs": [
                        {
                            k: p.get(k)
                            for k in ("guide_number", "section_number", "kind", "crossings")
                        }
                        for p in pairs
                    ]
                },
            )
            receipt_block = receipt.get("precheck") or {}
            check(
                "clean_receipt_carries_the_full_block",
                isinstance(receipt_block, dict) and len(receipt_block.get("pairs") or []) == 6,
            )

            # 2) Reversed guide: reported against the forward majority and never
            # blocked (FEAT-101 3B: the kernel aligns it), so the job builds and saves.
            reversed_state = await harness.submit(client, reversed_plan())
            remember(reversed_state)
            reversed_block = (await panel_receipt_of(client, reversed_state)).get("precheck") or {}
            findings = reversed_block.get("findings") or []
            check(
                "reversed_is_reported_not_blocked",
                reversed_state.get("status") == "succeeded"
                and harness.saved_verified(reversed_state)
                and reversed_block.get("blocking") is False
                and bool(findings)
                and findings[0].get("blocking") is False,
                {
                    "status": reversed_state.get("status"),
                    "message": str(reversed_state.get("message"))[:300],
                    "blocking": reversed_block.get("blocking"),
                    "findings": findings[:3],
                },
            )
            check(
                "reversed_names_guide_2_against_guide_1",
                len(findings) == 1
                and findings[0].get("kind") == "reversed"
                and findings[0].get("guide_number") == 2
                and findings[0].get("reference_guide_numbers") == [1],
                {"findings": findings[:3]},
            )
            check(
                "reversed_message_is_fixed",
                bool(findings)
                and findings[0].get("message")
                == "第 2 条导线方向（reverse）与第 1 条导线（forward）相反，不阻断（放样按截面顺序对齐导线）",
                {"message": findings[0].get("message") if findings else None},
            )
            check(
                "reversed_suggests_guide_2",
                [item.get("number") for item in reversed_block.get("suggested_reverse") or []]
                == [2]
                and all(
                    item.get("index") == 1 for item in reversed_block.get("suggested_reverse") or []
                ),
                {"suggested_reverse": reversed_block.get("suggested_reverse")},
            )
            reversed_orders = reversed_block.get("orders") or []
            check(
                "reversed_order_table_reads_guide_2_reverse",
                [o.get("direction") for o in reversed_orders] == ["forward", "reverse"]
                and [o.get("section_order") for o in reversed_orders] == [[1, 2, 3], [3, 2, 1]],
                {
                    "orders": [
                        {k: o.get(k) for k in ("guide_number", "direction", "section_order")}
                        for o in reversed_orders
                    ]
                },
            )

            # 3) Missed guide: one finding per section with the measured gap.
            missed_state = await harness.submit(client, missed_plan())
            remember(missed_state)
            missed_block = await blocked_evidence(client, missed_state, "missed", check)
            missed_findings = missed_block.get("findings") or []
            check(
                "missed_names_each_section",
                len(missed_findings) == 3
                and all(
                    f.get("kind") == "missed" and f.get("guide_number") == 2
                    for f in missed_findings
                )
                and [f.get("section_number") for f in missed_findings] == [1, 2, 3],
                {
                    "findings": [
                        {k: f.get(k) for k in ("kind", "guide_number", "section_number", "message")}
                        for f in missed_findings
                    ]
                },
            )
            check(
                "missed_reports_the_15_mm_gap",
                bool(missed_findings)
                and all(
                    f"最近距离 {MISSED_GAP_MM:.2f} mm" in str(f.get("message"))
                    for f in missed_findings
                ),
            )

            # 4) Multi-crossing guide: section 2 is crossed twice.
            multi_state = await harness.submit(client, multi_plan())
            remember(multi_state)
            multi_block = await blocked_evidence(client, multi_state, "multi_crossing", check)
            multi_findings = multi_block.get("findings") or []
            check(
                "multi_crossing_names_guide_2_section_2",
                len(multi_findings) == 1
                and multi_findings[0].get("kind") == "multi_crossing"
                and multi_findings[0].get("guide_number") == 2
                and multi_findings[0].get("section_number") == 2
                and multi_findings[0].get("crossings") == 2,
                {"findings": multi_findings[:3]},
            )
            check(
                "multi_crossing_summary",
                (multi_block.get("summary") or {}).get("multi_crossing_pairs") == 1
                and (multi_block.get("summary") or {}).get("ok_pairs") == 5,
                {"summary": multi_block.get("summary")},
            )

        # 5) 3B: the panel route's direction control (prototype gate). The baseline is
        # repeated first so that B is judged against a selection that is known to be
        # deterministic; geometry is compared on the same UV raster, never by area.
        if step in ("3B", "all"):

            async def precheck_of(state: dict) -> tuple[dict, list]:
                block = (await panel_receipt_of(client, state)).get("precheck") or {}
                return block, block.get("orders") or []

            def order_view(orders: list) -> list[dict]:
                return [
                    {k: o.get(k) for k in ("guide_number", "direction", "section_order")}
                    for o in orders
                ]

            def finding_view(findings: list) -> list[dict]:
                return [
                    {k: f.get(k) for k in ("kind", "blocking", "guide_number", "message")}
                    for f in findings
                ]

            async def compare_with(reference: dict, state: dict, name: str) -> dict:
                """Face of ``state`` against ``reference``: raster, sections, verdict."""
                raster = await face_raster(client, check, state, name)
                if not raster.get("grid"):
                    return {"comparable": False, "reason": "no face raster"}
                comparison = compare_rasters(reference, raster)
                if comparison.get("comparable"):
                    comparison["sections"] = compare_sections(reference, raster)
                    comparison["bbox_a"] = reference.get("bbox")
                    comparison["bbox_b"] = raster.get("bbox")
                    comparison["verdict"] = (
                        "kernel_aligns_reversed_guide"
                        if comparison["best"]["max_deviation_mm"] <= GEOMETRY_TOLERANCE_MM
                        and (
                            comparison["sections"]["max_deviation_mm"] is None
                            or comparison["sections"]["max_deviation_mm"] <= GEOMETRY_TOLERANCE_MM
                        )
                        else "reversed_guide_changes_the_surface"
                    )
                return comparison

            def verdict_checks(comparison: dict, prefix: str) -> None:
                check(
                    f"{prefix}_verdict_compared_on_the_raster",
                    comparison.get("comparable") is True,
                    comparison,
                )
                check(
                    f"{prefix}_verdict_recorded",
                    comparison.get("verdict")
                    in ("kernel_aligns_reversed_guide", "reversed_guide_changes_the_surface"),
                    {"verdict": comparison.get("verdict")},
                )
                # Whatever the kernel did, the receipt says so and the comparison is on
                # record; the acceptance only requires the verdict to be unambiguous
                # (no orientation "close but not equal").
                ambiguous = comparison.get("comparable") and not (
                    comparison["best"]["max_deviation_mm"] <= GEOMETRY_TOLERANCE_MM
                    or comparison["best"]["max_deviation_mm"] > 100 * GEOMETRY_TOLERANCE_MM
                )
                check(f"{prefix}_verdict_unambiguous", not ambiguous, {"ambiguous": ambiguous})

            # Group 1 (decisive): straight guides. A line is stored in its drawing
            # order, so clean_plan() and reversed_plan() are the same rectangle with
            # guide 2 stored forward and reverse. The kernel either aligns the opposed
            # guide (the faces coincide under one UV orientation and on the interior Z
            # planes) or the face changes under all eight.
            lines_clean = await submit_with_wait(client, clean_plan())
            remember(lines_clean)
            check(
                "lines_clean_succeeded",
                lines_clean.get("status") == "succeeded",
                {
                    "status": lines_clean.get("status"),
                    "message": str(lines_clean.get("message"))[:400],
                },
            )
            check("lines_clean_saved_verified", harness.saved_verified(lines_clean))
            clean_block, clean_orders = await precheck_of(lines_clean)
            check(
                "lines_clean_orders_forward",
                clean_block.get("blocking") is False
                and (clean_block.get("findings") or []) == []
                and [o.get("direction") for o in clean_orders] == ["forward", "forward"],
                {
                    "orders": order_view(clean_orders),
                    "findings": finding_view(clean_block.get("findings") or []),
                },
            )
            lines_clean_raster = (
                await face_raster(client, check, lines_clean, "lines_clean")
                if lines_clean.get("status") == "succeeded"
                else {}
            )

            lines_reversed = await submit_with_wait(client, reversed_plan())
            remember(lines_reversed)
            lines_block, lines_orders = await precheck_of(lines_reversed)
            lines_tickets = callback_result_of(lines_reversed.get("job_id"))
            check(
                "lines_reversed_precheck_reports_guide_2",
                lines_block.get("blocking") is False
                and [f.get("kind") for f in lines_block.get("findings") or []] == ["reversed"]
                and (lines_block.get("findings") or [{}])[0].get("blocking") is False
                and (lines_block.get("findings") or [{}])[0].get("guide_number") == 2
                and [i.get("number") for i in lines_block.get("suggested_reverse") or []] == [2]
                and [o.get("direction") for o in lines_orders] == ["forward", "reverse"]
                and [o.get("section_order") for o in lines_orders] == [[1, 2, 3], [3, 2, 1]],
                {
                    "findings": finding_view(lines_block.get("findings") or []),
                    "orders": order_view(lines_orders),
                },
            )
            check(
                "lines_reversed_job_ran_without_correction",
                lines_reversed.get("status") == "succeeded"
                and lines_tickets.get("selected") == 5
                and lines_tickets.get("codes") == [0] * 5,
                {
                    "status": lines_reversed.get("status"),
                    "message": str(lines_reversed.get("message"))[:400],
                    "selected": lines_tickets.get("selected"),
                    "codes": lines_tickets.get("codes"),
                },
            )
            lines_comparison: dict = {"comparable": False, "reason": "no clean face raster"}
            if lines_clean_raster.get("grid") and lines_reversed.get("status") == "succeeded":
                lines_comparison = await compare_with(
                    lines_clean_raster, lines_reversed, "lines_reversed"
                )
            verdict_checks(lines_comparison, "lines")

            # Group 2: splined guides. The baseline A is asymmetric (two splines bulging
            # to opposite sides) and is repeated before B is judged, so the selection is
            # known to be deterministic. A spline's stored direction is fixed by its
            # geometry (sketcher ignores the point order), so A already carries an
            # opposed guide 2 and B must report the same stored direction and reproduce A.
            baselines = []
            for attempt in range(BASELINE_REPEATS):
                base = await submit_with_wait(client, asym_plan())
                remember(base)
                check(
                    f"baseline_{attempt + 1}_succeeded",
                    base.get("status") == "succeeded",
                    {"status": base.get("status"), "message": str(base.get("message"))[:400]},
                )
                check(f"baseline_{attempt + 1}_saved_verified", harness.saved_verified(base))
                record = callback_result_of(base.get("job_id"))
                last_ticket = record.get("panel") or {}
                check(
                    f"baseline_{attempt + 1}_five_tickets_consumed",
                    record.get("selected") == 5
                    and record.get("codes") == [0] * 5
                    and last_ticket.get("slots") == 5
                    and last_ticket.get("slot") == 4
                    and last_ticket.get("direction") == 1
                    and last_ticket.get("command_finished") is True,
                    {
                        "selected": record.get("selected"),
                        "codes": record.get("codes"),
                        "last_ticket": last_ticket,
                    },
                )
                baseline_block, baseline_orders = await precheck_of(base)
                baseline_findings = baseline_block.get("findings") or []
                check(
                    f"baseline_{attempt + 1}_precheck_reports_guide_2",
                    baseline_block.get("blocking") is False
                    and [f.get("kind") for f in baseline_findings] == ["reversed"]
                    and baseline_findings[0].get("blocking") is False
                    and [o.get("direction") for o in baseline_orders] == ["forward", "reverse"],
                    {
                        "findings": finding_view(baseline_findings),
                        "orders": order_view(baseline_orders),
                    },
                )
                if base.get("status") == "succeeded":
                    baselines.append(
                        await face_raster(client, check, base, f"baseline_{attempt + 1}")
                    )

            if len(baselines) >= 2:
                repeats = [compare_rasters(baselines[0], other) for other in baselines[1:]]
                worst_repeat = max(
                    r["best"]["max_deviation_mm"] for r in repeats if r["comparable"]
                )
                check(
                    "baseline_repeats_same_geometry",
                    all(r["comparable"] for r in repeats) and worst_repeat <= GEOMETRY_TOLERANCE_MM,
                    {
                        "repeats": [r.get("best") or r for r in repeats],
                        "max_deviation_mm": worst_repeat,
                    },
                )

            # B: guide 2's points from the last section back to the first, nothing corrected.
            reversed_state = await submit_with_wait(client, asym_plan(reverse_right=True))
            remember(reversed_state)
            reversed_block, reversed_orders = await precheck_of(reversed_state)
            reversed_tickets = callback_result_of(reversed_state.get("job_id"))
            check(
                "reversed_point_order_keeps_the_stored_direction",
                reversed_state.get("status") == "succeeded"
                and reversed_block.get("blocking") is False
                and [f.get("kind") for f in reversed_block.get("findings") or []] == ["reversed"]
                and [o.get("direction") for o in reversed_orders] == ["forward", "reverse"]
                and reversed_tickets.get("selected") == 5
                and reversed_tickets.get("codes") == [0] * 5,
                {
                    "status": reversed_state.get("status"),
                    "message": str(reversed_state.get("message"))[:400],
                    "findings": finding_view(reversed_block.get("findings") or []),
                    "orders": order_view(reversed_orders),
                    "selected": reversed_tickets.get("selected"),
                    "codes": reversed_tickets.get("codes"),
                },
            )
            spline_comparison: dict = {
                "comparable": False,
                "reason": "no baseline or no B face raster",
            }
            if baselines and reversed_state.get("status") == "succeeded":
                spline_comparison = await compare_with(baselines[0], reversed_state, "reversed")
            check(
                "spline_a_vs_b_compared_on_the_raster",
                spline_comparison.get("comparable") is True,
                {k: v for k, v in spline_comparison.items() if k != "orientations"},
            )
            check(
                "spline_b_reproduces_a",
                spline_comparison.get("verdict") == "kernel_aligns_reversed_guide",
                {"verdict": spline_comparison.get("verdict")},
            )

    return {
        "mode": "live",
        "passed": all(item["ok"] for item in checks),
        "checks": checks,
        "jobs": jobs,
        "callback": callback,
        "step": step,
        "verdicts": {
            "lines": lines_comparison.get("verdict"),
            "spline_point_order_reversed": spline_comparison.get("verdict"),
        }
        if step in ("3B", "all")
        else {},
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--confirm-session-usable", action="store_true")
    parser.add_argument(
        "--step",
        default="3A",
        choices=("3A", "3B", "all"),
        help="3A keeps the mesh precheck groups (default); 3B adds the direction prototype",
    )
    parser.add_argument("--output", type=Path, default=None)
    args = parser.parse_args(argv)

    if args.live and not args.confirm_session_usable:
        parser.error("--live requires --confirm-session-usable")

    report = asyncio.run(case_live(args.step)) if args.live else case_offline()
    folder = "feat101_3b" if args.step == "3B" else "feat101_3a"
    output = args.output or (ROOT / "build" / folder / f"{datetime.now():%Y%m%dT%H%M%S}.json")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    failed = [item["check"] for item in report["checks"] if not item["ok"]]
    print(
        json.dumps(
            {
                "mode": report["mode"],
                "passed": report["passed"],
                "failed": failed,
                "report": str(output),
            },
            ensure_ascii=False,
        )
    )
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
