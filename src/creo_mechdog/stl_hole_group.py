"""Register parallel-ended STL discs and plan individually editable through holes."""

from __future__ import annotations

import math
from itertools import combinations

from .stl_disc_plan import (
    _TOL,
    _base_operations,
    _check_disc,
    _hole_operation,
    _new_part_plan,
    _read_disc,
    _require,
)


def _dot(a, b):
    return math.fsum(x * y for x, y in zip(a, b, strict=True))


def _cross(a, b):
    return [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]]


def _basis(axis):
    length = math.hypot(*axis)
    _require(abs(length - 1) <= 1e-9, "Expected a unit axis")
    z = [v / length for v in axis]
    # A round rim has no intrinsic clocking. Project source X, falling back
    # to source Y near the pole. Do not let missing holes redefine the frame.
    seed = [1, 0, 0] if abs(z[0]) < 0.95 else [0, 1, 0]
    side = _cross(z, seed)
    y = [v / math.hypot(*side) for v in side]
    return [_cross(y, z), y, z]


def _transform(rows, translation):
    return [[*row, t] for row, t in zip(rows, translation, strict=True)] + [[0, 0, 0, 1]]


def _register(report):
    group = report.recognition
    outer = [w for w in group.walls if not w.internal]
    _require(
        len(outer) == 1
        and len(group.planes) == 2
        and len(group.walls) >= 3
        and all(not w.internal or w.kind == "through_bore" for w in group.walls),
        "Expected a disc with at least two straight through bores",
    )
    origin = outer[0].centers[0]
    basis = _basis(group.axis)
    height = group.axial_span

    def local(point):
        _require(all(abs(x) <= 1e9 for x in point), "Coordinates outside supported range")
        delta = [a - b for a, b in zip(point, origin, strict=True)]
        return [_dot(v, delta) for v in basis]

    # Only the local copy is changed. Both planners use the same source checks,
    # cylinder and rim constraints, native operations and dry-run contract.
    local_report = report.model_copy(deep=True)
    aligned = local_report.recognition
    aligned.axis = [0, 0, 1]
    for w in aligned.walls:
        w.centers = [local(c) for c in w.centers]
    for p in aligned.planes:
        p.point = local(p.point)
    disc = _check_disc(local_report)
    ends = sorted(p.point[2] for p in aligned.planes)
    _require(
        abs(ends[0]) <= _TOL and abs(ends[1] - height) <= _TOL, "End planes disagree with span"
    )
    holes = []
    for wall in aligned.walls:
        if not wall.internal:
            continue
        a, b = wall.centers
        _require(
            abs(a[2]) <= _TOL and abs(b[2] - height) <= _TOL and abs(wall.height - height) <= _TOL,
            "Incomplete through bore",
        )
        holes.append(([(a[i] + b[i]) / 2 for i in range(2)], wall))
    for (a, left), (b, right) in combinations(holes, 2):
        _require(
            math.dist(a, b) > (max(left.diameters) + max(right.diameters)) / 2 + 2 * _TOL,
            "Coincident, touching or overlapping holes",
        )
    frame = {
        "source_mm_to_model_mm": _transform(basis, [-_dot(v, origin) for v in basis]),
        "model_mm_to_source_mm": _transform(zip(*basis), origin),
    }
    return frame, disc, sorted(holes, key=lambda item: item[0])


def build_registered_hole_group_plan(inspection: dict, *, expected_sha256: str) -> dict:
    """Plan a new disc with 2..15 individual through bores from a trusted receipt.

    The digest is a source identifier, not authentication of derived measurements.
    Matrices multiply homogeneous column vectors in mm. The part is modeled in
    local XY with its bottom center at zero. No write or execution is performed.
    Pattern hints are deliberately ignored. Each measured wall gets its own Hole.
    """
    report = _read_disc(inspection, expected_sha256)
    group = report.recognition
    frame, disc, holes = _register(report)
    operations = _base_operations(disc, group.axial_span)
    sources = []
    for index, (xy, wall) in enumerate(holes, 1):
        label = f"bore_{index:02d}"
        sources.append(dict(label=label, first_face=wall.first_face))
        operations.append(_hole_operation(label, xy, wall.diameter))
    return dict(
        _new_part_plan(report, operations),
        source_unit=group.source_unit,
        scale_to_mm=group.scale_to_mm,
        registration=frame,
        hole_sources=sources,
    )
