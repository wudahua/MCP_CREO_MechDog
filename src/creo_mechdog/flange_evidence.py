"""Cross-check saved flange topology and +Z probe results against a fixed design."""

from __future__ import annotations

import math
import re
from typing import Any

from ._hole_geometry import EPS, EvidenceError, openings, require
from ._hole_profile import compare_profile, missing_witnesses, validate_profiles, witnesses
from ._z_probe import READBACK_EPS_MM, finite, read_z_line
from .axial_check import check_through_hole_z
from .hole_pattern_check import Point, _point, _validate_design, compare_hole_pattern


def _job_identity(job):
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
        and job["result"]["saved_file_reloaded_and_verified"] is True,
        "UNVERIFIED_SNAPSHOT",
    )
    return mid, rev, digest


def _verify_probe(job, verified, probe, mid, rev, digest):
    # The probe carries a revision, but no file hash. Bind it to the collector's
    # independent checks of the saved file and model before and after probing.
    require(
        verified["after_reload"] is True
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


def _distinct_lines(points):
    return all(map(_point, points)) and all(
        max(abs(x - u), abs(y - v)) > 2 * READBACK_EPS_MM
        for i, (x, y) in enumerate(points)
        for u, v in points[:i]
    )


def _prepare(
    surface_pages,
    edge_pages,
    job,
    *,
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
    expected_steps: dict[int, list[dict[str, float]]] | None = None,
    depth_tol_mm: float = 0.01,
    extra_witness_offsets_mm: list[Point] | None = None,
):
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
        or not finite(z_limits_mm[1] - z_limits_mm[0])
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

    profiles = {} if expected_steps is None else expected_steps
    validate_profiles(
        profiles, len(expected_xy_mm), diameter_mm, z_limits_mm[1] - z_limits_mm[0], depth_tol_mm
    )
    clearance = [(0, 0), (d, 0), (-d, 0), (0, d), (0, -d)]
    offsets = clearance + list(witness_offsets_mm)
    extra_offsets = []
    if extra_witness_offsets_mm is not None:
        if (
            not isinstance(extra_witness_offsets_mm, (list, tuple))
            or not extra_witness_offsets_mm
            or not all(map(_point, extra_witness_offsets_mm))
        ):
            raise ValueError("Invalid extra-hole offsets")
        extra_offsets = clearance + list(extra_witness_offsets_mm)
        if not _distinct_lines(extra_offsets):
            raise ValueError("Extra-hole probe offsets overlap")
    points = _positions(expected_xy_mm, offsets)
    if not _distinct_lines(points):
        raise ValueError("Probe positions must be finite and distinct at readback precision")
    try:
        mid, rev, digest = _job_identity(job)
        require(
            all(p["last_job"] == job["job_id"] for p in (*surface_pages, *edge_pages)),
            "INSPECTION_JOB_MISMATCH",
        )
        actual, count = openings(
            surface_pages, edge_pages, mid, rev, digest, origin_mm, radial_band_mm, z_limits_mm
        )

        result = compare_hole_pattern(actual, **design)
        require("rows" in result, "INVALID_OPENING")
        result.update(model_id=mid, revision=rev, part_sha256=digest, openings=actual)
        if extra_offsets and result["extra_indices"]:
            centers = [actual[i]["xy_mm"] for i in result["extra_indices"]]
            points.extend(_positions(centers, extra_offsets))
            require(_distinct_lines(points), "OVERLAPPING_WITNESSES")
        return result, count, points, offsets, extra_offsets
    except EvidenceError:
        raise
    except (KeyError, IndexError, TypeError, ValueError, ArithmeticError, AttributeError) as exc:
        raise EvidenceError("MALFORMED_EVIDENCE") from exc


def _positions(centers, offsets):
    return [(round(x, 6) + dx, round(y, 6) + dy) for x, y in centers for dx, dy in offsets]


def plan_flange_probes(
    surface_pages: list[dict], edge_pages: list[dict], *, job: dict, **design
) -> dict[str, Any]:
    """Return one +Z probe layout from complete saved geometry, without making a verdict.

    Pass the design keywords of check_flange_holes, including extra_witness_offsets_mm
    to discover unassigned holes. Use the returned points and direction only for
    the identified model and revision. READY is not an inspection verdict.
    UNKNOWN has no partial plan. Invalid design specifications raise ValueError.
    """
    try:
        result, _, points, _, _ = _prepare(surface_pages, edge_pages, job, **design)
        require(result["status"] != "UNKNOWN", "AMBIGUOUS_PATTERN")
        # One dedicated creo_probe_points batch is limited to 64 lines.
        require(len(points) <= 64, "PROBE_LIMIT")
        z = design["z_limits_mm"][0] - 1.0
        require(finite(z) and z < design["z_limits_mm"][0], "INVALID_PROBE_ORIGIN")
        return dict(
            status="READY",
            model_id=result["model_id"],
            revision=result["revision"],
            part_sha256=result["part_sha256"],
            direction=[0, 0, 1],
            points=[[x, y, z] for x, y in points],
            extra_centers_mm=[result["openings"][i]["xy_mm"] for i in result["extra_indices"]],
        )
    except EvidenceError as exc:
        return {"status": "UNKNOWN", "reason": str(exc)}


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
    expected_steps: dict[int, list[dict[str, float]]] | None = None,
    depth_tol_mm: float = 0.01,
    extra_witness_offsets_mm: list[Point] | None = None,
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
    The radial band selects centers, not wall points. For split cylindrical
    bores, expected_steps maps zero-based slots to a list of flat recesses
    (diameter_mm and cumulative depth_mm from the top, widest first) or one
    countersink (diameter_mm and included angle_deg). Other slots require
    plain holes. Probe both sides of each step and two radii on a cone.

    Set extra_witness_offsets_mm to opt into material confirmation of missing
    and extra holes. Use plan_flange_probes before probing. It adds the five
    clearance lines and these extra offsets around each unmatched opening.
    Omitting this option retains the original NO_MATCH / extra_indices report.

    Invalid designs raise ValueError. Unverifiable evidence returns UNKNOWN.
    FAIL identifies design mismatches. PASS covers only this topology and
    the measured lines, not the entire volume between probes.
    """
    try:
        result, count, points, offsets, extra_offsets = _prepare(
            surface_pages,
            edge_pages,
            job,
            expected_xy_mm=expected_xy_mm,
            origin_mm=origin_mm,
            diameter_mm=diameter_mm,
            search_radius_mm=search_radius_mm,
            position_tol_mm=position_tol_mm,
            diameter_tol_mm=diameter_tol_mm,
            angle_tol_deg=angle_tol_deg,
            radial_band_mm=radial_band_mm,
            z_limits_mm=z_limits_mm,
            clearance_offset_mm=clearance_offset_mm,
            witness_offsets_mm=witness_offsets_mm,
            expected_steps=expected_steps,
            depth_tol_mm=depth_tol_mm,
            extra_witness_offsets_mm=extra_witness_offsets_mm,
        )
    except EvidenceError as exc:
        return {"status": "UNKNOWN", "reason": str(exc)}
    mid, rev = result["model_id"], result["revision"]
    actual = result["openings"]
    d = clearance_offset_mm
    profiles = expected_steps or {}
    try:
        _verify_probe(job, verified, probe, mid, rev, result["part_sha256"])
        result["probe_job_id"] = probe["job_id"]
        require(
            type(probe["active_solid_surface_count"]) is int
            and probe["active_solid_surface_count"] == count
            and len(probe["results"]) == len(points) <= 64,
            "PROBE_COUNT_CONFLICT",
        )
        extras = [actual[i] for i in result["extra_indices"]] if extra_offsets else []
        result["extra_holes"] = []
        for item in extras:
            extra = dict(item, expected_xy_mm=item["xy_mm"])
            try:
                extra["witnesses"] = witnesses(extra, probe, mid, rev, z_limits_mm, extra_offsets)
                extra["issue"] = "EXTRA_HOLE"
            except EvidenceError as exc:
                extra["evidence_error"] = str(exc)
                result.update(status="UNKNOWN", reason="UNRELIABLE_PROBE")
            del extra["expected_xy_mm"]
            result["extra_holes"].append(extra)
        for slot, row in enumerate(result["rows"]):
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
                if "kind" in row:
                    item = actual[row["candidates"][0]]
                    row.update(
                        wall_ids=item["wall_ids"],
                        rim_ids=item["rim_ids"],
                        steps=[dict(s) for s in item.get("steps", [])],
                    )
                    compare_profile(
                        row, profiles.get(slot, []), diameter_tol_mm, depth_tol_mm, angle_tol_deg
                    )
                    if row["issues"] and result["status"] == "PASS":
                        result["status"] = "FAIL"
                    row["witnesses"] = witnesses(row, probe, mid, rev, z_limits_mm, offsets)
                elif extra_offsets and "NO_MATCH" in row["issues"]:
                    row["witnesses"] = missing_witnesses(probe, mid, rev, z_limits_mm, xy, offsets)
                    row["issues"].append("MISSING_HOLE")
                else:
                    for pt in _positions([xy], offsets):
                        _, error = read_z_line(probe, mid, rev, pt)
                        require(error is None, "INCOMPLETE_PROBE")
            except EvidenceError as exc:
                row["evidence_error"] = str(exc)
                result.update(status="UNKNOWN", reason="UNRELIABLE_PROBE")
        return result
    except EvidenceError as exc:
        return {"status": "UNKNOWN", "reason": str(exc)}
    except (KeyError, IndexError, TypeError, ValueError, ArithmeticError, AttributeError):
        return {"status": "UNKNOWN", "reason": "MALFORMED_EVIDENCE"}
