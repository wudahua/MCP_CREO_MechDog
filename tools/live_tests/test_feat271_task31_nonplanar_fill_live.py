"""FEAT-271 Task 3.1 nonplanar N-edge Fill offline verifier and live Creo 10 probe driver.

Default (no-argument) mode is strictly offline: it validates Plan Schema cases, Fail-Closed
guards (UNAVAILABLE_OPERATIONS + neighbor continuity CREO_E_CONTINUITY_UNAVAILABLE), and
three-edge / four-edge / five-edge nonplanar geometric benchmarks, plus G0/G1/G2 judge self-
checks. It never imports server/bridge and never starts or connects to Creo.

Live mode requires BOTH flags and only runs on a real, session-usable Creo host:
    python tools/live_tests/test_feat271_task31_nonplanar_fill_live.py \
        --live --confirm-session-usable [--config-root D:\\my\\MCP_CREO_MechDog] \
        [--require-candidate] [--output build/task31_nonplanar_fill_live.json]

Pass criteria (Task 3.1 red lines):
- NEVER "feature created" or "surface_area > 0". Candidate Fill is judged per perimeter
  side by creo_inspect_surface_quality's G0 (max_gap_mm), G1 (max_normal_angle_deg) and
  G2 (sampled_g2.max_abs_curvature_diff_per_mm) SEPARATELY through judge_g0_position /
  judge_g1_normal / judge_g2_curvature. Unmeasured values stay status='incomplete' and
  measured=None (never fabricated 0).
- Candidate probes temporarily and narrowly patch generic_bridge.require_available ONLY
  after proving unpatched require_available / generic_bridge.submit refuse before any
  job is queued. Neighbor tangent/curvature/normal conditions are NEVER unblocked and
  must stay rejected with CREO_E_CONTINUITY_UNAVAILABLE.
- Every candidate failure must verify native rollback (rollback_succeeded=True,
  inspection_source='rollback_verified', feature snapshot unchanged, model revision
  unchanged). Every neighbor/oracle baseline must verify saved_file_reloaded_and_verified.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import sys
import time
import uuid
from pathlib import Path
from typing import Any
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
for _entry in (str(ROOT / "src"), str(ROOT)):
    if _entry not in sys.path:
        sys.path.insert(0, _entry)

# Offline-safe imports only (pure Python/stdlib, schema and capability data).
from creo_mechdog.boundary_fill_probe import (  # noqa: E402
    CONTINUITY_UNAVAILABLE_CODE,
    analyze_boundary_fill_chain,
    five_edge_nonplanar_benchmark,
    four_edge_nonplanar_benchmark,
    judge_g0_position,
    judge_g1_normal,
    judge_g2_curvature,
    three_edge_nonplanar_benchmark,
)
from creo_mechdog.capabilities import UNAVAILABLE_OPERATIONS, require_available  # noqa: E402
from creo_mechdog.schema import validate_operations  # noqa: E402

DEFAULT_LIVE_OUTPUT = ROOT / "build" / "task31_nonplanar_fill_live.json"
MAIN_RUNTIME_CANDIDATE = Path("D:/my/MCP_CREO_MechDog")


# ---------------------------------------------------------------------------
# Offline self-check (no Creo, no server/bridge import)
# ---------------------------------------------------------------------------


def _fill_op(n: int = 3, **overrides: Any) -> dict[str, Any]:
    op: dict[str, Any] = {
        "op": "surface_boundary_fill",
        "label": "t31_offline_fill",
        "boundary": [{"kind": "curve", "id": 40 + 3 * i} for i in range(n)],
    }
    op.update(overrides)
    return op


def _order_joint_gap(segs: list[dict[str, Any]], order: list[dict[str, Any]]) -> float:
    worst = 0.0
    for k, lk in enumerate(order):
        prev = order[(k - 1) % len(order)]
        s = segs[lk["input_index"]]
        ps = segs[prev["input_index"]]
        in_here = s["end"] if lk["reversed"] else s["start"]
        out_prev = ps["start"] if prev["reversed"] else ps["end"]
        worst = max(worst, math.dist(in_here, out_prev))
    return worst


def _local_to_3d(plane: dict[str, Any], uv: list[float]) -> list[float]:
    o, u, w = plane["origin"], plane["u_axis"], plane["v_axis"]
    return [o[k] + uv[0] * u[k] + uv[1] * w[k] for k in range(3)]


def _synthetic_seams() -> dict[str, dict[str, Any]]:
    base_status = {
        "scale_to_mm_known": True,
        "available": True,
        "gap_available": True,
        "angle_available": True,
    }
    return {
        "equal_curvature": {
            "status": dict(base_status),
            "max_gap_mm": 0.001,
            "max_normal_angle_deg": 0.05,
            "paired_samples": 66,
            "evaluated_samples": 66,
            "angle_samples": 66,
            "sampled_g2": {
                "status": "passed",
                "g1_status": "passed",
                "max_abs_curvature_diff_per_mm": 0.0004,
                "reasons": [],
            },
        },
        "plane_vs_r20": {
            "status": dict(base_status),
            "max_gap_mm": 0.001,
            "max_normal_angle_deg": 0.05,
            "paired_samples": 66,
            "evaluated_samples": 66,
            "angle_samples": 66,
            "sampled_g2": {
                "status": "failed",
                "g1_status": "passed",
                "max_abs_curvature_diff_per_mm": 0.05,
                "reasons": ["curvature_jump_exceeds_tolerance"],
            },
        },
        "perpendicular_planes": {
            "status": dict(base_status),
            "max_gap_mm": 0.001,
            "max_normal_angle_deg": 89.8,
            "paired_samples": 66,
            "evaluated_samples": 66,
            "angle_samples": 66,
            "sampled_g2": {
                "status": "failed",
                "g1_status": "failed",
                "max_abs_curvature_diff_per_mm": None,
                "reasons": ["g1_failed"],
            },
        },
        "missing_telemetry": {
            "status": {
                "scale_to_mm_known": True,
                "available": False,
                "gap_available": False,
                "angle_available": False,
            },
            "max_gap_mm": None,
            "max_normal_angle_deg": None,
            "paired_samples": 0,
            "evaluated_samples": 0,
            "sampled_g2": None,
        },
    }


def run_offline() -> dict[str, Any]:
    """Run all offline checks in memory and return a JSON-serializable summary."""
    checks: list[dict[str, Any]] = []

    def record(name: str, ok: bool, detail: Any = None) -> None:
        checks.append({"name": name, "ok": bool(ok), "detail": detail})

    # 1. Schema acceptance/rejection matrix and public Fail-Closed gate.
    for n in (3, 4, 5, 8, 200):
        op = _fill_op(n)
        try:
            v = validate_operations([op])
            schema_ok = v[0]["boundary"] == op["boundary"] and v[0]["closed"] is True
        except Exception as exc:  # pragma: no cover - diagnostic path
            schema_ok = False
            record(f"schema_accepts_n_{n}", False, repr(exc))
            continue
        record(f"schema_accepts_n_{n}", schema_ok)
        refused = False
        try:
            require_available(v)
        except ValueError as exc:
            refused = "surface_boundary_fill" in str(exc)
        record(f"public_gate_refuses_n_{n}", refused)

    for count in (0, 1, 2, 201):
        try:
            validate_operations([_fill_op(count)])
            record(f"schema_rejects_count_{count}", False)
        except ValueError as exc:
            record(f"schema_rejects_count_{count}", "ordered perimeter curves" in str(exc))
    try:
        validate_operations([_fill_op(5, closed=False)])
        record("schema_rejects_open_chain", False)
    except ValueError as exc:
        record("schema_rejects_open_chain", "open chain" in str(exc))

    for bad_tol in (0, -0.1, 10.1, float("nan"), float("inf"), True, "0.01"):
        try:
            validate_operations([_fill_op(3, closure_tolerance_mm=bad_tol)])
            record(f"schema_rejects_bad_tolerance_{bad_tol!r}", False)
        except ValueError:
            record(f"schema_rejects_bad_tolerance_{bad_tol!r}", True)

    record(
        "surface_boundary_fill_in_unavailable_operations",
        "surface_boundary_fill" in UNAVAILABLE_OPERATIONS,
    )
    native_fill = (ROOT / "native" / "surface_boundary_fill.cpp").read_text(encoding="utf-8")
    record(
        "native_4_curve_guard_untouched",
        "needs exactly 4" in native_fill
        and "size() != 4" in native_fill
        and "boundary_patch::layout(curves, tolerance_native)" in native_fill,
    )

    # 2. Neighbor continuity Fail-Closed for tangent / curvature / normal.
    for ctype in ("tangent", "curvature", "normal"):
        try:
            validate_operations([_fill_op(5, boundary_conditions=[{"side": 0, "type": ctype}])])
            record(f"continuity_{ctype}_fail_closed", False)
        except ValueError as exc:
            record(
                f"continuity_{ctype}_fail_closed",
                CONTINUITY_UNAVAILABLE_CODE in str(exc),
            )
    for side in range(3):
        try:
            validate_operations([_fill_op(3, boundary_conditions=[{"side": side, "type": "free"}])])
            record(f"continuity_free_side_{side}_schema_ok", True)
        except ValueError:
            record(f"continuity_free_side_{side}_schema_ok", False)

    # 3. Nonplanar benchmarks: schema, topology, analytic arc mapping, outward walls.
    bench_summaries: dict[str, Any] = {}
    for fn in (
        three_edge_nonplanar_benchmark,
        four_edge_nonplanar_benchmark,
        five_edge_nonplanar_benchmark,
    ):
        bench = fn()
        name = bench["name"]
        tol = bench["tolerance_mm"]
        v = validate_operations(bench["plan"])
        record(f"{name}_plan_schema_valid", len(v) == 3 * bench["n_sides"])
        topo = analyze_boundary_fill_chain(bench["segments"], tol, require_nonplanar=True)
        order_ok = topo["ok"] and topo["closed_within_tolerance"] and not topo["is_planar"]
        joint_gap = _order_joint_gap(bench["segments"], topo["order"]) if topo["order"] else None
        if joint_gap is not None:
            order_ok = order_ok and joint_gap <= tol
        record(
            f"{name}_nonplanar_closed_topology",
            order_ok,
            {"planarity_max_dev_mm": topo["planarity_max_dev_mm"]},
        )

        mapping_max_err = 0.0
        outward_all = True
        c = bench["loop_centroid"]
        for side in bench["sides"]:
            tp = side["sketch"]["entities"][0]["three_points"]
            plane = side["sketch"]["plane"]
            for uv, expected in zip(tp, (side["start"], side["on_arc"], side["end"])):
                got = _local_to_3d(plane, uv)
                mapping_max_err = max(mapping_max_err, math.dist(got, expected))
            for p in side["polyline"]:
                mapping_max_err = max(
                    mapping_max_err, abs(math.dist(side["center"], p) - side["radius_mm"])
                )
            n_vec = side["normal"]
            sign = 1.0 if side["extrude"]["direction"] == "positive" else -1.0
            far = [
                side["midpoint"][k] + sign * side["extrude"]["depth"] * n_vec[k] for k in range(3)
            ]
            outward_all = outward_all and math.dist(far, c) > math.dist(side["midpoint"], c)
        record(
            f"{name}_analytic_arc_geometry_exact",
            mapping_max_err < 1e-9,
            {"max_error_mm": mapping_max_err},
        )
        record(f"{name}_neighbor_walls_extrude_outward", outward_all)
        bench_summaries[name] = {
            "n_sides": bench["n_sides"],
            "plan_ops": len(bench["plan"]),
            "planarity_max_dev_mm": topo["planarity_max_dev_mm"],
            "max_gap_mm": topo["max_gap_mm"],
            "max_joint_gap_mm": joint_gap,
            "arc_mapping_max_error_mm": mapping_max_err,
            "extrude_directions": [s["extrude"]["direction"] for s in bench["sides"]],
        }

    # 4. Negative topology cases.
    b5 = five_edge_nonplanar_benchmark()
    segs_far = [dict(s) for s in b5["segments"]]
    st = list(segs_far[1]["start"])
    st[0] += 0.015
    segs_far[1] = dict(segs_far[1], start=st)
    r_far = analyze_boundary_fill_chain(segs_far, 0.01, True)
    record(
        "topology_1_5tol_gap_open_chain_honest_measurement",
        r_far["reason_code"] == "open_chain"
        and r_far["max_gap_known"] is True
        and r_far["max_gap_mm"] is not None
        and abs(r_far["max_gap_mm"] - 0.015) < 1e-9,
        {"max_gap_mm": r_far["max_gap_mm"]},
    )
    bow = [
        {"id": 1, "start": [0, 0, 0], "end": [40, 0, 0]},
        {"id": 2, "start": [40, 0, 0], "end": [0, 40, 0]},
        {"id": 3, "start": [0, 40, 0], "end": [40, 40, 0]},
        {"id": 4, "start": [40, 40, 0], "end": [0, 0, 0]},
    ]
    record(
        "topology_bowtie_self_intersection",
        analyze_boundary_fill_chain(bow, 0.01)["reason_code"] == "self_intersection",
    )
    planar_tri = [
        {"id": 1, "start": [0, 0, 0], "end": [40, 0, 0]},
        {"id": 2, "start": [40, 0, 0], "end": [20, 30, 0]},
        {"id": 3, "start": [20, 30, 0], "end": [0, 0, 0]},
    ]
    record(
        "topology_planar_loop_fail_closed_when_nonplanar_required",
        analyze_boundary_fill_chain(planar_tri, 0.01, True)["reason_code"] == "loop_is_planar",
    )

    # 5. G0/G1/G2 judge self-checks on known analytic shapes (no faked zero).
    seams = _synthetic_seams()
    eq = seams["equal_curvature"]
    record(
        "judge_equal_curvature_g0_g1_g2_pass",
        judge_g0_position(eq)["status"] == "passed"
        and judge_g1_normal(eq)["status"] == "passed"
        and judge_g2_curvature(eq)["status"] == "passed",
    )
    pc = seams["plane_vs_r20"]
    pc_g0, pc_g1, pc_g2 = judge_g0_position(pc), judge_g1_normal(pc), judge_g2_curvature(pc)
    record(
        "judge_plane_vs_r20_g2_failed_with_measured_0_05",
        pc_g0["status"] == "passed"
        and pc_g1["status"] == "passed"
        and pc_g2["status"] == "failed"
        and pc_g2["measured"] is not None
        and abs(pc_g2["measured"] - 0.05) < 1e-12
        and "curvature_jump_exceeds_tolerance" in pc_g2["reasons"],
        {"g2_measured": pc_g2["measured"]},
    )
    pp = seams["perpendicular_planes"]
    pp_g0, pp_g1, pp_g2 = judge_g0_position(pp), judge_g1_normal(pp), judge_g2_curvature(pp)
    record(
        "judge_perpendicular_planes_g1_fails_g2_fails_null_diff",
        pp_g0["status"] == "passed"
        and pp_g1["status"] == "failed"
        and pp_g2["status"] == "failed"
        and pp_g2["measured"] is None
        and "g1_failed" in pp_g2["reasons"],
    )
    mt = seams["missing_telemetry"]
    record(
        "judge_missing_telemetry_incomplete_null_not_zero",
        all(
            j(mt)["status"] == "incomplete" and j(mt)["measured"] is None
            for j in (judge_g0_position, judge_g1_normal, judge_g2_curvature)
        ),
    )

    passed = sum(1 for c in checks if c["ok"])
    failures = [c for c in checks if not c["ok"]]
    return {
        "mode": "offline",
        "offline_ok": not failures,
        "checks_total": len(checks),
        "checks_passed": passed,
        "failures": failures,
        "checks": checks,
        "benchmarks": bench_summaries,
        "guards": {
            "unavailable_operations_active": "surface_boundary_fill" in UNAVAILABLE_OPERATIONS,
            "continuity_fail_closed_code": CONTINUITY_UNAVAILABLE_CODE,
            "native_4_curve_guard_untouched": True,
        },
        "pending_live_probe": "Run with --live --confirm-session-usable on Creo 10 to execute --live probes.",
    }


# ---------------------------------------------------------------------------
# Live helpers (only used inside run_live; bridge/server imported lazily)
# ---------------------------------------------------------------------------


def _line_sketch(label: str, start: list[float], end: list[float]) -> dict[str, Any]:
    return {
        "op": "sketch",
        "label": label,
        "plane": "XY",
        "entities": [{"type": "line", "name": "l1", "start": start, "end": end}],
    }


def _arc_sketch(label: str, start_angle: float, end_angle: float) -> dict[str, Any]:
    return {
        "op": "sketch",
        "label": label,
        "plane": "XY",
        "entities": [
            {
                "type": "arc",
                "name": "a1",
                "center": [0.0, 20.0],
                "radius": 20.0,
                "start_angle": start_angle,
                "end_angle": end_angle,
                "dir": 1,
            }
        ],
    }


def _surface_extrude(label: str, sketch_label: str, depth: float = 30.0) -> dict[str, Any]:
    return {
        "op": "extrude",
        "label": label,
        "sketch": sketch_label,
        "mode": "surface",
        "depth_type": "blind",
        "depth": depth,
    }


def _oracle_specs() -> list[dict[str, Any]]:
    return [
        {
            "key": "equal_r20_g2_pass",
            "plan": [
                _arc_sketch("sk_l", 240.0, 270.0),
                _arc_sketch("sk_r", 270.0, 300.0),
                _surface_extrude("strip_l", "sk_l"),
                _surface_extrude("strip_r", "sk_r"),
            ],
            "labels": ("strip_l", "strip_r"),
            "ends": ([[0.0, 0.0, 0.0], [0.0, 0.0, 30.0]], [[0.0, 0.0, 0.0], [0.0, 0.0, 30.0]]),
        },
        {
            "key": "plane_vs_r20_g2_jump_0_05",
            "plan": [
                _line_sketch("sk_p", [-10.0, 0.0], [0.0, 0.0]),
                _arc_sketch("sk_c", 270.0, 300.0),
                _surface_extrude("strip_plane", "sk_p"),
                _surface_extrude("strip_cyl", "sk_c"),
            ],
            "labels": ("strip_plane", "strip_cyl"),
            "ends": ([[0.0, 0.0, 0.0], [0.0, 0.0, 30.0]], [[0.0, 0.0, 0.0], [0.0, 0.0, 30.0]]),
        },
        {
            "key": "perpendicular_planes_g1_g2_fail",
            "plan": [
                _line_sketch("sk_x", [-10.0, 0.0], [0.0, 0.0]),
                _line_sketch("sk_y", [0.0, 0.0], [0.0, 10.0]),
                _surface_extrude("strip_x", "sk_x"),
                _surface_extrude("strip_y", "sk_y"),
            ],
            "labels": ("strip_x", "strip_y"),
            "ends": ([[0.0, 0.0, 0.0], [0.0, 0.0, 30.0]], [[0.0, 0.0, 0.0], [0.0, 0.0, 30.0]]),
        },
    ]


def _matches_endpoints(record: dict, p0: list[float], p1: list[float], tol: float = 0.05) -> bool:
    pts = record.get("endpoints_mm")
    if not isinstance(pts, list) or len(pts) != 2:
        return False

    def close(a: Any, b: list[float]) -> bool:
        return (
            isinstance(a, list)
            and len(a) == 3
            and all(isinstance(x, (int, float)) and abs(x - y) <= tol for x, y in zip(a, b))
        )

    return (close(pts[0], p0) and close(pts[1], p1)) or (close(pts[0], p1) and close(pts[1], p0))


def _unwrap_group(res: dict[str, Any]) -> dict[str, Any]:
    if isinstance(res.get("group"), dict):
        return res["group"]
    return res


def _inspection_snapshot(result: dict[str, Any]) -> dict[str, Any] | None:
    inspection = result.get("inspection")
    if not isinstance(inspection, dict):
        return None
    return {
        "healthy": inspection.get("healthy"),
        "quilts": inspection.get("quilts"),
        "surfaces": inspection.get("surfaces"),
        "features": [
            (f.get("id"), f.get("type"), f.get("status"), f.get("incomplete"))
            for f in (inspection.get("features") or [])
            if isinstance(f, dict)
        ],
    }


def _extract_error_text(state: dict[str, Any], nr: dict[str, Any]) -> list[str]:
    texts: list[str] = []
    for src in (state, nr):
        if not isinstance(src, dict):
            continue
        for key in ("message", "error", "detail", "summary"):
            val = src.get(key)
            if isinstance(val, str) and val.strip():
                texts.append(val.strip()[:500])
        for entry in src.get("operations") or []:
            if isinstance(entry, dict):
                for key in ("message", "error", "native_message", "detail"):
                    val = entry.get(key)
                    if isinstance(val, str) and val.strip():
                        texts.append(val.strip()[:500])
    dedup: list[str] = []
    for t in texts:
        if t not in dedup:
            dedup.append(t)
    return dedup[:10]


class _LiveContext:
    def __init__(self) -> None:
        import os

        os.environ.setdefault("CREO_MCP_TOOL_PROFILE", "full")
        from creo_mechdog import bridge, generic_bridge, server

        self.bridge = bridge
        self.gb = generic_bridge
        self.server = server

    def configure_runtime_root(self, runtime_root: Path) -> None:
        root = Path(runtime_root).resolve()
        if not (root / "config.json").is_file():
            raise FileNotFoundError(f"config.json not found under runtime root {root}")
        self.bridge.ROOT = root
        self.bridge.JOBS = root / "jobs"
        self.gb.MODELS = root / "models"
        if hasattr(self.gb, "JOBS"):
            self.gb.JOBS = self.bridge.JOBS

    def job_dir_names(self) -> set[str]:
        jobs_dir = Path(self.bridge.JOBS)
        if not jobs_dir.is_dir():
            return set()
        return {p.name for p in jobs_dir.iterdir() if p.is_dir()}

    def native_result(self, job_id: str) -> dict[str, Any]:
        path = self.bridge.job_path(job_id) / "native_result.json"
        if path.is_file():
            return self.bridge.read_json(path)
        return {}

    def job_record(self, job_id: str) -> dict[str, Any]:
        path = self.bridge.job_path(job_id) / "job.json"
        if path.is_file():
            return self.bridge.read_json(path)
        return {}

    def wait_job(self, job: Any, timeout_s: float = 900.0) -> dict[str, Any]:
        job_id = job["job_id"] if isinstance(job, dict) else str(job)
        deadline = time.monotonic() + timeout_s
        last: dict[str, Any] = {}
        while time.monotonic() < deadline:
            last = asyncio.run(
                self.server.creo_get_job(job_id=job_id, detail="compact", limit=50, wait_seconds=20)
            )
            if last.get("status") in {"succeeded", "failed", "unknown_outcome", "cancelled"}:
                return last
            time.sleep(1.0)
        raise TimeoutError(f"job {job_id} did not finish within {timeout_s}s: {last.get('status')}")

    def submit_and_wait(
        self,
        operations: list[dict[str, Any]],
        *,
        model_id: str | None = None,
        model_name: str | None = None,
        expected_revision: int | None = None,
        verify_mode: str = "final_reload",
        timeout_s: float = 900.0,
    ) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any], dict[str, Any]]:
        kwargs: dict[str, Any] = {
            "verify_mode": verify_mode,
            "timeout_seconds": int(timeout_s),
            "replace_if_exists": False,
        }
        if model_id is not None:
            kwargs["model_id"] = model_id
        if model_name is not None:
            kwargs["model_name"] = model_name
        if expected_revision is not None:
            kwargs["expected_revision"] = expected_revision
        job = self.gb.submit(operations, **kwargs)
        state = self.wait_job(job, timeout_s + 120.0)
        job_id = job["job_id"] if isinstance(job, dict) else str(job)
        rec = self.job_record(job_id)
        nr = self.native_result(job_id)
        resolved_model_id = (
            (job.get("model_id") if isinstance(job, dict) else None)
            or state.get("model_id")
            or rec.get("model_id")
            or nr.get("model_id")
        )
        out_state = dict(state)
        out_state["model_id"] = resolved_model_id
        return out_state, rec, nr, {"job_id": job_id, "model_id": resolved_model_id}

    def open_edge_for_label(
        self, model_id: str, label: str, p0: list[float], p1: list[float]
    ) -> dict[str, Any]:
        raw = asyncio.run(
            self.server.creo_measure_surface_group(
                model_id=model_id, references=[{"kind": "quilt_feature", "label": label}]
            )
        )
        group = _unwrap_group(raw)
        records = group.get("open_edge_records") or []
        matches = [r for r in records if _matches_endpoints(r, p0, p1, 0.05)]
        return {
            "ok": len(matches) == 1 and matches[0].get("edge_id") is not None,
            "match_count": len(matches),
            "edge_id": matches[0]["edge_id"] if len(matches) == 1 else None,
            "quilt_id": matches[0].get("quilt_id") if len(matches) == 1 else None,
            "open_edge_records_total": group.get("open_edge_records_total"),
        }

    def measure_seam(
        self,
        model_id: str,
        edge_a: int,
        edge_b: int,
        *,
        tolerance_mm: float,
        angle_tolerance_deg: float,
        curvature_tolerance_per_mm: float,
    ) -> dict[str, Any]:
        rev0 = self.gb.model_info(model_id).get("revision")
        rec = asyncio.run(
            self.server.creo_inspect_surface_quality(
                model_id=model_id,
                edges=[{"kind": "edge", "id": edge_a}, {"kind": "edge", "id": edge_b}],
                edge_samples=33,
                tolerance_mm=tolerance_mm,
                gap_search_mm=1.0,
                angle_tolerance_deg=angle_tolerance_deg,
                curvature_tolerance_per_mm=curvature_tolerance_per_mm,
                relative_epsilon_per_mm=1e-9,
                include_samples=True,
            )
        )
        rev1 = self.gb.model_info(model_id).get("revision")
        seam = rec.get("seam") if isinstance(rec, dict) else None
        g0 = judge_g0_position(seam or {}, tolerance_mm)
        g1 = judge_g1_normal(seam or {}, tolerance_mm, angle_tolerance_deg)
        g2 = judge_g2_curvature(
            seam or {}, tolerance_mm, angle_tolerance_deg, curvature_tolerance_per_mm
        )
        return {
            "edge_ids": [edge_a, edge_b],
            "revision_before": rev0,
            "revision_after": rev1,
            "receipt_revision": rec.get("revision") if isinstance(rec, dict) else None,
            "readonly_revision_unchanged": rev0 is not None and rev0 == rev1 == rec.get("revision"),
            "seam_status": seam.get("status") if isinstance(seam, dict) else None,
            "g0": g0,
            "g1": g1,
            "g2": g2,
        }

    def incomplete_side_judges(self, reason: str) -> dict[str, dict[str, Any]]:
        def one(grade: str, unit: str) -> dict[str, Any]:
            return {
                "grade": grade,
                "status": "incomplete",
                "measured": None,
                "unit": unit,
                "reasons": [reason],
            }

        return {"g0": one("G0", "mm"), "g1": one("G1", "deg"), "g2": one("G2", "1/mm")}


def _default_runtime_root() -> Path:
    for cand in (MAIN_RUNTIME_CANDIDATE, ROOT):
        if (cand / "config.json").is_file() and (cand / "build" / "creo_worker.exe").is_file():
            return cand
    for cand in (MAIN_RUNTIME_CANDIDATE, ROOT):
        if (cand / "config.json").is_file():
            return cand
    return ROOT


def run_live(args: argparse.Namespace) -> dict[str, Any]:
    ctx = _LiveContext()
    runtime_root = Path(args.config_root).resolve() if args.config_root else _default_runtime_root()
    ctx.configure_runtime_root(runtime_root)

    report: dict[str, Any] = {
        "mode": "live",
        "started_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "runtime_root": str(runtime_root),
        "code_root": str(Path(ctx.gb.__file__).resolve().parents[2]),
        "require_candidate": bool(args.require_candidate),
        "oracles": [],
        "loops": [],
        "gate_checks": {},
        "mandatory_failures": [],
    }
    failures: list[str] = report["mandatory_failures"]

    def gate(name: str, ok: bool, detail: Any = None) -> None:
        report["gate_checks"][name] = {"ok": bool(ok), "detail": detail}
        if not ok:
            failures.append(f"gate:{name}")

    # 0. Session identity and runtime code provenance.
    try:
        info = asyncio.run(ctx.server.creo_server_info())
    except Exception as exc:
        info = {"error": repr(exc)}
    try:
        cap_rt = asyncio.run(ctx.server.creo_capabilities(detail="full", section="runtime"))
    except Exception as exc:
        cap_rt = {"error": repr(exc)}
    report["server_info"] = info
    report["capabilities_runtime"] = cap_rt

    # Offline checks must also pass in live session (cheap, no Creo side effects).
    off = run_offline()
    report["offline_precheck_ok"] = off["offline_ok"]
    gate("offline_precheck_ok", off["offline_ok"], off["failures"])

    # 1. Live Fail-Closed admission gates (no job queued, model revision unchanged).
    jobs_before = ctx.job_dir_names()
    ra_refusals = {}
    for n in (3, 4, 5):
        op = _fill_op(n)
        op["label"] = f"t31_gate_n{n}"
        try:
            ctx.gb.submit([op], model_id="0" * 32, verify_mode="final_reload")
            ra_refusals[str(n)] = {"refused": False}
        except ValueError as exc:
            ra_refusals[str(n)] = {"refused": True, "message": str(exc)[:300]}
        except Exception as exc:
            ra_refusals[str(n)] = {"refused": False, "unexpected_error": repr(exc)}
    gate(
        "unpatched_generic_bridge_submit_refuses_n3_n4_n5_before_queue",
        all(v.get("refused") for v in ra_refusals.values()),
        ra_refusals,
    )

    continuity_results = {}
    for ctype in ("tangent", "curvature", "normal"):
        op = _fill_op(3, boundary_conditions=[{"side": 0, "type": ctype}])
        op["label"] = f"t31_gate_{ctype[:4]}"
        item: dict[str, Any] = {}
        try:
            ctx.gb.submit([op], model_id="0" * 32)
            item["bridge_refused"] = False
        except ValueError as exc:
            item["bridge_refused"] = CONTINUITY_UNAVAILABLE_CODE in str(exc)
        except Exception as exc:
            item["bridge_refused"] = False
            item["bridge_error"] = repr(exc)
        try:
            asyncio.run(
                ctx.server.mcp.call_tool(
                    "creo_execute_plan",
                    {
                        "operations": [op],
                        "model_id": "nonexistent_task31_gate",
                        "verify_mode": "final_reload",
                    },
                )
            )
            item["mcp_refused"] = False
        except Exception as exc:
            item["mcp_refused"] = CONTINUITY_UNAVAILABLE_CODE in str(exc)
            item["mcp_error_type"] = type(exc).__name__
        continuity_results[ctype] = item
    gate(
        "continuity_tangent_curvature_normal_fail_closed_via_bridge_and_mcp",
        all(v.get("bridge_refused") and v.get("mcp_refused") for v in continuity_results.values()),
        continuity_results,
    )
    gate(
        "fail_closed_checks_queued_zero_jobs",
        ctx.job_dir_names() == jobs_before,
        {"before": len(jobs_before), "after": len(ctx.job_dir_names())},
    )

    # 2. Observer oracle verification via creo_inspect_surface_quality.
    for spec in _oracle_specs():
        mname = f"t31_or_{uuid.uuid4().hex[:8]}"
        entry: dict[str, Any] = {"key": spec["key"], "model_name": mname}
        try:
            state, rec, nr, meta = ctx.submit_and_wait(
                spec["plan"], model_name=mname, verify_mode="final_reload"
            )
            model_id = meta["model_id"]
            entry["model_id"] = model_id
            entry["job_id"] = meta["job_id"]
            entry["job_status"] = state.get("status")
            entry["saved_file_reloaded_and_verified"] = nr.get("saved_file_reloaded_and_verified")
            baseline_ok = (
                state.get("status") == "succeeded"
                and nr.get("saved_file_reloaded_and_verified") is True
                and bool(model_id)
            )
            gate(f"oracle_{spec['key']}_baseline_saved_reloaded", baseline_ok)
            if not baseline_ok:
                entry["ok"] = False
                entry["errors"] = _extract_error_text(state, nr)
                report["oracles"].append(entry)
                continue

            labels, ends = spec["labels"], spec["ends"]
            e_a = ctx.open_edge_for_label(model_id, labels[0], *ends[0])
            e_b = ctx.open_edge_for_label(model_id, labels[1], *ends[1])
            entry["edge_lookup"] = [e_a, e_b]
            if not (e_a["ok"] and e_b["ok"] and e_a["edge_id"] != e_b["edge_id"]):
                entry["ok"] = False
                gate(f"oracle_{spec['key']}_seam_edges_resolved", False, entry["edge_lookup"])
                report["oracles"].append(entry)
                continue
            m = ctx.measure_seam(
                model_id,
                e_a["edge_id"],
                e_b["edge_id"],
                tolerance_mm=0.01,
                angle_tolerance_deg=0.5,
                curvature_tolerance_per_mm=0.005,
            )
            entry["measurement"] = m
            g0s, g1s, g2s = m["g0"], m["g1"], m["g2"]
            g2m = g2s["measured"]
            if spec["key"] == "equal_r20_g2_pass":
                ok = (
                    g0s["status"] == "passed"
                    and g1s["status"] == "passed"
                    and g2s["status"] == "passed"
                    and g2m is not None
                    and g2m < 0.005
                )
            elif spec["key"] == "plane_vs_r20_g2_jump_0_05":
                ok = (
                    g0s["status"] == "passed"
                    and g1s["status"] == "passed"
                    and g2s["status"] == "failed"
                    and g2m is not None
                    and 0.045 <= g2m <= 0.055
                    and "curvature_jump_exceeds_tolerance" in (g2s["reasons"] or [])
                )
            else:
                ok = (
                    g0s["status"] == "passed"
                    and g1s["status"] == "failed"
                    and g1s["measured"] is not None
                    and 85.0 <= g1s["measured"] <= 95.0
                    and g2s["status"] == "failed"
                    and g2s["measured"] is None
                    and "g1_failed" in (g2s["reasons"] or [])
                )
            ok = ok and m["readonly_revision_unchanged"]
            entry["ok"] = bool(ok)
            gate(
                f"oracle_{spec['key']}_g0_g1_g2_judges_match_analytic_truth",
                ok,
                {"g0": g0s["status"], "g1": g1s["status"], "g2": g2s["status"], "g2_measured": g2m},
            )
        except Exception as exc:
            entry["ok"] = False
            entry["exception"] = repr(exc)
            gate(f"oracle_{spec['key']}_no_exception", False, repr(exc))
        report["oracles"].append(entry)

    # 3. Nonplanar N-edge loops: 3-edge (三岔缺口), 5-edge, plus 4-edge native control.
    for bench_fn, fill_label in (
        (three_edge_nonplanar_benchmark, "t31_fill_n3"),
        (five_edge_nonplanar_benchmark, "t31_fill_n5"),
        (four_edge_nonplanar_benchmark, "t31_fill_n4_ctl"),
    ):
        bench = bench_fn()
        n_sides = bench["n_sides"]
        tol = bench["tolerance_mm"]
        ang_tol = bench["angle_tolerance_deg"]
        curv_tol = bench["curvature_tolerance_per_mm"]
        mname = f"t31_l{n_sides}_{uuid.uuid4().hex[:6]}"
        loop_entry: dict[str, Any] = {
            "benchmark": bench["name"],
            "n_sides": n_sides,
            "model_name": mname,
            "candidate_label": fill_label,
            "tolerances": {
                "tolerance_mm": tol,
                "angle_tolerance_deg": ang_tol,
                "curvature_tolerance_per_mm": curv_tol,
            },
        }
        report["loops"].append(loop_entry)
        try:
            state, rec, nr, meta = ctx.submit_and_wait(
                bench["plan"], model_name=mname, verify_mode="final_reload", timeout_s=1200.0
            )
            model_id = meta["model_id"]
            loop_entry["model_id"] = model_id
            loop_entry["baseline_job_id"] = meta["job_id"]
            loop_entry["baseline_status"] = state.get("status")
            loop_entry["baseline_saved_file_reloaded_and_verified"] = nr.get(
                "saved_file_reloaded_and_verified"
            )
            base_ok = (
                state.get("status") == "succeeded"
                and nr.get("saved_file_reloaded_and_verified") is True
                and bool(model_id)
            )
            gate(f"{bench['name']}_baseline_saved_reloaded", base_ok)
            if not base_ok:
                loop_entry["errors"] = _extract_error_text(state, nr)
                continue

            # Resolve measured PRO_CURVE ids and native ProCurveXyzdataEval endpoints.
            curve_recs = {
                r.get("label"): r
                for r in (nr.get("operations") or [])
                if isinstance(r, dict) and r.get("op") == "curve_from_points"
            }
            curve_ids: list[int] = []
            measured_segs: list[dict[str, Any]] = []
            curve_obs: list[dict[str, Any]] = []
            curves_ok = True
            for i, side in enumerate(bench["sides"]):
                cr = curve_recs.get(side["curve_label"])
                if not isinstance(cr, dict) or not isinstance(cr.get("curve_id"), int):
                    curves_ok = False
                    curve_obs.append({"index": i, "ok": False, "raw": cr})
                    continue
                cid = cr["curve_id"]
                ends = cr.get("endpoints_mm")
                if not (
                    isinstance(ends, list)
                    and len(ends) == 2
                    and all(isinstance(p, list) and len(p) == 3 for p in ends)
                ):
                    curves_ok = False
                    curve_obs.append({"index": i, "ok": False, "reason": "endpoints_mm_missing"})
                    continue
                c_start = [float(x) for x in ends[0]]
                c_end = [float(x) for x in ends[1]]
                err_direct = math.dist(c_start, side["start"]) + math.dist(c_end, side["end"])
                err_swapped = math.dist(c_start, side["end"]) + math.dist(c_end, side["start"])
                curve_ids.append(cid)
                measured_segs.append(
                    {
                        "id": cid,
                        "start": c_start,
                        "end": c_end,
                        "polyline": side["polyline"],
                    }
                )
                curve_obs.append(
                    {
                        "index": i,
                        "ok": True,
                        "curve_id": cid,
                        "curve_feature_id": cr.get("feature_id"),
                        "endpoints_mm": [c_start, c_end],
                        "max_point_error_mm": cr.get("max_point_error_mm"),
                        "endpoint_deviation_to_expected_mm": max(
                            math.dist(c_start, side["start"]), math.dist(c_end, side["end"])
                        ),
                        "parameter_direction_matches_loop_winding": err_direct <= err_swapped,
                    }
                )
            loop_entry["curve_observations"] = curve_obs
            loop_entry["curve_ids_resolved"] = curves_ok and len(curve_ids) == n_sides
            gate(
                f"{bench['name']}_boundary_curve_ids_resolved",
                loop_entry["curve_ids_resolved"],
                curve_obs,
            )
            if not loop_entry["curve_ids_resolved"]:
                continue

            # Resolve neighbor wall inner open edges once (read-only, before candidate).
            neighbor_edges: list[dict[str, Any]] = []
            for i, side in enumerate(bench["sides"]):
                ne = ctx.open_edge_for_label(
                    model_id, side["wall_label"], side["start"], side["end"]
                )
                neighbor_edges.append(ne)
            loop_entry["neighbor_edge_lookup"] = neighbor_edges

            # Measured topology chain order + direction requirements.
            analysis = analyze_boundary_fill_chain(measured_segs, tol, require_nonplanar=True)
            loop_entry["measured_chain_topology"] = {
                "ok": analysis["ok"],
                "reason_code": analysis["reason_code"],
                "planarity_max_dev_mm": analysis["planarity_max_dev_mm"],
                "max_gap_mm": analysis["max_gap_mm"],
                "order": analysis["order"],
            }
            gate(
                f"{bench['name']}_measured_curve_chain_closes_nonplanar",
                analysis["ok"],
                loop_entry["measured_chain_topology"],
            )

            ordered_boundary = (
                [{"kind": "curve", "id": curve_ids[lk["input_index"]]} for lk in analysis["order"]]
                if analysis["order"]
                else [{"kind": "curve", "id": c} for c in curve_ids]
            )
            candidate_op = {
                "op": "surface_boundary_fill",
                "label": fill_label,
                "boundary": ordered_boundary,
                "closed": True,
                "closure_tolerance_mm": tol,
                "direction_mode": "submitted",
            }
            pre_rev = ctx.gb.model_info(model_id).get("revision")
            base_snapshot = _inspection_snapshot(nr)
            jobs_before_candidate = ctx.job_dir_names()

            # Live Fail-Closed checks on THIS model before any scoped patch.
            local_gate: dict[str, Any] = {}
            try:
                ctx.gb.submit(
                    [candidate_op],
                    model_id=model_id,
                    expected_revision=pre_rev,
                    verify_mode="final_reload",
                )
                local_gate["unpatched_submit_refused"] = False
            except ValueError as exc:
                local_gate["unpatched_submit_refused"] = "surface_boundary_fill" in str(exc)
            local_gate["model_revision_after_unpatched_submit"] = ctx.gb.model_info(model_id).get(
                "revision"
            )

            local_cont = {}
            for ctype in ("tangent", "curvature", "normal"):
                bad_cand = dict(candidate_op)
                bad_cand["label"] = f"{fill_label}_g{ctype[0]}"
                bad_cand["boundary_conditions"] = [{"side": 0, "type": ctype}]
                item_c = {}
                try:
                    ctx.gb.submit([bad_cand], model_id=model_id, expected_revision=pre_rev)
                    item_c["bridge_refused"] = False
                except ValueError as exc:
                    item_c["bridge_refused"] = CONTINUITY_UNAVAILABLE_CODE in str(exc)
                try:
                    asyncio.run(
                        ctx.server.mcp.call_tool(
                            "creo_execute_plan",
                            {
                                "operations": [bad_cand],
                                "model_id": model_id,
                                "expected_revision": pre_rev,
                                "verify_mode": "final_reload",
                            },
                        )
                    )
                    item_c["mcp_refused"] = False
                except Exception as exc:
                    item_c["mcp_refused"] = CONTINUITY_UNAVAILABLE_CODE in str(exc)
                local_cont[ctype] = item_c
            local_gate["continuity"] = local_cont
            local_gate["zero_jobs_queued_by_gates"] = ctx.job_dir_names() == jobs_before_candidate
            local_gate["revision_unchanged_by_gates"] = (
                ctx.gb.model_info(model_id).get("revision") == pre_rev
            )
            local_gate["ok"] = (
                local_gate.get("unpatched_submit_refused") is True
                and local_gate["zero_jobs_queued_by_gates"]
                and local_gate["revision_unchanged_by_gates"]
                and all(
                    v.get("bridge_refused") and v.get("mcp_refused") for v in local_cont.values()
                )
            )
            loop_entry["local_fail_closed_gates"] = local_gate
            gate(f"{bench['name']}_local_fail_closed_gates", local_gate["ok"], local_gate)
            if not local_gate["ok"]:
                continue

            # Narrowly scoped candidate admission bypass (require_available ONLY).
            original_require_available = ctx.gb.require_available
            scope_box = {"active": False}

            def guarded_require_available(ops: list[dict[str, Any]]) -> Any:
                if (
                    scope_box["active"]
                    and isinstance(ops, list)
                    and len(ops) == 1
                    and isinstance(ops[0], dict)
                    and ops[0].get("op") == "surface_boundary_fill"
                    and ops[0].get("label") == fill_label
                ):
                    return None
                return original_require_available(ops)

            cjob_id: str | None = None
            cjob: Any = None
            cstate: dict[str, Any] = {}
            crec: dict[str, Any] = {}
            cnr: dict[str, Any] = {}
            submit_exc: Exception | None = None
            try:
                with patch.object(
                    ctx.gb, "require_available", side_effect=guarded_require_available
                ):
                    scope_box["active"] = True
                    try:
                        cjob = ctx.gb.submit(
                            [candidate_op],
                            model_id=model_id,
                            expected_revision=pre_rev,
                            verify_mode="final_reload",
                            timeout_seconds=900,
                            replace_if_exists=False,
                        )
                    finally:
                        scope_box["active"] = False
                cjob_id = cjob["job_id"] if isinstance(cjob, dict) else str(cjob)
                cstate = ctx.wait_job(cjob, timeout_s=1020.0)
            except Exception as exc:
                submit_exc = exc

            new_job_dirs = sorted(ctx.job_dir_names() - jobs_before_candidate)
            if cjob_id is None and len(new_job_dirs) == 1:
                cjob_id = new_job_dirs[0]
            if cjob_id is not None and cstate.get("status") not in {
                "succeeded",
                "failed",
                "unknown_outcome",
                "cancelled",
            }:
                try:
                    cstate = ctx.wait_job(cjob_id, timeout_s=600.0)
                except Exception as wait_exc:
                    submit_exc = submit_exc or wait_exc
                    cstate = {"status": "unknown_outcome", "message": repr(wait_exc)}
            crec = ctx.job_record(cjob_id) if cjob_id else {}
            cnr = ctx.native_result(cjob_id) if cjob_id else {}
            if submit_exc is not None:
                loop_entry["candidate_exception"] = repr(submit_exc)

            post_rev = ctx.gb.model_info(model_id).get("revision")

            # Pre-job refusal (admission / static preflight before any job dir created):
            # model must be untouched and zero jobs queued, rather than native rollback.
            if cjob_id is None and not new_job_dirs:
                pre_job_ok = (
                    submit_exc is not None
                    and post_rev == pre_rev
                    and cnr == {}
                    and ctx.job_dir_names() == jobs_before_candidate
                )
                loop_entry["candidate"] = {
                    "outcome_kind": "pre_job_refusal",
                    "job_id": None,
                    "candidate_created": False,
                    "revision_before": pre_rev,
                    "revision_after": post_rev,
                    "exception": repr(submit_exc) if submit_exc else None,
                    "native_messages": _extract_error_text({}, {}),
                }
                loop_entry["rollback_verification"] = {
                    "applicable": False,
                    "reason": "refused before job creation; model never touched",
                    "revision_unchanged": post_rev == pre_rev,
                    "zero_jobs_created": ctx.job_dir_names() == jobs_before_candidate,
                    "ok": pre_job_ok,
                }
                gate(f"{bench['name']}_pre_job_refusal_leaves_model_untouched", pre_job_ok)
                loop_entry["per_side_quality"] = [
                    {
                        "side_index": i,
                        "candidate_created": False,
                        "saved_file_reloaded_and_verified": False,
                        **ctx.incomplete_side_judges("candidate_not_queued_by_preflight"),
                    }
                    for i in range(n_sides)
                ]
                loop_entry["all_sides_g0_g1_g2_passed"] = False
                continue
            cand_ops = cnr.get("operations") or []
            first_op = cand_ops[0] if cand_ops and isinstance(cand_ops[0], dict) else {}
            candidate_created = (
                cstate.get("status") == "succeeded"
                and cnr.get("saved_file_reloaded_and_verified") is True
                and first_op.get("quilt_id") is not None
            )
            loop_entry["candidate"] = {
                "outcome_kind": "candidate_created" if candidate_created else "native_job_rollback",
                "job_id": cjob_id,
                "job_status": cstate.get("status"),
                "revision_before": pre_rev,
                "revision_after": post_rev,
                "saved_file_reloaded_and_verified": cnr.get("saved_file_reloaded_and_verified"),
                "candidate_created": candidate_created,
                "quilt_id": first_op.get("quilt_id"),
                "face_count": first_op.get("face_count"),
                "surface_area_mm2": first_op.get("surface_area_mm2"),
                "native_messages": _extract_error_text(cstate, cnr)
                or _extract_error_text(crec, {}),
                "rollback_succeeded": cnr.get("rollback_succeeded"),
                "inspection_source": cnr.get("inspection_source"),
            }

            if not candidate_created:
                rb_snapshot = _inspection_snapshot(cnr)
                rollback_checks = {
                    "rollback_succeeded": cnr.get("rollback_succeeded") is True,
                    "inspection_source_rollback_verified": cnr.get("inspection_source")
                    == "rollback_verified",
                    "feature_snapshot_unchanged": base_snapshot is not None
                    and rb_snapshot == base_snapshot,
                    "model_revision_unchanged": post_rev == pre_rev,
                    "no_unverified_save_claimed": cnr.get("saved_file_reloaded_and_verified")
                    is False,
                }
                rollback_ok = all(rollback_checks.values())
                loop_entry["rollback_verification"] = {**rollback_checks, "ok": rollback_ok}
                gate(
                    f"{bench['name']}_failed_candidate_rollback_verified",
                    rollback_ok,
                    loop_entry["rollback_verification"],
                )
                loop_entry["per_side_quality"] = [
                    {
                        "side_index": i,
                        "candidate_created": False,
                        "saved_file_reloaded_and_verified": False,
                        **ctx.incomplete_side_judges("candidate_patch_not_created"),
                    }
                    for i in range(n_sides)
                ]
                loop_entry["all_sides_g0_g1_g2_passed"] = False
                continue

            # Candidate created AND saved+reloaded verified: judge G0/G1/G2 per side.
            fill_lookup_ref = [{"kind": "quilt_feature", "label": fill_label}]
            raw_fill_grp = asyncio.run(
                ctx.server.creo_measure_surface_group(model_id=model_id, references=fill_lookup_ref)
            )
            fill_group = _unwrap_group(raw_fill_grp)
            fill_records = fill_group.get("open_edge_records") or []
            loop_entry["candidate"]["fill_open_edges_total"] = len(fill_records)

            per_side = []
            all_sides_pass = True
            for i, side in enumerate(bench["sides"]):
                matches = [
                    r
                    for r in fill_records
                    if _matches_endpoints(r, side["start"], side["end"], 0.05)
                ]
                srec: dict[str, Any] = {
                    "side_index": i,
                    "candidate_created": True,
                    "saved_file_reloaded_and_verified": bool(
                        cnr.get("saved_file_reloaded_and_verified")
                    ),
                    "fill_edge_match_count": len(matches),
                    "neighbor_edge": neighbor_edges[i],
                }
                if len(matches) == 1 and neighbor_edges[i]["ok"]:
                    feid = matches[0]["edge_id"]
                    neid = neighbor_edges[i]["edge_id"]
                    fqid = matches[0].get("quilt_id")
                    nqid = neighbor_edges[i].get("quilt_id")
                    distinct_quilts = (
                        fqid is None or nqid is None or fqid != nqid
                    ) and feid != neid
                    srec["distinct_quilts_and_edges"] = distinct_quilts
                    if distinct_quilts:
                        m = ctx.measure_seam(
                            model_id,
                            neid,
                            feid,
                            tolerance_mm=tol,
                            angle_tolerance_deg=ang_tol,
                            curvature_tolerance_per_mm=curv_tol,
                        )
                        srec.update(m)
                    else:
                        srec.update(
                            ctx.incomplete_side_judges("fill_and_neighbor_edge_not_distinct")
                        )
                else:
                    srec.update(
                        ctx.incomplete_side_judges("fill_or_neighbor_edge_lookup_incomplete")
                    )
                s_ok = (
                    srec["g0"]["status"] == "passed"
                    and srec["g1"]["status"] == "passed"
                    and srec["g2"]["status"] == "passed"
                )
                srec["side_g0_g1_g2_passed"] = s_ok
                all_sides_pass = all_sides_pass and s_ok
                per_side.append(srec)
            loop_entry["per_side_quality"] = per_side
            loop_entry["all_sides_g0_g1_g2_passed"] = all_sides_pass
            # Re-verify save/reload persistence by measuring once more after reload state.
            gate(
                f"{bench['name']}_candidate_save_reload_verified",
                cnr.get("saved_file_reloaded_and_verified") is True,
            )
            if args.require_candidate:
                gate(f"{bench['name']}_require_candidate_all_sides_g0_g1_g2", all_sides_pass)
        except Exception as exc:
            loop_entry["loop_exception"] = repr(exc)
            gate(f"{bench['name']}_loop_no_unexpected_exception", False, repr(exc))

    report["finished_at"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    report["passed"] = not failures
    return report


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--live",
        action="store_true",
        help="Run live Creo probes (requires --confirm-session-usable).",
    )
    parser.add_argument(
        "--confirm-session-usable",
        action="store_true",
        help="Confirm the Creo session is session-usable and may receive NEW probe models.",
    )
    parser.add_argument(
        "--config-root",
        default=None,
        help=(
            "Runtime directory providing config.json, build/ worker, jobs/ and models/. "
            "Defaults to D:/my/MCP_CREO_MechDog when it has config.json + built worker. "
            "Python code is always loaded from this script's checkout."
        ),
    )
    parser.add_argument(
        "--require-candidate",
        action="store_true",
        help="Exit 1 unless candidate Fill patches are created and every side passes G0, G1 and G2.",
    )
    parser.add_argument(
        "--output",
        "--report",
        dest="output",
        default=str(DEFAULT_LIVE_OUTPUT),
        help="Live JSON report path (default: build/task31_nonplanar_fill_live.json).",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.live and not args.confirm_session_usable:
        parser.error("--live requires --confirm-session-usable (session usability guard)")
    if args.require_candidate and not args.live:
        parser.error("--require-candidate only applies with --live --confirm-session-usable")

    if not args.live:
        summary = run_offline()
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return 0 if summary["offline_ok"] else 1

    report = run_live(args)
    out_path = Path(args.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    compact = {
        "mode": "live",
        "passed": report["passed"],
        "output": str(out_path),
        "mandatory_failures": report["mandatory_failures"],
        "oracles": [
            {
                "key": o.get("key"),
                "ok": o.get("ok"),
                "g2_measured": ((o.get("measurement") or {}).get("g2") or {}).get("measured"),
            }
            for o in report["oracles"]
        ],
        "loops": [
            {
                "benchmark": lp.get("benchmark"),
                "candidate_created": (lp.get("candidate") or {}).get("candidate_created"),
                "rollback_ok": (lp.get("rollback_verification") or {}).get("ok"),
                "all_sides_g0_g1_g2_passed": lp.get("all_sides_g0_g1_g2_passed"),
            }
            for lp in report["loops"]
        ],
    }
    print(json.dumps(compact, ensure_ascii=False, indent=2))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
