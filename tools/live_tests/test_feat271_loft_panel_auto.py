"""FEAT-271 private Creo 10 probe on fresh parallel arcs. No public schema change."""

import argparse
import asyncio
import math
from pathlib import Path
from unittest.mock import patch

from creo_mechdog import bridge, generic_bridge, panel_profiles, server
from tools.live_tests.test_feat271_loft_control_points import native_result, snapshot
from tools.live_tests.test_feat271_loft_panel_controls import check_boundary, panel


def arcs():
    return [
        dict(
            op="sketch",
            label=f"cp_line{i}",
            plane="XY",
            offset=z,
            entities=[dict(type="arc", name=f"arc{i}", three_points=[[-20, 0], [0, 6], [20, 0]])],
        )
        for i, z in enumerate((0, 50))
    ]


def pairs(*rows):
    return [[dict(section=i, t=t) for i, t in enumerate(row)] for row in rows]


def attach(request, model, groups):
    guard = request["panel_guard"]
    ops = request["operations"]
    if (
        request["new"]
        or request["model"]["model_id"] != model
        or len(ops) != 1
        or ops[0]["label"] != "panel_base"
        or ops[0]["creation_route"] != "resident_panel"
        or not guard["nonce"]
        or guard["nonce"] != ops[0]["panel"]["nonce"]
        or guard["job_id"] != ops[0]["panel"]["job_id"]
        or request["verify_mode"] == "memory"
    ):
        raise RuntimeError("Unexpected private request")
    ops[0]["panel"]["control_points"] = groups


def verified_area(result, groups):
    state = result["inspection"]
    op = result["operations"][0]
    if not (
        result["saved_file_reloaded_and_verified"] is True
        and result["creo_release_numeric"] == 42
        and state["healthy"]
        and len(state["quilts"]) == 1
        and op["exit_observation"]["closed"]
    ):
        raise RuntimeError("Missing verified loft")
    area = state["quilts"][0]["area_mm2"]
    if not math.isfinite(area) or area <= 0:
        raise RuntimeError("Missing area")
    if groups:
        graph = {f["id"]: f for f in state["features"]}
        parents = graph[op["feature_id"]]["parent_ids"]
        points = op["control_points"]
        expected = [
            (k, cell["section"], cell["t"]) for k, row in enumerate(groups, 1) for cell in row
        ]
        if (
            [(p["set"], p["section"], p["t"]) for p in points] != expected
            or len({p["feature_id"] for p in points}) != len(expected)
            or any(
                p["feature_id"] not in parents or not graph[p["feature_id"]]["parent_ids"]
                for p in points
            )
        ):
            raise RuntimeError("Missing reloaded control dependencies")
    return area


def run_case(name, groups=None, rollback=False, fail_after=False):
    print(name, flush=True)
    job = generic_bridge.submit(arcs())
    base = native_result(job, "succeeded")
    if not base["saved_file_reloaded_and_verified"]:
        raise RuntimeError("Unverified checkpoint")
    model = job["model_id"]
    before = generic_bridge.model_info(model)
    write = bridge.write_json

    def write_probe(path, value, *args, **kwargs):
        if groups and Path(path).name == "request.json" and "panel_guard" in value:
            attach(value, model, groups)
        return write(path, value, *args, **kwargs)

    # A quilt cannot satisfy a solid assertion. Force failure after creation,
    # while the checkpoint is still the original two sketches.
    assertions = {"require_solid": True} if fail_after else None
    rollback = rollback or fail_after
    with patch.object(bridge, "write_json", write_probe):
        job = generic_bridge.submit(
            [panel()], model_id=model, expected_revision=before["revision"], assertions=assertions
        )
    result = native_result(job, "failed" if rollback else "succeeded")
    after = generic_bridge.model_info(model)
    if rollback:
        if not (
            result["rollback_succeeded"] is True
            and snapshot(result) == snapshot(base)
            and ("Solid assertion failed" if fail_after else "PANEL_CP_PARAMETER")
            in result["message"]
            and not after.get("pending_job")
            and all(before[k] == after[k] for k in ("revision", "part_sha256"))
        ):
            raise RuntimeError("Rollback unverified")
        print("rollback verified", model, flush=True)
        return None
    area = verified_area(result, groups)
    print(
        model,
        "saved_file_reloaded_and_verified=true",
        area,
        "mm2",
        result["operations"][0].get("control_window"),
        flush=True,
    )
    return area


def run():
    check_boundary()
    cb = asyncio.run(server.creo_callback_status())
    print(
        {key: cb.get(key) for key in ("readiness", "reason", "dll_sha256", "protocol")}, flush=True
    )
    if (
        cb.get("readiness") != "ready"
        or panel_profiles.host_release(bridge.surface_loft_admission_identity()) != 42
    ):
        raise RuntimeError("Requires ready Creo 10 callback")
    baseline = run_case("free")
    run_case("reject after first point", pairs((0.5, 1.2)), rollback=True)
    skew = run_case("skew", pairs((0.79, 0.50)))
    aligned = run_case("aligned", pairs((0.5, 0.5)))
    run_case("reject after loft", pairs((0.79, 0.5)), fail_after=True)
    run_case("endpoints", pairs((0, 0), (1, 1)))
    if abs(skew - aligned) < 1e-3 or abs(aligned - baseline) >= abs(skew - baseline):
        raise RuntimeError("No measurable return toward the parallel-arc baseline")
    print("area comparison only, no proof of global non-intersection", baseline, skew, aligned)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", required=True)
    parser.add_argument("--confirm-session-usable", action="store_true", required=True)
    parser.parse_args()
    run()
