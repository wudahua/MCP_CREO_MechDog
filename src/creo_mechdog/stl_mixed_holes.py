"""Read-only planning for discs with a mixture of native hole types."""

from __future__ import annotations

import math
import re
from itertools import combinations
from typing import Annotated, Literal

from pydantic import Field

from .schema import validate_operations
from .stl_disc_plan import (
    _TOL,
    _check_disc,
    _Inspection,
    _Plane,
    _profile,
    _Recognition,
    _require,
    _Wall,
)


# Extend the receipt only here. Single-hole and array callers keep their old limits.
class _MixedWall(_Wall):
    kind: Literal["through_bore", "flat_bottom_bore", "cylinder", "frustum"]


class _MixedRecognition(_Recognition):
    planes: Annotated[list[_Plane], Field(min_length=2, max_length=16)]
    walls: Annotated[list[_MixedWall], Field(min_length=3, max_length=16)]


class _MixedInspection(_Inspection):
    recognition: _MixedRecognition


def _dot(a, b):
    return math.fsum(x * y for x, y in zip(a, b, strict=True))


def _oriented(scan, reverse):
    # Reversing the entry swaps the two rims as well as the normal. Flip a
    # second axis to preserve handedness, and keep the original receipt intact.
    local = scan.model_copy(deep=True)
    r = local.recognition
    exterior = [w for w in r.walls if not w.internal]
    _require(len(exterior) == 1, "Expected one exterior cylinder")
    origin = exterior[0].centers[int(reverse)]
    length = math.hypot(*r.axis)
    _require(abs(length - 1) <= 1e-9, "Expected a unit axis")
    z = [(-v if reverse else v) / length for v in r.axis]
    seed = [1, 0, 0] if abs(z[0]) < 0.95 else [0, 1, 0]
    projection = _dot(seed, z)
    x = [p - projection * q for p, q in zip(seed, z)]
    x = [p / math.hypot(*x) for p in x]
    a, b, c = z
    u, v, w = x
    y = [b * w - c * v, c * u - a * w, a * v - b * u]
    axes = [x, y, z]

    def point(p):
        _require(all(abs(q) <= 1e9 for q in p), "Coordinates outside supported range")
        delta = [q - t for q, t in zip(p, origin)]
        return [_dot(row, delta) for row in axes]

    r.axis = [0, 0, 1]
    for plane in r.planes:
        plane.point = point(plane.point)
    for wall in r.walls:
        wall.centers = [point(p) for p in wall.centers]
        if reverse:
            wall.centers.reverse()
            wall.diameters.reverse()
    disc = _check_disc(local)
    frame = dict(
        source_mm_to_model_mm=[[*row, -_dot(row, origin)] for row in axes] + [[0, 0, 0, 1]],
        model_mm_to_source_mm=[[*row, t] for row, t in zip(zip(*axes), origin)] + [[0, 0, 0, 1]],
    )
    return r, disc, frame


def _sites(walls):
    """Partition only by observed coaxiality, never by pitch or nominal size."""
    remaining = sorted((w for w in walls if w.internal), key=lambda w: w.xy)
    while remaining:
        first = remaining.pop(0)
        matches = [w for w in remaining if math.dist(first.xy, w.xy) <= _TOL]
        _require(len(matches) <= 1, "More than two wall segments at a hole")
        if matches:
            remaining.remove(matches[0])
        yield sorted([first, *matches], key=lambda w: w.centers[0][2])


def _classify(r, segments):
    lower = segments[0]
    lo, hi = (p[2] for p in lower.centers)
    if len(segments) == 1:
        _require(abs(hi - r.axial_span) <= _TOL, "Expected a top opening")
        if lower.kind == "through_bore":
            _require(abs(lo) <= _TOL, "Short through bore")
            return "through_bore", {}, None
        _require(lower.kind == "flat_bottom_bore" and lo > 0.01, "Missing flat blind floor")
        return "flat_bottom_bore", {"depth": r.axial_span - lo}, (lo, 0, lower.diameter / 2)
    # A stepped passage must have a continuous pilot and exactly one larger
    # entry. Reuse the existing single-site checks and included-angle formula.
    single = r.model_copy(update={"walls": segments, "circular_pattern": None})
    _, options, steps = _profile(single)
    if steps:
        return "counterbore", options, (hi, lower.diameter / 2, segments[1].diameter / 2)
    return "countersink", options, None


def _match_floor(planes, xy, spec):
    z, small, big = spec
    matches = [
        p
        for p in planes
        if abs(p.point[2] - z) <= _TOL and small - _TOL <= math.dist(xy, p.point[:2]) <= big + _TOL
    ]
    _require(len(matches) == 1, "Missing or ambiguous blind floor or counterbore shoulder")
    planes.remove(matches[0])
    return matches[0].first_face


def _resolve(scan, reverse):
    r, disc, frame = _oriented(scan, reverse)
    bottom, *floors, top = sorted(r.planes, key=lambda p: p.point[2])
    _require(
        abs(bottom.point[2]) <= _TOL and abs(top.point[2] - r.axial_span) <= _TOL,
        "Disc end planes disagree with span",
    )
    sites = []
    for segments in _sites(r.walls):
        pilot = segments[0]
        kind, options, floor = _classify(r, segments)
        radius = max(max(w.diameters) for w in segments) / 2
        _require(
            math.hypot(*pilot.xy) + radius + _TOL < min(disc.diameters) / 2,
            "Entry touches the outer rim",
        )
        sources = dict(kind=kind, wall_faces=[w.first_face for w in segments])
        if floor is not None:
            sources["plane_face"] = _match_floor(floors, pilot.xy, floor)
        sites.append((pilot, radius, options, sources))
    _require(not floors, "Unassigned plane evidence")
    _require(len({s["kind"] for _, _, _, s in sites}) >= 2, "Expected mixed hole types")
    for (left, a, _, _), (right, b, _, _) in combinations(sites, 2):
        _require(
            math.dist(left.xy, right.xy) > a + b + 2 * _TOL, "Overlapping or tangent hole entries"
        )
    return disc, frame, sorted(sites, key=lambda item: item[0].xy)


def build_mixed_hole_plan(inspection: dict, *, expected_sha256: str) -> dict:
    """Plan individually editable holes from a trusted, unit-confirmed STL receipt.

    All blind floors and enlarged entries must admit one common opening side.
    Reject unassigned walls, planes or ambiguous orientations. The digest only
    identifies the source. No files are read and no Creo actions are executed.
    """
    scan = _MixedInspection.model_validate(inspection)
    _require(
        isinstance(expected_sha256, str)
        and re.fullmatch("[a-fA-F0-9]{64}", expected_sha256)
        and scan.sha256 == expected_sha256.lower(),
        "STL digest mismatch",
    )
    choices = []
    reasons = []
    for reverse in (False, True):
        try:
            choices.append((reverse, *_resolve(scan, reverse)))
        except ValueError as exc:
            reasons.append(str(exc))
    _require(len(choices) == 1, "No unique common opening side: " + " / ".join(reasons))
    reverse, disc, frame, sites = choices[0]
    operations = [
        dict(
            op="sketch",
            label="disc_sk",
            plane="XY",
            entities=[dict(type="circle", name="outside", center=[0, 0], radius=disc.diameter / 2)],
        ),
        dict(
            op="extrude",
            label="disc",
            sketch="disc_sk",
            depth=scan.recognition.axial_span,
            mode="add",
            direction="positive",
        ),
    ]
    sources = []
    for index, (pilot, _, options, source) in enumerate(sites, 1):
        label = f"hole_{index:02d}"
        sources.append(dict(label=label, **source))
        operations.append(
            dict(
                op="hole",
                label=label,
                placement=dict(kind="feature_face", feature="disc", face="top"),
                reference1=dict(kind="datum_plane", axis="x"),
                reference2=dict(kind="datum_plane", axis="y"),
                offset1=pilot.xy[0],
                offset2=pilot.xy[1],
                diameter=pilot.diameter,
                **options,
            )
        )
    validate_operations(operations)
    return dict(
        source_sha256=scan.sha256,
        units="mm",
        source_unit=scan.recognition.source_unit,
        scale_to_mm=scan.recognition.scale_to_mm,
        registration=frame,
        entry_side="lower" if reverse else "upper",
        hole_sources=sources,
        execute_args=dict(
            operations=operations,
            assertions=dict(require_solid=True),
            dry_run=True,
            verify_mode="final_reload",
            replace_if_exists=False,
        ),
    )
