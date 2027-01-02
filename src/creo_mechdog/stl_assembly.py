"""Read-only assembly planning for separate, capped +Z section lofts."""

from __future__ import annotations

import re
from itertools import pairwise

from .schema import validate_operations
from .stl_sections import _check_polygon, _points


def _number(x):
    return type(x) in (float, int) and abs(x) <= 1e9


def _ring(section):
    if (
        not isinstance(section, dict)
        or section.get("plane") != "XY"
        or section.get("op") != "sketch"
    ):
        raise ValueError("Expected local XY sketches")
    edges = section.get("entities")
    if not isinstance(edges, list) or not 3 <= len(edges) <= 128:
        raise ValueError("Expected 3 to 128 line segments")
    points = []
    for edge in edges:
        if not isinstance(edge, dict) or edge.get("type") != "line" or edge.get("construction"):
            raise ValueError("Only profile lines are supported")
        for field in ("start", "end"):
            xy = edge.get(field)
            if not isinstance(xy, (list, tuple)) or len(xy) != 2 or not all(map(_number, xy)):
                raise ValueError("Expected finite XY coordinates")
        if points and points[-1] != tuple(edge["start"]):
            raise ValueError("Disconnected profile")
        if not points:
            points.append(tuple(edge["start"]))
        points.append(tuple(edge["end"]))
    if points[0] != points[-1]:
        raise ValueError("Open profile")
    path = _points([(*p, 0) for p in points], 129)
    _check_polygon(path)
    return path


def _binding(row):
    model = row.get("model_id")
    digest = row.get("part_sha256")
    rev = row.get("revision")
    if not isinstance(model, str) or not re.fullmatch("[a-f0-9]{32}", model):
        raise ValueError("Expected a managed source model id")
    if (
        type(rev) is not int
        or rev < 1
        or not isinstance(digest, str)
        or not re.fullmatch("[a-f0-9]{64}", digest)
    ):
        raise ValueError("Expected a positive revision and lowercase part SHA-256")
    return dict(source_model_id=model, source_revision=rev, source_part_sha256=digest)


def _align(label, plane_id):
    # Multiple planes can occupy the same Z, including hidden seed datums.
    if type(plane_id) is not int or not 0 < plane_id <= 2147483647:
        raise ValueError("Supply the verified end_plane_id for the upstream part")
    return [
        dict(
            type="align",
            assembly_component=label,
            assembly_reference=dict(kind="datum_plane", id=plane_id)
            if axis == "z"
            else dict(kind="datum_plane", axis=axis, offset=0.0),
            component_reference=dict(kind="datum_plane", axis=axis, offset=0.0),
            assembly_side="yellow",
            component_side="yellow",
        )
        for axis in "xyz"
    ]


def plan_segment_assembly(regions):
    """Return operations for a new assembly, without reading or writing files.

    Each nonempty region contains ordered dicts with model_id, revision,
    part_sha256, base_z_mm and sections (the original local XY sketch list).
    For each part with a successor, supply end_plane_id (geometry id,
    not feature id) from the bound revision's datum_planes. Match its
    feature_id to the verified owner of the final offset dimension.
    Use verified parts and the matching profiles from a common frame. The
    planner checks input correspondence, not the contents of a saved part.
    After source edits explicitly refresh snapshots and inspect the actual
    placement, clearance and interference in the regenerated assembly.
    """
    if not isinstance(regions, list) or not 1 <= len(regions) <= 32:
        raise ValueError("Supply 1 to 32 regions")
    operations = []
    intervals = []
    pairs = []
    seen = set()
    for region in regions:
        if not isinstance(region, list) or not region or len(operations) + len(region) > 32:
            raise ValueError("Use nonempty regions with at most 32 parts in total")
        previous = None
        for row in region:
            if not isinstance(row, dict):
                raise ValueError("Expected a segment record")
            binding = _binding(row)
            source = binding["source_model_id"]
            if source in seen:
                raise ValueError("Use distinct managed parts")
            seen.add(source)
            z = row.get("base_z_mm")
            sections = row.get("sections")
            if not _number(z) or not isinstance(sections, list) or not 2 <= len(sections) <= 6:
                raise ValueError("Expected base height and 2 to 6 local sections")
            rings = [_ring(section) for section in sections]
            offsets = [s.get("offset") for s in sections]
            if (
                not all(map(_number, offsets))
                or offsets[0] != 0
                or any(b - a <= 1e-6 for a, b in pairwise(offsets))
                or any(len(r) != len(rings[0]) for r in rings)
            ):
                raise ValueError("Expected matching samples and increasing offsets from zero")
            label = f"seg_{len(operations) + 1}"
            op = dict(
                op="assemble_component",
                label=label,
                source_model_id=source,
                rebuild_binding=binding,
                translation=[0.0, 0.0, float(z)],
            )
            if previous is None:
                start = z
                op.update(placement="fixed")
            else:
                parent, base, height, end_ring, datum_id = previous
                if abs(base + height - z) > 1e-7 or end_ring != rings[0]:
                    raise ValueError(
                        "Adjacent parts must share the same height and ordered end ring"
                    )
                op.update(placement="constraints", constraints=_align(parent, datum_id))
                pairs.append(dict(a=parent, b=label))
            operations.append(op)
            previous = label, z, offsets[-1], rings[-1], row.get("end_plane_id")
        intervals.append((start, z + offsets[-1]))
    if any(right[0] <= left[1] + 1e-7 for left, right in pairwise(sorted(intervals))):
        raise ValueError("Separate regions require disjoint axial ranges")
    validate_operations(operations)
    return dict(
        assembly_args=dict(model_type="assembly", operations=operations, replace_if_exists=False),
        joint_pairs=pairs,
        artificial_end_caps=True,
    )
