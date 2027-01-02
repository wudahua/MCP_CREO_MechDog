"""Geometry entities and sketch primitives (DEV-118 / T3.2).

Moved verbatim out of :mod:`creo_mechdog.schema` so the public module stays a
facade. Nothing here depends on an operation model: entities, the ``Entity``
union, sketch references and the arc audit helpers form the bottom layer that
every domain schema imports.
"""

from __future__ import annotations

import math
import re
from typing import Annotated, Any, Literal, Union

from pydantic import (
    BeforeValidator,
    Field,
    PrivateAttr,
    StrictBool,
    TypeAdapter,
    ValidationError,
    field_validator,
    model_validator,
)

from creo_mechdog import schema_base as _schema_base
from creo_mechdog.schema_base import Dimension, Label, Point2, StrictModel

# Compatibility: the label pattern stays reachable from this module.
_LABEL_PATTERN = _schema_base._LABEL_PATTERN


def _normalize_sketch_ref(value: Any) -> Any:
    # Some public clients stringify the integer branch of str|int anyOf
    # (BUG-073); digit-only strings cannot be feature labels (labels start
    # with a letter), so normalize them to feature IDs like LoftOp does.
    if isinstance(value, str) and re.fullmatch(r"[0-9]+", value):
        value = int(value)
    if type(value) is int and not 0 <= value <= 2147483647:
        raise ValueError("Sketch feature IDs must be nonnegative 32-bit integers")
    return value


SketchRef = Annotated[str | int, BeforeValidator(_normalize_sketch_ref)]


class Line(StrictModel):
    type: Literal["line", "centerline"]
    name: Label
    start: Point2
    end: Point2
    construction: bool = False

    @model_validator(mode="after")
    def nonzero(self):
        if math.dist(self.start, self.end) < 1e-8:
            raise ValueError("Line endpoints coincide")
        return self


class SketchPoint(StrictModel):
    """2D sketch construction/virtual-sharp point (PRO_2D_POINT, RFC-004 P0-3)."""

    type: Literal["point"]
    name: Label
    position: Point2
    construction: bool = True
    virtual_sharp_parents: Annotated[list[Label], Field(min_length=2, max_length=2)] | None = None

    @model_validator(mode="after")
    def distinct_parents(self):
        if self.virtual_sharp_parents is not None and (
            self.virtual_sharp_parents[0] == self.virtual_sharp_parents[1]
        ):
            raise ValueError("virtual_sharp_parents must name two distinct entities")
        return self


class Circle(StrictModel):
    type: Literal["circle"]
    name: Label
    center: Point2
    radius: Dimension
    # FEAT-169: accept diameter as an alias for radius (normalized to radius = diameter / 2).
    diameter: Annotated[Dimension | None, Field(default=None, exclude=True)] = None
    construction: bool = False

    @model_validator(mode="before")
    @classmethod
    def _accept_circle_diameter(cls, data: Any) -> Any:
        if cls is not Circle or not isinstance(data, dict):
            return data
        copied = dict(data)
        if "diameter" in copied and copied["diameter"] is not None:
            if "radius" in copied and copied["radius"] is not None:
                raise ValueError("Provide either radius or diameter for a circle, not both")
            d = copied.pop("diameter")
            if (
                isinstance(d, bool)
                or not isinstance(d, (int, float))
                or not math.isfinite(float(d))
                or float(d) <= 0
            ):
                raise ValueError("circle diameter must be a positive finite number")
            copied["radius"] = float(d) / 2.0
        missing = [k for k in ("name", "center", "radius") if k not in copied or copied[k] is None]
        if missing:
            raise ValueError(
                f"circle missing required field(s): {', '.join(missing)}. "
                "Required: name, center, radius (or diameter)"
            )
        return copied


def _strict_arc_dir(value: Any) -> int:
    # FEAT-034/T02: dir is one strict integer field. True/False, 1.0, "1" and
    # null are not directions; the validated value is the only contract.
    if type(value) is not int or value not in (-1, 1):
        raise ValueError(
            "Arc dir must be the strict integer +1 (counterclockwise) or -1 (clockwise)"
        )
    return value


def _circumcircle(
    p0: list[float], p1: list[float], p2: list[float]
) -> tuple[tuple[float, float], float]:
    """Centre and radius of the unique circle through three 2D points.

    BUG-241: the three-point form is the robust input for an arc whose centre
    and angles the caller does not want to hand-compute. Collinear points do
    not determine a circle and are refused here instead of producing an
    arbitrary centre.
    """
    ax, ay = float(p0[0]), float(p0[1])
    bx, by = float(p1[0]), float(p1[1])
    cx, cy = float(p2[0]), float(p2[1])
    d = 2.0 * (ax * (by - cy) + bx * (cy - ay) + cx * (ay - by))
    if not math.isfinite(d) or abs(d) <= 1e-12:
        raise ValueError(
            "Arc three_points are collinear (or nearly collinear) and do not determine a "
            "circle; supply center/radius with start/end, or move the on-arc point"
        )
    a_sq = ax * ax + ay * ay
    b_sq = bx * bx + by * by
    c_sq = cx * cx + cy * cy
    ux = (a_sq * (by - cy) + b_sq * (cy - ay) + c_sq * (ay - by)) / d
    uy = (a_sq * (cx - bx) + b_sq * (ax - cx) + c_sq * (bx - ax)) / d
    radius = math.dist((ux, uy), (ax, ay))
    if not math.isfinite(ux) or not math.isfinite(uy) or not math.isfinite(radius):
        raise ValueError(
            "Arc three_points do not determine a usable circle; supply center/radius with "
            "start/end instead"
        )
    return (ux, uy), radius


class Arc(Circle):
    type: Literal["arc"]
    # BUG-241: optional only because three_points derives it; every other form
    # still requires it and the validator fills it before serialization.
    center: Point2 | None = None
    radius: Dimension | None = None
    start_angle: float | None = None
    end_angle: float | None = None
    # BUG-177: optional signed sweep in degrees (-360 < sweep_deg < 360, non-zero)
    # as an alternative to end_angle so major arcs (>180 deg) are unambiguous.
    # Normalized to end_angle + dir and excluded from native serialization.
    sweep_deg: Annotated[float | None, Field(default=None, exclude=True)] = None
    # FEAT-105: optional 2D endpoints [u, v] around center; normalized to
    # radius/start_angle/end_angle and excluded from native serialization so
    # callers do not have to hand-compute 10-digit angles to satisfy 1e-4 mm closure.
    start: Annotated[Point2 | None, Field(default=None, exclude=True)] = None
    end: Annotated[Point2 | None, Field(default=None, exclude=True)] = None
    # BUG-241: [start, on_arc, end] in sketch coordinates. The circle through the
    # three points is exact and the on-arc point decides minor versus major arc,
    # so no angle arithmetic and no separate direction flag are needed. Normalized
    # to center/radius/start_angle/end_angle/dir and excluded from native
    # serialization; the derived values are never rounded or repaired.
    three_points: Annotated[list[Point2] | None, Field(default=None, exclude=True)] = None
    # FEAT-034/T02: +1 sweeps counterclockwise from start_angle to end_angle in
    # the sketch-local frame (the legacy start/end meaning); -1 sweeps
    # clockwise. The default keeps every legacy request's geometry unchanged.
    dir: Annotated[int, BeforeValidator(_strict_arc_dir)] = 1
    # BUG-246 (MCP-3): when three_points is nearly collinear (R > 1e4 * chord or
    # sagitta < 1e-3 mm), fallback_to_line=True converts the arc into a line
    # between start and end instead of emitting a near-degenerate giant circle.
    fallback_to_line: Annotated[StrictBool, Field(default=False, exclude=True)] = False
    # FEAT-161 (P1-1): optional arc sweep policy. "minor" picks dir (+1 or -1)
    # so the swept angle is < 180 deg; "major" picks > 180 deg. With three_points
    # it acts as a guard that rejects unintended >180 deg (or <180 deg) flips.
    arc_policy: Annotated[Literal["minor", "major"] | None, Field(default=None, exclude=True)] = (
        None
    )
    # BUG-317: guard against Pydantic re-validating an already-normalized Arc
    # instance (e.g. when SweepOp/HelicalSweepOp forwards self.profile to SketchOp).
    _span_normalized: bool = PrivateAttr(default=False)

    @model_validator(mode="before")
    @classmethod
    def _hint_arc_field_names(cls, data: Any) -> Any:
        # BUG-235: give direct field-name suggestions for common arc typos
        # instead of opaque "Extra inputs are not permitted".
        if not isinstance(data, dict):
            return data
        aliases = {
            "start_deg": "start_angle (degrees)",
            "end_deg": "end_angle (degrees)",
            "direction": "dir (1 for ccw, -1 for cw)",
            "clockwise": "dir (-1 for cw, 1 for ccw)",
            "ccw": "dir (1 for ccw, -1 for cw)",
            "through": "three_points ([start, on_arc, end])",
            "mid_point": "three_points ([start, on_arc, end])",
            "diameter": "radius (half of diameter)",
        }
        hints = [f"'{k}' -> use {aliases[k]}" for k in sorted(data) if k in aliases]
        if hints:
            raise ValueError(
                "Unknown arc field(s): "
                + "; ".join(hints)
                + ". Valid arc fields: type, name, center, radius, start_angle, end_angle, "
                "sweep_deg, start, end, three_points, dir, arc_policy, fallback_to_line, "
                "construction"
            )
        return data

    @model_validator(mode="after")
    def span(self):
        if self._span_normalized:
            return self
        if self.three_points is not None:
            if (
                self.start is not None
                or self.end is not None
                or self.start_angle is not None
                or self.end_angle is not None
                or self.sweep_deg is not None
            ):
                raise ValueError(
                    "Provide either three_points or start/end/start_angle/end_angle/sweep_deg "
                    "for an arc, not both. When using three_points=[start, on_arc, end], omit "
                    "start/end/start_angle/end_angle/sweep_deg (and center/radius are also "
                    "unnecessary since three_points uniquely defines the circle)."
                )
            points = list(self.three_points)
            if len(points) != 3:
                raise ValueError(
                    "Arc three_points must be exactly [start, on_arc, end] (three points)"
                )
            start_point, on_arc_point, end_point = points
            for label, first, second in (
                ("start/on_arc", start_point, on_arc_point),
                ("on_arc/end", on_arc_point, end_point),
                ("start/end", start_point, end_point),
            ):
                if math.dist(first, second) <= 1e-8:
                    raise ValueError(f"Arc three_points {label} points coincide")
            (center_x, center_y), radius = _circumcircle(start_point, on_arc_point, end_point)
            if radius > 1_000_000:
                raise ValueError(
                    f"Arc three_points are collinear or nearly collinear (implied radius "
                    f"{radius:.6g} mm exceeds the 1000000 mm limit); supply center/radius with "
                    "start/end, or move the on-arc point"
                )
            if self.center is not None:
                offset = math.dist(self.center, (center_x, center_y))
                if offset > 0.05:
                    raise ValueError(
                        "Arc center conflicts with the circle through three_points "
                        f"(offset {offset:.6g} mm > 0.05 mm)"
                    )
            if self.radius is not None and abs(self.radius - radius) > 0.05:
                raise ValueError(
                    "Arc radius conflicts with the circle through three_points "
                    f"(difference {abs(self.radius - radius):.6g} mm > 0.05 mm)"
                )
            start_angle = math.degrees(
                math.atan2(start_point[1] - center_y, start_point[0] - center_x)
            )
            on_arc_angle = math.degrees(
                math.atan2(on_arc_point[1] - center_y, on_arc_point[0] - center_x)
            )
            end_angle = math.degrees(math.atan2(end_point[1] - center_y, end_point[0] - center_x))
            # The on-arc point decides the direction: it lies on the
            # counterclockwise run from start to end only when its own
            # counterclockwise offset is smaller than the start-to-end sweep.
            derived_dir = (
                1 if (on_arc_angle - start_angle) % 360 < (end_angle - start_angle) % 360 else -1
            )
            if "dir" in self.model_fields_set and self.dir != derived_dir:
                raise ValueError(
                    "Arc dir conflicts with the on-arc point of three_points; omit dir or move "
                    "the on-arc point onto the intended arc"
                )
            if self.arc_policy is not None:
                sweep_3pt = (
                    (end_angle - start_angle) % 360.0
                    if derived_dir == 1
                    else (start_angle - end_angle) % 360.0
                )
                if self.arc_policy == "minor" and sweep_3pt > 180.0 + 1e-6:
                    raise ValueError(
                        f"Arc three_points sweeps {sweep_3pt:.2f} deg (>180 deg), which conflicts "
                        "with arc_policy='minor'; move the on-arc point, swap start/end, or omit "
                        "arc_policy"
                    )
                if self.arc_policy == "major" and sweep_3pt < 180.0 - 1e-6:
                    raise ValueError(
                        f"Arc three_points sweeps {sweep_3pt:.2f} deg (<180 deg), which conflicts "
                        "with arc_policy='major'; move the on-arc point or omit arc_policy"
                    )
            self.center = [center_x + 0.0, center_y + 0.0]
            self.radius = radius
            self.start_angle = start_angle
            self.end_angle = end_angle
            self.dir = derived_dir
        elif self.start is not None or self.end is not None:
            if self.center is None:
                raise ValueError("Arc requires center when start/end are provided")
            if self.start is None or self.end is None:
                raise ValueError("Provide both start and end for an endpoint-defined arc")
            if (
                self.start_angle is not None
                or self.end_angle is not None
                or self.sweep_deg is not None
            ):
                raise ValueError(
                    "Provide either start/end or start_angle/end_angle/sweep_deg for an arc, not both"
                )
            r_start = math.dist(self.center, self.start)
            r_end = math.dist(self.center, self.end)
            if r_start <= 1e-8 or r_end <= 1e-8:
                raise ValueError("Arc start and end points must be distinct from center")
            if math.dist(self.start, self.end) <= 1e-8:
                raise ValueError(
                    "Arc start and end points coincide; use circle for a complete circle"
                )
            if abs(r_start - r_end) > 0.05:
                raise ValueError(
                    f"Arc start and end points must lie on the same circle around center "
                    f"(radius mismatch {abs(r_start - r_end):.6g} mm > 0.05 mm)"
                )
            if self.radius is not None:
                if abs(self.radius - r_start) > 0.05 or abs(self.radius - r_end) > 0.05:
                    raise ValueError(
                        "Arc radius conflicts with distance from center to start/end (> 0.05 mm)"
                    )
            else:
                if r_start > 1_000_000:
                    raise ValueError("Arc radius must be <= 1000000 mm")
                self.radius = r_start
            self.start_angle = math.degrees(
                math.atan2(self.start[1] - self.center[1], self.start[0] - self.center[0])
            )
            self.end_angle = math.degrees(
                math.atan2(self.end[1] - self.center[1], self.end[0] - self.center[0])
            )
            if self.arc_policy is not None:
                ccw_sweep = (self.end_angle - self.start_angle) % 360.0
                if abs(ccw_sweep - 180.0) <= 1e-6:
                    raise ValueError(
                        "Arc start and end are diametrically opposite (180 deg); "
                        f"arc_policy='{self.arc_policy}' is ambiguous - specify dir (+1/-1) or "
                        "three_points"
                    )
                policy_dir = (
                    (1 if ccw_sweep < 180.0 else -1)
                    if self.arc_policy == "minor"
                    else (1 if ccw_sweep > 180.0 else -1)
                )
                if "dir" in self.model_fields_set and self.dir != policy_dir:
                    raise ValueError(
                        f"Arc dir={self.dir} conflicts with arc_policy='{self.arc_policy}' "
                        f"(requires dir={policy_dir}); omit dir or adjust arc_policy"
                    )
                self.dir = policy_dir
        else:
            if self.center is None:
                raise ValueError(
                    "Arc requires center with start_angle/end_angle/sweep_deg "
                    "(or three_points / start+end forms)"
                )
            if self.radius is None:
                raise ValueError("Arc requires radius when start/end are not provided")
            if self.start_angle is None:
                raise ValueError("Arc requires start_angle when start/end are not provided")
            if not math.isfinite(self.start_angle):
                raise ValueError("Arc angles must be finite degrees")
            if self.sweep_deg is not None:
                if self.end_angle is not None:
                    raise ValueError("Provide either end_angle or sweep_deg for an arc, not both")
                if isinstance(self.sweep_deg, bool) or not math.isfinite(self.sweep_deg):
                    raise ValueError("Arc sweep_deg must be a finite number of degrees")
                if abs(self.sweep_deg) < 1e-10 or abs(self.sweep_deg) >= 360.0 - 1e-10:
                    raise ValueError(
                        "Arc sweep_deg must satisfy 0 < |sweep_deg| < 360 degrees; "
                        "use circle for a complete circle"
                    )
                implied_dir = 1 if self.sweep_deg > 0 else -1
                if "dir" in self.model_fields_set and self.dir != implied_dir:
                    raise ValueError(
                        "Arc dir conflicts with the sign of sweep_deg; omit dir or match the sign"
                    )
                self.dir = implied_dir
                self.end_angle = self.start_angle + self.sweep_deg
            elif self.end_angle is None:
                raise ValueError("Arc requires end_angle or sweep_deg")
            elif self.arc_policy is not None:
                ccw_sweep = (self.end_angle - self.start_angle) % 360.0
                if abs(ccw_sweep - 180.0) <= 1e-6:
                    raise ValueError(
                        "Arc start_angle and end_angle are 180 deg apart; "
                        f"arc_policy='{self.arc_policy}' is ambiguous - specify dir (+1/-1) or "
                        "sweep_deg"
                    )
                policy_dir = (
                    (1 if ccw_sweep < 180.0 else -1)
                    if self.arc_policy == "minor"
                    else (1 if ccw_sweep > 180.0 else -1)
                )
                if "dir" in self.model_fields_set and self.dir != policy_dir:
                    raise ValueError(
                        f"Arc dir={self.dir} conflicts with arc_policy='{self.arc_policy}' "
                        f"(requires dir={policy_dir}); omit dir or adjust arc_policy"
                    )
                self.dir = policy_dir
        if not math.isfinite(self.end_angle):
            raise ValueError("Arc angles must be finite degrees")
        sweep = (
            (self.end_angle - self.start_angle) % 360
            if self.dir > 0
            else (self.start_angle - self.end_angle) % 360
        )
        if sweep < 1e-10:
            raise ValueError(
                "Arc sweep must be strictly between 0 and 360 degrees; "
                "use circle for a complete circle"
            )
        self._span_normalized = True
        return self


def arc_endpoint_normalization(
    entities: list[Any], skip_names: set[str] | None = None
) -> dict[str, Any] | None:
    """BUG-241: how far arc normalization moved a requested endpoint.

    An arc submitted with ``center``/``radius`` plus ``start``/``end`` keeps the
    caller's direction but lands on the declared circle, so a text coordinate
    rounded to three decimals can sit a fraction of a micrometre off the arc
    that is actually built. That move used to be silent; this record publishes
    the requested point, the point that will be built and the distance between
    them for every such endpoint, so the caller (and the endpoint policy) can
    see the real maximum move instead of inferring it.

    ``skip_names`` excludes arcs the caller re-seated with
    ``arc_reseat='fit_endpoints'``: their endpoints are fixed by construction,
    so only the centre/radius correction (published as ``arc_reseat``) moved.
    """
    entries: list[dict[str, Any]] = []
    for entity in entities:
        if getattr(entity, "type", None) != "arc":
            continue
        if skip_names and getattr(entity, "name", None) in skip_names:
            continue
        requested_start = getattr(entity, "start", None)
        requested_end = getattr(entity, "end", None)
        three_pts = getattr(entity, "three_points", None)
        from_three_points = False
        if requested_start is None and requested_end is None and three_pts is not None:
            requested_start = three_pts[0]
            requested_end = three_pts[2]
            from_three_points = True
        if requested_start is None and requested_end is None:
            continue
        center = getattr(entity, "center", None)
        radius = getattr(entity, "radius", None)
        start_angle = getattr(entity, "start_angle", None)
        end_angle = getattr(entity, "end_angle", None)
        if center is None or radius is None or start_angle is None or end_angle is None:
            continue
        entry: dict[str, Any] = {"entity": entity.name}
        for key, requested, angle in (
            ("start", requested_start, start_angle),
            ("end", requested_end, end_angle),
        ):
            if requested is None:
                continue
            actual = (
                float(center[0]) + float(radius) * math.cos(math.radians(angle)),
                float(center[1]) + float(radius) * math.sin(math.radians(angle)),
            )
            entry[f"requested_{key}"] = [float(requested[0]), float(requested[1])]
            entry[f"actual_{key}"] = [actual[0], actual[1]]
            entry[f"{key}_move_mm"] = math.dist((float(requested[0]), float(requested[1])), actual)
        if (
            from_three_points
            and max(entry.get("start_move_mm", 0.0), entry.get("end_move_mm", 0.0)) <= 1e-12
        ):
            continue
        entries.append(entry)
    if not entries:
        return None
    moves = [
        entry[key] for entry in entries for key in ("start_move_mm", "end_move_mm") if key in entry
    ]
    return {"entities": entries, "max_move_mm": max(moves), "endpoint_count": len(moves)}


#: BUG-246 (MCP-3): near-collinear three_points arc thresholds.
ARC_DEGENERATE_RADIUS_CHORD_RATIO = 1e4


ARC_DEGENERATE_SAGITTA_MM = 1e-3


def arc_degenerate_audit(entities: list[Any]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """BUG-246 (MCP-3): detect near-collinear three_points arcs and optional line fallbacks."""
    warnings: list[dict[str, Any]] = []
    fallbacks: list[dict[str, Any]] = []
    for entity in entities:
        if getattr(entity, "type", None) != "arc":
            continue
        three_pts = getattr(entity, "three_points", None)
        radius = getattr(entity, "radius", None)
        if three_pts is None or radius is None:
            continue
        start_pt, on_arc_pt, end_pt = three_pts[0], three_pts[1], three_pts[2]
        chord = math.dist(start_pt, end_pt)
        if chord <= 1e-12:
            continue
        # Perpendicular distance from on_arc_pt to the line through start_pt..end_pt
        dx = float(end_pt[0]) - float(start_pt[0])
        dy = float(end_pt[1]) - float(start_pt[1])
        sagitta = (
            abs(
                dy * (float(on_arc_pt[0]) - float(start_pt[0]))
                - dx * (float(on_arc_pt[1]) - float(start_pt[1]))
            )
            / chord
        )
        ratio = float(radius) / chord
        if ratio > ARC_DEGENERATE_RADIUS_CHORD_RATIO or sagitta < ARC_DEGENERATE_SAGITTA_MM:
            entry = {
                "entity": entity.name,
                "radius_mm": float(radius),
                "chord_mm": chord,
                "sagitta_mm": sagitta,
                "radius_over_chord": ratio,
                "suggested": "line",
                "start": [float(start_pt[0]), float(start_pt[1])],
                "end": [float(end_pt[0]), float(end_pt[1])],
            }
            if getattr(entity, "fallback_to_line", False):
                entry["action"] = "converted_to_line"
                fallbacks.append(entry)
            else:
                entry["hint"] = (
                    "Near-collinear three_points arc is sensitive to 1e-3 mm rounding and may "
                    "shift solved endpoints; set fallback_to_line=true or use type='line'."
                )
                warnings.append(entry)
    return warnings, fallbacks


def arc_direction_receipt(entities: list[Any]) -> list[dict[str, Any]]:
    """BUG-246 (MCP-8): report how each arc's sweep direction was decided."""
    records: list[dict[str, Any]] = []
    for entity in entities:
        if getattr(entity, "type", None) != "arc":
            continue
        sa = getattr(entity, "start_angle", None)
        ea = getattr(entity, "end_angle", None)
        d = getattr(entity, "dir", 1)
        if sa is None or ea is None:
            continue
        raw = (ea - sa) % 360.0 if d == 1 else (sa - ea) % 360.0
        sweep_deg = raw if raw > 0.0 else 360.0
        fields_set = getattr(entity, "model_fields_set", set())
        if getattr(entity, "three_points", None) is not None:
            source = "auto"
        elif "dir" in fields_set or getattr(entity, "sweep_deg", None) is not None:
            source = "explicit"
        else:
            source = "default"
        records.append(
            {
                "entity": entity.name,
                "dir": int(d),
                "sweep_deg": round(float(sweep_deg), 6),
                "source": source,
            }
        )
    return records


def to_plan_payload(entity: Any) -> dict[str, Any]:
    """Serialize an entity for plan re-validation without dropping input-only fields.

    ``three_points``, ``sweep_deg``, ``start``/``end`` and ``fallback_to_line``
    are excluded from ``model_dump`` so the native serializer never sees them.
    Tools that validate entities once and then submit the dumped dict to the
    plan validator (``creo_create_sketch``) would lose the original arc form,
    silently skipping BUG-246's degenerate audit and direction source. Rebuild
    the minimal input form for arcs; other entities keep the plain dump.
    """
    payload = entity.model_dump()
    if getattr(entity, "type", None) != "arc":
        return payload
    fields_set = getattr(entity, "model_fields_set", set())
    three_points = getattr(entity, "three_points", None)
    sweep_deg = getattr(entity, "sweep_deg", None)
    start = getattr(entity, "start", None)
    end = getattr(entity, "end", None)
    if three_points is not None:
        rebuilt: dict[str, Any] = {
            "type": "arc",
            "name": entity.name,
            "three_points": [list(point) for point in three_points],
        }
        if getattr(entity, "fallback_to_line", False):
            rebuilt["fallback_to_line"] = True
    elif sweep_deg is not None:
        rebuilt = {
            "type": "arc",
            "name": entity.name,
            "center": list(entity.center),
            "radius": entity.radius,
            "start_angle": entity.start_angle,
            "sweep_deg": sweep_deg,
        }
    elif start is not None and end is not None:
        rebuilt = {
            "type": "arc",
            "name": entity.name,
            "center": list(entity.center),
            "start": list(start),
            "end": list(end),
        }
        if "dir" in fields_set:
            rebuilt["dir"] = entity.dir
    else:
        rebuilt = payload
        if "dir" not in fields_set:
            rebuilt.pop("dir", None)
    if payload.get("construction"):
        rebuilt["construction"] = True
    return rebuilt


class Polyline(StrictModel):
    type: Literal["polyline", "spline"]
    name: Label
    points: Annotated[list[Point2], Field(min_length=2, max_length=200)]
    closed: bool = False
    construction: bool = False

    @model_validator(mode="after")
    def distinct_points(self):
        if any(math.dist(a, b) < 1e-8 for a, b in zip(self.points, self.points[1:])):
            raise ValueError("Consecutive polyline/spline points must be distinct")
        if self.closed and self.type == "spline" and self.points[0] == self.points[-1]:
            self.points.pop()
        if self.closed and len(self.points) < 3:
            raise ValueError("Closed profiles need at least three points")
        if (
            self.type == "polyline"
            and self.closed
            and math.dist(self.points[0], self.points[-1]) < 1e-8
        ):
            raise ValueError("With closed=true omit the duplicated final point")
        return self


def clamped_knots(control_points: int, degree: int) -> list[float]:
    """Clamped uniform knot vector for one open B-spline.

    A clamped B-spline interpolates its first and last control point, which is
    what a text-driven profile needs; the interior knots are evenly spaced.
    """
    inner = control_points - degree - 1
    return (
        [0.0] * (degree + 1)
        + [index / (inner + 1) for index in range(1, inner + 1)]
        + [1.0] * (degree + 1)
    )


class BSpline(StrictModel):
    """Exact NURBS curve entity (FEAT-066, 0.21.0 feedback §8-4).

    ``spline`` only carries interpolant points, so the kernel fits a curve and
    the TXT NURBS (degree + control points + knots + weights) cannot be
    reproduced 1:1. This entity maps directly to the Toolkit
    ``Pro2dBSplinedef`` (``PRO_2D_B_SPLINE``), which takes ``degree``,
    ``params``/``num_knots``, ``c_pnts``/``num_c_points`` and ``weights``.

    Coordinates are sketch-local millimetres, like every other entity. The
    knot vector is clamped (first/last ``degree + 1`` values equal) and is
    passed unchanged to Creo when supplied. For a closed periodic loop set
    ``periodic=True`` (or ``closed=True``) and supply N unique periodic
    ``control_points`` plus N+1 span-breakpoint ``knots`` (FEAT-240); it is
    converted exactly to a clamped B-spline before native submission.
    """

    type: Literal["b_spline"]
    name: Label
    degree: Annotated[int, Field(ge=1, le=10)] = 3
    control_points: Annotated[list[Point2], Field(min_length=2, max_length=200)] | None = None
    # FEAT-138 / FEAT-156: optional 2D interpolant points (global B-spline
    # interpolation, Piegl & Tiller Algorithm A9.1). Normalized to exact
    # control_points + clamped knots and excluded from native serialization.
    through_points: Annotated[
        list[Point2] | None, Field(default=None, min_length=2, max_length=200, exclude=True)
    ] = None
    parametrization: Annotated[
        Literal["centripetal", "chord", "uniform"], Field(default="centripetal", exclude=True)
    ] = "centripetal"
    # FEAT-169: optional 2D endpoint tangent vectors [du, dv] for through_points
    # global interpolation (Piegl & Tiller §9.2.2). Excluded from native serialization.
    start_tangent: Annotated[Point2 | None, Field(default=None, exclude=True)] = None
    end_tangent: Annotated[Point2 | None, Field(default=None, exclude=True)] = None
    knots: list[float] | None = None
    weights: list[float] | None = None
    approximation_segments: Annotated[int, Field(strict=True, ge=2, le=199)] | None = None
    periodic: Annotated[
        StrictBool,
        Field(
            default=False,
            exclude=True,
            description=(
                "Closed periodic NURBS loop: pass N unique periodic control_points and N+1 "
                "span knots (or omit knots for uniform [0,1]); converted exactly to clamped knots."
            ),
        ),
    ] = False
    closed: Annotated[StrictBool | None, Field(default=None, exclude=True)] = None
    construction: bool = False

    @model_validator(mode="before")
    @classmethod
    def _accept_parameterization_alias(cls, data: Any) -> Any:
        # FEAT-161 (P2-5): accept US spelling "parameterization" alongside "parametrization".
        if isinstance(data, dict) and "parameterization" in data:
            copied = dict(data)
            us_val = copied.pop("parameterization")
            if "parametrization" in copied and copied["parametrization"] != us_val:
                raise ValueError(
                    "Provide either parametrization or parameterization for b_spline, "
                    "or give matching values"
                )
            copied.setdefault("parametrization", us_val)
            return copied
        return data

    @field_validator("degree", mode="before")
    @classmethod
    def degree_is_a_real_integer(cls, value: Any) -> Any:
        if isinstance(value, bool) or not isinstance(value, int):
            raise ValueError("b_spline degree must be an integer between 1 and 10")
        return value

    @model_validator(mode="after")
    def valid_nurbs_data(self):
        want_periodic = bool(self.periodic or self.closed is True)
        if self.periodic and self.closed is False:
            raise ValueError("b_spline cannot combine periodic=True with closed=False")
        if want_periodic:
            from creo_mechdog.bspline_periodic import periodic_bspline_to_clamped

            if (
                self.through_points is not None
                or self.start_tangent is not None
                or self.end_tangent is not None
            ):
                raise ValueError(
                    "periodic b_spline requires explicit control_points, not through_points/tangents"
                )
            if self.approximation_segments is not None:
                raise ValueError("periodic b_spline does not combine with approximation_segments")
            if self.control_points is None or len(self.control_points) < 2:
                raise ValueError("periodic b_spline requires at least 2 unique control_points")
            cp, kn, w, _domain = periodic_bspline_to_clamped(
                self.control_points, self.degree, self.knots, self.weights
            )
            self.control_points = cp
            self.knots = kn
            self.weights = w
            self.periodic = True
            self._periodic_clamped = True
        if self.through_points is not None:
            if self.control_points is not None:
                raise ValueError(
                    "Provide either control_points or through_points for a b_spline, not both"
                )
            if self.knots is not None or self.weights is not None:
                raise ValueError(
                    "b_spline through_points derives knots automatically and cannot be combined "
                    "with explicit knots or weights"
                )
            pts = list(self.through_points)
            if any(math.dist(a, b) < 1e-8 for a, b in zip(pts, pts[1:])):
                raise ValueError("Consecutive b_spline through_points must be distinct")
            n_tangents = int(self.start_tangent is not None) + int(self.end_tangent is not None)
            n_constraints = len(pts) + n_tangents
            if n_tangents > 0 and self.degree < 2:
                raise ValueError("b_spline start_tangent/end_tangent require degree >= 2")
            if "degree" not in self.model_fields_set and self.degree >= n_constraints:
                self.degree = n_constraints - 1
            if self.degree >= n_constraints:
                auto_deg = min(3, n_constraints - 1)
                raise ValueError(
                    f"b_spline degree {self.degree} needs at least {self.degree + 1} "
                    f"through_points (got {len(pts)}"
                    + (f" + {n_tangents} end tangent(s)" if n_tangents else "")
                    + f"); omit 'degree' to auto-select degree {auto_deg}, set degree={auto_deg}, "
                    "or supply start_tangent/end_tangent"
                )
            from creo_mechdog.sketch_primitives import interpolate_bspline_through_points

            self.control_points, self.knots = interpolate_bspline_through_points(
                pts,
                self.degree,
                parametrization=self.parametrization,
                start_tangent=self.start_tangent,
                end_tangent=self.end_tangent,
            )
        elif self.control_points is None:
            raise ValueError("b_spline requires either control_points or through_points")
        elif self.start_tangent is not None or self.end_tangent is not None:
            raise ValueError(
                "b_spline start_tangent/end_tangent can only be used with through_points"
            )
        count = len(self.control_points)
        if self.degree >= count:
            raise ValueError(
                f"b_spline degree {self.degree} needs at least {self.degree + 1} control points"
            )
        if any(
            math.dist(a, b) < 1e-8 for a, b in zip(self.control_points, self.control_points[1:])
        ):
            raise ValueError("Consecutive b_spline control points must be distinct")
        if self.knots is None:
            self.knots = clamped_knots(count, self.degree)
        else:
            expected = count + self.degree + 1
            if len(self.knots) != expected:
                raise ValueError(
                    f"b_spline needs {expected} knots for {count} control points at degree "
                    f"{self.degree} (len(control_points) + degree + 1), got {len(self.knots)}"
                )
            if any(not math.isfinite(value) for value in self.knots):
                raise ValueError("b_spline knots must be finite")
            if any(a > b for a, b in zip(self.knots, self.knots[1:])):
                raise ValueError("b_spline knots must be nondecreasing")
            head = self.knots[: self.degree + 1]
            tail = self.knots[-(self.degree + 1) :]
            if len(set(head)) != 1 or len(set(tail)) != 1:
                raise ValueError(
                    "b_spline knots must be clamped: the first and last degree+1 values each repeat"
                )
        if self.approximation_segments is not None and (
            self.knots[0] >= self.knots[-1]
            or any(
                a == b
                for a, b in zip(self.knots, self.knots[self.degree :])
                if self.knots[0] < a < self.knots[-1]
            )
        ):
            raise ValueError("B-spline approximation requires a continuous, nonempty knot range")
        if self.weights is not None:
            if len(self.weights) != count:
                raise ValueError(
                    f"b_spline weights need one value per control point ({count}), got "
                    f"{len(self.weights)}"
                )
            if any(not math.isfinite(value) or value <= 0 for value in self.weights):
                raise ValueError("b_spline weights must be finite and greater than zero")
            # BUG-405: a repeated endpoint can close a clamped curve without
            # periodic conversion. Creo 10 may reject its fill on the rational
            # path. Exactly equal positive weights cancel in the NURBS quotient.
            if (
                not want_periodic
                and self.control_points[0] == self.control_points[-1]
                and min(self.weights) == max(self.weights)
            ):
                self.weights = None
        return self


class Rectangle(StrictModel):
    type: Literal["rectangle"]
    name: Label
    min: Point2
    max: Point2
    construction: bool = False

    @model_validator(mode="before")
    @classmethod
    def normalize_rectangle_input(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        if "corner1" in data or "corner2" in data:
            raise ValueError(
                "Rectangle uses 'min' and 'max' [u, v] corners (or 'center' + 'width' + "
                "'height'), not 'corner1'/'corner2'"
            )
        # FEAT-191: accept center + width + height as a convenient alternative
        # to min/max corners, normalizing deterministically to [min, max].
        has_cwh = any(k in data for k in ("center", "width", "height"))
        if has_cwh:
            if "min" in data or "max" in data:
                raise ValueError(
                    "Provide either min/max or center/width/height for a rectangle, not both"
                )
            missing = [k for k in ("center", "width", "height") if data.get(k) is None]
            if missing:
                raise ValueError(
                    f"Rectangle with center/width/height is missing required field(s): "
                    f"{', '.join(missing)}"
                )
            copied = dict(data)
            center = copied.pop("center")
            width = copied.pop("width")
            height = copied.pop("height")
            if not isinstance(center, (list, tuple)) or len(center) != 2:
                raise ValueError("Rectangle center must be a 2D [u, v] coordinate")
            cx, cy = center[0], center[1]
            if (
                isinstance(cx, bool)
                or isinstance(cy, bool)
                or not isinstance(cx, (int, float))
                or not isinstance(cy, (int, float))
                or not math.isfinite(float(cx))
                or not math.isfinite(float(cy))
            ):
                raise ValueError("Rectangle center coordinates must be finite numbers")
            for fname, fval in (("width", width), ("height", height)):
                if (
                    isinstance(fval, bool)
                    or not isinstance(fval, (int, float))
                    or not math.isfinite(float(fval))
                    or float(fval) <= 0.0
                ):
                    raise ValueError(f"Rectangle {fname} must be a positive finite number")
            hw = float(width) / 2.0
            hh = float(height) / 2.0
            copied["min"] = [float(cx) - hw, float(cy) - hh]
            copied["max"] = [float(cx) + hw, float(cy) + hh]
            return copied
        return data

    @model_validator(mode="after")
    def corners(self):
        if self.max[0] <= self.min[0] or self.max[1] <= self.min[1]:
            raise ValueError("Rectangle max must exceed min")
        return self


class Ellipse(StrictModel):
    type: Literal["ellipse"]
    name: Label
    center: Point2
    x_radius: Dimension
    y_radius: Dimension
    # FEAT-138: optional CCW rotation in degrees. 0 (or multiples of 180 deg)
    # stays a native axis-aligned PRO_2D_ELLIPSE; non-zero angles expand into
    # 4 exact rational quadratic NURBS quarter-arcs before submission.
    rotation_deg: float = 0.0
    construction: bool = False

    @field_validator("rotation_deg")
    @classmethod
    def finite_rotation(cls, value: float) -> float:
        if isinstance(value, bool) or not math.isfinite(value):
            raise ValueError("Ellipse rotation_deg must be a finite number of degrees")
        return float(value)


class Polygon(StrictModel):
    """Regular N-sided polygon primitive (FEAT-138).

    Expands deterministically into ``sides`` CCW ``line`` entities
    (``<name>_0``..``<name>_{sides-1}``) before submission.
    ``inscribed=True`` (default) treats ``radius`` as circumradius (vertex
    distance from center); ``inscribed=False`` treats ``radius`` as inradius
    / apothem (half across-flats distance, e.g. 8 mm for an M10 16 mm hex).
    """

    type: Literal["polygon"]
    name: Label
    center: Point2
    radius: Dimension
    sides: Annotated[int, Field(strict=True, ge=3, le=64)]
    inscribed: bool = True
    rotation_deg: float = 0.0
    construction: bool = False

    @field_validator("rotation_deg")
    @classmethod
    def finite_rotation(cls, value: float) -> float:
        if isinstance(value, bool) or not math.isfinite(value):
            raise ValueError("Polygon rotation_deg must be a finite number of degrees")
        return float(value)


class RoundedRectangle(StrictModel):
    """Axis-aligned rectangle with four equal circular corner fillets (FEAT-106).

    Expands deterministically into 8 CCW alternating line/arc entities
    (``<name>_0``..``<name>_7``) before submission.
    """

    type: Literal["rounded_rectangle"]
    name: Label
    min: Point2
    max: Point2
    corner_radius: Dimension
    construction: bool = False

    @model_validator(mode="after")
    def valid_bounds(self):
        w = self.max[0] - self.min[0]
        h = self.max[1] - self.min[1]
        if w <= 0 or h <= 0:
            raise ValueError("RoundedRectangle max must exceed min")
        if self.corner_radius * 2.0 >= min(w, h) - 1e-6:
            raise ValueError(
                "RoundedRectangle corner_radius must be strictly less than half the shorter side; "
                "use type='slot' for a full-radius capsule/obround"
            )
        return self


class Slot(StrictModel):
    """Capsule / obround slot defined by two semicircle centers and radius (FEAT-106).

    Expands deterministically into 4 CCW alternating line/arc entities
    (``<name>_0``..``<name>_3``) before submission.
    """

    type: Literal["slot"]
    name: Label
    start: Point2
    end: Point2
    radius: Dimension
    construction: bool = False

    @model_validator(mode="after")
    def distinct_centers(self):
        if math.hypot(self.end[0] - self.start[0], self.end[1] - self.start[1]) <= 1e-6:
            raise ValueError("Slot start and end centers must be distinct")
        return self


class Offset(StrictModel):
    """2D parallel offset of a chain of preceding sketch line/arc/polyline entities (FEAT-146).

    Expands deterministically into exact ``line`` and ``arc`` entities before
    submission, collapsing concave arcs with ``radius <= distance`` into sharp
    intersections and optionally capping open ends to form a closed wall contour.
    """

    type: Literal["offset"]
    name: Label
    distance: Dimension
    side: Literal["left", "right", "toward_point", "away_from_point"] = "right"
    side_point: Point2 | None = None
    source_entities: Annotated[list[str] | None, Field(default=None, min_length=1)] = None
    cap_ends: bool = True
    keep_original: bool = True
    construction: bool = False

    @model_validator(mode="after")
    def valid_offset_options(self):
        if self.side in ("toward_point", "away_from_point") and self.side_point is None:
            raise ValueError(
                f"Offset side={self.side!r} requires side_point=[u, v] in sketch coordinates"
            )
        if self.side in ("left", "right") and self.side_point is not None:
            raise ValueError(
                "Offset side_point is only valid when side is 'toward_point' or 'away_from_point'"
            )
        if self.cap_ends and not self.keep_original:
            raise ValueError(
                "Offset cap_ends=true requires keep_original=true to form a closed wall contour"
            )
        if self.source_entities is not None and len(set(self.source_entities)) != len(
            self.source_entities
        ):
            raise ValueError("Offset source_entities must not contain duplicate entity names")
        return self


class ArcSlot(StrictModel):
    """FEAT-184: curved (arc) slot defined by centerline arc + half-width slot_radius."""

    type: Literal["arc_slot"]
    name: Label
    center: Point2
    arc_radius: Dimension
    start_angle: float
    end_angle: float
    dir: Annotated[int, BeforeValidator(_strict_arc_dir)] = 1
    slot_radius: Dimension
    construction: bool = False

    @model_validator(mode="after")
    def valid_arc_slot(self):
        if float(self.slot_radius) >= float(self.arc_radius) - 1e-4:
            raise ValueError(
                f"arc_slot slot_radius ({self.slot_radius}) must be smaller than "
                f"arc_radius ({self.arc_radius}) so the inner arc has positive radius"
            )
        if not (math.isfinite(self.start_angle) and math.isfinite(self.end_angle)):
            raise ValueError("arc_slot start_angle and end_angle must be finite numbers")
        if self.dir == 1:
            sweep = (float(self.end_angle) - float(self.start_angle)) % 360.0
        else:
            sweep = (float(self.start_angle) - float(self.end_angle)) % 360.0
        if sweep <= 1e-3 or sweep >= 360.0 - 1e-3:
            raise ValueError(
                f"arc_slot sweep angle ({sweep:.6g} deg) must be strictly between 0 and 360 deg"
            )
        return self


Entity = Annotated[
    Union[
        Line,
        SketchPoint,
        Circle,
        Arc,
        Polyline,
        BSpline,
        Rectangle,
        Ellipse,
        RoundedRectangle,
        Slot,
        ArcSlot,
        Polygon,
        Offset,
    ],
    Field(discriminator="type"),
]


_ENTITY_ADAPTER = TypeAdapter(Entity)


def normalized_entities(entities: Any) -> list[dict[str, Any]] | None:
    """Sketch entities in the form the native payload will carry, or None.

    ``submit`` runs several adapters (contour union, region extrudes, mirror
    expansion) before ``validate_operations``. Those adapters analyse geometry
    from the caller's raw dicts, but the robust arc input forms -- BUG-241's
    ``three_points`` and the endpoint form with only ``start``/``end`` -- carry
    no derived centre/radius/angles until the model validates them. This helper
    validates a *copy* through the public ``Entity`` union so an adapter sees
    exactly the geometry the native payload will use, without replacing the
    caller's request. A payload the schema refuses returns None; the adapter
    must then leave the plan to ``validate_operations`` for the normal error.
    """
    if not isinstance(entities, list) or not all(isinstance(entry, dict) for entry in entities):
        return None
    try:
        return [
            _ENTITY_ADAPTER.validate_python(entity).model_dump(exclude_none=True)
            for entity in entities
        ]
    except ValidationError:
        return None


class EntityRef(StrictModel):
    entity: str
    point: Literal[
        "whole",
        "start",
        "end",
        "center",
        "mid",
        "left_tangent",
        "right_tangent",
        "top_tangent",
        "bottom_tangent",
    ] = "whole"


class SketchDimension(StrictModel):
    name: Label
    type: Literal[
        "length",
        "radius",
        "diameter",
        "distance",
        "horizontal",
        "vertical",
        "line_distance",
        "angle",
        "arc_angle",
        "ellipse_x_radius",
        "ellipse_y_radius",
    ]
    refs: Annotated[list[EntityRef], Field(min_length=1, max_length=3)]
    value: Dimension
    position: Point2 = [0, 0]


class SketchConstraint(StrictModel):
    type: Literal[
        "coincident",
        "horizontal",
        "vertical",
        "point_on",
        "tangent",
        "perpendicular",
        "equal_radius",
        "parallel",
        "equal_length",
        "collinear",
        "midpoint",
        "symmetric",
        "concentric",
        "fix",
    ]
    refs: Annotated[list[EntityRef], Field(min_length=1, max_length=3)]
