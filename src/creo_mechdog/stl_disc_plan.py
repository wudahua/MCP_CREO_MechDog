"""Convert one complete, trusted STL inspection into a dry-run Creo disc plan.

No mesh I/O or Creo calls. The digest pairs the report with its source, not
with a signature over derived values. Never pass untrusted reports to execution.
"""

from __future__ import annotations

import math
import re
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from .schema import validate_operations

# Absolute consistency checks in mm, independent of the STL's original unit.
_TOL = 0.001
_Length = Annotated[float, Field(gt=0.01, le=100_000)]
_Error = Annotated[float, Field(ge=0, le=_TOL)]
_Point = Annotated[list[float], Field(min_length=3, max_length=3, strict=False)]
_Zero = Annotated[int, Field(ge=0, le=0)]


class _Evidence(BaseModel):
    model_config = ConfigDict(strict=True, allow_inf_nan=False, hide_input_in_errors=True)


class _Region(_Evidence):
    face_count: Annotated[int, Field(gt=0)]
    first_face: Annotated[int, Field(ge=0)]


class _Plane(_Region):
    point: _Point
    max_deviation: _Error


class _Wall(_Region):
    kind: Literal["cylinder", "through_bore", "frustum"]
    internal: bool
    centers: Annotated[list[_Point], Field(min_length=2, max_length=2)]
    diameters: Annotated[list[_Length], Field(min_length=2, max_length=2)]
    height: _Length
    max_vertex_fit_error: _Error
    center_offset: _Error
    max_gap_deg: Annotated[float, Field(gt=0, le=45.001)]

    @property
    def diameter(self):
        return sum(self.diameters) / 2

    @property
    def xy(self):
        return self.centers[0][:2]


class _Pattern(_Evidence):
    count: Annotated[int, Field(ge=3, le=15)]
    center: _Point
    radius: _Length
    step_deg: float
    max_radial_error: _Error


class _Topology(_Evidence):
    boundary_edges: _Zero
    boundary_components: _Zero
    nonmanifold_edges: _Zero
    inconsistent_edges: _Zero


class _Recognition(_Evidence):
    status: Literal["candidates"]
    candidates_only: bool
    source_unit: Literal["mm", "cm", "m", "in"]
    coordinate_unit: Literal["mm"]
    scale_to_mm: float
    axis: _Point
    axial_span: _Length
    topology: _Topology
    truncated: bool = False
    unclassified_faces: _Zero
    planes: Annotated[list[_Plane], Field(min_length=2, max_length=3)]
    walls: Annotated[list[_Wall], Field(min_length=2, max_length=16)]
    circular_pattern: _Pattern | None = None


class _Inspection(_Evidence):
    source_kind: Literal["stl_file"]
    sha256: str
    triangle_count: Annotated[int, Field(gt=0, le=50_000)]
    offset: _Zero
    triangles: Annotated[list, Field(max_length=0)]
    next_offset: None
    recognition: _Recognition


def _require(condition, reason):
    if not condition:
        raise ValueError(reason)


def _check_disc(report):
    r = report.recognition
    scale = {"mm": 1, "cm": 10, "m": 1000, "in": 25.4}[r.source_unit]
    _require(r.scale_to_mm == scale, "Inconsistent unit scale")
    regions = r.planes + r.walls
    _require(
        r.candidates_only
        and not r.truncated
        and sum(x.face_count for x in regions) == report.triangle_count
        and len({x.first_face for x in regions}) == len(regions)
        and all(x.first_face + x.face_count <= report.triangle_count for x in regions),
        "Incomplete or inconsistent region evidence",
    )
    _require(math.dist(r.axis, (0, 0, 1)) <= 1e-9, "Expected a +Z disc")
    outside = [w for w in r.walls if not w.internal]
    _require(len(outside) == 1 and outside[0].kind == "cylinder", "Expected one outer cylinder")
    disc = outside[0]
    _require(
        math.dist(disc.centers[0], (0, 0, 0)) <= _TOL
        and math.dist(disc.centers[1], (0, 0, r.axial_span)) <= _TOL,
        "Disc must be centered on the origin with bottom at Z=0",
    )
    for w in r.walls:
        a, b = w.centers
        _require(
            w.face_count >= 24
            and a[2] >= -_TOL
            and b[2] <= r.axial_span + _TOL
            and abs(b[2] - a[2] - w.height) <= _TOL
            and math.dist(a[:2], b[:2]) <= _TOL,
            "Inconsistent wall extent or alignment",
        )
        if w.kind != "frustum":
            _require(abs(w.diameters[0] - w.diameters[1]) <= _TOL, "Tapered cylinder")
        if w.internal:
            _require(
                max(math.hypot(*p[:2]) for p in w.centers) + max(w.diameters) / 2 + _TOL
                < min(disc.diameters) / 2,
                "Hole intersects the disc rim",
            )
    return disc


def _through(r, holes):
    _require(
        all(
            abs(w.centers[0][2]) <= _TOL and abs(w.centers[1][2] - r.axial_span) <= _TOL
            for w in holes
        ),
        "Incomplete through bore",
    )
    pattern = r.circular_pattern
    if len(holes) == 1 and pattern is None:
        return holes[0]
    _require(pattern is not None and pattern.count == len(holes), "Incomplete pattern")
    step = math.tau / len(holes)
    _require(
        math.dist(pattern.center, (0, 0, 0)) <= _TOL
        and abs(pattern.step_deg - 360 / len(holes)) <= 1e-8,
        "Expected a regular pattern centered on the disc",
    )

    # Use a measured leader. Recompute every target rather than trusting the summary.
    def angle(w):
        return math.atan2(w.xy[1], w.xy[0]) % math.tau

    ordered = sorted(holes, key=angle)
    leader = ordered[0]
    radius = math.hypot(*leader.xy)
    _require(
        abs(radius - pattern.radius) <= _TOL
        and 2 * radius * math.sin(step / 2) > max(max(w.diameters) for w in holes) + 3 * _TOL,
        "Invalid pattern radius or overlapping bores",
    )
    for i, w in enumerate(ordered):
        a = angle(leader) + step * i
        target = (radius * math.cos(a), radius * math.sin(a))
        _require(
            all(math.dist(p[:2], target) <= _TOL for p in w.centers)
            and all(abs(d - leader.diameter) <= _TOL for d in w.diameters),
            "Pattern would move or resize a bore",
        )
    return leader


def _profile(r):
    holes = [w for w in r.walls if w.internal]
    if all(w.kind == "through_bore" for w in holes):
        return _through(r, holes), {}, []
    _require(len(holes) == 2 and r.circular_pattern is None, "Unsupported bore group")
    pilot, seat = sorted(holes, key=lambda w: w.centers[0][2])
    _require(
        pilot.kind == "cylinder"
        and seat.kind in ("cylinder", "frustum")
        and abs(pilot.centers[0][2]) <= _TOL
        and abs(seat.centers[1][2] - r.axial_span) <= _TOL
        and math.dist(pilot.centers[1], seat.centers[0]) <= _TOL
        and all(math.dist(pilot.xy, p[:2]) <= _TOL for p in seat.centers),
        "Expected a continuous coaxial bore with a top entry",
    )
    z = pilot.centers[1][2]
    depth = r.axial_span - z
    _require(depth > 0.01 and abs(depth - seat.height) <= _TOL, "Invalid seat depth")
    if seat.kind == "cylinder":
        _require(min(seat.diameters) > max(pilot.diameters) + _TOL, "Invalid counterbore")
        return pilot, {"counterbore": {"diameter": seat.diameter, "depth": depth}}, [z]
    small, large = seat.diameters
    _require(abs(small - pilot.diameter) <= _TOL and large > small + _TOL, "Invalid countersink")
    angle = math.degrees(2 * math.atan2(large - pilot.diameter, 2 * depth))
    return pilot, {"countersink": {"diameter": large, "angle": angle}}, []


def _read_disc(inspection, expected_sha256):
    report = _Inspection.model_validate(inspection)
    _require(
        isinstance(expected_sha256, str)
        and re.fullmatch("[a-fA-F0-9]{64}", expected_sha256)
        and report.sha256 == expected_sha256.lower(),
        "STL digest mismatch",
    )
    return report


def _base_operations(disc, height):
    return [
        {
            "op": "sketch",
            "label": "disc_sk",
            "plane": "XY",
            "entities": [
                {"type": "circle", "name": "outside", "center": [0, 0], "radius": disc.diameter / 2}
            ],
        },
        {
            "op": "extrude",
            "label": "disc",
            "sketch": "disc_sk",
            "depth": height,
            "mode": "add",
            "direction": "positive",
        },
    ]


def _hole_operation(label, xy, diameter, **options):
    return {
        "op": "hole",
        "label": label,
        "placement": {"kind": "feature_face", "feature": "disc", "face": "top"},
        "reference1": {"kind": "datum_plane", "axis": "x"},
        "reference2": {"kind": "datum_plane", "axis": "y"},
        "offset1": xy[0],
        "offset2": xy[1],
        "diameter": diameter,
        **options,
    }


def _new_part_plan(report, operations):
    validate_operations(operations)
    return {
        "source_sha256": report.sha256,
        "units": "mm",
        "execute_args": {
            "operations": operations,
            "assertions": {"require_solid": True},
            "dry_run": True,
            "verify_mode": "final_reload",
            "replace_if_exists": False,
        },
    }


def build_stl_disc_plan(inspection: dict, *, expected_sha256: str) -> dict:
    """Build new-part creo_execute_plan arguments without writing or executing.

    Supply a complete recognition receipt and the independently recorded STL SHA-256.
    Reject unsupported or inconsistent geometry with ValueError. Review dimensions
    and the MCP dry run before explicitly enabling execution. No nominal snapping.
    """
    report = _read_disc(inspection, expected_sha256)
    r = report.recognition
    disc = _check_disc(report)
    pilot, options, steps = _profile(r)
    heights = sorted(p.point[2] for p in r.planes)
    targets = [0, *steps, r.axial_span]
    _require(
        len(heights) == len(targets) and all(abs(a - b) <= _TOL for a, b in zip(heights, targets)),
        "Unexpected or missing end/shoulder plane",
    )
    operations = _base_operations(disc, r.axial_span)
    if r.circular_pattern:
        operations.append(
            {
                "op": "datum_axis",
                "label": "z_axis",
                "references": [{"kind": "datum_plane", "axis": v} for v in "xy"],
            }
        )
    operations.append(_hole_operation("pilot", pilot.xy, pilot.diameter, **options))
    if r.circular_pattern:
        count = r.circular_pattern.count
        operations.append(
            {
                "op": "axis_pattern",
                "label": "bolt_array",
                "leader": "pilot",
                "axis": {"kind": "datum_axis_feature", "label": "z_axis"},
                "count": count,
                "increment_deg": 360 / count,
                "regen_method": "general",
            }
        )
    return _new_part_plan(report, operations)
