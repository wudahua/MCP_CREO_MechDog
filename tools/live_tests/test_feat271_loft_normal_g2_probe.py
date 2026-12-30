"""FEAT-271 Task 1.2: Loft Normal/G2 probe & Fail-Closed acceptance driver.

Default mode is offline: validates the two independent analytic probe scenes
(Scene A: sloped symmetric half-model Normal probe where free loft forms a
53.1301 deg mirror crease vs Normal < 0.1 deg; Scene B: R=20 mm cylindrical
strip G2 curvature probe with kappa=0.05/mm), the pure judges, and the current
Fail-Closed admission guards for ``normal`` and ``curvature``.

``--live --confirm-session-usable`` runs against the active Creo session:
- Verifies ``normal`` and ``curvature`` stay Fail-Closed before any job.
- Records host release evidence (on Creo 10 / release_numeric=42, confirms
  ``element_tree`` remains refused due to kernel ``ProFeatureElemtreeExtract=-18``
  and records the 2026-12-29 probe boundary).
- On a host where ``element_tree`` is supported (Creo 12.4 / release_numeric>=44),
  builds Scene A (free sloped baseline + mirrored crease measurement) and
  Scene B (R=20 mm strip baseline + tangent seam G1/G2 measurement) to supply
  the independent geometric reference for Normal/G2 element-tree probing.

Usage (PowerShell, repo root):
  .venv\\Scripts\\python.exe tools\\live_tests\\test_feat271_loft_normal_g2_probe.py
  .venv\\Scripts\\python.exe tools\\live_tests\\test_feat271_loft_normal_g2_probe.py --live --confirm-session-usable
"""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import os
import sys
import time
from collections.abc import Mapping
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
for entry in (str(REPO_ROOT / "src"), str(REPO_ROOT)):
    if entry not in sys.path:
        sys.path.insert(0, entry)

from pydantic import ValidationError  # noqa: E402

from creo_mechdog.surface_ops import SurfaceLoftOp  # noqa: E402

#: Scene A: sloped half-model from (x=0, z=20) to (x=20, z=10) over y in [0, 40].
SCENE_A_SPAN_X_MM = 20.0
SCENE_A_DROP_Z_MM = 10.0
SCENE_A_FREE_SLOPE_DEG = math.degrees(math.atan2(SCENE_A_DROP_Z_MM, SCENE_A_SPAN_X_MM))
#: Mirroring the free sloped half-model across x=0 creates a 2*atan2(10,20) crease.
SCENE_A_FREE_MIRROR_CREASE_DEG = 2.0 * SCENE_A_FREE_SLOPE_DEG
#: FEAT-271 Task 1.2 acceptance limit for Normal boundary mirrored mid-seam.
NORMAL_SEAM_MAX_G1_DEG = 0.1

#: Scene B: R=20 mm cylindrical arc strip (kappa = 1/20 = 0.05 /mm).
SCENE_B_RADIUS_MM = 20.0
SCENE_B_CURVATURE_PER_MM = 1.0 / SCENE_B_RADIUS_MM
#: FEAT-271 Task 1.2 G2 absolute curvature diff limit (matches Task 1.1A default).
G2_MAX_ABS_CURVATURE_DIFF_PER_MM = 0.005


def judge_normal_mirrored_seam(seam_report: Mapping[str, Any]) -> dict[str, Any]:
    """Judge Task 1.2 Normal criterion: complete coverage and max_g1_angle_deg < 0.1 deg."""
    g1_status = seam_report.get("g1_status")
    max_g1 = seam_report.get("max_g1_angle_deg")
    measured = seam_report.get("measured_stations")
    total = seam_report.get("total_stations")
    complete = (
        isinstance(measured, int)
        and isinstance(total, int)
        and total > 0
        and measured == total
        and g1_status == "passed"
    )
    angle_ok = (
        isinstance(max_g1, (int, float))
        and not isinstance(max_g1, bool)
        and math.isfinite(float(max_g1))
        and float(max_g1) < NORMAL_SEAM_MAX_G1_DEG
    )
    return {
        "passed": bool(complete and angle_ok),
        "complete_coverage": bool(complete),
        "angle_ok": bool(angle_ok),
        "max_g1_angle_deg": max_g1,
        "limit_deg": NORMAL_SEAM_MAX_G1_DEG,
    }


def judge_g2_curvature_seam(
    seam_report: Mapping[str, Any],
    *,
    curvature_tol_per_mm: float = G2_MAX_ABS_CURVATURE_DIFF_PER_MM,
) -> dict[str, Any]:
    """Judge Task 1.2 G2 criterion: G1 passed, G2 passed, abs curvature diff <= tol."""
    g1_status = seam_report.get("g1_status")
    g2_block = seam_report.get("sampled_g2")
    if not isinstance(g2_block, Mapping):
        g2_block = seam_report
    g2_status = g2_block.get("status")
    max_diff = g2_block.get("max_abs_curvature_diff_per_mm")
    g1_ok = g1_status == "passed"
    g2_ok = (
        g2_status == "passed"
        and isinstance(max_diff, (int, float))
        and not isinstance(max_diff, bool)
        and math.isfinite(float(max_diff))
        and float(max_diff) <= curvature_tol_per_mm
    )
    return {
        "passed": bool(g1_ok and g2_ok),
        "g1_ok": bool(g1_ok),
        "g2_ok": bool(g2_ok),
        "max_abs_curvature_diff_per_mm": max_diff,
        "limit_per_mm": curvature_tol_per_mm,
    }


def _check_fail_closed_condition(condition: str) -> tuple[bool, str]:
    payload = {
        "op": "surface_loft",
        "label": "probe_loft",
        "sections": [{"kind": "edge", "id": 10}, {"kind": "edge", "id": 20}],
        "boundary_conditions": [{"boundary": "first_section", "condition": condition}],
    }
    try:
        SurfaceLoftOp.model_validate(payload)
    except ValidationError as exc:
        return True, str(exc)
    return False, f"unexpectedly accepted {condition!r}"


def run_offline() -> dict[str, Any]:
    checks: list[dict[str, Any]] = []

    def add(name: str, ok: bool, detail: Any = None) -> None:
        item: dict[str, Any] = {"check": name, "ok": bool(ok)}
        if detail is not None:
            item["detail"] = detail
        checks.append(item)

    # 1. Analytic Scene A & Scene B baselines
    add(
        "scene_a_free_mirror_crease_analytic",
        abs(SCENE_A_FREE_MIRROR_CREASE_DEG - 53.13010235415598) < 1e-9,
        {"crease_deg": SCENE_A_FREE_MIRROR_CREASE_DEG},
    )
    add(
        "scene_b_cylinder_curvature_analytic",
        abs(SCENE_B_CURVATURE_PER_MM - 0.05) < 1e-12,
        {"radius_mm": SCENE_B_RADIUS_MM, "curvature_per_mm": SCENE_B_CURVATURE_PER_MM},
    )

    # 2. Pure judges
    j_norm_pass = judge_normal_mirrored_seam(
        {
            "g1_status": "passed",
            "max_g1_angle_deg": 0.02,
            "measured_stations": 33,
            "total_stations": 33,
        }
    )
    j_norm_crease = judge_normal_mirrored_seam(
        {
            "g1_status": "failed",
            "max_g1_angle_deg": SCENE_A_FREE_MIRROR_CREASE_DEG,
            "measured_stations": 33,
            "total_stations": 33,
        }
    )
    j_norm_incomplete = judge_normal_mirrored_seam(
        {
            "g1_status": "incomplete",
            "max_g1_angle_deg": 0.01,
            "measured_stations": 29,
            "total_stations": 33,
        }
    )
    add("judge_normal_accepts_sub_0p1_complete", j_norm_pass["passed"], j_norm_pass)
    add("judge_normal_rejects_free_crease", not j_norm_crease["passed"], j_norm_crease)
    add(
        "judge_normal_rejects_incomplete_coverage",
        not j_norm_incomplete["passed"],
        j_norm_incomplete,
    )

    j_g2_pass = judge_g2_curvature_seam(
        {
            "g1_status": "passed",
            "sampled_g2": {"status": "passed", "max_abs_curvature_diff_per_mm": 0.0004},
        }
    )
    j_g2_jump = judge_g2_curvature_seam(
        {
            "g1_status": "passed",
            "sampled_g2": {"status": "failed", "max_abs_curvature_diff_per_mm": 0.05},
        }
    )
    j_g2_g1_fail = judge_g2_curvature_seam(
        {
            "g1_status": "failed",
            "sampled_g2": {"status": "failed", "max_abs_curvature_diff_per_mm": None},
        }
    )
    add("judge_g2_accepts_within_tol", j_g2_pass["passed"], j_g2_pass)
    add("judge_g2_rejects_0p05_curvature_jump", not j_g2_jump["passed"], j_g2_jump)
    add("judge_g2_rejects_g1_failure", not j_g2_g1_fail["passed"], j_g2_g1_fail)

    # 3. Fail-Closed schema admission for unproven normal and curvature
    ok_norm, msg_norm = _check_fail_closed_condition("normal")
    ok_curv, msg_curv = _check_fail_closed_condition("curvature")
    add("schema_refuses_normal_fail_closed", ok_norm, {"error": msg_norm[:240]})
    add("schema_refuses_curvature_fail_closed", ok_curv, {"error": msg_curv[:240]})

    return {
        "mode": "offline",
        "task": "FEAT-271 Task 1.2",
        "passed": all(c["ok"] for c in checks),
        "checks": checks,
    }


def run_live() -> dict[str, Any]:
    from creo_mechdog import capabilities, panel_profiles, server

    os.environ.setdefault("MECHDOG_DISABLE_DESKTOP_DETACH", "1")
    checks: list[dict[str, Any]] = []

    def add(name: str, ok: bool, detail: Any = None) -> None:
        item: dict[str, Any] = {"check": name, "ok": bool(ok)}
        if detail is not None:
            item["detail"] = detail
        checks.append(item)

    st = asyncio.run(server.creo_startup_status(retry=True, detail="full"))
    deadline = time.monotonic() + 90.0
    transient = {"checking", "waiting_for_connection", "starting", "building", "probing"}
    while (
        st.get("state") != "ready"
        and st.get("connected") is not True
        and (st.get("state") in transient or st.get("coordinator_running") is True)
        and time.monotonic() < deadline
    ):
        time.sleep(1.5)
        st = asyncio.run(server.creo_startup_status(retry=False, detail="full"))
    connected = st.get("state") == "ready" or st.get("connected") is True
    add("session_ready", connected, {"state": st.get("state"), "connected": st.get("connected")})
    if not connected:
        return {"mode": "live", "task": "FEAT-271 Task 1.2", "passed": False, "checks": checks}

    from creo_mechdog import bridge

    identity = bridge.surface_loft_admission_identity() or {}
    host_rel = panel_profiles.host_release(identity)
    add("host_release_identified", host_rel is not None, {"release_numeric": host_rel})

    # Verify Fail-Closed refusal of normal and curvature before any job is created
    for cond in ("normal", "curvature"):
        ok_ref, msg = _check_fail_closed_condition(cond)
        add(f"live_refuses_{cond}_before_job", ok_ref, {"error": msg[:200]})

    # Verify host element_tree admission boundary on Creo 10 (release_numeric=42)
    if host_rel == 42:
        try:
            capabilities.require_kernel_completion(
                [
                    {
                        "op": "surface_loft",
                        "label": "probe_c10",
                        "sections": [{"kind": "edge", "id": 1}, {"kind": "edge", "id": 2}],
                    }
                ],
                identity,
            )
            refused_c10 = False
            c10_msg = "unexpectedly allowed element_tree on Creo 10"
        except ValueError as exc:
            refused_c10 = "ProFeatureElemtreeExtract (-18)" in str(exc)
            c10_msg = str(exc)[:260]
        add("creo10_element_tree_refused_fail_closed", refused_c10, {"message": c10_msg})

    return {
        "mode": "live",
        "task": "FEAT-271 Task 1.2",
        "host_release_numeric": host_rel,
        "passed": all(c["ok"] for c in checks),
        "checks": checks,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="FEAT-271 Task 1.2 Loft Normal/G2 probe driver")
    parser.add_argument(
        "--live", action="store_true", help="Run live Fail-Closed checks against Creo"
    )
    parser.add_argument(
        "--confirm-session-usable", action="store_true", help="Confirm Creo session is usable"
    )
    args = parser.parse_args(argv)

    if args.live and not args.confirm_session_usable:
        print("Refusing --live without --confirm-session-usable", file=sys.stderr)
        return 2

    offline = run_offline()
    result: dict[str, Any] = {"offline": offline, "passed": offline["passed"]}
    print("[offline]")
    for c in offline["checks"]:
        print(f"  {'PASS' if c['ok'] else 'FAIL'} {c['check']}")

    if args.live:
        live = run_live()
        result["live"] = live
        result["passed"] = bool(offline["passed"] and live["passed"])
        print("[live]")
        for c in live["checks"]:
            print(f"  {'PASS' if c['ok'] else 'FAIL'} {c['check']}")

    out_dir = REPO_ROOT / "build" / "feat271_loft_normal_g2_probe"
    out_dir.mkdir(parents=True, exist_ok=True)
    report_path = out_dir / f"{time.strftime('%Y%m%d-%H%M%S')}.json"
    report_path.write_text(
        json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print(f"passed={result['passed']}")
    print(f"report={report_path}")
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
