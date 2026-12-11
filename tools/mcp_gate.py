"""DEV-125: Automated Creo MCP geometry regression and stage-timing gate.

Default mode is strictly offline (zero Creo calls): validates IR admission
rejection, semantic_ref compilation, and native.log stage timing parsing.
Pass ``--live --confirm-session-usable`` to run the live Creo geometry & timing
benchmark suite and optionally save results with ``--output <path>``.
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
import time
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from creo_mechdog import bridge, generic_bridge  # noqa: E402
from creo_mechdog.ir_compiler import IRValidationError, compile_ir  # noqa: E402

_STAGE_RE = re.compile(r"^STAGE\s+name=(\S+)\s+elapsed_ms=(\d+)\s+since_start_ms=(\d+)\s+ts=(\d+)")
_PROGRESS_RE = re.compile(
    r"^PROGRESS\s+index=(\d+)\s+total=(\d+)\s+op=(\S+)\s+label=(\S+)\s+state=(\S+)\s+elapsed_ms=(\d+)\s+since_start_ms=(\d+)\s+ts=(\d+)"
)
_INSPECT_RE = re.compile(r"^INSPECT_SUMMARY\b.*?\belapsed_ms=(\d+)")


def _parse_iso_ms(ts: str | None) -> int | None:
    if not ts or not isinstance(ts, str):
        return None
    try:
        dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
        return int(round(dt.timestamp() * 1000))
    except ValueError:
        return None


def parse_native_log_timings(
    native_log_text: str,
    *,
    job_created_at: str | None = None,
    job_finished_at: str | None = None,
    native_timings: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Extract per-stage millisecond timings from native.log and job timestamps."""
    stages: dict[str, dict[str, int]] = {}
    first_ts: int | None = None
    first_since_start: int | None = None
    solve_ms = 0
    inspect_ms_list: list[int] = []
    daemon_reused = False

    for raw_line in native_log_text.splitlines():
        line = raw_line.strip()
        if line == "DAEMON_CONNECTION_REUSED=1":
            daemon_reused = True
        m_stage = _STAGE_RE.match(line)
        if m_stage:
            name = m_stage.group(1)
            elapsed = int(m_stage.group(2))
            since_start = int(m_stage.group(3))
            ts = int(m_stage.group(4))
            stages[name] = {
                "elapsed_ms": elapsed,
                "since_start_ms": since_start,
                "ts": ts,
            }
            if first_ts is None:
                first_ts = ts
                first_since_start = since_start
            continue
        m_prog = _PROGRESS_RE.match(line)
        if m_prog and m_prog.group(5) == "done":
            solve_ms += int(m_prog.group(6))
            continue
        m_insp = _INSPECT_RE.match(line)
        if m_insp:
            inspect_ms_list.append(int(m_insp.group(1)))

    created_ms = _parse_iso_ms(job_created_at)
    finished_ms = _parse_iso_ms(job_finished_at)
    total_job_ms = (
        max(0, finished_ms - created_ms)
        if (created_ms is not None and finished_ms is not None)
        else None
    )

    launch_ms: int | None = None
    if created_ms is not None and first_ts is not None and first_since_start is not None:
        native_start_ts = first_ts - first_since_start
        launch_ms = max(0, native_start_ts - created_ms)

    connect_ms: int | None = None
    if isinstance(native_timings, dict) and isinstance(
        native_timings.get("connect_ms"), (int, float)
    ):
        connect_ms = int(round(native_timings["connect_ms"]))
    elif "connected" in stages:
        connect_ms = stages["connected"]["elapsed_ms"]
    elif daemon_reused:
        connect_ms = 0

    verify_save_reload_ms: int | None = None
    if "verify_model_start" in stages and "verify_model_preview" in stages:
        verify_save_reload_ms = max(
            0,
            stages["verify_model_preview"]["since_start_ms"]
            - stages["verify_model_start"]["since_start_ms"],
        )

    preview_and_finish_ms: int | None = None
    if finished_ms is not None and "verify_model_preview" in stages:
        preview_and_finish_ms = max(0, finished_ms - stages["verify_model_preview"]["ts"])

    out: dict[str, Any] = {
        "daemon_reused": daemon_reused
        or bool(isinstance(native_timings, dict) and native_timings.get("daemon_reused")),
        "launch_ms": launch_ms,
        "connect_ms": connect_ms,
        "solve_ms": solve_ms
        if solve_ms > 0
        else (
            int(round(native_timings["solve_ms"]))
            if isinstance(native_timings, dict)
            and isinstance(native_timings.get("solve_ms"), (int, float))
            else 0
        ),
        "verify_save_reload_ms": verify_save_reload_ms,
        "preview_and_finish_ms": preview_and_finish_ms,
        "inspect_calls": len(inspect_ms_list),
        "inspect_total_ms": sum(inspect_ms_list),
        "total_job_ms": total_job_ms,
    }
    if isinstance(native_timings, dict):
        for key in ("preview_ms", "native_total_ms"):
            if isinstance(native_timings.get(key), (int, float)):
                out[key] = int(round(native_timings[key]))
    return out


def run_offline_gate() -> dict[str, Any]:
    """Zero-side-effect offline checks for IR admission, semantic_ref, and timing parser."""
    checks: list[dict[str, Any]] = []

    # 1. Missing units must fail offline with native_called=False
    bad_units = {
        "schema_version": "creo-ir/1.0",
        "nodes": [{"id": "b1", "type": "box", "width": 50, "depth": 30, "height": 10}],
    }
    try:
        compile_ir(bad_units)
        raise AssertionError("Expected IRValidationError for missing units")
    except IRValidationError as exc:
        assert exc.code == "IR_INVALID_UNITS", exc.code
        assert exc.payload.get("native_called") is False
        checks.append({"name": "ir_reject_missing_units", "passed": True, "code": exc.code})

    # 2. Forward reference must fail offline
    bad_forward = {
        "schema_version": "creo-ir/1.0",
        "units": "mm",
        "nodes": [
            {"id": "ext1", "type": "extrude", "sketch": "sk_later", "depth": 10},
            {
                "id": "sk_later",
                "type": "sketch",
                "plane": "XY",
                "entities": [{"type": "rectangle", "width": 20, "height": 20}],
            },
        ],
    }
    try:
        compile_ir(bad_forward)
        raise AssertionError("Expected IRValidationError for forward reference")
    except IRValidationError as exc:
        assert exc.payload.get("native_called") is False
        checks.append({"name": "ir_reject_forward_ref", "passed": True, "code": exc.code})

    # 3. Valid IR with semantic_ref compiles deterministically
    valid_ir = {
        "schema_version": "creo-ir/1.0",
        "units": "mm",
        "model_name": "gate_offline_box",
        "nodes": [
            {"id": "base", "type": "box", "width": 80, "depth": 50, "height": 20},
            {
                "id": "r1",
                "type": "fillet",
                "radius": 3.0,
                "references": [
                    {
                        "edge": {
                            "kind": "semantic_ref",
                            "target": "edge",
                            "length_mm": 80.0,
                            "bbox_mm": {"min": [-41, 24, 19], "max": [41, 26, 21]},
                        }
                    }
                ],
            },
        ],
    }
    compiled = compile_ir(valid_ir)
    assert len(compiled.operations) == 3
    assert compiled.operations[2]["op"] == "round"
    checks.append(
        {
            "name": "ir_compile_box_semantic_fillet",
            "passed": True,
            "operation_count": len(compiled.operations),
        }
    )

    # 4. Stage timing parser check
    sample_log = "\n".join(
        [
            "STAGE name=connect elapsed_ms=40 since_start_ms=40 ts=1796992298400",
            "STAGE name=connected elapsed_ms=4700 since_start_ms=4740 ts=1796992303100",
            "INSPECT_SUMMARY features=10 surfaces=6 edges=12 elapsed_ms=120",
            "PROGRESS index=1 total=1 op=extrude label=b1 state=done elapsed_ms=110 since_start_ms=4950 ts=1796992303310",
            "STAGE name=verify_model_start elapsed_ms=210 since_start_ms=4950 ts=1796992303310",
            "STAGE name=verify_model_preview elapsed_ms=700 since_start_ms=5650 ts=1796992304010",
        ]
    )
    parsed = parse_native_log_timings(
        sample_log,
        job_created_at="2026-12-11T12:31:37.060000+00:00",
        job_finished_at="2026-12-11T12:31:44.650000+00:00",
    )
    assert parsed["connect_ms"] == 4700
    assert parsed["solve_ms"] == 110
    assert parsed["verify_save_reload_ms"] == 700
    assert parsed["launch_ms"] == 1300
    checks.append({"name": "timing_parser_synthetic", "passed": True, "parsed": parsed})

    return {
        "mode": "offline",
        "passed": all(c["passed"] for c in checks),
        "checks": checks,
    }


def _wait_for_job(job_id: str, timeout_s: float = 180.0) -> dict[str, Any]:
    deadline = time.monotonic() + timeout_s
    while True:
        job = bridge.get_job(job_id, detail="compact")
        if job.get("status") in ("succeeded", "failed", "unknown_outcome", "cancelled"):
            return job
        if time.monotonic() >= deadline:
            raise TimeoutError(f"Job {job_id} did not finish within {timeout_s}s")
        time.sleep(0.1)


def _extract_job_geometry(job_doc: dict[str, Any]) -> tuple[float, dict[str, Any] | None, bool]:
    result = job_doc.get("result") or {}
    insp = (
        job_doc.get("inspection_summary")
        or result.get("inspection")
        or result.get("inspection_summary")
        or {}
    )
    vol_raw = (
        insp.get("volume_mm3")
        if insp.get("volume_mm3") is not None
        else (insp.get("mass_properties") or {}).get("volume_mm3")
    )
    vol = float(vol_raw or 0.0)
    counts = insp.get("counts")
    reloaded = bool(
        job_doc.get("saved_file_reloaded_and_verified")
        if job_doc.get("saved_file_reloaded_and_verified") is not None
        else result.get("saved_file_reloaded_and_verified")
    )
    return vol, counts, reloaded


def _extract_job_timings(job_id: str, job_doc: dict[str, Any]) -> dict[str, Any]:
    job_dir = bridge.job_path(job_id)
    log_path = job_dir / "native.log"
    log_text = log_path.read_text(encoding="utf-8", errors="replace") if log_path.is_file() else ""
    native_res_path = job_dir / "native_result.json"
    native_timings = None
    if native_res_path.is_file():
        try:
            native_res = json.loads(native_res_path.read_text(encoding="utf-8"))
            if isinstance(native_res, dict):
                native_timings = native_res.get("timings_ms")
        except (OSError, ValueError):
            native_timings = None
    return parse_native_log_timings(
        log_text,
        job_created_at=job_doc.get("created_at"),
        job_finished_at=job_doc.get("finished_at"),
        native_timings=native_timings,
    )


def run_live_gate() -> dict[str, Any]:
    """Run live Creo geometry regression cases and collect per-stage timings."""
    tag = uuid.uuid4().hex[:6]
    cases: list[dict[str, Any]] = []

    # Case 1: Plate + 2 through-holes + merge_same_circle single-feature R2 round (all in 1 plan)
    # Plate 60x40x12, two Ø12.7 through-holes at (-15,0) and (15,0).
    # Analytic volume before round: 60*40*12 - 2*(pi*6.35^2*12) = 28800 - 3040.2194 = 25759.7806 mm^3
    # Top+bottom 4 hole rims R2 round removes ~4 * 36.66 = ~146.6 mm^3 -> ~25613 mm^3.
    c1_ops = [
        {
            "op": "sketch",
            "label": "sk_plate",
            "plane": "XY",
            "entities": [
                {"type": "rectangle", "name": "outer", "min": [-30.0, -20.0], "max": [30.0, 20.0]},
                {"type": "circle", "name": "h1", "center": [-15.0, 0.0], "radius": 6.35},
                {"type": "circle", "name": "h2", "center": [15.0, 0.0], "radius": 6.35},
            ],
        },
        {"op": "extrude", "label": "ext_plate", "sketch": "sk_plate", "depth": 12.0},
        {
            "op": "round",
            "label": "rnd_holes",
            "size": 2.0,
            "references": [
                {
                    "edge": {
                        "kind": "edge_filter",
                        "circle_radius_mm": 6.35,
                        "merge_same_circle": True,
                        "expected_count": 4,
                    }
                }
            ],
        },
    ]
    t0 = time.perf_counter()
    sub1 = generic_bridge.submit(c1_ops, None, f"mg_plate_{tag}", None, None)
    j1 = _wait_for_job(sub1["job_id"])
    wall1_ms = int(round((time.perf_counter() - t0) * 1000))
    vol1, counts1, reloaded1 = _extract_job_geometry(j1)
    base_vol1 = 60.0 * 40.0 * 12.0 - 2.0 * math.pi * (6.35**2) * 12.0
    c1_pass = (
        j1.get("status") == "succeeded"
        and reloaded1 is True
        and (base_vol1 - 220.0) < vol1 < (base_vol1 - 100.0)
        and int((counts1 or {}).get("surfaces") or 0) >= 12
    )
    cases.append(
        {
            "name": "plate_holes_merge_round_batch",
            "job_id": sub1["job_id"],
            "model_id": sub1["model_id"],
            "passed": c1_pass,
            "status": j1.get("status"),
            "saved_file_reloaded_and_verified": reloaded1,
            "volume_mm3": round(vol1, 4),
            "counts": counts1,
            "wall_ms": wall1_ms,
            "timings": _extract_job_timings(sub1["job_id"], j1),
        }
    )

    # Case 2: Read-only dry_run round on Case 1 model (revision must stay unchanged)
    t0 = time.perf_counter()
    sub2 = generic_bridge.submit(
        [
            {
                "op": "round",
                "label": "rnd_dry",
                "size": 1.0,
                "dry_run": True,
                "references": [
                    {
                        "edge": {
                            "kind": "edge_filter",
                            "curve_type": "line",
                            "length_range_mm": [11.5, 12.5],
                            "expected_count": 4,
                        }
                    }
                ],
            }
        ],
        sub1["model_id"],
        None,
        j1.get("revision"),
        None,
    )
    j2 = _wait_for_job(sub2["job_id"])
    wall2_ms = int(round((time.perf_counter() - t0) * 1000))
    c2_pass = j2.get("status") == "succeeded" and j2.get("revision") == j1.get("revision")
    cases.append(
        {
            "name": "readonly_round_dry_run",
            "job_id": sub2["job_id"],
            "model_id": sub1["model_id"],
            "passed": c2_pass,
            "status": j2.get("status"),
            "revision_before": j1.get("revision"),
            "revision_after": j2.get("revision"),
            "wall_ms": wall2_ms,
            "timings": _extract_job_timings(sub2["job_id"], j2),
        }
    )

    # Case 3: Batch IR with semantic_ref (80x50x20 box + R3 fillet on top-front 80mm edge)
    ir_doc = {
        "schema_version": "creo-ir/1.0",
        "units": "mm",
        "model_name": f"mg_ir_{tag}",
        "nodes": [
            {"id": "base", "type": "box", "width": 80.0, "depth": 50.0, "height": 20.0},
            {
                "id": "r_top",
                "type": "fillet",
                "radius": 3.0,
                "references": [
                    {
                        "edge": {
                            "kind": "semantic_ref",
                            "target": "edge",
                            "length_mm": 80.0,
                            "bbox_mm": {"min": [-41.0, 24.0, 19.0], "max": [41.0, 26.0, 21.0]},
                        }
                    }
                ],
            },
        ],
    }
    compiled = compile_ir(ir_doc)
    t0 = time.perf_counter()
    sub3 = generic_bridge.submit(compiled.operations, None, compiled.model_name, None, None)
    j3 = _wait_for_job(sub3["job_id"])
    wall3_ms = int(round((time.perf_counter() - t0) * 1000))
    vol3, counts3, reloaded3 = _extract_job_geometry(j3)
    expected_vol3 = 80.0 * 50.0 * 20.0 - (1.0 - math.pi / 4.0) * (3.0**2) * 80.0
    c3_pass = (
        j3.get("status") == "succeeded" and reloaded3 is True and abs(vol3 - expected_vol3) <= 0.05
    )
    cases.append(
        {
            "name": "ir_box_semantic_ref_fillet",
            "job_id": sub3["job_id"],
            "model_id": sub3["model_id"],
            "passed": c3_pass,
            "status": j3.get("status"),
            "saved_file_reloaded_and_verified": reloaded3,
            "volume_mm3": round(vol3, 4),
            "expected_volume_mm3": round(expected_vol3, 4),
            "volume_error_mm3": round(abs(vol3 - expected_vol3), 6),
            "counts": counts3,
            "wall_ms": wall3_ms,
            "timings": _extract_job_timings(sub3["job_id"], j3),
        }
    )

    # Case 4: Follow-up mutation on Case 3 model (measures warm-daemon consecutive mutation latency)
    t0 = time.perf_counter()
    sub4 = generic_bridge.submit(
        [
            {
                "op": "round",
                "label": "r_back",
                "size": 3.0,
                "references": [
                    {
                        "edge": {
                            "kind": "semantic_ref",
                            "target": "edge",
                            "length_mm": 80.0,
                            "bbox_mm": {"min": [-41.0, -26.0, 19.0], "max": [41.0, -24.0, 21.0]},
                        }
                    }
                ],
            }
        ],
        sub3["model_id"],
        None,
        j3.get("revision"),
        None,
    )
    j4 = _wait_for_job(sub4["job_id"])
    wall4_ms = int(round((time.perf_counter() - t0) * 1000))
    vol4, counts4, reloaded4 = _extract_job_geometry(j4)
    expected_vol4 = 80.0 * 50.0 * 20.0 - 2.0 * (1.0 - math.pi / 4.0) * (3.0**2) * 80.0
    c4_pass = (
        j4.get("status") == "succeeded" and reloaded4 is True and abs(vol4 - expected_vol4) <= 0.05
    )
    cases.append(
        {
            "name": "consecutive_semantic_ref_fillet",
            "job_id": sub4["job_id"],
            "model_id": sub3["model_id"],
            "passed": c4_pass,
            "status": j4.get("status"),
            "saved_file_reloaded_and_verified": reloaded4,
            "volume_mm3": round(vol4, 4),
            "expected_volume_mm3": round(expected_vol4, 4),
            "volume_error_mm3": round(abs(vol4 - expected_vol4), 6),
            "counts": counts4,
            "wall_ms": wall4_ms,
            "timings": _extract_job_timings(sub4["job_id"], j4),
        }
    )

    connect_vals = [
        c["timings"]["connect_ms"] for c in cases if c["timings"]["connect_ms"] is not None
    ]
    wall_vals = [c["wall_ms"] for c in cases]
    return {
        "mode": "live",
        "passed": all(c["passed"] for c in cases),
        "case_count": len(cases),
        "cases": cases,
        "summary": {
            "avg_wall_ms": int(round(sum(wall_vals) / len(wall_vals))) if wall_vals else None,
            "avg_connect_ms": int(round(sum(connect_vals) / len(connect_vals)))
            if connect_vals
            else None,
            "warm_hits": sum(1 for c in cases if c["timings"].get("daemon_reused")),
        },
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Creo MCP geometry & stage-timing gate (DEV-125)")
    parser.add_argument(
        "--offline", action="store_true", help="Run zero-Creo offline gate (default)"
    )
    parser.add_argument("--live", action="store_true", help="Run live Creo geometry & timing suite")
    parser.add_argument(
        "--confirm-session-usable",
        action="store_true",
        help="Required guard flag when running --live against an active Creo session",
    )
    parser.add_argument("--output", type=Path, help="Optional JSON report output path")
    args = parser.parse_args(argv)

    if args.live:
        if not args.confirm_session_usable:
            parser.error("--live requires --confirm-session-usable")
        report = run_live_gate()
    else:
        report = run_offline_gate()

    text = json.dumps(report, indent=2, ensure_ascii=False)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(text, encoding="utf-8")
    print(text)
    return 0 if report.get("passed") else 1


if __name__ == "__main__":
    raise SystemExit(main())
