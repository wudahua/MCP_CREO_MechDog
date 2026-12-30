"""Public blackbox Creo 10 live verification for promoted FEAT-271 Task 2.1 ops.

Verifies ONLY through public ``creo_execute_plan`` (no private probe permit):
1. ``intersect_curve`` (Quilt-Quilt and Quilt-datum-plane locked to PRO_SURFACE)
2. ``surface_curve_offset`` (explicit ``kernel_normal_to_surface`` +/- 6 mm)
3. Saved-model failure rollback via public ``creo_execute_plan`` (``rollback_verified``)
4. Public Fail-Closed refusal (zero jobs queued) for ``project_curve_chain``,
   ``wireframe_chain_loft``, geodesic ``surface_curve_offset``, and removed switches.

Rebuilds ``creo_worker.exe`` only when needed; never touches the resident callback DLL.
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

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "src"
for entry in (str(ROOT), str(SRC)):
    if entry not in sys.path:
        sys.path.insert(0, entry)

from creo_mechdog import bridge, server  # noqa: E402
from creo_mechdog import generic_bridge as general  # noqa: E402
from tools.live_tests import test_feat271_task21_wireframe_live as t21  # noqa: E402


async def _poll_job(job_id: str, timeout_s: float = 120.0) -> dict[str, Any]:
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
    assertions: dict[str, Any] | None = None,
) -> dict[str, Any]:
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
        if assertions is not None:
            kwargs["assertions"] = assertions
        sub = await server.creo_execute_plan(**kwargs)
        job_id = sub.get("job_id")
        if not job_id:
            return {"submit": sub, "terminal": None}
        terminal = await _poll_job(job_id)
        return {"submit": sub, "terminal": terminal}


def _load_native_result(terminal: dict[str, Any]) -> dict[str, Any]:
    job_id = terminal.get("job_id")
    if not job_id:
        return {}
    p = bridge.JOBS / str(job_id) / "native_result.json"
    if p.exists():
        return json.loads(p.read_text(encoding="utf-8"))
    return {}


def _saved_reloaded(terminal: dict[str, Any]) -> bool:
    if terminal.get("saved_file_reloaded_and_verified") is True:
        return True
    res = terminal.get("result")
    if isinstance(res, dict) and res.get("saved_file_reloaded_and_verified") is True:
        return True
    native = _load_native_result(terminal)
    return native.get("saved_file_reloaded_and_verified") is True


def _find_op_result(terminal: dict[str, Any], op_name: str) -> dict[str, Any]:
    native = _load_native_result(terminal)
    containers = [
        native.get("operations"),
        native.get("operation_results"),
        (terminal.get("result") or {}).get("operations")
        if isinstance(terminal.get("result"), dict)
        else None,
        terminal.get("operation_results"),
    ]
    for items in containers:
        if not isinstance(items, list):
            continue
        for item in items:
            if isinstance(item, dict) and item.get("op") == op_name:
                return item
    return {}


async def run_live(report_path: Path) -> dict[str, Any]:
    # Rebuild creo_worker.exe only if out of date; never touches callback DLL.
    with bridge.toolkit_lock(operation="feat271_task21_public_e2e_build"):
        bridge.build_native()
    session = bridge.session_status()
    worker_id = session.get("worker_build_identity") or {}
    if not session.get("connected"):
        raise RuntimeError(f"Creo session not connected: {session}")

    suffix = uuid.uuid4().hex[:6]
    cases: list[dict[str, Any]] = []

    # 1. Public intersect_curve (Quilt-Quilt, all_branches)
    ops_qq = t21.cylinder_and_offset_plane_base() + [
        {
            "op": "intersect_curve",
            "label": "ic_qq_pub",
            "mode": "quilt_quilt",
            "first": {"kind": "quilt_feature", "label": "q_cyl"},
            "second": {"kind": "quilt_feature", "label": "q_plane_off"},
            "branch_policy": "all_branches",
        }
    ]
    r_qq = await _run_public_plan(ops_qq, model_name=f"t21p_qq_{suffix}")
    t_qq = r_qq["terminal"] or {}
    op_qq = _find_op_result(t_qq, "intersect_curve")
    qq_reloaded = _saved_reloaded(t_qq)
    cases.append(
        {
            "id": "public_intersect_quilt_quilt",
            "job_id": t_qq.get("job_id"),
            "model_id": t_qq.get("model_id"),
            "status": t_qq.get("status"),
            "saved_file_reloaded_and_verified": qq_reloaded,
            "branch_count": op_qq.get("branch_count"),
            "curve_id": op_qq.get("curve_id"),
            "never_merged": op_qq.get("never_merged"),
            "passed": (
                t_qq.get("status") == "succeeded"
                and qq_reloaded is True
                and op_qq.get("branch_count") == 2
                and op_qq.get("curve_id") is None
                and op_qq.get("never_merged") is True
            ),
        }
    )

    # 2. Public intersect_curve (Quilt-DatumPlane, locked to PRO_SURFACE)
    ops_dp = [
        t21._circle_sketch("sk_cyl", "XY", t21.CYL_RADIUS_MM),
        t21._surface_extrude("q_cyl", "sk_cyl", t21.CYL_HEIGHT_MM),
        {
            "op": "intersect_curve",
            "label": "ic_dp_pub",
            "mode": "quilt_datum_plane",
            "first": {"kind": "quilt_feature", "label": "q_cyl"},
            "second": {"kind": "datum_plane", "axis": "y", "offset": 0},
            "branch_policy": "all_branches",
        },
    ]
    r_dp = await _run_public_plan(ops_dp, model_name=f"t21p_dp_{suffix}")
    t_dp = r_dp["terminal"] or {}
    op_dp = _find_op_result(t_dp, "intersect_curve")
    dp_reloaded = _saved_reloaded(t_dp)
    cases.append(
        {
            "id": "public_intersect_quilt_datum_plane",
            "job_id": t_dp.get("job_id"),
            "model_id": t_dp.get("model_id"),
            "status": t_dp.get("status"),
            "saved_file_reloaded_and_verified": dp_reloaded,
            "branch_count": op_dp.get("branch_count"),
            "datum_plane_selection_type": op_dp.get("datum_plane_selection_type"),
            "passed": (
                t_dp.get("status") == "succeeded"
                and dp_reloaded is True
                and op_dp.get("branch_count") == 2
                and op_dp.get("datum_plane_selection_type") == "surface"
            ),
        }
    )

    # 3 & 4. Public surface_curve_offset (+/- 6 mm, explicit kernel_normal_to_surface)
    z_by_side: dict[str, float | None] = {}
    pos_model_id: str | None = None
    for side in ("positive", "negative"):
        ops_off = t21.horizontal_plane_and_line_base() + [
            {
                "op": "surface_curve_offset",
                "label": f"off_{side}_pub",
                "source": {"kind": "feature", "label": "src_line"},
                "surface": {"kind": "quilt_feature", "label": "q_flat"},
                "distance_mm": 6.0,
                "side": side,
                "offset_semantics": "kernel_normal_to_surface",
                "branch_policy": "require_single",
            }
        ]
        r_off = await _run_public_plan(ops_off, model_name=f"t21p_off_{side[:3]}_{suffix}")
        t_off = r_off["terminal"] or {}
        op_off = _find_op_result(t_off, "surface_curve_offset")
        off_reloaded = _saved_reloaded(t_off)
        branches = op_off.get("branches") or []
        mid_z = None
        if branches and branches[0].get("start_mm") and branches[0].get("end_mm"):
            mid_z = 0.5 * (branches[0]["start_mm"][2] + branches[0]["end_mm"][2])
        z_by_side[side] = mid_z
        if side == "positive":
            pos_model_id = t_off.get("model_id")
        z_ok = mid_z is not None and abs(abs(mid_z - 10.0) - 6.0) < 0.05
        cases.append(
            {
                "id": f"public_surface_curve_offset_{side}",
                "job_id": t_off.get("job_id"),
                "model_id": t_off.get("model_id"),
                "status": t_off.get("status"),
                "saved_file_reloaded_and_verified": off_reloaded,
                "offset_semantics": op_off.get("offset_semantics"),
                "geodesic_verified": op_off.get("geodesic_verified"),
                "mid_z_mm": mid_z,
                "passed": (
                    t_off.get("status") == "succeeded"
                    and off_reloaded is True
                    and op_off.get("offset_semantics") == "kernel_normal_to_surface"
                    and op_off.get("geodesic_verified") is False
                    and z_ok
                ),
            }
        )

    sep_ok = (
        z_by_side.get("positive") is not None
        and z_by_side.get("negative") is not None
        and abs(abs(z_by_side["positive"] - z_by_side["negative"]) - 12.0) < 0.05
    )
    cases.append(
        {
            "id": "public_surface_curve_offset_side_separation",
            "positive_z_mm": z_by_side.get("positive"),
            "negative_z_mm": z_by_side.get("negative"),
            "passed": sep_ok,
        }
    )

    # 5. Saved-model failure rollback via public creo_execute_plan
    assert pos_model_id is not None
    before_info = general.model_info(pos_model_id)
    r_rb = await _run_public_plan(
        [
            {
                "op": "surface_curve_offset",
                "label": "off_rb_canary",
                "source": {"kind": "feature", "label": "src_line"},
                "surface": {"kind": "quilt_feature", "label": "q_flat"},
                "distance_mm": 3.0,
                "side": "negative",
                "offset_semantics": "kernel_normal_to_surface",
                "branch_policy": "require_single",
            }
        ],
        model_id=pos_model_id,
        expected_revision=before_info["revision"],
        assertions={"require_solid": True},
    )
    t_rb = r_rb["terminal"] or {}
    after_info = general.model_info(pos_model_id)
    rb_native = _load_native_result(t_rb)
    cases.append(
        {
            "id": "public_saved_model_rollback",
            "job_id": t_rb.get("job_id"),
            "model_id": pos_model_id,
            "status": t_rb.get("status"),
            "rollback_succeeded": rb_native.get("rollback_succeeded"),
            "inspection_source": rb_native.get("inspection_source"),
            "revision_before": before_info["revision"],
            "revision_after": after_info["revision"],
            "sha256_unchanged": before_info["part_sha256"] == after_info["part_sha256"],
            "passed": (
                t_rb.get("status") == "failed"
                and rb_native.get("rollback_succeeded") is True
                and rb_native.get("inspection_source") == "rollback_verified"
                and before_info["revision"] == after_info["revision"]
                and before_info["part_sha256"] == after_info["part_sha256"]
            ),
        }
    )

    # 6. Public Fail-Closed refusals (zero new job dirs queued)
    before_jobs = set(p.name for p in bridge.JOBS.iterdir()) if bridge.JOBS.exists() else set()
    refusal_specs = [
        (
            "project_curve_chain",
            [
                {
                    "op": "project_curve_chain",
                    "label": "p_deny",
                    "source_chain": [
                        {"kind": "feature", "label": "c1"},
                        {"kind": "feature", "label": "c2"},
                    ],
                    "targets": [{"kind": "quilt_feature", "label": "q1"}],
                }
            ],
            "no native job was queued",
        ),
        (
            "wireframe_chain_loft",
            [
                {
                    "op": "wireframe_chain_loft",
                    "label": "w_deny",
                    "chains": [
                        {
                            "members": [
                                {"kind": "feature", "label": "a"},
                                {"kind": "feature", "label": "b"},
                            ]
                        },
                        {
                            "members": [
                                {"kind": "feature", "label": "c"},
                                {"kind": "feature", "label": "d"},
                            ]
                        },
                    ],
                }
            ],
            "no native job was queued",
        ),
        (
            "surface_curve_offset_geodesic",
            [
                {
                    "op": "surface_curve_offset",
                    "label": "geo_deny",
                    "source": {"kind": "feature", "label": "src_line"},
                    "surface": {"kind": "quilt_feature", "label": "q_flat"},
                    "distance_mm": 5.0,
                    "offset_semantics": "geodesic",
                }
            ],
            "SURFACE_OFFSET_SEMANTICS_UNSUPPORTED",
        ),
        (
            "intersect_curve_removed_datum_plane_switch",
            [
                {
                    "op": "intersect_curve",
                    "label": "dp_sw_deny",
                    "mode": "quilt_datum_plane",
                    "first": {"kind": "quilt_feature", "label": "q1"},
                    "second": {"kind": "datum_feature", "label": "FRONT"},
                    "datum_plane_selection_type": "datum_plane",
                }
            ],
            "Extra inputs are not permitted",
        ),
    ]
    refusals = []
    for name, ops, expected_token in refusal_specs:
        refused = False
        detail = ""
        try:
            res = await _run_public_plan(ops, model_name=f"t21p_ref_{suffix}")
            detail = json.dumps(res.get("submit"), ensure_ascii=False)
            refused = res.get("terminal") is None and expected_token in detail
        except Exception as exc:  # noqa: BLE001
            detail = str(exc)
            refused = expected_token in detail
        refusals.append(
            {"case": name, "refused": refused, "expected_token": expected_token, "detail": detail}
        )
    after_jobs = set(p.name for p in bridge.JOBS.iterdir()) if bridge.JOBS.exists() else set()
    new_jobs = sorted(after_jobs - before_jobs)
    cases.append(
        {
            "id": "public_fail_closed_refusals",
            "zero_new_jobs_queued": len(new_jobs) == 0,
            "new_job_dirs": new_jobs,
            "refusals": refusals,
            "passed": len(new_jobs) == 0 and all(r["refused"] for r in refusals),
        }
    )

    report = {
        "passed": all(c["passed"] for c in cases),
        "release_numeric": session.get("release_numeric"),
        "worker_sha256": worker_id.get("worker_sha256"),
        "cases_total": len(cases),
        "cases_passed": sum(1 for c in cases if c["passed"]),
        "cases": cases,
    }
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--confirm-session-usable", action="store_true")
    parser.add_argument("--report", default="build/t21-public-e2e.json")
    args = parser.parse_args(argv)
    if not args.live or not args.confirm_session_usable:
        print("Pass --live --confirm-session-usable to run public Creo 10 E2E.", file=sys.stderr)
        return 2
    report = asyncio.run(run_live(ROOT / args.report))
    for c in report["cases"]:
        print(
            f"[public-e2e] {c['id']}: passed={c['passed']} "
            f"status={c.get('status')} job={c.get('job_id')} "
            f"reloaded={c.get('saved_file_reloaded_and_verified')}"
        )
    print(f"Report written to {args.report}; passed={report['passed']}")
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
