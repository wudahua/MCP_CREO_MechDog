"""FEAT-271 Task 4.2: Reproducible 20+ step semantic long-chain driver.

Constructs a 24-step ``loft -> trim -> merge -> fill -> round`` modeling plan
with ZERO hardcoded integer ``edge_id`` or ``quilt_id`` values, exercising all
four specialized semantic edge-chain selectors:
- ``open_loop_nearest``
- ``shared_interface_edges``
- ``facing_direction_edges``
- ``bbox_slice_edges``

Default mode (no arguments) runs completely offline:
1. Audits the 24-step plan with ``assert_plan_has_no_hardcoded_geometry_ids``.
2. Validates the entire plan through ``schema.validate_operations``.
3. Evolves a synthetic multi-quilt model snapshot step-by-step across all 24
   steps (incrementing ``revision`` and shifting internal integer geometry IDs
   on every rebuild) and resolves every semantic edge selector, recording full
   audit receipts.
4. Injects Fail-Closed probes (stale revision & tie ambiguity) to confirm
   structured rejection without silent fallback.

``--live --confirm-session-usable`` reserves the live Creo execution entry point
for hardware verification once native semantic-edge-selector dispatch is active.

Usage (PowerShell, repo root):
  .venv\\Scripts\\python.exe tools\\live_tests\\test_feat271_task42_long_chain_live.py
  .venv\\Scripts\\python.exe tools\\live_tests\\test_feat271_task42_long_chain_live.py --report build\\t42-offline.json
  .venv\\Scripts\\python.exe tools\\live_tests\\test_feat271_task42_long_chain_live.py --live --confirm-session-usable
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import tempfile
import uuid
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
for _entry in (str(REPO_ROOT / "src"), str(REPO_ROOT)):
    if _entry not in sys.path:
        sys.path.insert(0, _entry)

from creo_mechdog import schema  # noqa: E402
from creo_mechdog.geometry_selectors import (  # noqa: E402
    BBOX_SLICE_EDGES_KIND,
    FACING_DIRECTION_EDGES_KIND,
    OPEN_LOOP_NEAREST_KIND,
    SEMANTIC_EDGE_SELECTOR_KINDS,
    SHARED_INTERFACE_EDGES_KIND,
    assert_plan_has_no_hardcoded_geometry_ids,
    resolve_plan_semantic_edge_selectors,
    resolve_semantic_edge_selector,
)


def _open_arc_sketch(label: str, z_mm: float, y_mid: float) -> dict[str, Any]:
    return {
        "op": "sketch",
        "label": label,
        "plane": "XY",
        "offset": z_mm,
        "entities": [
            {
                "type": "arc",
                "name": "a1",
                "three_points": [[0.0, 0.0], [50.0, y_mid], [100.0, 0.0]],
            }
        ],
    }


def _closed_rect_sketch(label: str, z_mm: float, x0: float, x1: float) -> dict[str, Any]:
    return {
        "op": "sketch",
        "label": label,
        "plane": "XY",
        "offset": z_mm,
        "entities": [
            {"type": "line", "name": "l1", "start": [x0, 0.0], "end": [x1, 0.0]},
            {"type": "line", "name": "l2", "start": [x1, 0.0], "end": [x1, 40.0]},
            {"type": "line", "name": "l3", "start": [x1, 40.0], "end": [x0, 40.0]},
            {"type": "line", "name": "l4", "start": [x0, 40.0], "end": [x0, 0.0]},
        ],
    }


def build_long_chain_plan() -> list[dict[str, Any]]:
    """Build a 24-step loft -> trim -> merge -> fill -> round plan with zero integer IDs."""
    return [
        # Steps 1-4: Base profile sketches for upper & lower shells
        _open_arc_sketch("sk_upper_root", 20.0, 22.0),
        _open_arc_sketch("sk_upper_crown", 40.0, 14.0),
        _open_arc_sketch("sk_lower_root", 20.0, -22.0),
        _open_arc_sketch("sk_lower_belly", 0.0, -12.0),
        # Steps 5-6: Primary surface lofts
        {
            "op": "surface_loft",
            "label": "loft_upper",
            "sections": ["sk_upper_root", "sk_upper_crown"],
            "interpolation": "straight",
        },
        {
            "op": "surface_loft",
            "label": "loft_lower",
            "sections": ["sk_lower_root", "sk_lower_belly"],
            "interpolation": "straight",
        },
        # Steps 7-8: Trim planes (pure semantic datum planes)
        {
            "op": "datum_plane",
            "label": "trim_plane_front",
            "reference": {"kind": "datum_plane", "axis": "x"},
            "offset": 90.0,
        },
        {
            "op": "datum_plane",
            "label": "trim_plane_rear",
            "reference": {"kind": "datum_plane", "axis": "x"},
            "offset": 10.0,
        },
        # Steps 9-10: Trim upper & lower shells using semantic quilt_feature + keep_near_point
        {
            "op": "surface_trim",
            "label": "trim_upper",
            "target": {"kind": "quilt_feature", "label": "loft_upper"},
            "tool": {"kind": "datum_plane", "label": "trim_plane_front"},
            "keep_near_point": [50.0, 15.0, 30.0],
        },
        {
            "op": "surface_trim",
            "label": "trim_lower",
            "target": {"kind": "quilt_feature", "label": "loft_lower"},
            "tool": {"kind": "datum_plane", "label": "trim_plane_rear"},
            "keep_near_point": [50.0, -15.0, 10.0],
        },
        # Step 11: Merge trimmed upper and lower shells
        {
            "op": "quilt_merge",
            "label": "merge_shell_main",
            "target": {"kind": "quilt_feature", "label": "trim_upper"},
            "tool": {"kind": "quilt_feature", "label": "trim_lower"},
            "mode": "join",
        },
        # Steps 12-13: Cap fill sketches + planar surface fills
        _closed_rect_sketch("sk_cap_top", 40.0, 10.0, 90.0),
        {
            "op": "surface_fill",
            "label": "fill_top_cap",
            "sketch": "sk_cap_top",
        },
        # Step 14: Merge top cap into main shell
        {
            "op": "quilt_merge",
            "label": "merge_with_top_cap",
            "target": {"kind": "quilt_feature", "label": "merge_shell_main"},
            "tool": {"kind": "quilt_feature", "label": "fill_top_cap"},
            "mode": "join",
        },
        # Step 15: Secondary loft driven by open_loop_nearest & bbox_slice_edges (ZERO integer IDs)
        {
            "op": "surface_loft",
            "label": "loft_side_bridge",
            "sections": [
                {
                    "kind": OPEN_LOOP_NEAREST_KIND,
                    "quilt": {"kind": "quilt_feature", "label": "merge_with_top_cap"},
                    "near_point_mm": [20.0, 10.0, 40.0],
                    "selection_mode": "edge",
                    "tolerance_mm": 0.05,
                },
                {
                    "kind": BBOX_SLICE_EDGES_KIND,
                    "quilt": {"kind": "quilt_feature", "label": "merge_with_top_cap"},
                    "axis": "z",
                    "range_mm": [-0.5, 0.5],
                    "near_point_mm": [20.0, -10.0, 0.0],
                    "tolerance_mm": 0.05,
                },
            ],
            "interpolation": "straight",
        },
        # Step 16: Trim the bridge surface against rear datum plane
        {
            "op": "surface_trim",
            "label": "trim_side_bridge",
            "target": {"kind": "quilt_feature", "label": "loft_side_bridge"},
            "tool": {"kind": "datum_plane", "label": "trim_plane_rear"},
            "keep_near_point": [50.0, 0.0, 20.0],
        },
        # Step 17: Merge bridge into shell
        {
            "op": "quilt_merge",
            "label": "merge_with_bridge",
            "target": {"kind": "quilt_feature", "label": "merge_with_top_cap"},
            "tool": {"kind": "quilt_feature", "label": "trim_side_bridge"},
            "mode": "join",
        },
        # Steps 18-19: Bottom cap sketch + fill
        _closed_rect_sketch("sk_cap_bottom", 0.0, 10.0, 90.0),
        {
            "op": "surface_fill",
            "label": "fill_bottom_cap",
            "sketch": "sk_cap_bottom",
        },
        # Step 20: Final merge closing the shell
        {
            "op": "quilt_merge",
            "label": "merge_closed_shell",
            "target": {"kind": "quilt_feature", "label": "merge_with_bridge"},
            "tool": {"kind": "quilt_feature", "label": "fill_bottom_cap"},
            "mode": "join",
        },
        # Step 21: Round along shared interface edges between upper and lower halves
        {
            "op": "round",
            "label": "round_parting_seam",
            "radius": 2.0,
            "references": [
                {
                    "edge": {
                        "kind": SHARED_INTERFACE_EDGES_KIND,
                        "between": [
                            {"kind": "quilt_feature", "label": "trim_upper"},
                            {"kind": "quilt_feature", "label": "trim_lower"},
                        ],
                        "direction_axis": [1.0, 0.0, 0.0],
                        "tolerance_mm": 0.05,
                    }
                }
            ],
        },
        # Step 22: Round along +X facing shoulder edge
        {
            "op": "round",
            "label": "round_front_shoulder",
            "radius": 1.5,
            "references": [
                {
                    "edge": {
                        "kind": FACING_DIRECTION_EDGES_KIND,
                        "quilt": {"kind": "quilt_feature", "label": "merge_closed_shell"},
                        "direction": [1.0, 0.0, 0.0],
                        "angle_tolerance_deg": 5.0,
                        "order_axis": [0.0, 1.0, 0.0],
                        "tolerance_mm": 0.05,
                    }
                }
            ],
        },
        # Step 23: Round along upper crown slice edges (relative Z slice + X window)
        {
            "op": "round",
            "label": "round_crown_slice",
            "radius": 1.0,
            "references": [
                {
                    "edge": {
                        "kind": BBOX_SLICE_EDGES_KIND,
                        "quilt": {"kind": "quilt_feature", "label": "merge_closed_shell"},
                        "axis": "z",
                        "relative_range": [0.95, 1.0],
                        "x_range_mm": [5.0, 35.0],
                        "order_axis": [1.0, 0.0, 0.0],
                        "tolerance_mm": 0.05,
                    }
                }
            ],
        },
        # Step 24: Final round on nearest open rim loop (simulated open inspection port)
        {
            "op": "round",
            "label": "round_port_rim",
            "radius": 0.8,
            "references": [
                {
                    "edge": {
                        "kind": OPEN_LOOP_NEAREST_KIND,
                        "quilt": {"kind": "quilt_feature", "label": "merge_closed_shell"},
                        "near_point_mm": [50.0, 20.0, 40.0],
                        "loop_orientation": "ccw",
                        "orientation_axis": [0.0, 0.0, 1.0],
                        "tolerance_mm": 0.05,
                    }
                }
            ],
        },
    ]


def _synthetic_snapshot_for_revision(revision: int) -> dict[str, Any]:
    """Generate a snapshot whose internal integer IDs shift deterministically with revision.

    Proves that all 4 semantic selectors stay invariant even when Creo reassigns
    every ``quilt_id``, ``surface_id``, and ``edge_id`` across rebuilds.
    """
    base = 1000 * (revision + 1)
    q_upper = base + 1
    q_lower = base + 2
    q_merged = base + 3
    q_closed = base + 4
    s_upper = base + 11
    s_lower = base + 12
    s_front = base + 13
    s_crown = base + 14

    return {
        "model_id": "feat271_task42_long_chain_demo",
        "revision": revision,
        "bounding_box_mm": {"min": [10.0, -22.0, 0.0], "max": [90.0, 40.0, 40.0]},
        "quilts": [
            {"quilt_id": q_upper, "feature_label": "trim_upper", "surface_ids": [s_upper]},
            {"quilt_id": q_lower, "feature_label": "trim_lower", "surface_ids": [s_lower]},
            {
                "quilt_id": q_merged,
                "feature_label": "merge_with_top_cap",
                "surface_ids": [s_upper, s_lower, s_crown],
            },
            {
                "quilt_id": q_closed,
                "feature_label": "merge_closed_shell",
                "surface_ids": [s_upper, s_lower, s_front, s_crown],
            },
        ],
        "surfaces": [
            {"surface_id": s_upper, "quilt_id": q_upper, "normal": [0.0, 0.0, 1.0]},
            {"surface_id": s_lower, "quilt_id": q_lower, "normal": [0.0, 0.0, -1.0]},
            {"surface_id": s_front, "quilt_id": q_closed, "normal": [1.0, 0.0, 0.0]},
            {"surface_id": s_crown, "quilt_id": q_merged, "normal": [0.0, 0.0, 1.0]},
        ],
        "edges": [
            # Open edge at top left for step 15 open_loop_nearest(selection_mode="edge")
            {
                "edge_id": base + 101,
                "quilt_id": q_merged,
                "surface_id": s_crown,
                "adjacent_surface_ids": [s_crown],
                "is_open_boundary": True,
                "endpoints_mm": [[10.0, 10.0, 40.0], [30.0, 10.0, 40.0]],
                "normal": [0.0, 0.0, 1.0],
                "length_mm": 20.0,
            },
            # Bottom Z=0 open edges (two edges, disambiguated by near_point_mm=[20,-10,0])
            {
                "edge_id": base + 102,
                "quilt_id": q_merged,
                "surface_id": s_lower,
                "adjacent_surface_ids": [s_lower],
                "is_open_boundary": True,
                "endpoints_mm": [[10.0, -10.0, 0.0], [30.0, -10.0, 0.0]],
                "normal": [0.0, 0.0, -1.0],
                "length_mm": 20.0,
            },
            {
                "edge_id": base + 103,
                "quilt_id": q_merged,
                "surface_id": s_lower,
                "adjacent_surface_ids": [s_lower],
                "is_open_boundary": True,
                "endpoints_mm": [[70.0, -10.0, 0.0], [90.0, -10.0, 0.0]],
                "normal": [0.0, 0.0, -1.0],
                "length_mm": 20.0,
            },
            # Shared parting seam chain between trim_upper and trim_lower at Z=20
            {
                "edge_id": base + 201,
                "quilt_id": q_closed,
                "adjacent_quilt_ids": [q_upper, q_lower],
                "adjacent_surface_ids": [s_upper, s_lower],
                "is_open_boundary": False,
                "endpoints_mm": [[50.0, 0.0, 20.0], [10.0, 0.0, 20.0]],
                "normal": [0.0, -1.0, 0.0],
                "length_mm": 40.0,
            },
            {
                "edge_id": base + 202,
                "quilt_id": q_closed,
                "adjacent_quilt_ids": [q_upper, q_lower],
                "adjacent_surface_ids": [s_upper, s_lower],
                "is_open_boundary": False,
                "endpoints_mm": [[50.0, 0.0, 20.0], [90.0, 0.0, 20.0]],
                "normal": [0.0, -1.0, 0.0],
                "length_mm": 40.0,
            },
            # +X facing front shoulder edge
            {
                "edge_id": base + 301,
                "quilt_id": q_closed,
                "surface_id": s_front,
                "adjacent_surface_ids": [s_upper, s_front],
                "is_open_boundary": False,
                "endpoints_mm": [[90.0, -5.0, 25.0], [90.0, 25.0, 25.0]],
                "normal": [1.0, 0.0, 0.0],
                "length_mm": 30.0,
            },
            # Closed open-port rim loop at Z=40 around (50, 20, 40) for steps 23 & 24
            {
                "edge_id": base + 401,
                "quilt_id": q_closed,
                "surface_id": s_crown,
                "adjacent_surface_ids": [s_crown],
                "is_open_boundary": True,
                "endpoints_mm": [[45.0, 15.0, 40.0], [55.0, 15.0, 40.0]],
                "normal": [0.0, 0.0, 1.0],
                "length_mm": 10.0,
            },
            {
                "edge_id": base + 402,
                "quilt_id": q_closed,
                "surface_id": s_crown,
                "adjacent_surface_ids": [s_crown],
                "is_open_boundary": True,
                "endpoints_mm": [[55.0, 15.0, 40.0], [55.0, 25.0, 40.0]],
                "normal": [0.0, 0.0, 1.0],
                "length_mm": 10.0,
            },
            {
                "edge_id": base + 403,
                "quilt_id": q_closed,
                "surface_id": s_crown,
                "adjacent_surface_ids": [s_crown],
                "is_open_boundary": True,
                "endpoints_mm": [[55.0, 25.0, 40.0], [45.0, 25.0, 40.0]],
                "normal": [0.0, 0.0, 1.0],
                "length_mm": 10.0,
            },
            {
                "edge_id": base + 404,
                "quilt_id": q_closed,
                "surface_id": s_crown,
                "adjacent_surface_ids": [s_crown],
                "is_open_boundary": True,
                "endpoints_mm": [[45.0, 25.0, 40.0], [45.0, 15.0, 40.0]],
                "normal": [0.0, 0.0, 1.0],
                "length_mm": 10.0,
            },
        ],
    }


def run_offline_verification() -> dict[str, Any]:
    """Run offline static preflight, 24-step simulated resolution, and Fail-Closed probes."""
    plan = build_long_chain_plan()
    if len(plan) < 20:
        raise ValueError(f"Expected >= 20 steps, got {len(plan)}")

    # 1. Zero hardcoded integer edge_id / quilt_id audit
    id_audit = assert_plan_has_no_hardcoded_geometry_ids(plan)
    if not id_audit["clean"]:
        raise ValueError(f"Plan contains hardcoded geometry IDs: {id_audit['violations']}")

    # 2. Public schema validation
    validated = schema.validate_operations(plan)
    if len(validated) != len(plan):
        raise ValueError("Validated operation count mismatch")

    # 3. Step-by-step simulated snapshot evolution with shifting IDs & revision bumps
    selector_receipts: list[dict[str, Any]] = []
    seen_kinds: set[str] = set()
    for step_idx, op in enumerate(plan, start=1):
        snap = _synthetic_snapshot_for_revision(revision=step_idx)
        res = resolve_plan_semantic_edge_selectors(
            [op],
            snap,
            expected_revision=step_idx,
            expected_model_id=snap["model_id"],
        )
        if not res["ok"]:
            raise ValueError(f"Step {step_idx} ({op['label']}) failed resolution: {res['errors']}")
        for item in res["resolutions"]:
            seen_kinds.add(item["selector_kind"])
            selector_receipts.append(
                {
                    "step": step_idx,
                    "op": op["op"],
                    "label": op["label"],
                    "selector_kind": item["selector_kind"],
                    "snapshot_revision": item["receipt"]["snapshot_revision"],
                    "resolved_edge_ids": item["receipt"]["resolved_edge_ids"],
                    "chain_direction": item["receipt"]["chain_direction"],
                    "disambiguation": item["receipt"]["disambiguation"],
                }
            )

    missing_kinds = set(SEMANTIC_EDGE_SELECTOR_KINDS) - seen_kinds
    if missing_kinds:
        raise ValueError(
            f"Long-chain plan did not exercise selector kinds: {sorted(missing_kinds)}"
        )

    # 4. Fail-Closed probes (stale revision & tie ambiguity)
    stale_snap = _synthetic_snapshot_for_revision(revision=10)
    stale_receipt = resolve_semantic_edge_selector(
        {
            "kind": BBOX_SLICE_EDGES_KIND,
            "axis": "z",
            "range_mm": [-0.5, 0.5],
            "near_point_mm": [20.0, -10.0, 0.0],
            "tolerance_mm": 0.05,
        },
        stale_snap,
        expected_revision=9,
    )
    if stale_receipt["ok"] or stale_receipt["error"]["code"] != "STALE_REVISION":
        raise ValueError(f"Expected STALE_REVISION refusal, got {stale_receipt}")

    tie_receipt = resolve_semantic_edge_selector(
        {
            "kind": BBOX_SLICE_EDGES_KIND,
            "axis": "z",
            "range_mm": [-0.5, 0.5],
            "near_point_mm": [50.0, -10.0, 0.0],  # exact midpoint between X=[10,30] and X=[70,90]
            "tolerance_mm": 0.05,
        },
        stale_snap,
        expected_revision=10,
    )
    if tie_receipt["ok"] or tie_receipt["error"]["code"] != "AMBIGUOUS_TIE":
        raise ValueError(f"Expected AMBIGUOUS_TIE refusal, got {tie_receipt}")

    return {
        "offline": "passed",
        "live": "not_run",
        "step_count": len(plan),
        "op_types_covered": sorted({op["op"] for op in plan}),
        "hardcoded_id_audit": id_audit,
        "selector_kinds_exercised": sorted(seen_kinds),
        "resolved_selector_count": len(selector_receipts),
        "selector_receipts": selector_receipts,
        "fail_closed_probes": {
            "stale_revision": stale_receipt["error"]["code"],
            "tie_ambiguity": tie_receipt["error"]["code"],
        },
    }


async def _poll_job(job_id: str, timeout_s: float = 120.0) -> dict[str, Any]:
    from creo_mechdog import server

    deadline = asyncio.get_running_loop().time() + timeout_s
    while True:
        res = await server.creo_get_job(job_id=job_id, detail="full", limit=50)
        if res.get("status") in ("succeeded", "failed", "cancelled", "unknown_outcome"):
            return res
        if asyncio.get_running_loop().time() > deadline:
            raise TimeoutError(f"job {job_id} did not finish within {timeout_s}s")
        await asyncio.sleep(0.5)


async def _run_public_plan(
    ops: list[dict[str, Any]],
    *,
    model_name: str | None = None,
    model_id: str | None = None,
    expected_revision: int | None = None,
) -> dict[str, Any]:
    from creo_mechdog import server

    audit = assert_plan_has_no_hardcoded_geometry_ids(ops)
    if not audit["clean"]:
        raise ValueError(f"Live plan contains hardcoded geometry IDs: {audit['violations']}")
    with tempfile.TemporaryDirectory() as td:
        plan_path = Path(td) / "plan.json"
        plan_path.write_text(json.dumps(ops, ensure_ascii=False), encoding="utf-8")
        kwargs: dict[str, Any] = {
            "plan_file": str(plan_path),
            "verify_mode": "final_reload",
            "skip_preview": True,
        }
        if model_id is not None:
            kwargs["model_id"] = model_id
            kwargs["expected_revision"] = expected_revision
        else:
            kwargs["model_name"] = model_name
        try:
            sub = await server.creo_execute_plan(**kwargs)
        except Exception as exc:  # noqa: BLE001 - capture ToolError for Fail-Closed probes
            return {"submit": {"error": str(exc)}, "terminal": None}
        job_id = sub.get("job_id")
        if not job_id:
            return {"submit": sub, "terminal": None}
        terminal = await _poll_job(job_id)
        return {"submit": sub, "terminal": terminal}


def _saved_reloaded(terminal: dict[str, Any]) -> bool:
    from creo_mechdog import bridge

    if terminal.get("saved_file_reloaded_and_verified") is True:
        return True
    res = terminal.get("result")
    if isinstance(res, dict) and res.get("saved_file_reloaded_and_verified") is True:
        return True
    job_id = terminal.get("job_id")
    if job_id:
        p = bridge.JOBS / str(job_id) / "native_result.json"
        if p.exists():
            native = json.loads(p.read_text(encoding="utf-8"))
            if native.get("saved_file_reloaded_and_verified") is True:
                return True
    return False


def _job_manifest(job_id: str | None) -> dict[str, Any]:
    from creo_mechdog import bridge

    if not job_id:
        return {}
    p = bridge.JOBS / str(job_id) / "job.json"
    if p.exists():
        return json.loads(p.read_text(encoding="utf-8"))
    return {}


async def run_live_verification() -> dict[str, Any]:
    """Execute Creo 10.0.0.0 live verification of all 4 semantic edge selectors + Fail-Closed."""
    from creo_mechdog import bridge, inspection_refs, server
    from creo_mechdog import generic_bridge as general

    session = bridge.session_status()
    if not session.get("connected"):
        raise RuntimeError(f"Creo session not connected: {session}")
    if (session.get("blocking_dialogs") or {}).get("blocking") is True:
        raise RuntimeError(f"Creo session has blocking dialog: {session.get('blocking_dialogs')}")

    worker_id = session.get("worker_build_identity") or {}
    release_info = session.get("creo_release") or {}
    suffix = uuid.uuid4().hex[:6]
    cases: list[dict[str, Any]] = []

    # ------------------------------------------------------------------
    # Part A: Stepped solid for shared_interface_edges, facing_direction_edges, bbox_slice_edges
    # ------------------------------------------------------------------
    base_ops = [
        {
            "op": "sketch",
            "label": "sk_base",
            "plane": "XY",
            "offset": 0.0,
            "entities": [
                {"type": "line", "name": "b1", "start": [0.0, 0.0], "end": [60.0, 0.0]},
                {"type": "line", "name": "b2", "start": [60.0, 0.0], "end": [60.0, 40.0]},
                {"type": "line", "name": "b3", "start": [60.0, 40.0], "end": [0.0, 40.0]},
                {"type": "line", "name": "b4", "start": [0.0, 40.0], "end": [0.0, 0.0]},
            ],
        },
        {"op": "extrude", "label": "ext_base", "sketch": "sk_base", "depth": 20.0, "mode": "add"},
        {
            "op": "sketch",
            "label": "sk_boss",
            "plane": "XY",
            "offset": 20.0,
            "entities": [
                {"type": "line", "name": "u1", "start": [0.0, 0.0], "end": [30.0, 0.0]},
                {"type": "line", "name": "u2", "start": [30.0, 0.0], "end": [30.0, 20.0]},
                {"type": "line", "name": "u3", "start": [30.0, 20.0], "end": [0.0, 20.0]},
                {"type": "line", "name": "u4", "start": [0.0, 20.0], "end": [0.0, 0.0]},
            ],
        },
        {"op": "extrude", "label": "ext_boss", "sketch": "sk_boss", "depth": 15.0, "mode": "add"},
    ]
    r_base = await _run_public_plan(base_ops, model_name=f"t42_solid_{suffix}")
    t_base = r_base["terminal"] or {}
    solid_model_id = t_base.get("model_id")
    solid_rev = t_base.get("revision")
    base_reloaded = _saved_reloaded(t_base)
    cases.append(
        {
            "id": "live_solid_base",
            "job_id": t_base.get("job_id"),
            "model_id": solid_model_id,
            "revision": solid_rev,
            "status": t_base.get("status"),
            "saved_file_reloaded_and_verified": base_reloaded,
            "passed": t_base.get("status") == "succeeded" and base_reloaded and solid_rev == 1,
        }
    )
    if not cases[-1]["passed"]:
        return {"live": "failed", "cases": cases}

    # Case 2: shared_interface_edges (top Z=20 face vs +X=60 face -> edge at x=60, z=20)
    r_shared = await _run_public_plan(
        [
            {
                "op": "round",
                "label": "rnd_shared_front",
                "radius": 2.0,
                "references": [
                    {
                        "edge": {
                            "kind": SHARED_INTERFACE_EDGES_KIND,
                            "between": [
                                {
                                    "kind": "semantic_ref",
                                    "target": "surface",
                                    "normal": [0.0, 0.0, 1.0],
                                    "bbox_mm": {
                                        "min": [-1.0, -1.0, 19.5],
                                        "max": [61.0, 41.0, 20.5],
                                    },
                                },
                                {
                                    "kind": "semantic_ref",
                                    "target": "surface",
                                    "normal": [1.0, 0.0, 0.0],
                                    "bbox_mm": {
                                        "min": [59.5, -1.0, -1.0],
                                        "max": [60.5, 41.0, 21.0],
                                    },
                                },
                            ],
                            "direction_axis": [0.0, 1.0, 0.0],
                            "tolerance_mm": 0.05,
                        }
                    }
                ],
            }
        ],
        model_id=solid_model_id,
        expected_revision=solid_rev,
    )
    t_shared = r_shared["terminal"] or {}
    m_shared = _job_manifest(t_shared.get("job_id"))
    res_shared = m_shared.get("semantic_edge_selector_resolutions") or []
    shared_reloaded = _saved_reloaded(t_shared)
    cases.append(
        {
            "id": "live_shared_interface_edges_round",
            "job_id": t_shared.get("job_id"),
            "revision": t_shared.get("revision"),
            "status": t_shared.get("status"),
            "saved_file_reloaded_and_verified": shared_reloaded,
            "selector_resolutions": res_shared,
            "passed": (
                t_shared.get("status") == "succeeded"
                and shared_reloaded
                and len(res_shared) == 1
                and len(res_shared[0]["receipt"]["resolved_edge_ids"]) == 1
            ),
        }
    )
    solid_rev = t_shared.get("revision", solid_rev)

    # Case 3: facing_direction_edges (-X face adjacent edges, disambiguated near [0, 30, 20])
    r_facing = await _run_public_plan(
        [
            {
                "op": "round",
                "label": "rnd_facing_neg_x",
                "radius": 1.5,
                "references": [
                    {
                        "edge": {
                            "kind": FACING_DIRECTION_EDGES_KIND,
                            "direction": [-1.0, 0.0, 0.0],
                            "angle_tolerance_deg": 5.0,
                            "normal_source": "any_adjacent_face",
                            "near_point_mm": [0.0, 30.0, 20.0],
                            "order_axis": [0.0, 1.0, 0.0],
                            "tolerance_mm": 0.05,
                        }
                    }
                ],
            }
        ],
        model_id=solid_model_id,
        expected_revision=solid_rev,
    )
    t_facing = r_facing["terminal"] or {}
    m_facing = _job_manifest(t_facing.get("job_id"))
    res_facing = m_facing.get("semantic_edge_selector_resolutions") or []
    facing_reloaded = _saved_reloaded(t_facing)
    cases.append(
        {
            "id": "live_facing_direction_edges_round",
            "job_id": t_facing.get("job_id"),
            "revision": t_facing.get("revision"),
            "status": t_facing.get("status"),
            "saved_file_reloaded_and_verified": facing_reloaded,
            "selector_resolutions": res_facing,
            "passed": (
                t_facing.get("status") == "succeeded"
                and facing_reloaded
                and len(res_facing) == 1
                and len(res_facing[0]["receipt"]["resolved_edge_ids"]) == 1
            ),
        }
    )
    solid_rev = t_facing.get("revision", solid_rev)

    # Case 4: bbox_slice_edges (top boss relative Z slice [0.95, 1.0], near [15, 0, 35])
    r_slice = await _run_public_plan(
        [
            {
                "op": "round",
                "label": "rnd_boss_top_slice",
                "radius": 1.0,
                "references": [
                    {
                        "edge": {
                            "kind": BBOX_SLICE_EDGES_KIND,
                            "axis": "z",
                            "relative_range": [0.95, 1.0],
                            "near_point_mm": [15.0, 0.0, 35.0],
                            "order_axis": [1.0, 0.0, 0.0],
                            "tolerance_mm": 0.05,
                        }
                    }
                ],
            }
        ],
        model_id=solid_model_id,
        expected_revision=solid_rev,
    )
    t_slice = r_slice["terminal"] or {}
    m_slice = _job_manifest(t_slice.get("job_id"))
    res_slice = m_slice.get("semantic_edge_selector_resolutions") or []
    slice_reloaded = _saved_reloaded(t_slice)
    cases.append(
        {
            "id": "live_bbox_slice_edges_round",
            "job_id": t_slice.get("job_id"),
            "revision": t_slice.get("revision"),
            "status": t_slice.get("status"),
            "saved_file_reloaded_and_verified": slice_reloaded,
            "selector_resolutions": res_slice,
            "passed": (
                t_slice.get("status") == "succeeded"
                and slice_reloaded
                and len(res_slice) == 1
                and len(res_slice[0]["receipt"]["resolved_edge_ids"]) == 1
            ),
        }
    )
    solid_rev = t_slice.get("revision", solid_rev)

    # Case 5: Live Fail-Closed probes against real solid_model_id (ZERO jobs queued)
    fail_closed_checks: list[dict[str, Any]] = []
    for probe_name, probe_rev, probe_sel, expected_substr in (
        (
            "stale_revision",
            max(0, (solid_rev or 1) - 2),
            {
                "kind": BBOX_SLICE_EDGES_KIND,
                "axis": "z",
                "range_mm": [34.0, 36.0],
                "near_point_mm": [15.0, 20.0, 35.0],
                "tolerance_mm": 0.05,
            },
            "Stale revision",
        ),
        (
            "zero_match",
            solid_rev,
            {
                "kind": BBOX_SLICE_EDGES_KIND,
                "axis": "z",
                "range_mm": [900.0, 950.0],
                "tolerance_mm": 0.05,
            },
            "ZERO_MATCH",
        ),
        (
            "ambiguous_tie",
            solid_rev,
            {
                "kind": BBOX_SLICE_EDGES_KIND,
                "axis": "z",
                "range_mm": [-0.5, 0.5],
                "near_point_mm": [
                    30.0,
                    20.0,
                    0.0,
                ],  # equidistant (20 mm) to y=0 & y=40 bottom edges
                "tolerance_mm": 0.05,
            },
            "AMBIGUOUS_TIE",
        ),
    ):
        r_fc = await _run_public_plan(
            [
                {
                    "op": "round",
                    "label": f"fc_{probe_name}",
                    "radius": 1.0,
                    "references": [{"edge": probe_sel}],
                }
            ],
            model_id=solid_model_id,
            expected_revision=probe_rev,
        )
        sub_fc = r_fc["submit"]
        err_text = json.dumps(sub_fc, ensure_ascii=False)
        ok_fc = (
            r_fc["terminal"] is None
            and sub_fc.get("job_id") is None
            and expected_substr in err_text
        )
        fail_closed_checks.append(
            {
                "probe": probe_name,
                "zero_jobs_queued": r_fc["terminal"] is None and sub_fc.get("job_id") is None,
                "matched_expected_error": expected_substr in err_text,
                "passed": ok_fc,
            }
        )
    cases.append(
        {
            "id": "live_fail_closed_probes",
            "checks": fail_closed_checks,
            "passed": all(c["passed"] for c in fail_closed_checks),
        }
    )

    # ------------------------------------------------------------------
    # Part B: Live open quilt chain (extrude surface -> trim -> fill -> merge)
    # + creo_measure_surface_group -> real Creo 10 open_edge_records -> open_loop_nearest
    # ------------------------------------------------------------------
    quilt_ops = [
        {
            "op": "sketch",
            "label": "sk_q_wall",
            "plane": "XY",
            "offset": 0.0,
            "entities": [
                {"type": "line", "name": "q1", "start": [0.0, 0.0], "end": [50.0, 0.0]},
                {"type": "line", "name": "q2", "start": [50.0, 0.0], "end": [50.0, 30.0]},
                {"type": "line", "name": "q3", "start": [50.0, 30.0], "end": [0.0, 30.0]},
                {"type": "line", "name": "q4", "start": [0.0, 30.0], "end": [0.0, 0.0]},
            ],
        },
        {
            "op": "extrude",
            "label": "q_shell",
            "sketch": "sk_q_wall",
            "depth": 25.0,
            "mode": "surface",
        },
        {
            "op": "datum_plane",
            "label": "trim_top_cut",
            "reference": {"kind": "datum_plane", "axis": "z"},
            "offset": 20.0,
        },
        {
            "op": "surface_trim",
            "label": "q_shell_trimmed",
            "target": {"kind": "quilt_feature", "label": "q_shell"},
            "tool": {"kind": "datum_plane", "label": "trim_top_cut"},
            "keep_near_point": [25.0, 0.0, 10.0],
        },
        {
            "op": "surface_fill",
            "label": "q_bottom_cap",
            "sketch": "sk_q_wall",
        },
        {
            "op": "quilt_merge",
            "label": "q_open_box",
            "target": {"kind": "quilt_feature", "label": "q_shell_trimmed"},
            "tool": {"kind": "quilt_feature", "label": "q_bottom_cap"},
            "mode": "join",
        },
    ]
    r_quilt = await _run_public_plan(quilt_ops, model_name=f"t42_quilt_{suffix}")
    t_quilt = r_quilt["terminal"] or {}
    quilt_model_id = t_quilt.get("model_id")
    quilt_rev = t_quilt.get("revision")
    quilt_reloaded = _saved_reloaded(t_quilt)

    # Read-only measure_surface_group to obtain real Creo 10 open_edge_records
    sg_sub = await server.creo_measure_surface_group(
        model_id=quilt_model_id,
        references=[{"kind": "quilt_feature", "label": "q_open_box"}],
    )
    t_sg = await _poll_job(sg_sub["job_id"]) if sg_sub.get("job_id") else {}
    sg_native = {}
    if t_sg.get("job_id"):
        np = bridge.JOBS / str(t_sg["job_id"]) / "native_result.json"
        if np.exists():
            sg_native = json.loads(np.read_text(encoding="utf-8"))
    sg_ops = sg_native.get("operations") or []
    sg_group = (sg_ops[0].get("group") if sg_ops and isinstance(sg_ops[0], dict) else None) or {}
    open_records = sg_group.get("open_edge_records") or []

    # Check whether saved inspection["edges"] itself includes quilt open edges
    saved_quilt_model = general.model_info(quilt_model_id) if quilt_model_id else {}
    saved_quilt_insp = (
        inspection_refs.full_inspection(saved_quilt_model) if saved_quilt_model else {}
    ) or {}
    insp_edge_count = len(saved_quilt_insp.get("edges") or [])

    # Resolve open_loop_nearest against real Creo 10 open_edge_records
    open_loop_snap = {
        "model_id": quilt_model_id,
        "revision": quilt_rev,
        "open_edge_records": open_records,
    }
    r_open_loop = resolve_semantic_edge_selector(
        {
            "kind": OPEN_LOOP_NEAREST_KIND,
            "near_point_mm": [25.0, 0.0, 20.0],
            "loop_orientation": "ccw",
            "orientation_axis": [0.0, 0.0, 1.0],
            "expected_edge_count": 4,
            "tolerance_mm": 0.05,
        },
        open_loop_snap,
        expected_revision=quilt_rev,
        expected_model_id=quilt_model_id,
    )
    cases.append(
        {
            "id": "live_open_quilt_and_open_loop_nearest",
            "quilt_job_id": t_quilt.get("job_id"),
            "measure_job_id": t_sg.get("job_id"),
            "model_id": quilt_model_id,
            "revision_before_measure": quilt_rev,
            "revision_after_measure": t_sg.get("revision"),
            "saved_file_reloaded_and_verified": quilt_reloaded,
            "inspection_edges_count_on_pure_quilt": insp_edge_count,
            "surface_group_open_edge_records_count": len(open_records),
            "open_loop_nearest_receipt": r_open_loop,
            "passed": (
                t_quilt.get("status") == "succeeded"
                and quilt_reloaded
                and t_sg.get("status") == "succeeded"
                and t_sg.get("revision") == quilt_rev
                and r_open_loop.get("ok") is True
                and len(r_open_loop.get("resolved_edge_ids") or []) == 4
                and (r_open_loop.get("chain_direction") or {}).get("closed_loop") is True
                and (r_open_loop.get("chain_direction") or {}).get("winding") == "ccw"
            ),
        }
    )

    all_passed = all(c.get("passed") is True for c in cases)
    return {
        "live": "passed" if all_passed else "failed",
        "creo_release": release_info,
        "worker_sha256": worker_id.get("worker_sha256"),
        "passed": all_passed,
        "cases_passed": sum(1 for c in cases if c.get("passed") is True),
        "cases_total": len(cases),
        "cases": cases,
        "notes": {
            "pure_quilt_inspection_edges_gap": (
                "Pure-quilt inspection.edges contains 0 edges on Creo 10 (ProSolidSurfaceVisit "
                "walks solid body faces only); open quilt boundary edges come from "
                "measure_surface_group.open_edge_records."
                if insp_edge_count == 0
                else None
            )
        },
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--live",
        action="store_true",
        help="Run against a live Creo session (requires --confirm-session-usable)",
    )
    parser.add_argument(
        "--confirm-session-usable",
        action="store_true",
        help="Explicitly confirm the local Creo session is ready for live execution",
    )
    parser.add_argument(
        "--report",
        type=Path,
        default=None,
        help="Optional path to write the JSON audit report",
    )
    args = parser.parse_args(argv)

    report = run_offline_verification()
    exit_code = 0

    if args.live:
        if not args.confirm_session_usable:
            report["live"] = "blocked"
            report["live_message"] = (
                "Live mode requires --confirm-session-usable to prevent unintended Creo dispatch."
            )
            exit_code = 2
        else:
            live_result = asyncio.run(run_live_verification())
            report["live"] = live_result["live"]
            report["live_verification"] = live_result
            exit_code = 0 if live_result.get("passed") is True else 1

    payload = json.dumps(report, indent=2, ensure_ascii=False)
    if args.report is not None:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(payload + "\n", encoding="utf-8")
    print(payload)
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
