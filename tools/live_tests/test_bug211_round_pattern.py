"""BUG-211 developer controls for round, axis pattern and their combination."""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from creo_mechdog import bridge, generic_bridge
from tools.live_tests.test_feedback0430_live import job_revision, run_ops

CENTERS = [(15, 0), (0, 15), (-15, 0), (0, -15)]
THICKNESS = 8
HOLE_RADIUS = 3
DISK_RADIUS = 30
ROUND_RADIUS = 1
RIM_ROUND_RADIUS = 2


def contents(model_id: str, section: str) -> list[dict]:
    return generic_bridge.inspect_model(model_id, "full", section)["data"][section]


def volume(model_id: str) -> float:
    return generic_bridge.inspect_model(model_id)["inspection"]["volume_mm3"]


def sketch(label: str, centers: list[tuple[int, int]], radius: int) -> dict:
    return {
        "op": "sketch",
        "plane": "XY",
        "label": label,
        "entities": [
            {"type": "circle", "name": f"c{i}", "center": list(center), "radius": radius}
            for i, center in enumerate(centers)
        ],
    }


def extrude(label: str, profile: str, depth: int, mode: str) -> dict:
    return {
        "op": "extrude",
        "label": label,
        "sketch": profile,
        "depth": depth,
        "direction": "symmetric",
        "mode": mode,
    }


def edit(prior: dict, operations: list[dict], *, allow_failure: bool = False) -> dict:
    return run_ops(
        operations,
        model_id=prior["model_id"],
        expected_revision=job_revision(prior),
        allow_failure=allow_failure,
    )


def verify_saved(job: dict) -> None:
    assert job["result"].get("saved_file_reloaded_and_verified") is True, job["job_id"]


def make_disk(centers: list[tuple[int, int]]) -> dict:
    disk = run_ops(
        [
            sketch("disk_profile", [(0, 0)], DISK_RADIUS),
            extrude("disk", "disk_profile", THICKNESS, "add"),
            sketch("hole_profile", centers, HOLE_RADIUS),
            extrude("hole", "hole_profile", 12, "cut"),
        ],
        model_name=f"round_pattern_{uuid4().hex[:10]}",
    )
    verify_saved(disk)
    surfaces = contents(disk["model_id"], "surfaces")
    wall = next(s for s in surfaces if math.isclose(s.get("radius") or 0, DISK_RADIUS))
    axis = edit(
        disk,
        [
            {
                "op": "datum_axis",
                "label": "disk_axis",
                "references": [{"kind": "surface", "id": wall["id"]}],
            },
        ],
    )
    verify_saved(axis)
    return axis


def pattern(leader: str, regen_method: str = "general") -> dict:
    return {
        "op": "axis_pattern",
        "label": "quarter_pattern",
        "leader": leader,
        "axis": {"kind": "datum_axis_feature", "label": "disk_axis"},
        "count": 4,
        "increment_deg": 90,
        "regen_method": regen_method,
    }


def hole_rim_ids(model_id: str, centers: list[tuple[int, int]]) -> list[int]:
    records = contents(model_id, "edges")
    ids = []
    for center in centers:
        matches = []
        for edge in records:
            arc = edge.get("arc")
            if not arc or not math.isclose(arc["radius"], HOLE_RADIUS, abs_tol=1e-5):
                continue
            if math.dist(arc["origin"], [*center, THICKNESS / 2]) < 1e-5:
                matches.append(edge["id"])
        assert matches, (center, records)
        ids.append(min(matches))
    return ids


def round_op(model_id: str, centers: list[tuple[int, int]]) -> dict:
    return {
        "op": "round",
        "label": "rim_round",
        "size": ROUND_RADIUS,
        "references": [
            {"edge": {"kind": "edge", "id": edge_id}} for edge_id in hole_rim_ids(model_id, centers)
        ],
    }


def disk_rim_ids(model_id: str) -> list[int]:
    """The two circular edges of the disk's outer wall (top and bottom)."""
    records = contents(model_id, "edges")
    ids = []
    for z in (THICKNESS / 2, -THICKNESS / 2):
        matches = [
            edge["id"]
            for edge in records
            if (arc := edge.get("arc"))
            and math.isclose(arc["radius"], DISK_RADIUS, abs_tol=1e-5)
            and math.dist(arc["origin"], [0, 0, z]) < 1e-5
        ]
        assert matches, (z, records)
        ids.append(min(matches))
    return ids


def disk_rim_round_op(model_id: str, size: float) -> dict:
    return {
        "op": "round",
        "label": "disk_rim_round",
        "size": size,
        "references": [
            {"edge": {"kind": "edge", "id": edge_id}} for edge_id in disk_rim_ids(model_id)
        ],
    }


def pattern_result(
    job: dict, prior: dict, prior_volume: float, expected_volume: float | None = None
) -> dict:
    """Common record for a pattern attempt that is allowed to fail."""
    result = job["result"]
    entry = {
        "job_id": job["job_id"],
        "status": job["status"],
        "message": job.get("message"),
        "failed_features": result.get("failed_features"),
        "saved_file_reloaded_and_verified": result.get("saved_file_reloaded_and_verified"),
        "rollback_succeeded": result.get("rollback_succeeded"),
        "volume": volume(prior["model_id"]),
    }
    if job["status"] != "succeeded":
        assert result.get("rollback_succeeded") is True, job.get("message")
        assert generic_bridge.model_info(prior["model_id"])["revision"] == job_revision(prior)
        assert math.isclose(entry["volume"], prior_volume, abs_tol=0.01), entry
    else:
        verify_saved(job)
        if expected_volume is not None:
            assert math.isclose(entry["volume"], expected_volume, abs_tol=0.2), entry
    return entry


def run() -> dict:
    first = make_disk(CENTERS[:1])
    only_pattern = edit(first, [pattern("hole")])
    verify_saved(only_pattern)
    only_pattern_volume = volume(first["model_id"])
    expected = math.pi * (DISK_RADIUS**2 - 4 * HOLE_RADIUS**2) * THICKNESS
    assert len(hole_rim_ids(first["model_id"], CENTERS)) >= 4
    assert math.isclose(only_pattern_volume, expected, abs_tol=0.2), only_pattern_volume

    second = make_disk(CENTERS)
    before = volume(second["model_id"])
    only_round = edit(second, [round_op(second["model_id"], CENTERS[:1])])
    verify_saved(only_round)
    rounded = volume(second["model_id"])
    delta = before - rounded
    assert not math.isclose(delta, 0, abs_tol=0.2), (before, rounded)
    combined = edit(only_round, [pattern("rim_round")], allow_failure=True)
    combined_volume = volume(second["model_id"])
    if combined["status"] == "succeeded":
        verify_saved(combined)
        assert math.isclose(before - combined_volume, 4 * delta, abs_tol=0.2), combined_volume
    else:
        assert combined["status"] == "failed", combined["status"]
        assert combined["result"].get("rollback_succeeded") is True, combined["message"]
        assert generic_bridge.model_info(second["model_id"])["revision"] == job_revision(only_round)
        assert math.isclose(combined_volume, rounded, abs_tol=0.01), combined_volume
    # A failed attempt rolls back to the round, so the other regeneration
    # options can be tried on the very same model.
    hole_round_by_method = {"general": combined["status"]}
    for method in ("identical", "varying"):
        attempt = edit(only_round, [pattern("rim_round", method)], allow_failure=True)
        hole_round_by_method[method] = pattern_result(
            attempt, only_round, rounded, rounded - 3 * delta
        )
        if attempt["status"] == "succeeded":
            # The model now carries the pattern; no further attempt on it.
            break

    third = make_disk(CENTERS)
    multi_edge = edit(third, [round_op(third["model_id"], CENTERS)])
    verify_saved(multi_edge)
    multi_edge_volume = volume(third["model_id"])
    assert math.isclose(before - multi_edge_volume, 4 * delta, abs_tol=0.2), multi_edge_volume

    # Closest to the reported plan: a round on the disk's own two rim edges,
    # then a 4 x 90 pattern of that round about the disk axis. The rim round
    # is already rotationally symmetric, so every member coincides with the
    # leader; what the kernel does with that is the point of this control.
    fourth = make_disk(CENTERS[:1])
    fourth_before = volume(fourth["model_id"])
    rim_round = edit(fourth, [disk_rim_round_op(fourth["model_id"], RIM_ROUND_RADIUS)])
    verify_saved(rim_round)
    rim_rounded = volume(fourth["model_id"])
    assert rim_rounded < fourth_before, (fourth_before, rim_rounded)
    rim_pattern = edit(rim_round, [pattern("disk_rim_round")], allow_failure=True)
    rim_pattern_entry = {"general": pattern_result(rim_pattern, rim_round, rim_rounded)}
    for method in ("identical", "varying"):
        attempt = edit(rim_round, [pattern("disk_rim_round", method)], allow_failure=True)
        rim_pattern_entry[method] = pattern_result(attempt, rim_round, rim_rounded, rim_rounded)
        if attempt["status"] == "succeeded":
            break

    # Does a preceding rim round break a hole pattern that worked without it?
    fifth = make_disk(CENTERS[:1])
    fifth_round = edit(fifth, [disk_rim_round_op(fifth["model_id"], RIM_ROUND_RADIUS)])
    verify_saved(fifth_round)
    fifth_rounded = volume(fifth["model_id"])
    hole_after_round = edit(fifth_round, [pattern("hole")], allow_failure=True)
    hole_after_round_entry = pattern_result(hole_after_round, fifth_round, fifth_rounded)
    if hole_after_round["status"] == "succeeded":
        hole_after_round_entry["volume_before_pattern"] = fifth_rounded
        hole_after_round_entry["three_holes_mm3"] = 3 * math.pi * HOLE_RADIUS**2 * THICKNESS
        assert math.isclose(
            fifth_rounded - hole_after_round_entry["volume"],
            hole_after_round_entry["three_holes_mm3"],
            abs_tol=0.5,
        ), hole_after_round_entry
    return {
        "worker": bridge.worker_build_identity(),
        "pattern_only_job": only_pattern["job_id"],
        "pattern_only_volume": only_pattern_volume,
        "round_only_job": only_round["job_id"],
        "round_only_volume": rounded,
        "round_plus_pattern_job": combined["job_id"],
        "round_plus_pattern_status": combined["status"],
        "round_plus_pattern_message": combined.get("message"),
        "round_plus_pattern_volume": combined_volume,
        "round_plus_pattern_failed_features": combined["result"].get("failed_features"),
        "round_plus_pattern_saved_reload": combined["result"].get(
            "saved_file_reloaded_and_verified"
        ),
        "round_plus_pattern_rollback_succeeded": combined["result"].get("rollback_succeeded"),
        "hole_round_pattern_by_regen_method": hole_round_by_method,
        "multi_edge_job": multi_edge["job_id"],
        "multi_edge_volume": multi_edge_volume,
        "multi_edge_saved_reload": True,
        "rim_round_radius": RIM_ROUND_RADIUS,
        "rim_round_job": rim_round["job_id"],
        "rim_round_volume": rim_rounded,
        "rim_round_pattern": rim_pattern_entry,
        "hole_pattern_after_rim_round": hole_after_round_entry,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--confirm-session-usable", action="store_true", required=True)
    parser.parse_args()
    report = run()
    path = ROOT / "build" / f"bug211_round_pattern_{report['multi_edge_job'][:8]}.json"
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
