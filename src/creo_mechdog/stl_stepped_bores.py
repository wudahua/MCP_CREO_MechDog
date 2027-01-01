"""Plan flat cylindrical cuts from either end of a unit-confirmed STL disc."""

from __future__ import annotations

import math
import re
from itertools import combinations, pairwise
from typing import Annotated, Literal

from pydantic import Field

from .schema import validate_operations
from .stl_disc_plan import _TOL, _check_disc, _Inspection, _Plane, _Recognition, _require, _Wall
from .stl_recognition import _cross, _dot, _sub, _unit


class _Cylinder(_Wall):
    kind: Literal["cylinder", "through_bore", "flat_bottom_bore"]

    @property
    def low(self):
        return self.centers[0][2]

    @property
    def high(self):
        return self.centers[1][2]


class _Steps(_Recognition):
    planes: Annotated[list[_Plane], Field(min_length=2, max_length=16)]
    walls: Annotated[list[_Cylinder], Field(min_length=3, max_length=16)]


class _Scan(_Inspection):
    recognition: _Steps


def _register(scan):
    """Keep the measured axis sign. Both ends can be machining faces."""
    r = scan.recognition
    exterior = [w for w in r.walls if not w.internal]
    _require(len(exterior) == 1, "Expected one outside wall")
    origin = exterior[0].centers[0]
    _require(abs(math.hypot(*r.axis) - 1) < 1e-9, "Expected a unit axis")
    z = _unit(r.axis)
    y = _unit(_cross(z, (1, 0, 0) if abs(z[0]) < 0.95 else (0, 1, 0)))
    axes = (_cross(y, z), y, z)

    def local(p):
        _require(max(map(abs, p)) <= 1e9, "Coordinates outside supported range")
        return [_dot(row, _sub(p, origin)) for row in axes]

    for wall in r.walls:
        wall.centers = [local(p) for p in wall.centers]
    for plane in r.planes:
        plane.point = local(plane.point)
    r.axis = [0, 0, 1]
    frame = dict(
        source_mm_to_model_mm=[[*row, -_dot(row, origin)] for row in axes] + [[0, 0, 0, 1]],
        model_mm_to_source_mm=[[*row, t] for row, t in zip(zip(*axes), origin)] + [[0, 0, 0, 1]],
    )
    return _check_disc(scan), frame


def _groups(walls):
    pending = sorted((w for w in walls if w.internal), key=lambda w: w.xy)
    groups = []
    while pending:
        xy = pending[0].xy
        stack = [w for w in pending if math.dist(xy, w.xy) <= _TOL]
        pending = [w for w in pending if w not in stack]
        _require(
            all(math.dist(xy, p[:2]) <= _TOL for w in stack for p in w.centers),
            "Non-coaxial steps",
        )
        groups.append(
            (xy, max(max(w.diameters) for w in stack) / 2, sorted(stack, key=lambda w: w.low))
        )
    for (a, ra, _), (b, rb, _) in combinations(groups, 2):
        _require(math.dist(a, b) > ra + rb + 2 * _TOL, "Overlapping bore envelopes")
    return groups


def _split(stack, height):
    """Return a through pilot, then bottom/top cuts ordered from deep to shallow."""
    bottom = abs(stack[0].low) <= _TOL
    top = abs(stack[-1].high - height) <= _TOL
    gaps = []
    for index, (a, b) in enumerate(pairwise(stack), 1):
        gap = b.low - a.high
        _require(gap >= -_TOL, "Overlapping axial bands")
        if gap > _TOL:
            _require(gap > 0.01, "Unresolved web thickness")
            gaps.append(index)
    if gaps:
        _require(len(gaps) == 1 and bottom and top, "Enclosed cavity")
        i = gaps[0]
        web = stack[i].low - stack[i - 1].high
        return None, stack[:i][::-1], stack[i:], web
    _require(bottom or top, "No opening at either disc face")
    if bottom and top:
        i = min(range(len(stack)), key=lambda j: stack[j].diameter)
        return stack[i], stack[:i][::-1], stack[i + 1 :], None
    return (None, stack[::-1], [], None) if bottom else (None, [], stack, None)


def _take_plane(planes, xy, z, inner, outer):
    matches = [
        p
        for p in planes
        if abs(p.point[2] - z) <= _TOL
        and inner - _TOL <= math.dist(xy, p.point[:2]) <= outer + _TOL
    ]
    _require(len(matches) == 1, "Missing or ambiguous floor or shoulder")
    planes.remove(matches[0])
    return matches[0].first_face


def _cuts(stack, xy, height, planes):
    pilot, bottom, top, web = _split(stack, height)
    cuts = []
    if pilot:
        expected = "through_bore" if len(stack) == 1 else "cylinder"
        _require(pilot.kind == expected, "Through pilot evidence mismatch")
        cuts.append((pilot, "top", None, None))
    for face, levels in (("bottom", bottom), ("top", top)):
        inner = pilot.diameter if pilot else 0
        for wall in levels:
            expected = "flat_bottom_bore" if not inner and len(levels) == 1 else "cylinder"
            _require(wall.kind == expected, "Blind floor evidence mismatch")
            _require(wall.diameter > inner + 2 * _TOL, "Undercut or unresolved diameter change")
            z = wall.high if face == "bottom" else wall.low
            depth = z if face == "bottom" else height - z
            _require(0.01 < depth < height - 0.01, "Unresolved cut depth or remaining material")
            plane = _take_plane(planes, xy, z, inner / 2, wall.diameter / 2)
            cuts.append((wall, face, depth, plane))
            inner = wall.diameter
    kind = "through" if pilot else ("opposed_blind" if web else "blind")
    return kind, web, cuts


def build_stepped_bore_plan(inspection: dict, *, expected_sha256: str) -> dict:
    """Plan a new disc from a trusted full recognition receipt, without executing.

    Depth is cumulative from the selected end face. A through pilot removes
    material along the entire axis. Opposed blind stacks keep their solid web.
    The source digest binds the file, not the authenticity of derived data.
    """
    scan = _Scan.model_validate(inspection)
    _require(
        isinstance(expected_sha256, str)
        and re.fullmatch("[a-fA-F0-9]{64}", expected_sha256)
        and scan.sha256 == expected_sha256.lower(),
        "STL digest mismatch",
    )
    disc, frame = _register(scan)
    r = scan.recognition
    bottom, *planes, top = sorted(r.planes, key=lambda p: p.point[2])
    _require(
        abs(bottom.point[2]) <= _TOL and abs(top.point[2] - r.axial_span) <= _TOL,
        "Expected both disc end planes",
    )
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
            depth=r.axial_span,
            mode="add",
            direction="positive",
        ),
    ]
    sites = []
    for i, (xy, radius, stack) in enumerate(_groups(r.walls), 1):
        _require(math.hypot(*xy) + radius + _TOL < min(disc.diameters) / 2, "Entry touches the rim")
        kind, web, cuts = _cuts(stack, xy, r.axial_span, planes)
        sources = []
        for j, (wall, face, depth, plane) in enumerate(cuts, 1):
            label = f"bore_{i:02d}_{j:02d}"
            op = dict(
                op="hole",
                label=label,
                placement=dict(kind="feature_face", feature="disc", face=face),
                reference1=dict(kind="datum_plane", axis="x"),
                reference2=dict(kind="datum_plane", axis="y"),
                offset1=xy[0],
                offset2=xy[1],
                diameter=wall.diameter,
            )
            if depth is not None:
                op["depth"] = depth
            operations.append(op)
            sources.append(
                dict(label=label, face=face, wall_face=wall.first_face, plane_face=plane)
            )
        sites.append(dict(kind=kind, center_mm=xy, web_mm=web, cuts=sources))
    _require(not planes, "Unassigned plane evidence")
    _require(
        any(len(site["cuts"]) > 1 for site in sites)
        or {op["placement"]["face"] for op in operations[2:] if "depth" in op} == {"bottom", "top"},
        "Expected steps or blind openings on both faces",
    )
    validate_operations(operations)
    return dict(
        source_sha256=scan.sha256,
        units="mm",
        source_unit=r.source_unit,
        scale_to_mm=r.scale_to_mm,
        registration=frame,
        sites=sites,
        execute_args=dict(
            operations=operations,
            assertions=dict(require_solid=True),
            dry_run=True,
            verify_mode="final_reload",
            replace_if_exists=False,
        ),
    )
