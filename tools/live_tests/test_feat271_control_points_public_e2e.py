"""FEAT-271 public MCP blackbox E2E & multi-window (main_dlg_wN, N>1) Creo 10 test."""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import time
import uuid
from pathlib import Path
from typing import Any

from creo_mechdog import bridge, generic_bridge, panel_profiles, server


def _arc_sketches() -> list[dict[str, Any]]:
    return [
        {
            "op": "sketch",
            "label": f"cp_line{i}",
            "plane": "XY",
            "offset": z,
            "entities": [
                {
                    "type": "arc",
                    "name": f"arc{i}",
                    "three_points": [[-20, 0], [0, 6], [20, 0]],
                }
            ],
        }
        for i, z in enumerate((0, 50))
    ]


def _panel_loft(
    control_points: Any = None,
    *,
    sections: list[Any] | None = None,
    guides: list[Any] | None = None,
    creation_route: str | None = "resident_panel",
    interpolation: str = "straight",
) -> dict[str, Any]:
    op: dict[str, Any] = {
        "op": "surface_loft",
        "label": "panel_cp_loft",
        "sections": sections
        if sections is not None
        else [
            {"label": "cp_line0", "open_confirmed": True},
            {"label": "cp_line1", "open_confirmed": True},
        ],
        "interpolation": interpolation,
    }
    if creation_route is not None:
        op["creation_route"] = creation_route
    if guides is not None:
        op["guides"] = guides
    if control_points is not None:
        op["control_points"] = control_points
    return op


def _skew_cp() -> list[list[dict[str, Any]]]:
    return [[{"section": 0, "t": 0.79}, {"section": 1, "t": 0.50}]]


def _extract_json(reply: Any) -> dict[str, Any]:
    if isinstance(reply, tuple) and len(reply) == 2 and isinstance(reply[1], dict):
        return reply[1]
    if isinstance(reply, dict):
        return reply
    blocks = reply[0] if isinstance(reply, tuple) else getattr(reply, "content", reply) or []
    text = "".join(getattr(block, "text", "") for block in blocks)
    return json.loads(text) if text.strip().startswith("{") else {"raw": text}


async def _call_ok(tool: str, args: dict[str, Any]) -> dict[str, Any]:
    reply = await server.mcp.call_tool(tool, args)
    return _extract_json(reply)


async def _wait_job(job_id: str, timeout_s: float = 180.0) -> dict[str, Any]:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        job = await _call_ok("creo_get_job", {"job_id": job_id, "detail": "full"})
        if job.get("status") in ("succeeded", "failed", "unknown_outcome"):
            return job
        await asyncio.sleep(1.0)
    raise TimeoutError(f"Job {job_id} did not finish within {timeout_s}s")


def _native_result(job_id: str) -> dict[str, Any]:
    return json.loads((bridge.job_path(job_id) / "native_result.json").read_text(encoding="utf-8"))


async def _check_fail_closed_public_entries() -> list[dict[str, str]]:
    """Verify out-of-bounds control_points fail closed via public MCP creo_execute_plan."""
    cases = [
        (
            "element_tree_route",
            _panel_loft(_skew_cp(), creation_route="element_tree"),
            "LOFT_CP_ROUTE",
        ),
        (
            "omitted_route",
            _panel_loft(_skew_cp(), creation_route=None, sections=["cp_line0", "cp_line1"]),
            "LOFT_CP_ROUTE",
        ),
        (
            "three_sections",
            _panel_loft(
                _skew_cp(),
                sections=[
                    {"label": "cp_line0", "open_confirmed": True},
                    {"label": "cp_line1", "open_confirmed": True},
                    {"label": "cp_line2", "open_confirmed": True},
                ],
                interpolation="smooth",
            ),
            "LOFT_CP_SECTION_COUNT",
        ),
        (
            "with_guides",
            _panel_loft(
                _skew_cp(),
                guides=[
                    {"label": "g0", "open_confirmed": True},
                    {"label": "g1", "open_confirmed": True},
                ],
            ),
            "LOFT_CP_GUIDES_UNSUPPORTED",
        ),
        (
            "three_sets",
            _panel_loft(
                [
                    [{"section": 0, "t": 0.1}, {"section": 1, "t": 0.1}],
                    [{"section": 0, "t": 0.5}, {"section": 1, "t": 0.5}],
                    [{"section": 0, "t": 0.9}, {"section": 1, "t": 0.9}],
                ]
            ),
            "LOFT_CP_SET_COUNT",
        ),
        (
            "empty_sets",
            _panel_loft([]),
            "LOFT_CP_SET_COUNT",
        ),
        (
            "t_out_of_range",
            _panel_loft([[{"section": 0, "t": 0.5}, {"section": 1, "t": 1.2}]]),
            "LOFT_CP_RANGE",
        ),
        (
            "duplicate_t",
            _panel_loft(
                [
                    [{"section": 0, "t": 0.5}, {"section": 1, "t": 0.5}],
                    [{"section": 0, "t": 0.5}, {"section": 1, "t": 0.8}],
                ]
            ),
            "LOFT_CP_DUPLICATE",
        ),
        (
            "decreasing_t",
            _panel_loft(
                [
                    [{"section": 0, "t": 0.7}, {"section": 1, "t": 0.5}],
                    [{"section": 0, "t": 0.3}, {"section": 1, "t": 0.8}],
                ]
            ),
            "LOFT_CP_ORDER",
        ),
        (
            "point_section",
            _panel_loft(
                _skew_cp(),
                sections=[
                    {"kind": "datum_point_feature", "label": "pt0"},
                    {"label": "cp_line1", "open_confirmed": True},
                ],
            ),
            "LOFT_CP_POINT_SECTION",
        ),
    ]
    checked: list[dict[str, str]] = []
    for name, op, expected_code in cases:
        try:
            reply = await server.mcp.call_tool("creo_execute_plan", {"operations": [op]})
            raise RuntimeError(f"Fail-closed case {name!r} unexpectedly succeeded: {reply}")
        except Exception as exc:
            text = str(exc)
        if expected_code not in text:
            raise RuntimeError(f"Fail-closed case {name!r} expected {expected_code!r}, got: {text}")
        checked.append({"case": name, "expected_code": expected_code, "status": "rejected"})
    return checked


async def _create_two_arc_part() -> tuple[str, int, str, list[int]]:
    sub = await _call_ok("creo_execute_plan", {"operations": _arc_sketches()})
    job = await _wait_job(sub["job_id"])
    if job.get("status") != "succeeded":
        raise RuntimeError(f"Base part job failed: {job}")
    native = _native_result(sub["job_id"])
    if native.get("saved_file_reloaded_and_verified") is not True:
        raise RuntimeError("Base part was not reload-verified")
    model_id = sub["model_id"]
    info = generic_bridge.model_info(model_id)
    part_file = str(info["part_file"])
    feat_ids = [f["id"] for f in (native.get("inspection") or {}).get("features", [])]
    return model_id, int(info["revision"]), part_file, feat_ids


async def _open_background_window() -> dict[str, Any]:
    """Open a separate seed part in a new Creo object window (main_dlg_wN, N > 1)."""
    root = Path(__file__).resolve().parents[2]
    candidates = sorted((root / "seed_library" / "seeds").rglob("*.prt.*"))
    if not candidates:
        raise RuntimeError("No seed .prt.* file found to open a second window")
    for candidate in candidates:
        sub = await _call_ok(
            "creo_open_file",
            {"file_path": str(candidate), "idempotency_key": uuid.uuid4().hex},
        )
        if sub.get("status") in ("succeeded", "failed", "unknown_outcome"):
            job = sub
        else:
            job = await _wait_job(sub["job_id"])
        if job.get("status") == "succeeded":
            return {"job_id": job.get("job_id"), "file": str(candidate), "opened": True}
        if "SESSION_NAME_CONFLICT" in str(job.get("message") or ""):
            continue
        raise RuntimeError(f"creo_open_file({candidate}) failed: {job}")
    raise RuntimeError("All seed .prt.* files are already in session; erase one first")


def _verify_control_loft(
    native: dict[str, Any],
    *,
    expected_groups: list[list[dict[str, Any]]],
    min_control_window: int,
) -> dict[str, Any]:
    if native.get("saved_file_reloaded_and_verified") is not True:
        raise RuntimeError("Loft was not reload-verified")
    if native.get("creo_release_numeric") != 42:
        raise RuntimeError(f"Expected Creo 10 (42), got {native.get('creo_release_numeric')}")
    insp = native["inspection"]
    op = native["operations"][0]
    if not insp.get("healthy") or len(insp.get("quilts") or []) != 1:
        raise RuntimeError("Expected 1 healthy quilt")
    cw = op.get("control_window")
    if not isinstance(cw, int) or cw < min_control_window:
        raise RuntimeError(f"Expected control_window >= {min_control_window}, got {cw!r}")
    area = float(insp["quilts"][0]["area_mm2"])
    if not math.isfinite(area) or area <= 0:
        raise RuntimeError(f"Invalid area: {area}")
    graph = {f["id"]: f for f in insp["features"]}
    parents = set(graph[op["feature_id"]]["parent_ids"])
    cps = op.get("control_points") or []
    expected = [
        (k, cell["section"], float(cell["t"]))
        for k, row in enumerate(expected_groups, 1)
        for cell in row
    ]
    actual = [(p["set"], p["section"], float(p["t"])) for p in cps]
    if actual != expected:
        raise RuntimeError(f"Control points mismatch: expected {expected}, got {actual}")
    for p in cps:
        if p["feature_id"] not in parents:
            raise RuntimeError(f"Control point feature {p['feature_id']} not in loft parents")
    return {
        "control_window": cw,
        "feature_id": op["feature_id"],
        "parent_ids": sorted(parents),
        "control_point_feature_ids": [p["feature_id"] for p in cps],
        "area_mm2": area,
        "saved_file_reloaded_and_verified": True,
    }


async def run_live() -> dict[str, Any]:
    cb = await _call_ok("creo_callback_status", {"detail": "full"})
    if cb.get("readiness") != "ready" or cb.get("reason") != "live_identity_verified":
        raise RuntimeError(f"Callback not ready: {cb.get('readiness')} / {cb.get('reason')}")
    if panel_profiles.host_release(bridge.surface_loft_admission_identity()) != 42:
        raise RuntimeError("Requires Creo 10 (release 42)")

    report: dict[str, Any] = {
        "callback": {
            "readiness": cb.get("readiness"),
            "reason": cb.get("reason"),
            "dll_sha256": cb.get("dll_sha256"),
            "protocol": cb.get("protocol"),
        },
        "fail_closed_checks": await _check_fail_closed_public_entries(),
    }
    print(
        f"fail_closed_checks: {len(report['fail_closed_checks'])}/10 rejected",
        flush=True,
    )

    # 1. Public blackbox positive case via MCP creo_execute_plan (Model A)
    model_a, rev_a, file_a, _ = await _create_two_arc_part()
    sub_a = await _call_ok(
        "creo_execute_plan",
        {
            "model_id": model_a,
            "expected_revision": rev_a,
            "operations": [_panel_loft(_skew_cp())],
        },
    )
    job_a = await _wait_job(sub_a["job_id"])
    if job_a.get("status") != "succeeded":
        raise RuntimeError(f"Public E2E Model A failed: {job_a}")
    res_a = _verify_control_loft(
        _native_result(sub_a["job_id"]),
        expected_groups=_skew_cp(),
        min_control_window=0,
    )
    report["public_single_window"] = {"model_id": model_a, "job_id": sub_a["job_id"], **res_a}
    print("public_single_window:", json.dumps(report["public_single_window"]), flush=True)

    # 2. Multi-window N>1 test: open a separate part in Window 1, then run Model B in Window N>1
    bg_win = await _open_background_window()
    model_b, rev_b, _file_b, _ = await _create_two_arc_part()
    sub_b = await _call_ok(
        "creo_execute_plan",
        {
            "model_id": model_b,
            "expected_revision": rev_b,
            "operations": [_panel_loft(_skew_cp())],
        },
    )
    job_b = await _wait_job(sub_b["job_id"])
    if job_b.get("status") != "succeeded":
        raise RuntimeError(f"Multi-window Model B failed: {job_b}")
    res_b = _verify_control_loft(
        _native_result(sub_b["job_id"]),
        expected_groups=_skew_cp(),
        min_control_window=1,
    )
    if abs(res_b["area_mm2"] - 2109.548122) > 1e-2:
        raise RuntimeError(f"Unexpected skew area on Model B: {res_b['area_mm2']}")
    report["multi_window_success"] = {
        "background_window": bg_win,
        "window2_model_id": model_b,
        "job_id": sub_b["job_id"],
        **res_b,
    }
    print("multi_window_success:", json.dumps(report["multi_window_success"]), flush=True)

    # 3. Multi-window N>1 failure rollback test (open a fresh second window before Model C)
    bg_win_c = await _open_background_window()
    model_c, rev_c, _file_c, feat_ids_c = await _create_two_arc_part()
    before_c = generic_bridge.model_info(model_c)
    sub_c = await _call_ok(
        "creo_execute_plan",
        {
            "model_id": model_c,
            "expected_revision": rev_c,
            "operations": [_panel_loft(_skew_cp())],
            "assertions": {"require_solid": True},
        },
    )
    job_c = await _wait_job(sub_c["job_id"])
    if job_c.get("status") != "failed":
        raise RuntimeError(f"Multi-window rollback Model C expected failed, got: {job_c}")
    native_c = _native_result(sub_c["job_id"])
    after_c = generic_bridge.model_info(model_c)
    cw_c = (native_c.get("operations") or [{}])[0].get("control_window")
    after_feat_ids_c = [f["id"] for f in (native_c.get("inspection") or {}).get("features", [])]
    if not (
        native_c.get("rollback_succeeded") is True
        and native_c.get("inspection_source") == "rollback_verified"
        and isinstance(cw_c, int)
        and cw_c >= 1
        and after_feat_ids_c == feat_ids_c
        and before_c["revision"] == after_c["revision"]
        and before_c["part_sha256"] == after_c["part_sha256"]
    ):
        raise RuntimeError(f"Multi-window rollback unverified: cw={cw_c}, native={native_c}")
    report["multi_window_rollback"] = {
        "background_window": bg_win_c,
        "model_id": model_c,
        "job_id": sub_c["job_id"],
        "control_window": cw_c,
        "rollback_succeeded": True,
        "inspection_source": native_c.get("inspection_source"),
        "feature_ids_restored": after_feat_ids_c,
        "revision_unchanged": after_c["revision"],
    }
    print("multi_window_rollback:", json.dumps(report["multi_window_rollback"]), flush=True)
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", required=True)
    parser.add_argument("--confirm-session-usable", action="store_true", required=True)
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args()
    report = asyncio.run(run_live())
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print("ALL PUBLIC E2E & MULTI-WINDOW CHECKS PASSED", flush=True)


if __name__ == "__main__":
    main()
