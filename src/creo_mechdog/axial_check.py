"""Offline checks of through-hole clearance and exposed boss height on a flat plate."""

from __future__ import annotations

from typing import Any

from ._z_probe import READBACK_EPS_MM, finite, read_z_line


def _check_inputs(
    model_id: str, revision: int, base: float, top: float, points: list[tuple[float, float]]
) -> None:
    if (
        not isinstance(model_id, str)
        or not model_id.strip()
        or type(revision) is not int
        or revision < 0
        or not finite(base)
        or not finite(top)
        or base >= top
        or any(len(p) != 2 or not all(map(finite, p)) for p in points)
    ):
        raise ValueError("Expected a model, revision, increasing Z bounds and finite XY pairs")
    # No two requested XY positions may match the same returned line.
    for i, (x, y) in enumerate(points):
        for a, b in points[:i]:
            if max(abs(x - a), abs(y - b)) <= 2 * READBACK_EPS_MM:
                raise ValueError("Probe positions must be distinct at readback precision")


def _measure(
    probe: dict[str, Any], model_id: str, revision: int, xy: tuple[float, float]
) -> dict[str, Any]:
    spans, error = read_z_line(probe, model_id, revision, xy)
    # Native point_probe also returns empty intervals if the part has no active solid.
    count = probe.get("active_solid_surface_count")
    if error is None and (type(count) is not int or count <= 0):
        spans, error = None, "NO_SOLID_EVIDENCE"
    return {"xy_mm": list(xy), "actual_z_mm": spans, "error": error}


def check_through_hole_z(
    probe: dict[str, Any],
    *,
    model_id: str,
    revision: int,
    xy_mm: tuple[float, float],
    offset_mm: float,
    base_z_mm: float,
    top_z_mm: float,
) -> dict[str, Any]:
    """Test five open paths. The caller locates them inside an independently specified bore.

    A pass establishes clearance along those paths only. No bore wall, diameter,
    position or even the presence of surrounding material is inferred.
    """
    if not finite(offset_mm) or offset_mm <= 0:
        raise ValueError("Expected a positive interior offset in mm")
    if len(xy_mm) != 2 or not all(map(finite, xy_mm)):
        raise ValueError("Expected a finite hole center")
    x, y = xy_mm
    d = offset_mm
    points = [xy_mm, (x + d, y), (x - d, y), (x, y + d), (x, y - d)]
    _check_inputs(model_id, revision, base_z_mm, top_z_mm, points)
    lines = [_measure(probe, model_id, revision, pt) for pt in points]
    status, code = "PASS", "PATHS_CLEAR"
    for line in lines:
        spans = line["actual_z_mm"]
        if spans is None:
            line["blocked_z_mm"] = None
            if status != "FAIL":
                status, code = "UNKNOWN", "INCOMPLETE_PROBE"
            continue
        # Keep even a thin plug. Material touching only an end plane is outside.
        blocked = [
            [max(a, base_z_mm), min(b, top_z_mm)]
            for a, b in spans
            if a < top_z_mm and b > base_z_mm
        ]
        line["blocked_z_mm"] = blocked
        if blocked:
            status, code = "FAIL", "PATH_BLOCKED"
    return {
        "model_id": model_id,
        "revision": revision,
        "status": status,
        "code": code,
        "required_clear_z_mm": [base_z_mm, top_z_mm],
        "lines": lines,
    }


def check_boss_height_z(
    probe: dict[str, Any],
    *,
    model_id: str,
    revision: int,
    plate_xy_mm: tuple[float, float],
    boss_xy_mm: tuple[float, float],
    base_z_mm: float,
    top_z_mm: float,
    height_mm: float,
    tolerance_mm: float,
) -> dict[str, Any]:
    """Compare two continuous solid columns from a common base, outside any holes."""
    points = [plate_xy_mm, boss_xy_mm]
    _check_inputs(model_id, revision, base_z_mm, top_z_mm, points)
    if (
        not finite(height_mm)
        or not finite(tolerance_mm)
        or not 0 <= tolerance_mm < min(height_mm, top_z_mm - base_z_mm)
        or not finite(top_z_mm + height_mm)
    ):
        raise ValueError("Expected a resolvable positive boss height and absolute tolerance")
    plate, boss = [_measure(probe, model_id, revision, pt) for pt in points]
    result = {
        "model_id": model_id,
        "revision": revision,
        "plate": plate,
        "boss": boss,
        "expected_height_mm": height_mm,
        "actual_height_mm": None,
    }
    ref, raised = plate["actual_z_mm"], boss["actual_z_mm"]
    if ref is None or raised is None:
        return result | {"status": "UNKNOWN", "code": "INCOMPLETE_PROBE"}
    if any(len(s) != 1 or abs(s[0][0] - base_z_mm) > tolerance_mm for s in (ref, raised)):
        return result | {"status": "FAIL", "code": "COLUMN_MISMATCH"}
    measured_top = ref[0][1]
    height = raised[0][1] - measured_top
    result["actual_height_mm"] = height
    if abs(measured_top - top_z_mm) > tolerance_mm:
        return result | {"status": "FAIL", "code": "PLATE_TOP_MISMATCH"}
    if abs(height - height_mm) > tolerance_mm:
        return result | {"status": "FAIL", "code": "BOSS_HEIGHT_MISMATCH"}
    return result | {"status": "PASS", "code": "BOSS_HEIGHT_MATCH"}
