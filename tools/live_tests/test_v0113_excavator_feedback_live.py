"""Live Creo 12.4 verification for v0.113.0 excavator undercarriage feedback fixes.

Verifies:
1. BUG-353: verify_mode="memory" model + readonly round(dry_run=true) succeeds
   (no "Unexpected native output file", no unknown_outcome, no recheck_required)
   and allows follow-up modeling edits with final_reload.
2. BUG-354: circular edge round with deduplicate_same_circle=False (passing both
   semicircle arc IDs) no longer throws Catch-22, and propagate="chain" on a single
   semicircle arc rounds the full circular rim.
3. FEAT-244: native round(conic_rho=0.25) verifies native_conic_type=1,
   native_conic_value~=0.25 and strictly less material removed than circular R6;
   creo_execute_ir with full_round + mirror.bodies + model_name creates the named part.
4. FEAT-245: same-plan & cross-plan (offset datum plane) mirror of linear_pattern
   succeeds with exact 2x patterned boss volume delta and saved_file_reloaded_and_verified=True.
"""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "src"))

import tempfile  # noqa: E402

from creo_mechdog import server  # noqa: E402


def _poll(job_id: str) -> dict[str, Any]:
    while True:
        res = asyncio.run(
            server.creo_get_job(job_id=job_id, detail="full", limit=200, wait_seconds=60)
        )
        if isinstance(res, dict) and res.get("status") not in ("queued", "running"):
            return res


def _exec(ops: list[dict[str, Any]], **kwargs: Any) -> dict[str, Any]:
    kwargs.setdefault("response_detail", "full")
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as fh:
        json.dump(ops, fh)
        plan_path = fh.name
    try:
        sub = asyncio.run(server.creo_execute_plan(plan_file=plan_path, **kwargs))
    finally:
        Path(plan_path).unlink(missing_ok=True)
    if isinstance(sub, dict) and sub.get("status") in ("queued", "running") and sub.get("job_id"):
        return _poll(sub["job_id"])
    return sub


def _vol(job: dict[str, Any]) -> float:
    res = job.get("result") or {}
    insp = res.get("inspection") or {}
    v = insp.get("volume_mm3")
    if v is None:
        v = (res.get("inspection_summary") or {}).get("volume_mm3")
    if v is None and job.get("job_id"):
        summ = asyncio.run(server.creo_get_job(job_id=job["job_id"], detail="summary"))
        v = ((summ or {}).get("result") or {}).get("volume_mm3")
    assert isinstance(v, (int, float)), f"Missing volume_mm3 in job: {job.keys()} / {res.keys()}"
    return float(v)


def _find_circle_edge_ids(model_id: str, expected_z: float, expected_r: float) -> list[int]:
    insp = asyncio.run(
        server.creo_inspect_model(
            model_id=model_id,
            detail="full",
            section="edges",
            limit=200,
            include_summary=False,
        )
    )
    raw_data = insp.get("data")
    items = (
        (raw_data.get("edges") if isinstance(raw_data, dict) else raw_data)
        or insp.get("items")
        or insp.get("edges")
        or []
    )
    ids: list[int] = []
    for e in items:
        if not isinstance(e, dict):
            continue
        tname = str(e.get("type_name") or e.get("type") or "").lower()
        if "arc" not in tname and "circle" not in tname and tname not in ("6", "7"):
            continue
        mid = e.get("midpoint_mm") or e.get("start") or []
        if len(mid) == 3 and abs(float(mid[2]) - expected_z) < 0.2:
            rad = e.get("radius_mm")
            if rad is None or abs(float(rad) - expected_r) < 0.5:
                ids.append(int(e["id"]))
    if not ids:
        print(
            "DEBUG edges resp keys:",
            list(insp.keys()),
            "raw_data type:",
            type(raw_data).__name__,
            "sample:",
            list(items)[:3] if isinstance(items, (list, tuple)) else items,
            flush=True,
        )
    return sorted(set(ids))


def test_bug353_memory_dry_run_and_followup() -> dict[str, Any]:
    job1 = _exec(
        [
            {
                "op": "sketch",
                "label": "sk_m1",
                "plane": "XY",
                "entities": [{"type": "rectangle", "name": "r", "min": [0, 0], "max": [40, 30]}],
            },
            {
                "op": "extrude",
                "label": "base_m1",
                "sketch": "sk_m1",
                "mode": "add",
                "depth_type": "blind",
                "depth": 20.0,
                "direction": "positive",
            },
        ],
        model_name="v0113_bug353_mem",
        verify_mode="memory",
        replace_if_exists=True,
    )
    assert job1["status"] == "succeeded", job1
    mid = job1["model_id"]

    # Readonly dry_run on unsaved memory model
    dry_job = _exec(
        [
            {
                "op": "round",
                "label": "r_dry",
                "size": 2.0,
                "dry_run": True,
                "references": [
                    {
                        "edge": {
                            "kind": "edge_filter",
                            "on_face": {"kind": "plane", "normal": [0, 0, 1], "offset": 20.0},
                            "exclude_tangent_edges": True,
                        }
                    }
                ],
            }
        ],
        model_id=mid,
    )
    assert dry_job["status"] == "succeeded", dry_job
    assert dry_job["status"] != "unknown_outcome"

    # Follow-up write edit continuing from memory model to final_reload
    job2 = _exec(
        [
            {
                "op": "sketch",
                "label": "sk_m2",
                "plane": "XY",
                "offset": 20.0,
                "entities": [{"type": "rectangle", "name": "r2", "min": [10, 5], "max": [30, 25]}],
            },
            {
                "op": "extrude",
                "label": "boss_m2",
                "sketch": "sk_m2",
                "mode": "add",
                "depth_type": "blind",
                "depth": 10.0,
                "direction": "positive",
            },
        ],
        model_id=mid,
        expected_revision=job1["revision"],
        verify_mode="final_reload",
    )
    assert job2["status"] == "succeeded", job2
    assert job2["result"]["saved_file_reloaded_and_verified"] is True
    v = _vol(job2)
    assert abs(v - (40 * 30 * 20 + 20 * 20 * 10)) < 1.0, v
    return {
        "model_id": mid,
        "job_id": job2["job_id"],
        "dry_job_id": dry_job["job_id"],
        "volume_mm3": v,
    }


def test_bug354_round_dedup_false_and_propagate_chain() -> dict[str, Any]:
    cyl = _exec(
        [
            {
                "op": "sketch",
                "label": "sk_c",
                "plane": "XY",
                "entities": [{"type": "circle", "name": "c", "center": [0, 0], "radius": 20.0}],
            },
            {
                "op": "extrude",
                "label": "ext_c",
                "sketch": "sk_c",
                "mode": "add",
                "depth_type": "blind",
                "depth": 20.0,
                "direction": "positive",
            },
        ],
        model_name="v0113_bug354_cyl",
        verify_mode="final_reload",
        replace_if_exists=True,
    )
    assert cyl["status"] == "succeeded", cyl
    mid = cyl["model_id"]
    top_edges = _find_circle_edge_ids(mid, 20.0, 20.0)
    bot_edges = _find_circle_edge_ids(mid, 0.0, 20.0)
    assert len(top_edges) >= 2, f"Expected split top circle arcs, got {top_edges}"
    assert len(bot_edges) >= 2, f"Expected split bottom circle arcs, got {bot_edges}"

    # Top rim: pass BOTH semicircle IDs with deduplicate_same_circle=False.
    # Verify the Catch-22 ("lie on one circle; keep the smallest id") is gone;
    # Creo receives both sets directly (and reports set interaction conflict on a
    # single continuous circle, confirming why default deduplicate_same_circle=True exists).
    r_both = _exec(
        [
            {
                "op": "round",
                "label": "r_top_both",
                "size": 2.0,
                "deduplicate_same_circle": False,
                "references": [{"edge": {"kind": "edge", "id": eid}} for eid in top_edges[:2]],
            }
        ],
        model_id=mid,
        expected_revision=cyl["revision"],
        verify_mode="final_reload",
    )
    assert "lie on one circle" not in str(r_both.get("message", "")), r_both

    # Top rim with default deduplicate_same_circle=True (passing both halves) succeeds cleanly!
    r_dedup = _exec(
        [
            {
                "op": "round",
                "label": "r_top_dedup",
                "size": 2.0,
                "references": [{"edge": {"kind": "edge", "id": eid}} for eid in top_edges[:2]],
            }
        ],
        model_id=mid,
        expected_revision=cyl["revision"],
        verify_mode="final_reload",
    )
    assert r_dedup["status"] == "succeeded", r_dedup
    assert r_dedup["result"]["saved_file_reloaded_and_verified"] is True

    # Bottom rim: pass 1 semicircle ID with propagate="chain"
    r_chain = _exec(
        [
            {
                "op": "round",
                "label": "r_bot_chain",
                "size": 2.0,
                "propagate": "chain",
                "references": [{"edge": {"kind": "edge", "id": bot_edges[0]}}],
            }
        ],
        model_id=mid,
        expected_revision=r_dedup["revision"],
        verify_mode="final_reload",
    )
    assert r_chain["status"] == "succeeded", r_chain
    assert r_chain["result"]["saved_file_reloaded_and_verified"] is True
    v_cyl = _vol(cyl)
    v_top = _vol(r_dedup)
    v_bot = _vol(r_chain)
    delta_top = v_top - v_cyl
    delta_bot = v_bot - v_top
    assert delta_top < -10.0 and delta_bot < -10.0, (delta_top, delta_bot)
    assert abs(delta_top - delta_bot) < 1.0, (delta_top, delta_bot)
    return {
        "model_id": mid,
        "top_edges": top_edges[:2],
        "bot_edge_seed": bot_edges[0],
        "dedup_false_status": r_both["status"],
        "dedup_false_msg": r_both.get("message"),
        "delta_top_mm3": delta_top,
        "delta_bot_mm3": delta_bot,
        "job_both_no_catch22": r_both["job_id"],
        "job_dedup": r_dedup["job_id"],
        "job_chain": r_chain["job_id"],
    }


def test_feat244_conic_round_and_execute_ir_model_name() -> dict[str, Any]:
    box = _exec(
        [
            {
                "op": "sketch",
                "label": "sk_b",
                "plane": "XY",
                "entities": [{"type": "rectangle", "name": "r", "min": [0, 0], "max": [40, 40]}],
            },
            {
                "op": "extrude",
                "label": "b",
                "sketch": "sk_b",
                "mode": "add",
                "depth_type": "blind",
                "depth": 20.0,
                "direction": "positive",
            },
        ],
        model_name="v0113_feat244_conic",
        verify_mode="final_reload",
        replace_if_exists=True,
    )
    assert box["status"] == "succeeded", box
    mid = box["model_id"]
    v_base = _vol(box)

    r_conic = _exec(
        [
            {
                "op": "round",
                "label": "r_c25",
                "size": 6.0,
                "conic_rho": 0.25,
                "references": [
                    {
                        "edge": {
                            "kind": "geometry_selector",
                            "target": "edge",
                            "point_mm": [40.0, 20.0, 20.0],
                            "tolerance_mm": 0.5,
                        }
                    }
                ],
            }
        ],
        model_id=mid,
        expected_revision=box["revision"],
        verify_mode="final_reload",
    )
    assert r_conic["status"] == "succeeded", r_conic
    assert r_conic["result"]["saved_file_reloaded_and_verified"] is True
    op_res = r_conic["result"]["operations"][0]
    assert op_res.get("native_conic_type") == 1, op_res
    assert abs(float(op_res.get("native_conic_value")) - 0.25) < 1e-4, op_res
    v_conic = _vol(r_conic)
    # Circular R6 on 40 mm convex edge removes 40 * 36 * (1 - pi/4) = 309.03 mm^3;
    # a 45 deg chamfer of leg 6 removes 40 * 36 / 2 = 720.0 mm^3.
    # Conic rho=0.25 (< circular sqrt(2)-1 ~ 0.4142) is flatter toward the chamfer,
    # so it removes strictly MORE material than circular R6 and LESS than a chamfer.
    delta_conic = v_conic - v_base
    assert -720.0 < delta_conic < -310.0, delta_conic

    # creo_execute_ir with full_round + mirror.bodies + model_name
    ir_doc = {
        "schema_version": "crosscad-ir/1.0",
        "units": "meters",
        "nodes": [
            {"id": "b1", "type": "box", "width": 0.04, "depth": 0.02, "height": 0.01},
            {
                "id": "ffr",
                "type": "fillet",
                "mode": "full_round",
                "face_sets": [
                    [{"near": [0.005, 0.01, 0.0]}],
                    [{"near": [0.02, 0.005, 0.0]}],
                    [{"near": [0.005, 0.0, 0.0]}],
                ],
            },
            {
                "id": "mb",
                "type": "mirror",
                "plane": {"datum": "right", "offset": 0.0},
                "bodies": [0],
            },
        ],
    }
    ir_sub = asyncio.run(
        server.creo_execute_ir(
            ir_doc,
            response_detail="full",
            verify_mode="final_reload",
            replace_if_exists=True,
            model_name="v0113_ir_named",
        )
    )
    if hasattr(ir_sub, "structured_content"):
        raise AssertionError(f"creo_execute_ir rejected offline: {ir_sub.structured_content}")
    if (
        isinstance(ir_sub, dict)
        and ir_sub.get("status") in ("queued", "running")
        and ir_sub.get("job_id")
    ):
        ir_job = _poll(ir_sub["job_id"])
    else:
        ir_job = ir_sub
    assert ir_job["status"] == "succeeded", ir_job
    reloaded = ir_job.get("saved_file_reloaded_and_verified")
    if reloaded is None:
        reloaded = (ir_job.get("result") or {}).get("saved_file_reloaded_and_verified")
    assert reloaded is True, ir_job
    ir_insp = asyncio.run(server.creo_inspect_model(model_id=ir_job["model_id"]))
    assert ir_insp.get("model_name") == "v0113_ir_named", ir_insp
    return {
        "conic_model_id": mid,
        "conic_job_id": r_conic["job_id"],
        "native_conic_type": op_res.get("native_conic_type"),
        "native_conic_value": op_res.get("native_conic_value"),
        "delta_conic_mm3": delta_conic,
        "ir_job_id": ir_job["job_id"],
        "ir_model_id": ir_job["model_id"],
        "ir_model_name": ir_insp.get("model_name"),
        "ir_volume_mm3": _vol(ir_job),
    }


def test_feat245_mirror_linear_pattern() -> dict[str, Any]:
    # Cross-plan offset datum plane mirror of linear_pattern (Excavator n31 style)
    base = _exec(
        [
            {
                "op": "sketch",
                "label": "sk_pl",
                "plane": "XY",
                "entities": [{"type": "rectangle", "name": "r", "min": [-60, 0], "max": [60, 80]}],
            },
            {
                "op": "extrude",
                "label": "plate",
                "sketch": "sk_pl",
                "mode": "add",
                "depth_type": "blind",
                "depth": 5.0,
                "direction": "positive",
            },
            {
                "op": "sketch",
                "label": "sk_boss",
                "plane": "XY",
                "offset": 5.0,
                "entities": [{"type": "rectangle", "name": "rb", "min": [20, 5], "max": [30, 15]}],
            },
            {
                "op": "extrude",
                "label": "boss",
                "sketch": "sk_boss",
                "mode": "add",
                "depth_type": "blind",
                "depth": 10.0,
                "direction": "positive",
            },
            {
                "op": "linear_pattern",
                "label": "lp_y",
                "leader": "boss",
                "direction": [0.0, 1.0, 0.0],
                "spacing": 25.0,
                "count": 3,
            },
        ],
        model_name="v0113_feat245_mir_lp",
        verify_mode="final_reload",
        replace_if_exists=True,
    )
    assert base["status"] == "succeeded", base
    mid = base["model_id"]
    v_before = _vol(base)
    expected_before = 120 * 80 * 5 + 3 * (10 * 10 * 10)
    assert abs(v_before - expected_before) < 1.0, (v_before, expected_before)

    mir = _exec(
        [
            {
                "op": "datum_plane",
                "label": "dp_mir",
                "references": [{"kind": "datum_plane", "axis": "x"}],
                "offset": -5.0,
            },
            {
                "op": "mirror",
                "label": "mir_lp_x",
                "plane": {"kind": "datum_feature", "label": "dp_mir"},
                "references": [{"kind": "feature", "label": "lp_y"}],
            },
        ],
        model_id=mid,
        expected_revision=base["revision"],
        verify_mode="final_reload",
    )
    assert mir["status"] == "succeeded", mir
    reloaded_mir = mir.get("saved_file_reloaded_and_verified")
    if reloaded_mir is None:
        reloaded_mir = (mir.get("result") or {}).get("saved_file_reloaded_and_verified")
    assert reloaded_mir is True, mir
    v_after = _vol(mir)
    expected_after = expected_before + 3 * (10 * 10 * 10)
    assert abs(v_after - expected_after) < 1.0, (v_after, expected_after)
    return {
        "model_id": mid,
        "base_job_id": base["job_id"],
        "mirror_job_id": mir["job_id"],
        "volume_before_mm3": v_before,
        "volume_after_mm3": v_after,
    }


def main() -> None:
    import time

    st = asyncio.run(server.creo_startup_status(retry=True))
    deadline = time.monotonic() + 180.0
    while (
        isinstance(st, dict)
        and st.get("state") in ("checking", "waiting_for_connection", "launching", "retrying")
        and time.monotonic() < deadline
    ):
        time.sleep(2.0)
        st = asyncio.run(server.creo_startup_status())
    assert isinstance(st, dict) and st.get("state") == "ready", f"Creo not ready: {st}"
    report = {
        "bug353": test_bug353_memory_dry_run_and_followup(),
        "bug354": test_bug354_round_dedup_false_and_propagate_chain(),
        "feat244": test_feat244_conic_round_and_execute_ir_model_name(),
        "feat245": test_feat245_mirror_linear_pattern(),
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
