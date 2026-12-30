"""FEAT-271 Task 3.2. Offline by default. Live requires a verified private probe adapter."""

import argparse
import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from creo_mechdog.modeling_recipes import reference_route  # noqa: E402
from creo_mechdog.quilt_offset_probe import (  # noqa: E402
    OffsetFailure,
    OffsetReceipt,
    QuiltOffsetProbe,
    Snapshot,
)
from creo_mechdog.schema import validate_operations  # noqa: E402
from creo_mechdog.validation_errors import OperationValidationError  # noqa: E402
from tools.test_surface_revolve import CUT_PLANE_X_MM, RADIUS_MM, revolve_plan, trim_plan  # noqa: E402

DISTANCE = 1.5
EDIT_RADIUS = 9.0


def request(source, distance=DISTANCE, direction="outward"):
    return QuiltOffsetProbe.model_validate(
        {
            "op": "quilt_offset",
            "label": "independent_offset",
            "reference": {"kind": "quilt", "id": source},
            "distance": distance,
            "direction": direction,
        }
    ).model_dump()


def trim(target):
    plan = trim_plan("one")
    plan[-1]["target"] = {"kind": "quilt", "id": target}
    validate_operations(plan)
    return plan


def cases(source):
    torus = revolve_plan()
    torus[0]["entities"][1] = {
        "type": "circle",
        "name": "tube",
        "center": [0, 5],
        "radius": 2,
    }
    torus[1]["label"] = "torus_quilt"
    return {
        "sphere": (revolve_plan(), request(source)),
        "excessive_offset": (revolve_plan(), request(source, 9, "inward")),
        "self_intersection": (torus, request(source, 3.5)),
        "regeneration_failed": (revolve_plan(), request(source)),
    }


def check_measurement(actual, expected, tolerance=0.001):
    if type(actual) not in (int, float) or not math.isclose(
        actual, expected, rel_tol=0, abs_tol=tolerance
    ):
        raise ValueError(f"measurement {actual!r} outside {expected} +/- {tolerance}")


def offline():
    plans = cases(1)
    for plan, probe in plans.values():
        validate_operations(plan)
        try:
            validate_operations([probe])
        except OperationValidationError as error:
            if error.errors()[0]["type"] != "quilt_offset_unavailable":
                raise
        else:
            raise RuntimeError("public quilt_offset unexpectedly accepted")
    trim(1)
    trim(2)
    check_measurement(RADIUS_MM + DISTANCE, 9.5)
    check_measurement(EDIT_RADIUS + DISTANCE, 10.5)
    tube = plans["self_intersection"][0][0]["entities"][1]
    if (
        plans["excessive_offset"][1]["distance"] <= RADIUS_MM
        or tube["radius"] + plans["self_intersection"][1]["distance"] <= tube["center"][1]
    ):
        raise ValueError("negative fixtures no longer cross their singularities")
    return {
        "reference": reference_route("standard_quilt_offset"),
        "offline": "passed",
        "cases": list(plans),
        "radii_mm": [[RADIUS_MM, 9.5], [EDIT_RADIUS, 10.5]],
    }


def verify_spheres(observation, receipt, radius):
    if observation["saved_file_reloaded_and_verified"] is not True:
        raise ValueError("missing reload")
    for target, expected in (
        (receipt.source_quilt_id, radius),
        (receipt.quilt_id, radius + DISTANCE),
    ):
        sphere = observation["spheres"][str(target)]
        check_measurement(sphere["radius_mm"], expected)
        check_measurement(sphere["area_mm2"], 4 * math.pi * expected**2, 0.1)
        check_measurement(sphere["center_distance_from_origin_mm"], 0)


def run_live(adapter):
    """One fresh model per case. Adapter handles single submissions and job polling.

    trim_copy must start from the same saved, unedited pair for each target.
    The regeneration case requires private fault injection before commit.
    """
    for case, (plan, _) in cases(1).items():
        model, initial = adapter.build(plan)
        before = Snapshot.model_validate(initial)
        if before.solid_body_count or before.nonempty_quilt_ids != [before.source_quilt_id]:
            raise ValueError("expected one isolated source quilt")
        probe = cases(before.source_quilt_id)[case][1]
        raw = adapter.offset(
            model,
            probe,
            expected_revision=before.revision,
            inject_regen_failure=case == "regeneration_failed",
        )
        if case != "sphere":
            failure = OffsetFailure.model_validate(raw)
            if failure.reason != case or failure.before != before:
                raise ValueError(f"wrong rejection or baseline for {case}")
            continue
        receipt = OffsetReceipt.model_validate(raw)
        if receipt.before != before or receipt.direction != probe["direction"]:
            raise ValueError("wrong baseline or direction")
        check_measurement(receipt.measured_normal_distance_mm, DISTANCE)
        revision = receipt.after.revision
        verify_spheres(adapter.reload_and_measure(model, revision), receipt, RADIUS_MM)
        for target, radius in ((receipt.source_quilt_id, RADIUS_MM), (receipt.quilt_id, 9.5)):
            result = adapter.trim_copy(model, revision, trim(target))
            if (
                result["saved_file_reloaded_and_verified"] is not True
                or result["target_quilt_id"] != target
            ):
                raise ValueError("trim target or reload mismatch")
            # The native side flag can select either spherical segment.
            area = result["retained_area_mm2"]
            cap = 2 * math.pi * radius * (radius - CUT_PLANE_X_MM)
            check_measurement(min(area, 4 * math.pi * radius**2 - area), cap, 0.1)
        edited = adapter.edit_radius(model, revision, "meridian_half", EDIT_RADIUS)
        if edited <= revision:
            raise ValueError("source edit did not advance revision")
        verify_spheres(adapter.reload_and_measure(model, edited), receipt, EDIT_RADIUS)


def main(argv=None, *, adapter=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--confirm-session-usable", action="store_true")
    parser.add_argument("--report", default=None, help="Optional JSON report output path.")
    args = parser.parse_args(argv)
    if args.live and not args.confirm_session_usable:
        parser.error("--live requires --confirm-session-usable")
    report = offline()
    exit_code = 0
    if args.live:
        if adapter is None:
            report = {
                **report,
                "status": "blocked",
                "native_called": False,
                "reason": "standard_offset_reference_and_adapter_missing",
            }
            exit_code = 2
        else:
            run_live(adapter)
            report["live"] = "passed"
    payload = json.dumps(report, ensure_ascii=False, indent=2)
    if args.report:
        out_path = Path(args.report)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(payload + "\n", encoding="utf-8")
    print(payload)
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
