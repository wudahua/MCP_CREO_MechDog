"""Screen a local straight loft for a single replacement smooth Blend."""

from __future__ import annotations

import math
from itertools import pairwise

from .stl_recognition import _cross, _dot, _sub
from .stl_regions import _number, plan_section_runs


def _angles(before, seam, after):
    """Sample oriented normals of adjacent ruled patches along each seam edge."""
    samples = []
    for edge, (p, q) in enumerate(pairwise(seam)):
        tangent = _sub(q, p)
        incoming = [_sub(seam[j], before[j]) for j in (edge, edge + 1)]
        outgoing = [_sub(after[j], seam[j]) for j in (edge, edge + 1)]
        for fraction in (0.0, 0.5, 1.0):
            normals = []
            for start, end in (incoming, outgoing):
                rail = tuple((1 - fraction) * a + fraction * b for a, b in zip(start, end))
                normal = _cross(tangent, rail)
                length = math.hypot(*normal)
                if not length:
                    raise ValueError("Degenerate seam normal")
                normals.append(tuple(v / length for v in normal))
            angle = math.atan2(math.hypot(*_cross(*normals)), _dot(*normals))
            samples.append(dict(edge=edge, fraction=fraction, angle_deg=math.degrees(angle)))
    return samples


def plan_seam_blend(levels, *, seam_index, max_gap_mm, max_shift_mm, max_angle_deg):
    """Plan a new local part from 3–6 consecutive levels including the joint.

    Use plan_section_runs inputs from one frame, with the shared section
    included once. Pick an interior zero-based seam_index. Sample the
    straight, bilinear baseline at each edge's endpoints and midpoint.
    These angles are estimates, not measured CAD normals. A smooth Blend
    changes every interior transition, so block the entire candidate if
    any sampled turn exceeds the caller's limit. Never infer design intent
    or G1 from this plan. Check the resulting part against held-out slices.
    """
    if not isinstance(levels, (list, tuple)) or not 3 <= len(levels) <= 6:
        raise ValueError("Supply a window of 3 to 6 levels")
    if type(seam_index) is not int or not 0 < seam_index < len(levels) - 1:
        raise ValueError("Expected an interior seam index")
    if not _number(max_angle_deg) or not 0 < max_angle_deg < 180:
        raise ValueError("Supply an angle limit strictly between 0 and 180 degrees")
    run = plan_section_runs(levels, max_gap_mm=max_gap_mm, max_shift_mm=max_shift_mm)
    if run["skipped"] or run["breaks"] or len(run["regions"]) != 1:
        raise ValueError("Cannot bridge gaps, multiple paths or discontinuous sampling")
    (segment,) = run["regions"][0]["segments"]
    args = segment["loft_args"]
    profiles = []
    for section in args["sections"]:
        points = [(*line["start"], section["offset"]) for line in section["entities"]]
        profiles.append(points + points[:1])
    transitions = []
    for index in range(1, len(profiles) - 1):
        samples = _angles(*profiles[index - 1 : index + 2])
        transitions.append(
            dict(index=index, peak_deg=max(s["angle_deg"] for s in samples), samples=samples)
        )
    blocked = [t["index"] for t in transitions if t["peak_deg"] > max_angle_deg]
    return dict(
        seam_index=seam_index,
        straight_estimates=transitions,
        blocked_indices=blocked,
        base_z_mm=segment["base_z_mm"],
        local_envelope_only=True,
        artificial_end_caps=True,
        loft_args=None if blocked else dict(args, interpolation="smooth"),
    )
