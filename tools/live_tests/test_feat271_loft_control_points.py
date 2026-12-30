"""Private Creo 10 FEAT-271 control point probe. Never use on existing models."""

import argparse
import asyncio
import json
import time
from copy import deepcopy
from unittest.mock import patch

from creo_mechdog import bridge, generic_bridge, panel_profiles, server
from creo_mechdog.surface_ops import SurfaceLoftOp, validate_loft_control_probe


def groups():
    return [
        [{"section": i, "t": t, "xyz": [40 * t, 0, 20 * i]} for i in range(2)] for t in (0.25, 0.75)
    ]


def wait(job):
    job_id = job["job_id"]
    print(job_id, flush=True)
    deadline = time.monotonic() + 240
    while time.monotonic() < deadline:
        state = asyncio.run(
            server.creo_get_job(job_id=job_id, detail="compact", limit=50, wait_seconds=20)
        )
        if state["status"] in {"succeeded", "failed", "unknown_outcome"}:
            return state
        time.sleep(1)
    raise TimeoutError(job_id)


LOFT = {"op": "surface_loft", "label": "cp_probe", "sections": ["cp_a", "cp_b"]}


def cases():
    yield "SURFACE_LOFT_EXTRACT_UNSUPPORTED", groups()
    for code, field, value in [
        ("SECTION", "section", 2),
        ("RANGE", "t", 1.1),
        ("RANGE", "xyz", [1e7, 0, 20]),
        ("DUPLICATE", "t", 0.25),
        ("ORDER", "t", 0.1),
    ]:
        points = groups()
        points[1][1][field] = value
        yield "LOFT_CP_" + code, points
    points = groups()
    yield "LOFT_CP_COUNT", []
    points[0].pop()
    yield "LOFT_CP_COUNT", points
    points = groups()
    points[1][1]["xyz"] = points[1][0]["xyz"]
    yield "LOFT_CP_MAPPING", points
    points = groups()
    points[1][1]["xyz"][0] += 1
    yield "LOFT_CP_MAPPING", points


def snapshot(result):
    inspection = result["inspection"]
    if (
        not inspection["healthy"]
        or inspection["quilts"]
        or inspection["surfaces"]
        or not inspection["features"]
    ):
        raise RuntimeError("Unexpected section model geometry")
    return sorted(
        (f["id"], f["type"], f["status"], f["incomplete"]) for f in inspection["features"]
    )


def native_result(job, expected):
    state = wait(job)
    if state["status"] != expected:
        raise RuntimeError(state["message"])
    return json.loads(
        (bridge.JOBS / job["job_id"] / "native_result.json").read_text(encoding="utf-8")
    )


def run():
    if panel_profiles.host_release(bridge.surface_loft_admission_identity()) != 42:
        raise RuntimeError("Requires ready Creo 10")
    sketches = [
        {
            "op": "sketch",
            "label": name,
            "plane": "XY",
            "offset": z,
            "entities": [{"type": "line", "name": name + "_line", "start": [0, 0], "end": [40, 0]}],
        }
        for name, z in zip(("cp_a", "cp_b"), (0, 20), strict=True)
    ]
    job = generic_bridge.submit(sketches)
    base = native_result(job, "succeeded")
    if base["saved_file_reloaded_and_verified"] is not True or base["creo_release_numeric"] != 42:
        raise RuntimeError("Baseline not verified")
    before = snapshot(base)
    model_id = job["model_id"]
    revision = generic_bridge.model_info(model_id)["revision"]
    print("baseline", model_id, revision, len(before), flush=True)

    gate = generic_bridge.require_kernel_completion

    def submit_probe(points):
        # Test a raw worker request on this new model only. Keep the channel,
        # revision guard, worker availability, runner and rollback unchanged.
        def inject(operations, identity):
            if (
                panel_profiles.host_release(identity) != 42
                or len(operations) != 1
                or operations[0]["label"] != "cp_probe"
            ):
                raise RuntimeError("unexpected probe")
            try:
                gate(operations, identity)
            except ValueError as exc:
                if "ProFeatureElemtreeExtract (-18)" not in str(exc):
                    raise
            else:
                raise RuntimeError("Recheck the kernel boundary before probing")
            operations[0]["control_points"] = points
            operations[0]["accept_unverified_completion"] = True

        with patch.object(generic_bridge, "require_kernel_completion", inject):
            return generic_bridge.submit(
                [deepcopy(LOFT)], model_id=model_id, expected_revision=revision
            )

    for code, points in cases():
        result = native_result(submit_probe(points), "failed")
        op = result["operations"][0]
        if not (
            result["rollback_succeeded"] is True
            and result["inspection_source"] == "rollback_verified"
            and snapshot(result) == before
            and generic_bridge.model_info(model_id)["revision"] == revision
            and code in result["message"]
            and result["saved_file_reloaded_and_verified"] is False
        ):
            raise RuntimeError(result["message"])
        if code.startswith("LOFT_CP_"):
            if op.get("control_points_error") != code or "create_code" in op:
                raise RuntimeError(op)
        elif (
            op["control_groups_verified"],
            op["create_code"],
            op["extract_code"],
            op["extract_create_code"],
        ) != (2, 0, -18, -18):
            raise RuntimeError(op)
        print("PASS", code, "rollback_verified", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--confirm-session-usable", action="store_true")
    args = parser.parse_args()
    for expected, payload in cases():
        try:
            validate_loft_control_probe(SurfaceLoftOp(**LOFT), payload)
        except ValueError as exc:
            if str(exc) != expected and (str(exc), expected) != (
                "LOFT_CP_AMBIGUOUS",
                "LOFT_CP_MAPPING",
            ):
                raise
        else:
            if expected not in ("SURFACE_LOFT_EXTRACT_UNSUPPORTED", "LOFT_CP_MAPPING"):
                raise RuntimeError(f"Missed {expected}")
    if args.live:
        if not args.confirm_session_usable:
            parser.error("--live requires --confirm-session-usable")
        run()
