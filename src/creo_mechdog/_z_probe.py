"""Read a single verified +Z line from a point probe without changing its result."""

from __future__ import annotations

import math
from typing import Any

# Only for checking redundant representations of the same native measurement.
READBACK_EPS_MM = 1e-7


def finite(value: object) -> bool:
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
        and all(finite(v) and abs(v - e) <= READBACK_EPS_MM for v, e in zip(value, expected))
    )


def _read_profile(row: dict[str, Any]) -> list[list[float]] | None:
    point = row["point_mm"]
    if (
        row.get("on_boundary") is not False
        or not _success(row.get("direction_query_code", 0))
        or not _success(row.get("ray_query_code", 0))
        or len(point) != 3
        or not all(map(finite, point))
        or not _same_point(row.get("interval_origin_mm"), tuple(point))
    ):
        return None

    hits = row.get("ray_hits_mm")
    offsets = row.get("material_intervals_mm")
    world = row.get("material_intervals_world_mm")
    if not all(isinstance(v, list) for v in (hits, offsets, world)):
        return None
    # Native interval pairing can leave a final unmatched hit. Never drop it silently.
    if len(hits) != 2 * len(world) or len(offsets) != len(world) or not all(map(finite, hits)):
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
        start, end = interval["start_mm"][2], interval["end_mm"][2]
        if end <= start or (profile and start <= profile[-1][1]):
            return None
        profile.append([start, end])
    if row.get("inside_solid") is True and not any(a <= z <= b for a, b in profile):
        return None
    return profile


def read_z_line(
    probe: dict[str, Any], model_id: str, revision: int, xy_mm: tuple[float, float]
) -> tuple[list[list[float]] | None, str | None]:
    """Distinguish a measured empty line from missing or inconsistent evidence."""
    if probe.get("model_id") != model_id or probe.get("revision") != revision:
        return None, "SNAPSHOT_MISMATCH"
    if (
        type(probe["revision"]) is not int
        or probe.get("status") != "measured"
        or not _success(probe.get("query_code"))
        or not isinstance(probe.get("units"), str)
        or not probe["units"].strip()
        or not finite(probe.get("scale_to_mm"))
        or probe["scale_to_mm"] <= 0
        or probe.get("direction") != [0, 0, 1]
        or not all(map(finite, probe["direction"]))
        or not isinstance(probe.get("results"), list)
    ):
        return None, "INVALID_PROBE"

    matches = [
        r
        for r in probe["results"]
        if isinstance(r, dict)
        and isinstance(r.get("point_mm"), list)
        and _same_point(r["point_mm"][:2], xy_mm)
    ]
    if len(matches) != 1:
        return None, "RAY_NOT_UNIQUE"
    spans = _read_profile(matches[0])
    if spans is None:
        return None, "INVALID_PROBE"
    return spans, None
