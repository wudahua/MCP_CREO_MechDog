"""Offline verification of one +Z material profile from creo_probe_points."""

from __future__ import annotations

from typing import Any

from ._z_probe import finite, read_z_line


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
        or not all(map(finite, (*xy_mm, base_z_mm, top_z_mm, floor, depth_mm, tolerance_mm)))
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
    spans, error = read_z_line(probe, model_id, revision, xy_mm)
    if spans is None:
        return result | {"code": error}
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
