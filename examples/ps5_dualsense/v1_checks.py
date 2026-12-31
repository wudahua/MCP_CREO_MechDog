"""Independent geometry and evidence checks for FEAT-271. No Creo connection."""

import math

from creo_mechdog.schema import validate_operations


def right_extent(section):
    u, v = section["major_axis_dir"], section["minor_axis_dir"]
    n = section["normal"]
    cross = [u[i - 2] * v[i - 1] - u[i - 1] * v[i - 2] for i in range(3)]
    if not (
        math.hypot(*n[1:]) >= 1e-6
        and math.dist(cross, n) < 1e-10
        and all(abs(math.hypot(*axis) - 1) < 1e-10 for axis in (u, v, n))
    ):
        raise ValueError("invalid section frame")
    return section["origin_mm"][0] + math.hypot(
        section["semi_major_mm"] * u[0], section["semi_minor_mm"] * v[0]
    )


def grip(reference, width, major, drop):
    from copy import deepcopy

    data = deepcopy(reference["grip"])
    sections = data["sections"]
    shift = width / 2 - max(map(right_extent, sections))
    for point in data["spine_points_mm"].values():
        point[0] += shift
    points = data["spine_points_mm"]
    points["P3"][2] = points["P0"][2] - drop
    data["tip"]["origin_mm"] = points["P3"].copy()
    for section in sections:
        section["origin_mm"] = points[section["id"]].copy()
        if section["id"] == "P1":
            section["semi_major_mm"] = major / 2
    if not math.isclose(max(map(right_extent, sections)), width / 2, abs_tol=1e-9):
        raise ValueError("width conflict")
    return data


def risk(radius):
    if type(radius) not in (int, float) or not math.isfinite(radius) or radius <= 0:
        return "incomplete"
    if radius <= 2:
        return "hard_fail"
    return "warning" if radius < 2.5 else "pass"


def validate_chain(operations):
    """Validate an ordered sequence of write stages, consuming merged aliases."""
    active = set()

    def walk(item):
        if isinstance(item, list):
            for child in item:
                walk(child)
        if isinstance(item, dict):
            if {"edge_id", "quilt_id"} & item.keys() or (
                item.get("kind") in ("edge", "quilt") and "id" in item
            ):
                raise ValueError("hard-coded topology")
            if item.get("kind") == "quilt_alias" and item.get("alias") not in active:
                raise ValueError("broken alias")
            for child in item.values():
                walk(child)

    for stage in operations:
        validate_operations(stage)
        for op in stage:
            walk(op)
            if op["op"] == "quilt_merge":
                for key in ("target", "tool"):
                    active.remove(op[key]["alias"])
            if "as_quilt" in op:
                active.add(op["as_quilt"])


def complete(plan, evidence):
    """Conservative check of normalized V1 evidence, never infer missing measurements."""

    def number(x):
        return type(x) in (float, int) and math.isfinite(x)

    for key, value in plan["required"].items():
        if type(evidence.get(key)) is not type(value) or evidence[key] != value:
            return False
    for key, (target, tolerance) in plan["envelope_target_tolerance_mm"].items():
        if not number(evidence.get(key)) or abs(evidence[key] - target) > tolerance:
            return False
    wall = plan["wall"]
    samples = evidence.get("wall_mm")
    angle = evidence.get("max_g1_angle_deg")
    return (
        isinstance(samples, list)
        and len(samples) == len(wall["points"])
        and all(
            number(t) and abs(t - wall["thickness_mm"]) <= wall["tolerance_mm"] + 1e-12
            for t in samples
        )
        and evidence.get("coverage") == [1, 1]
        and number(angle)
        and 0 <= angle < plan["seam"]["max_g1_exclusive_deg"]
        and number(evidence.get("sampled_g2"))
        and evidence.get("all_faces_complete") is True
        and evidence.get("draft_both_complete") is True
        and risk(evidence.get("local_min_concave_radius_mm")) == "pass"
    )


def seam_evidence(plan, receipt, model_id, revision):
    """Only accept a full bilateral online read from the requested revision."""
    if (
        receipt.get("model_id") != model_id
        or receipt.get("revision") != revision
        or receipt.get("readonly") is not True
    ):
        return None
    seam = receipt.get("seam") or {}
    g2 = seam.get("sampled_g2") or {}
    count = plan["seam"]["edge_samples"]
    coverage = seam.get("coverage") or []
    angle = seam.get("max_normal_angle_deg")
    delta = g2.get("max_abs_curvature_diff_per_mm")
    if not (
        len(coverage) == 2
        and len(set(seam.get("edge_ids") or [])) == 2
        and [row.get("edge_id") for row in coverage] == seam["edge_ids"]
        and all(
            row.get("paired_samples") == row.get("evaluated_samples") == count
            and row.get("coverage_ratio") == plan["seam"]["coverage_each_direction"]
            for row in coverage
        )
        and seam.get("angle_samples") == seam.get("samples_total") == 2 * count
        and seam.get("angle_failures") == 0
        and (seam.get("sampled_g1") or {}).get("status") == "passed"
        and g2.get("status") in ("passed", "failed")
        and g2.get("expected_stations") == g2.get("measured_stations") == 2 * count
        and all(type(x) in (int, float) and math.isfinite(x) and x >= 0 for x in (angle, delta))
        and angle < plan["seam"]["max_g1_exclusive_deg"]
    ):
        return None
    return dict(
        coverage=[row["coverage_ratio"] for row in coverage],
        max_g1_angle_deg=angle,
        sampled_g2=delta,
    )
