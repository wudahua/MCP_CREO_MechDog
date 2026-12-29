"""Offline verification of one +Z material profile from creo_probe_points."""

from __future__ import annotations

import math
from typing import Any

# Only for checking redundant representations of the same native measurement.
_READBACK_EPS_MM = 1e-7


def _finite(value: object) -> bool:
    try:
        return type(value) in (int, float) and math.isfinite(value)
    except OverflowError:
        return False


def _success(code: object) -> bool:
    return type(code) is int and code == 0


def _same_point(value: object, expected: tuple[float, ...]) -> bool:
    return (
        isinstance(value, list)
        and len(value) == len(expected)
        and all(_finite(v) and abs(v - e) <= _READBACK_EPS_MM for v, e in zip(value, expected))
    )


def _read_profile(row: dict[str, Any]) -> list[list[float]] | None:
    point = row["point_mm"]
    if (
        row.get("on_boundary") is not False
        or not _success(row.get("direction_query_code", 0))
        or not _success(row.get("ray_query_code", 0))
        or len(point) != 3
        or not all(map(_finite, point))
        or not _same_point(row.get("interval_origin_mm"), tuple(point))
    ):
        return None

    hits = row.get("ray_hits_mm")
    offsets = row.get("material_intervals_mm")
    world = row.get("material_intervals_world_mm")
    if not all(isinstance(v, list) for v in (hits, offsets, world)):
        return None
    # Native interval pairing can leave a final unmatched hit. Never drop it silently.
    if len(hits) != 2 * len(world) or len(offsets) != len(world) or not all(map(_finite, hits)):
        return None
    if any(b <= a for a, b in zip(hits, hits[1:])):
        return None

    x, y, z = point
    profile = []
    for i, interval in enumerate(world):
        a, b = hits[2 * i : 2 * i + 2]
        if (
            not isinstance(interval, dict)
            or not _same_point(offsets[i], (a, b))
            or not _same_point(interval.get("start_mm"), (x, y, z + a))
            or not _same_point(interval.get("end_mm"), (x, y, z + b))
        ):
            return None
        profile.append([interval["start_mm"][2], interval["end_mm"][2]])
    return profile


def check_blind_hole_z(
    probe: dict[str, Any],
    *,
    model_id: str,
    revision: int,
    xy_mm: tuple[float, float],
    base_z_mm: float,
    top_z_mm: float,
    depth_mm: float,
    tolerance_mm: float,
) -> dict[str, Any]:
    """Check a single flat-bottom blind hole in a plate with a known top and base.

    The caller supplies independent model, revision and geometry expectations.
    PASS applies only to the requested line, not the hole diameter or the full part.
    The native report already expresses distances in mm regardless of model units.
    """
    floor = top_z_mm - depth_mm
    if (
        not isinstance(model_id, str)
        or not model_id.strip()
        or type(revision) is not int
        or revision < 0
        or len(xy_mm) != 2
        or not all(map(_finite, (*xy_mm, base_z_mm, top_z_mm, floor, depth_mm, tolerance_mm)))
        or not 0 <= tolerance_mm < min(depth_mm, floor - base_z_mm)
    ):
        raise ValueError("Expected a valid model, revision and resolvable blind depth in mm")

    result = {
        "model_id": model_id,
        "revision": revision,
        "xy_mm": list(xy_mm),
        "expected_z_mm": [[base_z_mm, floor]],
        "actual_z_mm": None,
        "status": "UNKNOWN",
        "code": "INVALID_PROBE",
    }
    if probe.get("model_id") != model_id or probe.get("revision") != revision:
        return result | {"code": "SNAPSHOT_MISMATCH"}
    if (
        type(probe["revision"]) is not int
        or probe.get("status") != "measured"
        or not _success(probe.get("query_code"))
        or not isinstance(probe.get("units"), str)
        or not probe["units"].strip()
        or not _finite(probe.get("scale_to_mm"))
        or probe["scale_to_mm"] <= 0
        or probe.get("direction") != [0, 0, 1]
        or not all(map(_finite, probe["direction"]))
        or not isinstance(probe.get("results"), list)
    ):
        return result

    matches = [
        r
        for r in probe["results"]
        if isinstance(r, dict)
        and isinstance(r.get("point_mm"), list)
        and _same_point(r["point_mm"][:2], xy_mm)
    ]
    if len(matches) != 1:
        return result | {"code": "RAY_NOT_UNIQUE"}
    spans = _read_profile(matches[0])
    if spans is None:
        return result
    result["actual_z_mm"] = spans
    if (
        len(spans) == 1
        and abs(spans[0][0] - base_z_mm) <= tolerance_mm
        and abs(spans[0][1] - floor) <= tolerance_mm
    ):
        return result | {"status": "PASS", "code": "PROFILE_MATCH"}
    if (
        len(spans) == 2
        and abs(spans[0][0] - base_z_mm) <= tolerance_mm
        and abs(spans[-1][1] - top_z_mm) <= tolerance_mm
    ):
        return result | {
            "status": "FAIL",
            "code": "BLIND_CLOSED",
            "cap_mm": spans[-1][1] - spans[-1][0],
        }
    return result | {"status": "FAIL", "code": "PROFILE_MISMATCH"}
