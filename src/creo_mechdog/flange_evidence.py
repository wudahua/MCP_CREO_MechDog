"""Cross-check saved flange topology and +Z probe results against a fixed design."""

from __future__ import annotations

import math
import re
from typing import Any

from ._hole_geometry import EPS, EvidenceError, openings, require
from ._z_probe import READBACK_EPS_MM, finite, read_z_line
from .axial_check import check_through_hole_z
from .hole_pattern_check import Point, _point, _validate_design, compare_hole_pattern


def _snapshot(job, verified, probe):
    # A point probe carries a revision, but no file hash. The collector records
    # the probe job between two checks of the saved part and its model metadata.
    mid, rev = job["model_id"], job["revision"]
    digest = job["result"]["sha256"]
    require(
        isinstance(mid, str)
        and mid.strip()
        and type(rev) is int
        and rev >= 0
        and isinstance(digest, str)
        and re.fullmatch("[0-9a-f]{64}", digest)
        and isinstance(job["job_id"], str)
        and job["job_id"].strip()
        and job["status"] == "succeeded"
        and job["verify_mode"] == "final_reload"
        and job["result"]["success"] is True
        and job["result"]["delivery_complete"] is True
        and type(job["result"]["toolkit_code"]) is int
        and job["result"]["toolkit_code"] == 0
        and job["result"]["verify_mode"] == "final_reload"
        and job["result"]["saved_file_reloaded_and_verified"] is True
        and verified["after_reload"] is True
        and verified["unchanged_after_queries"] is True
        and verified["sha256"] == digest
        and verified["model_id"] == mid
        and type(verified["revision"]) is int
        and verified["revision"] == rev,
        "UNVERIFIED_SNAPSHOT",
    )
    require(
        probe["model_id"] == mid
        and type(probe["revision"]) is int
        and probe["revision"] == rev
        and isinstance(probe["job_id"], str)
        and probe["job_id"].strip()
        and probe["job_id"] == verified["probe_job_id"]
        and probe["job_id"] != job["job_id"]
        and probe["readonly"] is True
        and probe["units"] == "mm"
        and finite(probe["scale_to_mm"])
        and probe["scale_to_mm"] == 1
        and isinstance(probe["results"], list)
        and type(verified["lines"]) is int
        and verified["lines"] == len(probe["results"]),
        "PROBE_MISMATCH",
    )
    return mid, rev, digest


def _witnesses(row, probe, mid, rev, levels, offsets):
    x, y = (round(t, 6) for t in row["expected_xy_mm"])
    exterior = set()
    inside = 0
    for dx, dy in offsets:
        xy = (x + dx, y + dy)
        spans, error = read_z_line(probe, mid, rev, xy)
        require(error is None, "INCOMPLETE_PROBE")
        # Even unmatched sites must account for every requested line. There is
        # no unique geometry there against which to classify inside/outside.
        if "kind" not in row:
            continue
        center = row["xy_mm"]
        if row["kind"] == "circle":
            margin = math.dist(xy, center) - row["diameter_mm"] / 2
        else:
            margin = max(abs(xy[k] - center[k]) for k in (0, 1)) - row["side_mm"] / 2
        require(abs(margin) > EPS, "BOUNDARY_WITNESS")
        if margin < 0:
            require(not spans, "INTERIOR_CONFLICT")
            inside += 1
        else:
            require(len(spans) == 1 and math.dist(spans[0], levels) <= EPS, "EXTERIOR_CONFLICT")
            if dx == 0 and dy != 0:
                exterior.add((0, math.copysign(1, dy)))
            if dy == 0 and dx != 0:
                exterior.add((math.copysign(1, dx), 0))
    if "kind" not in row:
        return None
    require(inside and len(exterior) == 4, "INSUFFICIENT_WITNESSES")
    return {"empty": inside, "solid": len(offsets) - inside}


def check_flange_holes(
    surface_pages: list[dict],
    edge_pages: list[dict],
    probe: dict,
    *,
    job: dict,
    verified: dict,
    expected_xy_mm: list[Point],
    origin_mm: Point,
    diameter_mm: float,
    search_radius_mm: float,
    position_tol_mm: float,
    diameter_tol_mm: float,
    angle_tol_deg: float,
    radial_band_mm: Point,
    z_limits_mm: Point,
    clearance_offset_mm: float,
    witness_offsets_mm: list[Point],
) -> dict[str, Any]:
    """Check +Z holes in one saved, reloaded mm flange. No MCP calls or model edits.

    Pass an independent design and the complete, dedicated probe batch. Probe
    centers are the design coordinates rounded to six decimal places in mm.
    witness_offsets_mm adds checks beyond the five clearance lines, including
    solid material in all four axial XY directions. verified is the collector's
    before/after file verification record, bound to the read-only probe job.
    Provide the full successful final_reload job, every full surface and edge
    page and the measured probe payload (not a compact or pending response).
    The caller must independently check the saved PRT and model metadata before
    and after probing. Supply verified with model_id, revision, sha256,
    probe_job_id, lines, after_reload=True and unchanged_after_queries=True.
    A probe alone cannot establish which saved file was measured.

    For example, with 4 mm holes in a 5 mm plate use z_limits_mm=(0, 5),
    clearance_offset_mm=1 and witness_offsets_mm=[(3,0),(-3,0),(0,3),(0,-3)]
    where material is expected at those four offsets. Measure one dedicated
    batch of nine lines per site in this example, including the center.
    The radial band selects centers, not wall points. Only split cylindrical
    walls and axis-aligned square walls between the two Z planes are supported.
    Invalid designs raise ValueError. Unverifiable evidence returns UNKNOWN.
    FAIL identifies design mismatches. PASS covers only this topology and
    the measured lines, not the entire volume between probes.
    """
    design = dict(
        expected_xy_mm=expected_xy_mm,
        origin_mm=origin_mm,
        diameter_mm=diameter_mm,
        search_radius_mm=search_radius_mm,
        position_tol_mm=position_tol_mm,
        diameter_tol_mm=diameter_tol_mm,
        angle_tol_deg=angle_tol_deg,
    )
    # Validate the caller's specification before reading evidence.
    _validate_design(**design)
    d = clearance_offset_mm
    if (
        not _point(z_limits_mm)
        or z_limits_mm[1] - z_limits_mm[0] <= 2 * EPS
        or not _point(radial_band_mm)
        or radial_band_mm[0] < 0
        or any(
            not radial_band_mm[0] + search_radius_mm
            <= math.dist(pt, origin_mm)
            <= radial_band_mm[1] - search_radius_mm
            for pt in expected_xy_mm
        )
        or not finite(d)
        or not EPS < d < diameter_mm / 2
        or not isinstance(witness_offsets_mm, (list, tuple))
        or not witness_offsets_mm
        or not all(map(_point, witness_offsets_mm))
    ):
        raise ValueError("Invalid plate bounds, inspection annulus or probe layout")
    offsets = [(0, 0), (d, 0), (-d, 0), (0, d), (0, -d), *witness_offsets_mm]
    points = [(round(x, 6) + dx, round(y, 6) + dy) for x, y in expected_xy_mm for dx, dy in offsets]
    if not all(map(_point, points)) or any(
        max(abs(x - u), abs(y - v)) <= 2 * READBACK_EPS_MM
        for i, (x, y) in enumerate(points)
        for u, v in points[:i]
    ):
        raise ValueError("Probe positions must be finite and distinct at readback precision")
    try:
        mid, rev, digest = _snapshot(job, verified, probe)
        require(
            all(p["last_job"] == job["job_id"] for p in (*surface_pages, *edge_pages)),
            "INSPECTION_JOB_MISMATCH",
        )
        actual, count = openings(
            surface_pages, edge_pages, mid, rev, digest, origin_mm, radial_band_mm, z_limits_mm
        )
        require(
            type(probe["active_solid_surface_count"]) is int
            and probe["active_solid_surface_count"] == count
            and len(probe["results"]) == len(points),
            "PROBE_COUNT_CONFLICT",
        )
        result = compare_hole_pattern(actual, **design)
        require("rows" in result, "INVALID_OPENING")
        result.update(
            model_id=mid,
            revision=rev,
            part_sha256=digest,
            probe_job_id=probe["job_id"],
            openings=actual,
        )
        for row in result["rows"]:
            xy = tuple(round(t, 6) for t in row["expected_xy_mm"])
            paths = check_through_hole_z(
                probe,
                model_id=mid,
                revision=rev,
                xy_mm=xy,
                offset_mm=d,
                base_z_mm=z_limits_mm[0],
                top_z_mm=z_limits_mm[1],
            )
            row["five_line_clearance"] = paths["status"]
            if paths["status"] == "FAIL":
                row["issues"].append("BLOCKED")
                if result["status"] == "PASS":
                    result["status"] = "FAIL"
            try:
                require(paths["status"] != "UNKNOWN", "INCOMPLETE_PROBE")
                witnesses = _witnesses(row, probe, mid, rev, z_limits_mm, offsets)
                if "kind" in row:
                    item = actual[row["candidates"][0]]
                    row.update(wall_ids=item["wall_ids"], rim_ids=item["rim_ids"])
                    row["witnesses"] = witnesses
            except EvidenceError as exc:
                row["evidence_error"] = str(exc)
                result.update(status="UNKNOWN", reason="UNRELIABLE_PROBE")
        return result
    except EvidenceError as exc:
        return {"status": "UNKNOWN", "reason": str(exc)}
    except (KeyError, IndexError, TypeError, ValueError, ArithmeticError, AttributeError):
        return {"status": "UNKNOWN", "reason": "MALFORMED_EVIDENCE"}
