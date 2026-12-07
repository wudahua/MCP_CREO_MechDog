"""FEAT-102: surface_trim keep_near_point on the local Creo.

Offline: validates the operation schemas this driver submits and checks that the
native source wires the point into the side decision (no Creo, no claims about
geometry).

Live (``--live --confirm-session-usable``), step 1+2: one 40 x 20 mm fill is cut
by the datum plane x = 10, which leaves two regions of different size (200 mm2
on the -x side, 600 mm2 on the +x side). Only the reference point changes
between the two cuts, so a sign written backwards shows up as the wrong area:

  normal group   point (5, 10, 0)  -> 200 mm2     point (30, 10, 0) -> 600 mm2
  flipped group  plane flip=true, same points -> the same regions again
  on-cut group   point on x = 10 (+-0.0005 mm)   -> refused, revision unchanged

Step 3a (``--step 3a``): a revolved cylinder quilt (one surface, split by Creo
at its seam into several faces) cuts the XZ fill along one closed circle and
leaves either the disc (314.159 mm2) or the rest (1285.841 mm2); the retained
region is judged by area, by projection_kept and by the revolve-direction flip.
``--step probe`` measures the tool quilt's face count and anchors the explicit
keep_side one/two flags to the retained regions (read-only facts).

Step 3b (``--step 3b``): the intersect merge takes one keep point per quilt.
On this Creo the documented INTERSECT tree and the trim-then-JOIN replacement
are both blocked by the kernel (an accepted intersect owns trimmed surfaces in
no quilt that answer no area query; a second cut whose knife is the first
trimmed quilt is refused with -1). The mode therefore refuses with those
measured facts and its input areas plus both point projections, for each of
the four point combinations, and the model must stay untouched.

Usage:
  .venv\\Scripts\\python.exe tools\\live_tests\\test_feat102_trim_keep_point.py
  .venv\\Scripts\\python.exe tools\\live_tests\\test_feat102_trim_keep_point.py --live --confirm-session-usable
  .venv\\Scripts\\python.exe tools\\live_tests\\test_feat102_trim_keep_point.py --live --confirm-session-usable --step probe
  .venv\\Scripts\\python.exe tools\\live_tests\\test_feat102_trim_keep_point.py --live --confirm-session-usable --step 3a
  .venv\\Scripts\\python.exe tools\\live_tests\\test_feat102_trim_keep_point.py --live --confirm-session-usable --step 3b
"""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
TOOLS = Path(__file__).resolve().parent
for entry in (str(ROOT), str(TOOLS)):
    if entry not in sys.path:
        sys.path.insert(0, entry)

import test_surface_loft_multisection as harness  # noqa: E402

WIDTH_MM = 40.0
HEIGHT_MM = 20.0
CUT_X_MM = 10.0
AREA_SMALL_MM2 = CUT_X_MM * HEIGHT_MM  # 200
AREA_LARGE_MM2 = (WIDTH_MM - CUT_X_MM) * HEIGHT_MM  # 600
AREA_TOLERANCE_MM2 = 1.0
SIDE_TOLERANCE_MM = 1e-3
POINT_SMALL = [CUT_X_MM / 2.0, HEIGHT_MM / 2.0, 0.0]  # (5, 10, 0) -> x < 10
POINT_LARGE = [CUT_X_MM + (WIDTH_MM - CUT_X_MM) / 2.0, HEIGHT_MM / 2.0, 0.0]  # (30, 10, 0)
POINT_ON_CUT = [CUT_X_MM, HEIGHT_MM / 2.0, 0.0]
POINT_NEAR_CUT = [CUT_X_MM + SIDE_TOLERANCE_MM / 2.0, HEIGHT_MM / 2.0, 0.0]
PLANE_LABEL = "keep_cut_plane"
TARGET_LABEL = "keep_target"
CYLINDER_LABEL = "keep_cut_cylinder"
CYLINDER_RADIUS_MM = 10.0
CYL_FILL_HALF_MM = 20.0  # the XZ fill is [0, 40] x [-20, 20] -> 1600 mm2
CYL_FILL_AREA_MM2 = WIDTH_MM * 2.0 * CYL_FILL_HALF_MM
#: Step 3a: the fill lies on XZ; the cylinder tool is a revolved surface whose
#: axis is the line x = 20, z = 0 along y (radius 10 mm, y in [-10, 10]), so
#: the tool meets the fill in ONE closed curve (the circle x^2 + z^2 = 100
#: around (20, 0)) and cuts it into two regions of different size: inside the
#: circle pi r^2 and outside the circle. Creo splits a 360 deg revolved face
#: at its seam, so the tool quilt has several faces while being one surface;
#: the side is decided at the face closest to the projection.
CYL_INSIDE_AREA_MM2 = math.pi * CYLINDER_RADIUS_MM**2  # 314.159
CYL_OUTSIDE_AREA_MM2 = CYL_FILL_AREA_MM2 - CYL_INSIDE_AREA_MM2  # 1285.841
CYL_AREA_TOLERANCE_MM2 = 1.0
#: Both points sit at the 90 deg meridian (z axis), away from the seam at 0 deg,
#: so the closest point on the tool is unique and on one face.
CYL_POINT_INSIDE = [WIDTH_MM / 2.0, 0.0, CYLINDER_RADIUS_MM / 2.0]  # (20, 0, 5)
CYL_POINT_OUTSIDE = [WIDTH_MM / 2.0, 0.0, CYLINDER_RADIUS_MM * 1.75]  # (20, 0, 17.5)


def base_plan(plane_flip: bool = False) -> list[dict]:
    """40x20 fill on the default sketch plane plus the datum plane x = 10."""
    return [
        {
            "op": "sketch",
            "label": "keep_profile",
            "entities": [
                {"type": "rectangle", "name": "rect", "min": [0, 0], "max": [WIDTH_MM, HEIGHT_MM]}
            ],
        },
        {"op": "surface_fill", "label": TARGET_LABEL, "sketch": "keep_profile"},
        {
            "op": "datum_plane",
            "label": PLANE_LABEL,
            "reference": {"kind": "datum_plane", "axis": "x", "offset": 0},
            "offset": CUT_X_MM,
            "flip": plane_flip,
        },
    ]


def trim_op(point: list[float], label: str = "keep_trim", tool: dict | None = None) -> dict:
    return {
        "op": "surface_trim",
        "label": label,
        "target": {"kind": "quilt_feature", "label": TARGET_LABEL},
        "tool": tool or {"kind": "datum_plane", "label": PLANE_LABEL},
        "keep_near_point": point,
    }


def plane_plan(point: list[float], plane_flip: bool = False) -> list[dict]:
    return [*base_plan(plane_flip), trim_op(point)]


def cylinder_base(direction: str = "positive", flip: str | None = None) -> list[dict]:
    """Step 3a sample: the XZ fill plus the revolved cylinder tool (no trim).

    The meridian sketch lies on XY: the centerline is x = 20 along y, the
    meridian line is x = 30 (radius 10) from y = -10 to y = 10. Revolving it
    360 deg about the centerline gives the cylinder whose axis is x = 20, z = 0
    along y. ``direction`` is the revolve direction. ``flip`` names the
    tool-normal flip used by the flipped group: "meridian" reverses the
    meridian line, "axis" reverses the centerline (the probe records which of
    these actually reverses the quilt normal on this Creo).
    """
    meridian = [
        [WIDTH_MM / 2.0 + CYLINDER_RADIUS_MM, -CYLINDER_RADIUS_MM],
        [WIDTH_MM / 2.0 + CYLINDER_RADIUS_MM, CYLINDER_RADIUS_MM],
    ]
    axis = [
        [WIDTH_MM / 2.0, -CYLINDER_RADIUS_MM],
        [WIDTH_MM / 2.0, CYLINDER_RADIUS_MM],
    ]
    if flip == "meridian":
        meridian.reverse()
    elif flip == "axis":
        axis.reverse()
    return [
        {
            "op": "sketch",
            "label": "keep_cyl_profile",
            "plane": "XZ",
            "entities": [
                {
                    "type": "rectangle",
                    "name": "rect",
                    "min": [0.0, -CYL_FILL_HALF_MM],
                    "max": [WIDTH_MM, CYL_FILL_HALF_MM],
                }
            ],
        },
        {"op": "surface_fill", "label": TARGET_LABEL, "sketch": "keep_cyl_profile"},
        {
            "op": "sketch",
            "label": "keep_cyl_meridian",
            "plane": "XY",
            "entities": [
                {"type": "centerline", "name": "revolve_axis", "start": axis[0], "end": axis[1]},
                {"type": "line", "name": "meridian", "start": meridian[0], "end": meridian[1]},
            ],
        },
        {
            "op": "revolve",
            "label": CYLINDER_LABEL,
            "sketch": "keep_cyl_meridian",
            "angle": 360,
            "mode": "surface",
            "direction": direction,
        },
    ]


def cylinder_trim(point: list[float] | None, keep_side: str | None = None) -> dict:
    operation = {
        "op": "surface_trim",
        "label": "keep_trim",
        "target": {"kind": "quilt_feature", "label": TARGET_LABEL},
        "tool": {"kind": "quilt_feature", "label": CYLINDER_LABEL},
    }
    if point is not None:
        operation["keep_near_point"] = point
    else:
        operation["keep_side"] = keep_side or "one"
    return operation


def cylinder_plan(
    point: list[float],
    direction: str = "positive",
    keep_side: str | None = None,
    flip: str | None = None,
) -> list[dict]:
    """Step 3a: the cylinder quilt cuts the XZ fill along one closed circle.

    The fill is 40 x 40 on XZ; the tool is the revolved cylinder of
    ``cylinder_base``. Their only intersection is the circle of radius 10
    around (20, 0), so the trim leaves either the disc (pi r^2 = 314.159 mm2)
    or the rest of the fill (1285.841 mm2). A point inside the circle names
    the disc; a point outside names the rest. ``keep_side`` (probe only)
    trims with the explicit one/two flag to anchor the flag-to-region mapping;
    ``flip``/``direction`` build the tool with the other normal.
    """
    return [
        *cylinder_base(direction, flip),
        cylinder_trim(point, keep_side),
    ]


def case_offline() -> dict:
    from creo_mechdog.job_projection import SURFACE_TRIM_KEYS
    from creo_mechdog.schema import validate_operations

    checks: list[dict[str, Any]] = []

    def check(name: str, ok: bool, detail: dict | None = None) -> None:
        checks.append({"check": name, "ok": bool(ok), **({"detail": detail} if detail else {})})

    validate_operations(plane_plan(POINT_SMALL))
    validate_operations(plane_plan(POINT_LARGE, plane_flip=True))
    validate_operations(cylinder_plan(CYL_POINT_INSIDE))
    check("offline_plans_validate", True)
    both = dict(trim_op(POINT_SMALL), keep_side="one")
    try:
        validate_operations([*base_plan(), both])
        refused = False
    except ValueError:
        refused = True
    check("offline_both_side_and_point_refused", refused)
    for key in ("keep_near_point", "retained_area_mm2", "retained_area_status"):
        check(f"offline_projection_keeps_{key}", key in SURFACE_TRIM_KEYS)
    source = (ROOT / "native" / "surface_trim.cpp").read_text(encoding="utf-8")
    check("offline_native_decides_side_from_point", "mechdog::keep_side_for" in source)
    check("offline_native_refuses_on_cut_point", "无法判断保留侧" in source)
    check("offline_native_verifies_projection_kept", "kept the opposite side" in source)
    # Step 3b: the intersect merge plan validates, the join refuses points,
    # and the native source anchors the side and verifies the merged quilt.
    validate_operations([merge_intersect_op(MERGE_POINT_TARGET_POS, MERGE_POINT_TOOL_POS)])
    check("offline_merge_intersect_plan_validates", True)
    try:
        validate_operations([merge_intersect_op(MERGE_POINT_TARGET_POS, None)])
        intersect_refused = False
    except ValueError:
        intersect_refused = True
    check("offline_merge_intersect_needs_both_points", intersect_refused)
    try:
        validate_operations(
            [merge_intersect_op(MERGE_POINT_TARGET_POS, MERGE_POINT_TOOL_POS, mode="join")]
        )
        join_refused = False
    except ValueError:
        join_refused = True
    check("offline_merge_join_refuses_points", join_refused)
    merge_source = (ROOT / "native" / "quilt_merge.cpp").read_text(encoding="utf-8")
    check("offline_merge_native_intersect_mode", "PRO_SRF_MRG_INTSCT" not in merge_source)
    check(
        "offline_merge_native_states_the_blocked_reason",
        "kernel_intersect_result_unverifiable" in merge_source,
    )
    passed = all(item["ok"] for item in checks)
    return {"mode": "offline", "passed": passed, "checks": checks}


async def submit_with_wait(
    client, plan: list[dict], budget_seconds: int = 180, model_id=None, revision=None
) -> dict:
    """Submit, retrying only while the channel answers busy (FEAT-101 pattern)."""
    deadline = time.monotonic() + budget_seconds
    while True:
        state = await harness.submit(client, plan, model_id=model_id, revision=revision)
        if state.get("status") != "refused" or "busy" not in str(state.get("message")):
            return state
        if time.monotonic() >= deadline:
            return state
        await asyncio.sleep(2)


async def model_record(client, model_id) -> dict:
    """The registry's own record of a model (revision, part hash, status).

    Read from creo_list_models so "the model did not move" is the registry's
    statement, not the refused job's self-report.
    """
    cursor = None
    for _ in range(6):
        arguments: dict = {"limit": 50}
        if cursor:
            arguments["cursor"] = cursor
        listed = await harness.call_tool(client, "creo_list_models", arguments)
        for record in listed.get("models") or []:
            if record.get("model_id") == model_id:
                return record
        cursor = listed.get("next_cursor")
        if not cursor:
            break
    return {}


def area_of(state: dict) -> float | None:
    value = harness.operation_of(state, "surface_trim").get("retained_area_mm2")
    return float(value) if isinstance(value, (int, float)) else None


def block_of(state: dict) -> dict:
    return harness.operation_of(state, "surface_trim").get("keep_near_point") or {}


MERGE_TARGET_LABEL = "merge_target"
MERGE_TOOL_LABEL = "merge_tool"
MERGE_HALF_MM = 10.0
#: Step 3b: two perpendicular 40 x 20 fills (800 mm2 each) cross along the line
#: x in [0, 40], y = 0, z = 0. The four point combinations are the ones the
#: acceptance asks for; on this build they all end in the documented refusal.
MERGE_POINT_TARGET_POS = [WIDTH_MM / 2.0, MERGE_HALF_MM / 2.0, 0.0]  # (20, 5, 0) -> y > 0
MERGE_POINT_TARGET_NEG = [WIDTH_MM / 2.0, -MERGE_HALF_MM / 2.0, 0.0]  # (20, -5, 0) -> y < 0
MERGE_POINT_TOOL_POS = [WIDTH_MM / 2.0, 0.0, MERGE_HALF_MM / 2.0]  # (20, 0, 5) -> z > 0
MERGE_POINT_TOOL_NEG = [WIDTH_MM / 2.0, 0.0, -MERGE_HALF_MM / 2.0]  # (20, 0, -5) -> z < 0


def merge_base() -> list[dict]:
    """Step 3b sample: XY fill (target) and XZ fill (tool) crossing along a line."""
    rectangle = {
        "type": "rectangle",
        "name": "rect",
        "min": [0.0, -MERGE_HALF_MM],
        "max": [WIDTH_MM, MERGE_HALF_MM],
    }
    return [
        {
            "op": "sketch",
            "label": "merge_target_profile",
            "plane": "XY",
            "entities": [dict(rectangle)],
        },
        {"op": "surface_fill", "label": MERGE_TARGET_LABEL, "sketch": "merge_target_profile"},
        {
            "op": "sketch",
            "label": "merge_tool_profile",
            "plane": "XZ",
            "entities": [dict(rectangle)],
        },
        {"op": "surface_fill", "label": MERGE_TOOL_LABEL, "sketch": "merge_tool_profile"},
    ]


def merge_intersect_op(
    target_point: list[float] | None, tool_point: list[float] | None, mode: str = "intersect"
) -> dict:
    operation = {
        "op": "quilt_merge",
        "label": "keep_merge",
        "target": {"kind": "quilt_feature", "label": MERGE_TARGET_LABEL},
        "tool": {"kind": "quilt_feature", "label": MERGE_TOOL_LABEL},
        "mode": mode,
    }
    if target_point is not None:
        operation["target_keep_near_point"] = target_point
    if tool_point is not None:
        operation["tool_keep_near_point"] = tool_point
    return operation


def merge_result(state: dict) -> dict:
    return harness.operation_of(state, "quilt_merge")


async def failed_operation(client, state: dict, op: str) -> dict:
    """The staged receipt of a failed operation: only detail='full' carries it."""
    job_id = state.get("job_id")
    if not job_id:
        return {}
    full = await harness.call_tool(client, "creo_get_job", {"job_id": job_id, "detail": "full"})
    operations = (full.get("result") or {}).get("operations") or full.get("operations") or []
    for operation in operations:
        if operation.get("op") == op:
            return operation
    return {}


def within(value: float | None, expected: float, tolerance: float = AREA_TOLERANCE_MM2) -> bool:
    return value is not None and abs(value - expected) <= tolerance


async def case_live(step: str) -> dict:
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
            return {"mode": "live", "step": step, "passed": False, "checks": checks, "jobs": jobs}

        capabilities = await harness.call_tool(client, "creo_capabilities", {})
        check(
            "surface_trim_published",
            "surface_trim" in (capabilities.get("operations") or []),
            {"operations_sample": sorted(capabilities.get("operations") or [])[:5]},
        )
        server_info = await harness.call_tool(client, "creo_server_info", {})
        runtime = await harness.call_tool(
            client, "creo_capabilities", {"detail": "full", "section": "runtime"}
        )
        # The runtime section is paged as {key, value} entries.
        runtime_info = {
            str(entry.get("key")): entry.get("value")
            for entry in (runtime.get("entries") or [])
            if isinstance(entry, dict)
        }
        check(
            "native_source_current",
            str(runtime_info.get("code_root") or "").lower() == str(ROOT).lower()
            and runtime_info.get("source_changed_since_startup") in (False, "false", "False", None),
            {
                "code_root": runtime_info.get("code_root"),
                "source_changed_since_startup": runtime_info.get("source_changed_since_startup"),
            },
        )

        if step in ("1", "all"):
            # Normal group: the same board, the same knife, only the point moves.
            small = await submit_with_wait(client, plane_plan(POINT_SMALL))
            remember(small)
            check(
                "small_job_succeeded",
                small.get("status") == "succeeded",
                {"status": small.get("status"), "message": str(small.get("message"))[:400]},
            )
            block = block_of(small)
            check(
                "small_keeps_the_x_lt_10_side",
                within(area_of(small), AREA_SMALL_MM2) and block.get("projection_kept") is True,
                {"retained_area_mm2": area_of(small), "block": block},
            )
            check("small_saved_reloaded_and_verified", harness.saved_verified(small))

            large = await submit_with_wait(client, plane_plan(POINT_LARGE))
            remember(large)
            check(
                "large_job_succeeded",
                large.get("status") == "succeeded",
                {"status": large.get("status"), "message": str(large.get("message"))[:400]},
            )
            block_large = block_of(large)
            check(
                "large_keeps_the_x_gt_10_side",
                within(area_of(large), AREA_LARGE_MM2)
                and block_large.get("projection_kept") is True,
                {"retained_area_mm2": area_of(large), "block": block_large},
            )
            check("large_saved_reloaded_and_verified", harness.saved_verified(large))

            # Flipped group: the plane normal reverses, the point does not move,
            # so the region must not move either.
            flipped = await submit_with_wait(client, plane_plan(POINT_SMALL, plane_flip=True))
            remember(flipped)
            check(
                "flipped_job_succeeded",
                flipped.get("status") == "succeeded",
                {"status": flipped.get("status"), "message": str(flipped.get("message"))[:400]},
            )
            block_flipped = block_of(flipped)
            check(
                "flipped_keeps_the_same_region",
                within(area_of(flipped), AREA_SMALL_MM2)
                and block_flipped.get("projection_kept") is True,
                {"retained_area_mm2": area_of(flipped), "block": block_flipped},
            )
            check(
                "flipped_decision_is_the_other_flag",
                block_flipped.get("decided_keep_side") in ("one", "two")
                and block_flipped.get("decided_keep_side") != block.get("decided_keep_side"),
                {
                    "normal": block.get("decided_keep_side"),
                    "flipped": block_flipped.get("decided_keep_side"),
                },
            )
            check("flipped_saved_reloaded_and_verified", harness.saved_verified(flipped))

            # On-cut group: a projection on the cut line names no side. The
            # sample is built once; each refused trim is submitted against that
            # model's id and revision, and the model's revision and part hash
            # must not move (creo_list_models, not a job's self-report).
            built = await submit_with_wait(client, base_plan())
            remember(built)
            check(
                "on_cut_sample_built",
                built.get("status") == "succeeded",
                {"status": built.get("status"), "message": str(built.get("message"))[:400]},
            )
            for name, point in (("on_cut", POINT_ON_CUT), ("near_cut", POINT_NEAR_CUT)):
                before = await model_record(client, built.get("model_id"))
                refused = await submit_with_wait(
                    client,
                    [trim_op(point)],
                    model_id=built.get("model_id"),
                    revision=built.get("revision"),
                )
                remember(refused)
                message = str(refused.get("message"))
                check(
                    f"{name}_refused",
                    refused.get("status") == "failed" and "无法判断保留侧" in message,
                    {"status": refused.get("status"), "message": message[:500]},
                )
                after = await model_record(client, built.get("model_id"))
                check(
                    f"{name}_model_untouched",
                    before.get("revision") == built.get("revision")
                    and after.get("revision") == before.get("revision")
                    and after.get("part_sha256") == before.get("part_sha256")
                    and bool(after.get("part_sha256")),
                    {
                        "model_id": built.get("model_id"),
                        "built_revision": built.get("revision"),
                        "before": {k: before.get(k) for k in ("revision", "part_sha256", "status")},
                        "after": {k: after.get(k) for k in ("revision", "part_sha256", "status")},
                    },
                )

        if step == "probe":
            # Read-only anchoring before step 3a: how many faces does the
            # revolved cylinder quilt have, and which region does each explicit
            # keep_side flag retain? Nothing here is an acceptance check on the
            # keep_near_point path; the facts go into the evidence file.
            built = await submit_with_wait(client, cylinder_base())
            remember(built)
            check(
                "probe_sample_built",
                built.get("status") == "succeeded",
                {"status": built.get("status"), "message": str(built.get("message"))[:400]},
            )
            measured = await submit_with_wait(
                client,
                [
                    {
                        "op": "surface_group_measure",
                        "references": [{"kind": "quilt_feature", "label": CYLINDER_LABEL}],
                    }
                ],
                model_id=built.get("model_id"),
                revision=built.get("revision"),
            )
            remember(measured)
            group = harness.operation_of(measured, "surface_group_measure").get("group") or {}
            check(
                "probe_cylinder_face_count_read",
                measured.get("status") == "succeeded" and isinstance(group.get("face_count"), int),
                {"status": measured.get("status"), "group": group},
            )
            for side in ("one", "two"):
                trimmed = await submit_with_wait(client, cylinder_plan(None, keep_side=side))
                remember(trimmed)
                operation = harness.operation_of(trimmed, "surface_trim")
                check(
                    f"probe_explicit_{side}_trim_succeeded",
                    trimmed.get("status") == "succeeded",
                    {
                        "status": trimmed.get("status"),
                        "message": str(trimmed.get("message"))[:400],
                        "area_after_mm2": operation.get("area_after_mm2"),
                        "kept_bbox_mm": (operation.get("kept_side_basis") or {}).get(
                            "kept_bbox_mm"
                        ),
                        "kept_quilt_source": operation.get("kept_quilt_source"),
                    },
                )
            # Which sketch reversal reverses the tool normal on this Creo? The
            # inside point has signed offset -5 on the base tool; a reversed
            # normal answers +5 (and the decided flag flips) while the disc
            # must stay at 314.159 mm2.
            for flip in ("meridian", "axis"):
                flipped = await submit_with_wait(client, cylinder_plan(CYL_POINT_INSIDE, flip=flip))
                remember(flipped)
                block = block_of(flipped)
                check(
                    f"probe_flip_{flip}_trim_succeeded",
                    flipped.get("status") == "succeeded",
                    {
                        "status": flipped.get("status"),
                        "message": str(flipped.get("message"))[:400],
                        "retained_area_mm2": area_of(flipped),
                        "decided_keep_side": block.get("decided_keep_side"),
                        "point_signed_offset_mm": block.get("point_signed_offset_mm"),
                        "projection_kept": block.get("projection_kept"),
                    },
                )

        if step in ("3a", "all"):
            inside = await submit_with_wait(client, cylinder_plan(CYL_POINT_INSIDE))
            remember(inside)
            check(
                "cylinder_inside_job_succeeded",
                inside.get("status") == "succeeded",
                {"status": inside.get("status"), "message": str(inside.get("message"))[:400]},
            )
            block = block_of(inside)
            check(
                "cylinder_inside_keeps_the_disc",
                within(area_of(inside), CYL_INSIDE_AREA_MM2, CYL_AREA_TOLERANCE_MM2)
                and block.get("projection_kept") is True
                and block.get("side_basis") == "tool_quilt_face_normal",
                {"retained_area_mm2": area_of(inside), "block": block},
            )
            check("cylinder_inside_saved_reloaded_and_verified", harness.saved_verified(inside))

            outside = await submit_with_wait(client, cylinder_plan(CYL_POINT_OUTSIDE))
            remember(outside)
            check(
                "cylinder_outside_job_succeeded",
                outside.get("status") == "succeeded",
                {"status": outside.get("status"), "message": str(outside.get("message"))[:400]},
            )
            block = block_of(outside)
            check(
                "cylinder_outside_keeps_the_rest_of_the_fill",
                within(area_of(outside), CYL_OUTSIDE_AREA_MM2, CYL_AREA_TOLERANCE_MM2)
                and block.get("projection_kept") is True,
                {"retained_area_mm2": area_of(outside), "block": block},
            )
            check(
                "cylinder_outside_keeps_the_other_flag",
                block.get("decided_keep_side") in ("one", "two")
                and block.get("decided_keep_side") != block_of(inside).get("decided_keep_side"),
                {
                    "inside": block_of(inside).get("decided_keep_side"),
                    "outside": block.get("decided_keep_side"),
                },
            )
            check("cylinder_outside_saved_reloaded_and_verified", harness.saved_verified(outside))

            # Flipped group: reversing the meridian line reverses the tool
            # normal (probe 2026-11-30: signed offset -5 -> +5, decided two ->
            # one); the point does not move, so the disc must not move either.
            flipped = await submit_with_wait(
                client, cylinder_plan(CYL_POINT_INSIDE, flip="meridian")
            )
            remember(flipped)
            check(
                "cylinder_flipped_job_succeeded",
                flipped.get("status") == "succeeded",
                {"status": flipped.get("status"), "message": str(flipped.get("message"))[:400]},
            )
            block = block_of(flipped)
            inside_block = block_of(inside)
            check(
                "cylinder_flipped_reverses_the_tool_normal",
                block.get("side_basis") == "tool_quilt_face_normal"
                and block.get("point_signed_offset_mm") is not None
                and inside_block.get("point_signed_offset_mm") is not None
                and block["point_signed_offset_mm"] * inside_block["point_signed_offset_mm"] < 0
                and block.get("decided_keep_side") in ("one", "two")
                and block.get("decided_keep_side") != inside_block.get("decided_keep_side"),
                {
                    "base_signed": inside_block.get("point_signed_offset_mm"),
                    "flipped_signed": block.get("point_signed_offset_mm"),
                    "base_decided": inside_block.get("decided_keep_side"),
                    "flipped_decided": block.get("decided_keep_side"),
                },
            )
            check(
                "cylinder_flipped_keeps_the_same_disc",
                within(area_of(flipped), CYL_INSIDE_AREA_MM2, CYL_AREA_TOLERANCE_MM2)
                and block.get("projection_kept") is True,
                {"retained_area_mm2": area_of(flipped), "block": block},
            )
            check("cylinder_flipped_saved_reloaded_and_verified", harness.saved_verified(flipped))

            # A projection on the cut circle names no side; refuse before a
            # feature is built and leave the model untouched. The sample (fill +
            # cylinder) is built once; the refused trim is submitted against
            # that model's id and revision.
            built = await submit_with_wait(client, cylinder_base())
            remember(built)
            check(
                "cylinder_on_cut_sample_built",
                built.get("status") == "succeeded",
                {"status": built.get("status"), "message": str(built.get("message"))[:400]},
            )
            before = await model_record(client, built.get("model_id"))
            on_cut = await submit_with_wait(
                client,
                [cylinder_trim([WIDTH_MM / 2.0, 0.0, CYLINDER_RADIUS_MM])],
                model_id=built.get("model_id"),
                revision=built.get("revision"),
            )
            remember(on_cut)
            after = await model_record(client, built.get("model_id"))
            check(
                "cylinder_on_cut_refused_model_untouched",
                on_cut.get("status") == "failed"
                and "无法判断保留侧" in str(on_cut.get("message"))
                and before.get("revision") == built.get("revision")
                and after.get("revision") == before.get("revision")
                and after.get("part_sha256") == before.get("part_sha256")
                and bool(after.get("part_sha256")),
                {
                    "status": on_cut.get("status"),
                    "message": str(on_cut.get("message"))[:500],
                    "model_id": built.get("model_id"),
                    "built_revision": built.get("revision"),
                    "before": {k: before.get(k) for k in ("revision", "part_sha256", "status")},
                    "after": {k: after.get(k) for k in ("revision", "part_sha256", "status")},
                },
            )

        if step in ("3b", "all"):
            # Step 3b contract on this build: the intersect mode is present in
            # the schema and refuses with the measured reason instead of
            # returning an unverified region. Both limits were observed live on
            # 2026-11-30: the documented INTERSECT tree builds trimmed surfaces
            # in no quilt that answer no area query, and a second trim whose
            # knife is the first trimmed quilt is refused with kernel code -1.
            # No feature is created, so for each of the four point combinations
            # the model must be untouched.
            combinations = (
                ("pp", MERGE_POINT_TARGET_POS, MERGE_POINT_TOOL_POS),
                ("pn", MERGE_POINT_TARGET_POS, MERGE_POINT_TOOL_NEG),
                ("np", MERGE_POINT_TARGET_NEG, MERGE_POINT_TOOL_POS),
                ("nn", MERGE_POINT_TARGET_NEG, MERGE_POINT_TOOL_NEG),
            )
            for name, target_point, tool_point in combinations:
                sample = await submit_with_wait(client, merge_base())
                remember(sample)
                check(
                    f"merge_{name}_sample_built",
                    sample.get("status") == "succeeded",
                    {"status": sample.get("status"), "message": str(sample.get("message"))[:300]},
                )
                before = await model_record(client, sample.get("model_id"))
                refused = await submit_with_wait(
                    client,
                    [merge_intersect_op(target_point, tool_point)],
                    model_id=sample.get("model_id"),
                    revision=sample.get("revision"),
                )
                remember(refused)
                operation = merge_result(refused)
                if not operation.get("intersect_blocked"):
                    operation = await failed_operation(client, refused, "quilt_merge") or operation
                members = operation.get("members") or []
                after = await model_record(client, sample.get("model_id"))
                check(
                    f"merge_{name}_refused_with_the_measured_reason",
                    refused.get("status") == "failed"
                    and "mode='intersect' is not available" in str(refused.get("message"))
                    and operation.get("intersect_blocked") is True
                    and operation.get("intersect_block_reason")
                    == "kernel_intersect_result_unverifiable"
                    and len(members) == 2
                    and all(member.get("projection_on_face") is True for member in members),
                    {
                        "status": refused.get("status"),
                        "message": str(refused.get("message"))[:500],
                        "operation": operation,
                    },
                )
                check(
                    f"merge_{name}_model_untouched",
                    before.get("revision") == sample.get("revision")
                    and after.get("revision") == before.get("revision")
                    and after.get("part_sha256") == before.get("part_sha256")
                    and bool(after.get("part_sha256")),
                    {
                        "model_id": sample.get("model_id"),
                        "built_revision": sample.get("revision"),
                        "before": {k: before.get(k) for k in ("revision", "part_sha256")},
                        "after": {k: after.get(k) for k in ("revision", "part_sha256")},
                    },
                )

        passed = all(item["ok"] for item in checks)
        return {
            "mode": "live",
            "step": step,
            "passed": passed,
            "checks": checks,
            "jobs": jobs,
            "environment": {
                "server_version": server_info.get("version"),
                "creo_root": server_info.get("creo_root"),
                "creo_version": runtime_info.get("creo_version"),
                "code_root": runtime_info.get("code_root"),
                "server_entry": runtime_info.get("server_entry"),
                "python_executable": runtime_info.get("python_executable"),
            },
        }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--confirm-session-usable", action="store_true")
    parser.add_argument("--step", default="1", choices=["1", "probe", "3a", "3b", "all"])
    args = parser.parse_args(argv)
    if args.live and not args.confirm_session_usable:
        parser.error("--live requires --confirm-session-usable")
    result = asyncio.run(case_live(args.step)) if args.live else case_offline()
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")
    out = ROOT / "build" / "evidence" / f"feat102_{args.step}_{stamp}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    print(
        json.dumps(
            {"mode": result["mode"], "passed": result["passed"], "report": str(out)},
            ensure_ascii=False,
        )
    )
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
