"""Analytic multi-contour diagnostics for solid sketch profiles (DEV-047 T06).

The module analyses the coordinates supplied to a sketch operation only. It
does not model the Creo section solver: every category is derived from the
input curves and the native solver stays authoritative for anything else.
Only conditions that follow from the supplied geometry reject admission, and
unsupported curve types disable rejection instead of guessing.

Two published tolerances come from the native sketch path: coordinate
dimensioning solves with a 1e-9 mm epsilon, other modes use 1e-4 mm. A contour
that closes only through the looser tolerance is therefore reported as
``near_tolerance`` and rejected for explicit coordinate dimensioning.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from functools import lru_cache

from creo_mechdog.validation_errors import PreflightError

CLOSURE_TOLERANCE_MM = 1e-4
EXACT_TOLERANCE_MM = 1e-9
# BUG-159: the kernel merges an arc endpoint pair at or below this residual even
# though the sketch epsilon stays 1e-9; Creo 12.4 welded an 8.215e-7 mm gap
# (endpoint_welding.OBSERVED_KERNEL_WELD_MM). The coordinate admission gate and
# the endpoint-welding policy share this one constant.
KERNEL_COINCIDENT_TOLERANCE_MM = 1e-6
# DEV-081/F02: a join gap this small relative to the requested closure scale
# is an input floating-point residual, not a kernel-visible open profile.
RESIDUAL_RATIO = 1e-3
ZERO_AREA_MM2 = 1e-9
_INTERSECTION_EPS = 1e-9
_TANGENT_EPS = 1e-8
_TWO_PI = 2.0 * math.pi
_MAX_ITEMS = 20

Point = tuple[float, float]


@dataclass(frozen=True)
class Curve:
    """One analytic piece of the supplied profile."""

    name: str
    kind: str  # "line", "arc", "circle", "unsupported"
    start: Point | None = None
    end: Point | None = None
    center: Point | None = None
    radius: float = 0.0
    start_angle: float = 0.0
    sweep: float = 0.0


@dataclass
class _Contour:
    curves: list[int]
    closed: bool
    area: float = 0.0
    max_gap: float = 0.0
    polygon: list[Point] = field(default_factory=list)
    depth: int = 0
    interior_known: bool = True


def _point(value) -> Point:
    return (float(value[0]), float(value[1]))


def _on_circle(center: Point, radius: float, angle: float) -> Point:
    return (center[0] + radius * math.cos(angle), center[1] + radius * math.sin(angle))


def _arc_direction(entity: dict) -> int:
    # FEAT-034/T02: the analyzer consumes the same strict dir contract as the
    # schema. Payloads without the field keep the legacy counterclockwise +1.
    value = entity.get("dir", 1)
    if type(value) is not int or value not in (-1, 1):
        raise ValueError(
            "Arc dir must be the strict integer +1 (counterclockwise) or -1 (clockwise)"
        )
    return value


def _distance(a: Point, b: Point) -> float:
    return math.hypot(a[0] - b[0], a[1] - b[1])


def _cross(a: Point, b: Point, c: Point) -> float:
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def _sample_catmull_rom(
    points: list[Point], closed: bool = False, steps_per_seg: int = 8
) -> list[Point]:
    """Sample an interpolating spline using true centripetal Catmull-Rom (alpha=0.5).

    BUG-278: Barry-Goldman pyramidal evaluation with centripetal knots
    ``t_{i+1} = t_i + |P_{i+1} - P_i|^{0.5}`` is mathematically guaranteed not
    to form cusps or self-intersecting loops within a segment even when
    consecutive chord lengths differ by an order of magnitude.
    """
    n = len(points)
    if n < 2:
        return list(points)
    if n == 2:
        return list(points)

    def _lerp(a: Point, b: Point, ta: float, tb: float, t: float) -> Point:
        denom = tb - ta
        if abs(denom) <= 1e-12:
            return a
        w1 = (tb - t) / denom
        w2 = (t - ta) / denom
        return (w1 * a[0] + w2 * b[0], w1 * a[1] + w2 * b[1])

    sampled: list[Point] = []
    seg_count = n if closed else n - 1
    for i in range(seg_count):
        if closed:
            p0 = points[(i - 1) % n]
            p1 = points[i % n]
            p2 = points[(i + 1) % n]
            p3 = points[(i + 2) % n]
        else:
            p1 = points[i]
            p2 = points[i + 1]
            p0 = points[i - 1] if i > 0 else (2.0 * p1[0] - p2[0], 2.0 * p1[1] - p2[1])
            p3 = points[i + 2] if i + 2 < n else (2.0 * p2[0] - p1[0], 2.0 * p2[1] - p1[1])
        if i == 0:
            sampled.append(p1)
        d01 = max(math.sqrt(max(_distance(p0, p1), 1e-12)), 1e-6)
        d12 = max(math.sqrt(max(_distance(p1, p2), 1e-12)), 1e-6)
        d23 = max(math.sqrt(max(_distance(p2, p3), 1e-12)), 1e-6)
        t0 = 0.0
        t1 = t0 + d01
        t2 = t1 + d12
        t3 = t2 + d23
        for s in range(1, steps_per_seg + 1):
            t = t1 + (t2 - t1) * (s / steps_per_seg)
            a1 = _lerp(p0, p1, t0, t1, t)
            a2 = _lerp(p1, p2, t1, t2, t)
            a3 = _lerp(p2, p3, t2, t3, t)
            b1 = _lerp(a1, a2, t0, t2, t)
            b2 = _lerp(a2, a3, t1, t3, t)
            c = _lerp(b1, b2, t1, t2, t)
            sampled.append(c)
    return sampled


class ProfileBudgetExceeded(ValueError):
    """Refuse pathological input before it can monopolize the server."""


@lru_cache(maxsize=8)
def _sample_bspline(ctrl, knots, degree):
    """Share only immutable sample points across welding and contour checks."""
    from creo_mechdog.sketch_primitives import evaluate_bspline

    start, end = knots[degree], knots[len(ctrl)]
    # BUG-343: preserve the area resolution independently of the spatial index.
    count = max(256, len(ctrl) * 64)
    return tuple(
        tuple(evaluate_bspline(ctrl, knots, degree, start + (end - start) * (k / count)))
        for k in range(count + 1)
    )


class _PointGrid:
    """Index candidates only. Callers still apply their exact distance predicate."""

    def __init__(self, tolerance):
        self.width = max(tolerance, EXACT_TOLERANCE_MM)
        self.buckets = {}
        self.remaining = 1_000_000

    def cell(self, point):
        return math.floor(point[0] / self.width), math.floor(point[1] / self.width)

    def insert(self, point, index):
        self.buckets.setdefault(self.cell(point), []).append(index)

    def nearby(self, point):
        x, y = self.cell(point)
        matches = []
        for i in range(x - 1, x + 2):
            for j in range(y - 1, y + 2):
                matches.extend(self.buckets.get((i, j), ()))
        self.remaining -= len(matches)
        if self.remaining < 0:
            raise ProfileBudgetExceeded(
                "Profile endpoint candidate budget exceeded; split dense contours"
            )
        return sorted(matches)


def _expand(entities: list[dict]) -> tuple[list[Curve], list[str]]:
    curves: list[Curve] = []
    unsupported: list[str] = []
    for entity in entities:
        kind = entity["type"]
        if entity.get("construction") or kind == "centerline":
            continue
        name = str(entity["name"])
        if kind == "circle":
            curves.append(
                Curve(
                    name,
                    "circle",
                    center=_point(entity["center"]),
                    radius=float(entity["radius"]),
                    sweep=_TWO_PI,
                )
            )
        elif kind == "arc":
            center = _point(entity["center"])
            radius = float(entity["radius"])
            start_deg = float(entity["start_angle"])
            end_deg = float(entity["end_angle"])
            direction = _arc_direction(entity)
            if not math.isfinite(start_deg) or not math.isfinite(end_deg):
                raise ValueError("Arc angles must be finite degrees")
            start = math.radians(start_deg)
            # Signed sweep: positive runs counterclockwise from the logical
            # start, negative clockwise (FEAT-034/T02). A zero sweep or a
            # complete circle belongs to the circle entity.
            magnitude = (
                (end_deg - start_deg) % 360 if direction > 0 else (start_deg - end_deg) % 360
            )
            if magnitude <= 1e-9:
                raise ValueError(
                    "Arc sweep must be strictly between 0 and 360 degrees; "
                    "use circle for a complete circle"
                )
            sweep = direction * math.radians(magnitude)
            curves.append(
                Curve(
                    name,
                    "arc",
                    start=_on_circle(center, radius, start),
                    end=_on_circle(center, radius, start + sweep),
                    center=center,
                    radius=radius,
                    start_angle=start,
                    sweep=sweep,
                )
            )
        elif kind == "line":
            curves.append(
                Curve(name, "line", start=_point(entity["start"]), end=_point(entity["end"]))
            )
        elif kind == "rectangle":
            low, high = _point(entity["min"]), _point(entity["max"])
            corners = [low, (high[0], low[1]), high, (low[0], high[1])]
            for index in range(4):
                curves.append(
                    Curve(
                        f"{name}_{index}",
                        "line",
                        start=corners[index],
                        end=corners[(index + 1) % 4],
                    )
                )
        elif kind == "polyline":
            points = [_point(value) for value in entity["points"]]
            segments = len(points) - 1 + (1 if entity.get("closed") else 0)
            for index in range(segments):
                curves.append(
                    Curve(
                        f"{name}_{index}",
                        "line",
                        start=points[index],
                        end=points[(index + 1) % len(points)],
                    )
                )
        elif kind == "spline":
            # BUG-177: sample interpolating spline points smoothly so closed
            # profiles containing splines still yield numerical material_area_mm2.
            points = [_point(value) for value in entity["points"]]
            closed = bool(entity.get("closed"))
            sampled = _sample_catmull_rom(points, closed=closed)
            for index in range(len(sampled) - 1):
                curves.append(
                    Curve(
                        f"{name}_{index}",
                        "line",
                        start=sampled[index],
                        end=sampled[index + 1],
                    )
                )
        elif kind == "ellipse":
            # BUG-277: support ellipse closed-form area (pi * rx * ry) and
            # sampled polygon for contour nesting instead of marking it unsupported.
            center = _point(entity["center"])
            rx = float(entity["x_radius"])
            ry = float(entity["y_radius"])
            rot_rad = math.radians(float(entity.get("rotation_deg") or 0.0))
            curves.append(
                Curve(
                    name,
                    "ellipse",
                    center=center,
                    radius=rx,
                    start_angle=rot_rad,
                    sweep=ry,
                )
            )
        elif (
            kind == "b_spline"
            and entity.get("control_points")
            and (not entity.get("weights") or all(w == 1 for w in entity["weights"]))
        ):
            # FEAT-169: sample non-rational B-spline curves so closed profiles using
            # b_spline / b_spline.through_points report complete analytic area and
            # section_area_agreement (rational weighted NURBS stay unsupported).
            ctrl = [[float(p[0]), float(p[1])] for p in entity["control_points"]]
            deg = int(entity.get("degree", 3))
            knots = entity.get("knots")
            if knots is None and len(ctrl) > deg >= 1:
                spans = len(ctrl) - deg
                knots = [0.0] * (deg + 1) + [i / spans for i in range(1, spans)] + [1.0] * (deg + 1)
            if knots is not None and len(ctrl) > deg >= 1 and len(knots) == len(ctrl) + deg + 1:
                if len(curves) + max(256, len(ctrl) * 64) > 100_000:
                    raise ProfileBudgetExceeded("Profile sample budget exceeded; split the sketch")
                sampled = _sample_bspline(tuple(map(tuple, ctrl)), tuple(knots), deg)
                for index in range(len(sampled) - 1):
                    if math.dist(sampled[index], sampled[index + 1]) <= 1e-12:
                        continue
                    curves.append(
                        Curve(
                            f"{name}_{index}",
                            "line",
                            start=sampled[index],
                            end=sampled[index + 1],
                        )
                    )
            else:
                unsupported.append(name)
        else:
            # Rational/incomplete b_spline or unknown entity topology is checked by
            # the native solver; a static verdict here would be a guess.
            unsupported.append(name)
    return curves, unsupported


class _Nodes:
    """Cluster curve endpoints that meet within the closure tolerance."""

    def __init__(self, tolerance: float) -> None:
        self.tolerance = tolerance
        self.grid = _PointGrid(tolerance)
        self.points: list[Point] = []
        self.cluster: list[int] = []
        self.representative: list[Point] = []
        self.members: list[list[int]] = []

    def add(self, point: Point) -> int:
        index = len(self.points)
        self.points.append(point)
        for candidate in self.grid.nearby(point):
            existing = self.representative[candidate]
            if _distance(point, existing) <= self.tolerance:
                self.cluster.append(candidate)
                self.members[candidate].append(index)
                return candidate
        self.cluster.append(len(self.representative))
        self.grid.insert(point, len(self.representative))
        self.representative.append(point)
        self.members.append([index])
        return len(self.representative) - 1

    def gap(self, node: int) -> float:
        members = self.members[node]
        if len(members) < 2:
            return 0.0
        return max(
            _distance(self.points[a], self.points[b])
            for position, a in enumerate(members)
            for b in members[position + 1 :]
        )


def _components(
    edges: list[tuple[int, int, int]], adjacency: dict[int, list[tuple[int, int]]]
) -> list[list[int]]:
    ends = {edge: (first, second) for edge, first, second in edges}
    remaining = set(ends)
    result = []
    while remaining:
        seed = next(iter(remaining))
        stack = [seed]
        component = []
        while stack:
            edge = stack.pop()
            if edge not in remaining:
                continue
            remaining.remove(edge)
            component.append(edge)
            for vertex in ends[edge]:
                for neighbour, _ in adjacency[vertex]:
                    if neighbour in remaining:
                        stack.append(neighbour)
        result.append(component)
    return result


def _ordered(adjacency: dict[int, list], start: int) -> list[tuple[int, int]]:
    """Walk a closed component: (curve index, entry node) in traversal order."""
    order: list[tuple[int, int]] = []
    used: set[int] = set()
    node = start
    while True:
        options = [(edge, other) for edge, other in adjacency[node] if edge not in used]
        if not options:
            return []
        edge, other = options[0]
        used.add(edge)
        order.append((edge, node))
        node = other
        if node == start:
            return order


def _area(curve: Curve, forward: bool) -> float:
    if curve.kind == "line":
        a, b = (curve.start, curve.end) if forward else (curve.end, curve.start)
        return 0.5 * (a[0] * b[1] - b[0] * a[1])
    center, radius = curve.center, curve.radius
    start, end = curve.start_angle, curve.start_angle + curve.sweep
    value = 0.5 * (
        radius * center[0] * (math.sin(end) - math.sin(start))
        - radius * center[1] * (math.cos(end) - math.cos(start))
        + radius * radius * curve.sweep
    )
    return value if forward else -value


def _sample(curve: Curve, forward: bool) -> list[Point]:
    if curve.kind == "line":
        return [curve.start, curve.end] if forward else [curve.end, curve.start]
    if curve.kind == "ellipse":
        cx, cy = curve.center
        rx, ry = curve.radius, curve.sweep
        cos_r, sin_r = math.cos(curve.start_angle), math.sin(curve.start_angle)
        steps = 48
        pts: list[Point] = []
        for idx in range(steps + 1):
            t = _TWO_PI * idx / steps
            lx = rx * math.cos(t)
            ly = ry * math.sin(t)
            pts.append((cx + lx * cos_r - ly * sin_r, cy + lx * sin_r + ly * cos_r))
        return pts if forward else list(reversed(pts))
    steps = max(8, math.ceil(abs(curve.sweep) / (math.pi / 18)))
    angles = [curve.start_angle + curve.sweep * index / steps for index in range(steps + 1)]
    if not forward:
        angles.reverse()
    return [_on_circle(curve.center, curve.radius, angle) for angle in angles]


def _dedupe(points: list[Point]) -> list[Point]:
    result: list[Point] = []
    for point in points:
        if not result or _distance(result[-1], point) > EXACT_TOLERANCE_MM:
            result.append(point)
    if len(result) > 1 and _distance(result[0], result[-1]) <= EXACT_TOLERANCE_MM:
        result.pop()
    return result


def _polygon_area(points: list[Point]) -> float:
    return 0.5 * sum(
        points[index][0] * points[(index + 1) % len(points)][1]
        - points[(index + 1) % len(points)][0] * points[index][1]
        for index in range(len(points))
    )


def _inside(point: Point, polygon: list[Point]) -> bool:
    """Even-odd ray casting against the sampled contour boundary."""
    x, y = point
    inside = False
    for index, first in enumerate(polygon):
        second = polygon[(index + 1) % len(polygon)]
        if (first[1] > y) == (second[1] > y):
            continue
        crossing = first[0] + (y - first[1]) * (second[0] - first[0]) / (second[1] - first[1])
        if x < crossing:
            inside = not inside
    return inside


def _interior(polygon: list[Point]) -> tuple[Point, bool]:
    if len(polygon) >= 3 and abs(_polygon_area(polygon)) > ZERO_AREA_MM2:
        centroid = (
            sum(point[0] for point in polygon) / len(polygon),
            sum(point[1] for point in polygon) / len(polygon),
        )
        if _inside(centroid, polygon):
            return centroid, True
    for index, first in enumerate(polygon):
        second = polygon[(index + 1) % len(polygon)]
        midpoint = ((first[0] + second[0]) / 2, (first[1] + second[1]) / 2)
        for scale in (1e-6, 1e-5, 1e-4):
            toward = (
                midpoint[0] + (polygon[0][0] - midpoint[0]) * scale,
                midpoint[1] + (polygon[0][1] - midpoint[1]) * scale,
            )
            if _inside(toward, polygon):
                return toward, True
    return polygon[0], False


def _segment_segment(a1: Point, a2: Point, b1: Point, b2: Point) -> list[tuple[str, Point]]:
    rx, ry = a2[0] - a1[0], a2[1] - a1[1]
    sx, sy = b2[0] - b1[0], b2[1] - b1[1]
    denominator = rx * sy - ry * sx
    scale = math.hypot(rx, ry) * math.hypot(sx, sy)
    if abs(denominator) <= _INTERSECTION_EPS * max(scale, 1.0):
        if abs(_cross(a1, a2, b1)) > _TANGENT_EPS or abs(_cross(a1, a2, b2)) > _TANGENT_EPS:
            return []
        length = rx * rx + ry * ry
        projections = [(b[0] - a1[0]) * rx + (b[1] - a1[1]) * ry for b in (b1, b2)]
        low, high = min(projections), max(projections)
        if high < -_TANGENT_EPS or low > length + _TANGENT_EPS:
            return []
        start = max(low, 0.0) / length
        return [("overlap", (a1[0] + rx * start, a1[1] + ry * start))]
    t = ((b1[0] - a1[0]) * sy - (b1[1] - a1[1]) * sx) / denominator
    u = ((b1[0] - a1[0]) * ry - (b1[1] - a1[1]) * rx) / denominator
    if not -_INTERSECTION_EPS <= t <= 1 + _INTERSECTION_EPS:
        return []
    if not -_INTERSECTION_EPS <= u <= 1 + _INTERSECTION_EPS:
        return []
    point = (a1[0] + t * rx, a1[1] + t * ry)
    interior = (
        _INTERSECTION_EPS < t < 1 - _INTERSECTION_EPS
        and _INTERSECTION_EPS < u < 1 - _INTERSECTION_EPS
    )
    return [("cross" if interior else "touch", point)]


def _segment_circle(a1: Point, a2: Point, center: Point, radius: float) -> list[tuple[str, Point]]:
    dx, dy = a2[0] - a1[0], a2[1] - a1[1]
    fx, fy = a1[0] - center[0], a1[1] - center[1]
    a = dx * dx + dy * dy
    if a <= EXACT_TOLERANCE_MM:
        return []
    b = 2 * (fx * dx + fy * dy)
    c = fx * fx + fy * fy - radius * radius
    discriminant = b * b - 4 * a * c
    if discriminant < -_TANGENT_EPS:
        return []
    if discriminant <= _TANGENT_EPS:
        t = -b / (2 * a)
        if -_INTERSECTION_EPS <= t <= 1 + _INTERSECTION_EPS:
            return [("touch", (a1[0] + t * dx, a1[1] + t * dy))]
        return []
    root = math.sqrt(max(discriminant, 0.0))
    result = []
    for t in ((-b - root) / (2 * a), (-b + root) / (2 * a)):
        if -_INTERSECTION_EPS <= t <= 1 + _INTERSECTION_EPS:
            result.append(("cross", (a1[0] + t * dx, a1[1] + t * dy)))
    return result


def _circle_circle(c1: Point, r1: float, c2: Point, r2: float) -> list[tuple[str, Point]]:
    distance = _distance(c1, c2)
    if distance <= _TANGENT_EPS and abs(r1 - r2) <= _TANGENT_EPS:
        return [("overlap", c1)]
    if distance > r1 + r2 + _TANGENT_EPS:
        return []
    if distance < abs(r1 - r2) - _TANGENT_EPS:
        return []
    if abs(distance - (r1 + r2)) <= _TANGENT_EPS or abs(distance - abs(r1 - r2)) <= _TANGENT_EPS:
        if distance <= _TANGENT_EPS:
            return [("touch", c1)]
        point = (c1[0] + (c2[0] - c1[0]) * r1 / distance, c1[1] + (c2[1] - c1[1]) * r1 / distance)
        return [("touch", point)]
    projection = (r1 * r1 - r2 * r2 + distance * distance) / (2 * distance)
    height = math.sqrt(max(r1 * r1 - projection * projection, 0.0))
    base = (
        c1[0] + (c2[0] - c1[0]) * projection / distance,
        c1[1] + (c2[1] - c1[1]) * projection / distance,
    )
    offset = (-(c2[1] - c1[1]) * height / distance, (c2[0] - c1[0]) * height / distance)
    return [
        ("cross", (base[0] + offset[0], base[1] + offset[1])),
        ("cross", (base[0] - offset[0], base[1] - offset[1])),
    ]


def _in_arc(curve: Curve, point: Point) -> bool:
    angle = math.atan2(point[1] - curve.center[1], point[0] - curve.center[0])
    offset = (angle - curve.start_angle) % _TWO_PI
    if curve.sweep >= 0:
        return offset <= curve.sweep + 1e-9 or offset >= _TWO_PI - 1e-9
    # Clockwise arc: the covered band ends at the logical start angle.
    return offset >= _TWO_PI + curve.sweep - 1e-9 or offset <= 1e-9


def _arc_angular_intervals(curve: Curve) -> list[tuple[float, float]]:
    """Return normalized [lo, hi] angular intervals in [0, 2*pi] covered by an arc."""
    start = curve.start_angle % _TWO_PI
    if curve.sweep >= 0:
        end = start + curve.sweep
        if end <= _TWO_PI + 1e-12:
            return [(start, min(end, _TWO_PI))]
        return [(start, _TWO_PI), (0.0, end - _TWO_PI)]
    # Clockwise arc: sweeps downward from start to start + sweep
    lo = start + curve.sweep
    if lo >= -1e-12:
        return [(max(lo, 0.0), start)]
    return [(0.0, start), (lo + _TWO_PI, _TWO_PI)]


def _cocircular_arc_overlap(first: Curve, second: Curve) -> list[tuple[str, Point]]:
    """BUG-285 (B-4): check angular interval overlap for two cocircular arcs.

    Never pass the circle center into _in_arc(), which evaluates atan2(0, 0)=0
    and falsely flags disjoint concentric arcs (e.g. 0-60 deg and 90-150 deg)
    as intersecting at the center.
    """
    eps = 1e-9
    for a0, a1 in _arc_angular_intervals(first):
        for b0, b1 in _arc_angular_intervals(second):
            lo = max(a0, b0)
            hi = min(a1, b1)
            if hi - lo > eps:
                mid = 0.5 * (lo + hi)
                pt = (
                    first.center[0] + first.radius * math.cos(mid),
                    first.center[1] + first.radius * math.sin(mid),
                )
                return [("overlap", pt)]
            if abs(hi - lo) <= eps:
                pt = (
                    first.center[0] + first.radius * math.cos(lo),
                    first.center[1] + first.radius * math.sin(lo),
                )
                return [("touch", pt)]
    return []


def _intersections(first: Curve, second: Curve) -> list[tuple[str, Point]]:
    if first.kind == "circle" and second.kind == "circle":
        return _circle_circle(first.center, first.radius, second.center, second.radius)
    if first.kind == "line" and second.kind == "line":
        return _segment_segment(first.start, first.end, second.start, second.end)
    if first.kind == "line" and second.kind in ("circle", "arc"):
        points = _segment_circle(first.start, first.end, second.center, second.radius)
        return (
            points
            if second.kind == "circle"
            else [item for item in points if _in_arc(second, item[1])]
        )
    if first.kind in ("circle", "arc") and second.kind == "line":
        return _intersections(second, first)
    if first.kind in ("circle", "arc") and second.kind in ("circle", "arc"):
        points = _circle_circle(first.center, first.radius, second.center, second.radius)
        if len(points) == 1 and points[0][0] == "overlap":
            if first.kind == "arc" and second.kind == "arc":
                return _cocircular_arc_overlap(first, second)
            if first.kind == "arc":
                mid_angle = first.start_angle + 0.5 * first.sweep
                pt = (
                    first.center[0] + first.radius * math.cos(mid_angle),
                    first.center[1] + first.radius * math.sin(mid_angle),
                )
                return [("overlap", pt)]
            if second.kind == "arc":
                mid_angle = second.start_angle + 0.5 * second.sweep
                pt = (
                    second.center[0] + second.radius * math.cos(mid_angle),
                    second.center[1] + second.radius * math.sin(mid_angle),
                )
                return [("overlap", pt)]
            return points
        if first.kind == "arc":
            points = [item for item in points if _in_arc(first, item[1])]
        if second.kind == "arc":
            points = [item for item in points if _in_arc(second, item[1])]
        return points
    return []


def _item(kind: str, names: list[str], **extra) -> dict:
    return {"category": kind, "entities": names, **extra}


def _arc_echo(curve: Curve) -> dict:
    # FEAT-034/T02: logical start/end, tangents, direction and sweep of one arc
    # in the sketch-local frame. This block describes the supplied input only
    # (source="input"); measured kernel geometry never enters this report and
    # input values are never presented as a native result.
    direction = 1 if curve.sweep >= 0 else -1

    def tangent(angle: float) -> list[float]:
        if direction > 0:
            return [-math.sin(angle), math.cos(angle)]
        return [math.sin(angle), -math.cos(angle)]

    return {
        "name": curve.name,
        "source": "input",
        "query_code": None,
        "frame": "sketch_local",
        "start_uv": [curve.start[0], curve.start[1]],
        "end_uv": [curve.end[0], curve.end[1]],
        # BUG-049/N03: center and radius enable the two-stage comparison
        # against the measured arc report; both describe the input only.
        "center_uv": [curve.center[0], curve.center[1]],
        "radius_mm": curve.radius,
        "start_tangent_uv": tangent(curve.start_angle),
        "end_tangent_uv": tangent(curve.start_angle + curve.sweep),
        "dir": direction,
        "sweep_deg": math.degrees(abs(curve.sweep)),
    }


def _entity_value(entity, key: str, default=None):
    # Requested entities reach this module either as raw dicts or as validated
    # models; both expose the same field names.
    if isinstance(entity, dict):
        return entity.get(key, default)
    return getattr(entity, key, default)


def arc_input_audit(entities, tolerance: float = CLOSURE_TOLERANCE_MM) -> dict | None:
    """BUG-242/#4: requested arc endpoints versus the declared circle.

    A closed profile can share every vertex exactly while each arc's centre is
    a fraction of a micrometre off the circle through its own endpoints. The
    declared radius then cannot pass through both points, and the build
    projects each endpoint onto its own circle, opening a seam nobody drew.
    This audit names that condition before the solver runs:

    * per arc, the distances from the centre to the requested start and end
      (``start_radius_mm`` / ``end_radius_mm``) and their difference;
    * per requested join between two arcs, the gap the caller wrote and the gap
      the projected endpoints actually leave;
    * the direction of every arc, so a re-seat can be verified to keep it.

    Returns ``None`` unless at least one requested arc misses its declared
    circle by more than the kernel coincidence tolerance, so ordinary rounded
    endpoints do not grow the report.
    """
    arcs: list[dict] = []
    for entity in entities:
        if _entity_value(entity, "type") != "arc":
            continue
        if _entity_value(entity, "construction"):
            continue
        name = _entity_value(entity, "name")
        center = _entity_value(entity, "center")
        start = _entity_value(entity, "start")
        end = _entity_value(entity, "end")
        direction = _entity_value(entity, "dir", 1)
        if name is None or center is None or start is None or end is None:
            continue
        if type(direction) is not int or direction not in (-1, 1):
            continue
        center = (float(center[0]), float(center[1]))
        start = (float(start[0]), float(start[1]))
        end = (float(end[0]), float(end[1]))
        radius = _entity_value(entity, "radius")
        radius = float(radius) if radius is not None else _distance(center, start)
        start_radius = _distance(center, start)
        end_radius = _distance(center, end)
        start_angle = _entity_value(entity, "start_angle")
        end_angle = _entity_value(entity, "end_angle")
        if start_angle is None:
            start_angle = math.degrees(math.atan2(start[1] - center[1], start[0] - center[0]))
        if end_angle is None:
            end_angle = math.degrees(math.atan2(end[1] - center[1], end[0] - center[0]))
        projected_start = _on_circle(center, radius, math.radians(float(start_angle)))
        projected_end = _on_circle(center, radius, math.radians(float(end_angle)))
        arcs.append(
            {
                "entity": str(name),
                "center_uv": [center[0], center[1]],
                "declared_radius_mm": radius,
                "start_radius_mm": start_radius,
                "end_radius_mm": end_radius,
                "radius_mismatch_mm": abs(start_radius - end_radius),
                "requested_start_uv": [start[0], start[1]],
                "requested_end_uv": [end[0], end[1]],
                "projected_start_uv": [projected_start[0], projected_start[1]],
                "projected_end_uv": [projected_end[0], projected_end[1]],
                "start_projected_mm": _distance(start, projected_start),
                "end_projected_mm": _distance(end, projected_end),
                "dir": direction,
            }
        )
    mismatched = [arc for arc in arcs if arc["radius_mismatch_mm"] > KERNEL_COINCIDENT_TOLERANCE_MM]
    if not mismatched:
        return None
    joins: list[dict] = []
    for first in range(len(arcs)):
        for second in range(first + 1, len(arcs)):
            best: tuple[float, str, str] | None = None
            for end_a in ("start", "end"):
                for end_b in ("start", "end"):
                    gap = _distance(
                        arcs[first][f"requested_{end_a}_uv"],
                        arcs[second][f"requested_{end_b}_uv"],
                    )
                    if best is None or gap < best[0]:
                        best = (gap, end_a, end_b)
            if best is None or best[0] > tolerance:
                continue
            gap, end_a, end_b = best
            projected_a = arcs[first][f"projected_{end_a}_uv"]
            projected_b = arcs[second][f"projected_{end_b}_uv"]
            joins.append(
                {
                    "entities": [arcs[first]["entity"], arcs[second]["entity"]],
                    "ends": [end_a, end_b],
                    "requested_gap_mm": gap,
                    "projected_gap_mm": _distance(projected_a, projected_b),
                    "projected_points": [projected_a, projected_b],
                }
            )
    return {
        "method": "analytic-input",
        "closure_tolerance_mm": tolerance,
        "arc_count": len(arcs),
        "max_radius_mismatch_mm": max(arc["radius_mismatch_mm"] for arc in mismatched),
        "arcs": mismatched[:_MAX_ITEMS],
        "joins": joins[:_MAX_ITEMS],
        "truncated": len(mismatched) > _MAX_ITEMS or len(joins) > _MAX_ITEMS,
    }


def _arc_seat_advice(audit: dict) -> str:
    """BUG-242/#4: executable advice for a per-arc radius mismatch.

    Only the arcs whose requested endpoints do not lie on one declared circle
    are named. The advice prefers the exact three-point form when an on-arc
    point is available and otherwise offers the explicit endpoint-fixed
    re-seat with the measured change and a concrete bound. Welding is stated
    as inapplicable because the two arcs of such a seam are not on one circle.
    """
    from creo_mechdog import arc_reseat

    arcs = [arc for arc in audit.get("arcs") or [] if isinstance(arc, dict)]
    joins = [join for join in audit.get("joins") or [] if isinstance(join, dict)]
    if not arcs:
        return ""
    records = [
        {
            "type": "arc",
            "name": arc["entity"],
            "center": arc["center_uv"],
            "radius": arc["declared_radius_mm"],
            "start": arc["requested_start_uv"],
            "end": arc["requested_end_uv"],
            "start_angle": None,
            "end_angle": None,
            "dir": arc["dir"],
        }
        for arc in arcs
    ]
    reseat = arc_reseat.plan(records)
    lines = []
    for arc in arcs[:3]:
        cx, cy = float(arc["center_uv"][0]), float(arc["center_uv"][1])
        sx, sy = float(arc["requested_start_uv"][0]), float(arc["requested_start_uv"][1])
        ex, ey = float(arc["requested_end_uv"][0]), float(arc["requested_end_uv"][1])
        a_start = math.atan2(sy - cy, sx - cx)
        a_end = math.atan2(ey - cy, ex - cx)
        arc_dir = int(arc.get("dir", 1))
        if arc_dir > 0:
            sweep_rad = (a_end - a_start) % (2.0 * math.pi)
            mid_rad = a_start + 0.5 * sweep_rad
        else:
            sweep_rad = (a_start - a_end) % (2.0 * math.pi)
            mid_rad = a_start - 0.5 * sweep_rad
        avg_r = 0.5 * (float(arc["start_radius_mm"]) + float(arc["end_radius_mm"]))
        mid_x = cx + avg_r * math.cos(mid_rad)
        mid_y = cy + avg_r * math.sin(mid_rad)
        lines.append(
            f"[arc_reseat] {arc['entity']}: requested endpoints "
            f"({sx:.6f}, {sy:.6f}) and "
            f"({ex:.6f}, {ey:.6f}) lie at "
            f"{arc['start_radius_mm']:.6f} and {arc['end_radius_mm']:.6f} mm from centre "
            f"({cx:.6f}, {cy:.6f}), a radius difference of "
            f"{arc['radius_mismatch_mm']:.6f} mm; the declared radius "
            f"{arc['declared_radius_mm']:.6f} mm cannot pass through both, so projection moves "
            f"the endpoints by {arc['start_projected_mm']:.6f} and "
            f"{arc['end_projected_mm']:.6f} mm; suggested three_points="
            f"[[{sx:.6f}, {sy:.6f}], [{mid_x:.6f}, {mid_y:.6f}], [{ex:.6f}, {ey:.6f}]]"
        )
    for join in joins[:3]:
        lines.append(
            f"[arc_reseat] seam {join['entities'][0]}.{join['ends'][0]} -> "
            f"{join['entities'][1]}.{join['ends'][1]}: requested "
            f"{join['requested_gap_mm']:.6f} mm, built {join['projected_gap_mm']:.6f} mm after "
            "each arc was projected onto its declared circle"
        )
    if reseat["applicable_count"]:
        bound = reseat["max_change_mm"]
        lines.append(
            "Weld/snap cannot close these joins: the arcs of the seam are not on one circle, so "
            "the pair is refused (arc_inconsistent) instead of moved. Fix the input instead: "
            "submit three_points=[start, on_arc, end] when a reliable on-arc point is known (it "
            "also decides minor/major), or pass arc_reseat='fit_endpoints' with "
            f"max_arc_reseat_mm >= {bound:.6g} to keep both endpoints and move the centres onto "
            f"their chord bisectors (largest centre shift {reseat['max_center_shift_mm']:.6f} mm, "
            f"largest radius change {reseat['max_radius_change_mm']:.6f} mm)"
        )
        for entry in reseat["arcs"][:3]:
            lines.append(
                f"[arc_reseat] {entry['entity']}: centre "
                f"({entry['center_before_uv'][0]:.6f}, {entry['center_before_uv'][1]:.6f}) -> "
                f"({entry['center_after_uv'][0]:.6f}, {entry['center_after_uv'][1]:.6f}) "
                f"({entry['center_shift_mm']:.6f} mm towards "
                f"{entry['center_shift_direction_deg']:.1f} deg), radius "
                f"{entry['radius_before_mm']:.6f} -> {entry['radius_after_mm']:.6f} mm "
                f"(change {entry['radius_change_mm']:.6f} mm), dir {entry['dir']}"
            )
    else:
        reasons = sorted({entry["reason"] for entry in reseat["refused"]})
        lines.append(
            "Weld/snap cannot close these joins: the arcs are not on one circle. The "
            f"endpoint-fixed re-seat is not applicable either ({', '.join(reasons)}); correct "
            "the source coordinates or supply three_points=[start, on_arc, end]"
        )
    return " " + ". ".join(lines) + "."


def _line_box(curve):
    x, y = curve.start
    u, v = curve.end
    length = math.hypot(u - x, v - y)
    # Include the parallel cross-product and segment parameter tolerances.
    pad = max(_INTERSECTION_EPS * length, 2 * _TANGENT_EPS / max(length, 1e-15))
    return (min(x, u) - pad, min(y, v) - pad, max(x, u) + pad, max(y, v) + pad)


class _IntersectionIndex:
    """Balanced bounding boxes for sampled lines. Keep analytic pairs unfiltered."""

    def __init__(self, curves):
        self.size = len(curves)
        boxes = {i: _line_box(c) for i, c in enumerate(curves) if c.kind == "line"}
        self.other = [i for i in range(self.size) if i not in boxes]
        self.remaining = 1_000_000

        def build(items):
            if not items:
                return None
            bounds = tuple(
                (min if axis < 2 else max)(boxes[i][axis] for i in items) for axis in range(4)
            )
            if len(items) <= 8:
                return bounds, items, None, None
            axis = int(bounds[3] - bounds[1] > bounds[2] - bounds[0])
            items.sort(key=lambda i: boxes[i][axis] + boxes[i][axis + 2])
            mid = len(items) // 2
            return bounds, None, build(items[:mid]), build(items[mid:])

        self.root = build(list(boxes))

    def candidates(self, curve, start=0):
        if curve.kind != "line":
            result = range(start, self.size)
        else:
            x, y, u, v = _line_box(curve)
            matches = [i for i in self.other if i >= start]
            stack = [self.root] if self.root else []
            while stack:
                (a, b, c, d), items, left, right = stack.pop()
                if a > u or b > v or c < x or d < y:
                    continue
                if items is None:
                    stack.extend((left, right))
                else:
                    matches.extend(i for i in items if i >= start)
            result = sorted(matches)
        self.remaining -= len(result)
        if self.remaining < 0:
            raise ProfileBudgetExceeded(
                "Profile intersection candidate budget exceeded; split dense contours"
            )
        return result


def analyze_profile(entities: list[dict], tolerance: float = CLOSURE_TOLERANCE_MM) -> dict:
    """Return the analytic contour report for one sketch entity list."""
    curves, unsupported = _expand(entities)
    nodes = _Nodes(tolerance)
    edges: list[tuple[int, int, int]] = []
    for index, curve in enumerate(curves):
        if curve.kind in ("line", "arc"):
            edges.append((index, nodes.add(curve.start), nodes.add(curve.end)))
    edge_nodes = {edge: (first, second) for edge, first, second in edges}
    adjacency: dict[int, list[tuple[int, int]]] = {}
    degrees: dict[int, int] = {}
    for edge, first, second in edges:
        adjacency.setdefault(first, []).append((edge, second))
        adjacency.setdefault(second, []).append((edge, first))
        degrees[first] = degrees.get(first, 0) + 1
        degrees[second] = degrees.get(second, 0) + 1

    categories: dict[str, list[dict]] = {
        "open": [],
        "branched": [],
        "self_intersecting": [],
        "intersecting": [],
        "tangent": [],
        "zero_area": [],
        "near_tolerance": [],
        "unsupported": [_item("unsupported", [name]) for name in unsupported],
    }
    contours: list[_Contour] = []
    for component in _components(edges, adjacency):
        vertices = set()
        for edge in component:
            vertices.update(edge_nodes[edge])
        closed = all(degrees[vertex] == 2 for vertex in vertices)
        contour = _Contour(curves=list(component), closed=closed)
        contour.max_gap = max(nodes.gap(vertex) for vertex in vertices)
        if closed:
            order = _ordered(adjacency, edge_nodes[component[0]][0])
            area = 0.0
            points: list[Point] = []
            for edge, entry in order:
                curve = curves[edge]
                forward = edge_nodes[edge][0] == entry
                area += _area(curve, forward)
                points.extend(_sample(curve, forward))
            contour.area = area
            contour.polygon = _dedupe(points)
            if abs(area) <= ZERO_AREA_MM2:
                categories["zero_area"].append(
                    _item("zero_area", [curves[edge].name for edge in component], area_mm2=area)
                )
        else:
            names = [curves[edge].name for edge in component]
            open_ends = [vertex for vertex in vertices if degrees[vertex] == 1]
            branches = [vertex for vertex in vertices if degrees[vertex] > 2]
            if open_ends:
                open_pts = [nodes.representative[vertex] for vertex in open_ends]
                extra_open: dict[str, object] = {"points": open_pts}
                if len(open_pts) >= 2:
                    min_gap = min(
                        _distance(open_pts[a], open_pts[b])
                        for a in range(len(open_pts))
                        for b in range(a + 1, len(open_pts))
                    )
                    extra_open["min_open_gap_mm"] = min_gap
                    extra_open["hint"] = (
                        f"Closest open endpoints are {min_gap:.6g} mm apart; pass "
                        f"snap_endpoints=true (e.g. max_endpoint_move_mm={max(min_gap, 0.001):.6g}) "
                        "to snap near-coincident line/arc ends."
                    )
                categories["open"].append(_item("open", names, **extra_open))
            if branches:
                branch_set = set(branches)
                self_loop_names: list[str] = []
                dup_edge_names: list[str] = []
                seen_pairs: dict[tuple[int, int], str] = {}
                for edge in component:
                    u_node, v_node = edge_nodes[edge]
                    ename = curves[edge].name
                    if u_node == v_node and u_node in branch_set:
                        self_loop_names.append(ename)
                    elif u_node in branch_set or v_node in branch_set:
                        pair = (min(u_node, v_node), max(u_node, v_node))
                        if pair in seen_pairs:
                            dup_edge_names.extend([seen_pairs[pair], ename])
                        else:
                            seen_pairs[pair] = ename
                extra_branch: dict[str, object] = {
                    "points": [nodes.representative[vertex] for vertex in branches],
                    "degrees": sorted(degrees[vertex] for vertex in branches),
                }
                if self_loop_names:
                    extra_branch["cause"] = "duplicate_vertex"
                    extra_branch["duplicate_vertex_entities"] = sorted(set(self_loop_names))
                    extra_branch["hint"] = (
                        "Repeated/coincident vertex created a zero-length segment "
                        f"({', '.join(sorted(set(self_loop_names)))}); remove the duplicate vertex."
                    )
                elif dup_edge_names:
                    extra_branch["cause"] = "duplicate_edge"
                    extra_branch["duplicate_edge_entities"] = sorted(set(dup_edge_names))
                    extra_branch["hint"] = (
                        "Multiple entities share the exact same endpoints "
                        f"({', '.join(sorted(set(dup_edge_names)))}); remove the duplicate segment."
                    )
                else:
                    extra_branch["cause"] = "t_junction"
                categories["branched"].append(_item("branched", names, **extra_branch))
        contours.append(contour)

    circle_curves = [index for index, curve in enumerate(curves) if curve.kind == "circle"]
    for index in circle_curves:
        contour = _Contour(curves=[index], closed=True, area=math.pi * curves[index].radius ** 2)
        contour.polygon = _dedupe(_sample(curves[index], True))
        contours.append(contour)

    ellipse_curves = [index for index, curve in enumerate(curves) if curve.kind == "ellipse"]
    for index in ellipse_curves:
        rx = abs(curves[index].radius)
        ry = abs(curves[index].sweep)
        contour = _Contour(curves=[index], closed=True, area=math.pi * rx * ry)
        contour.polygon = _dedupe(_sample(curves[index], True))
        contours.append(contour)

    for node, _members in enumerate(nodes.members):
        gap = nodes.gap(node)
        if EXACT_TOLERANCE_MM < gap <= tolerance:
            names = sorted({curves[edge].name for edge, _ in adjacency.get(node, [])})
            categories["near_tolerance"].append(
                _item(
                    "near_tolerance",
                    names,
                    gap_mm=gap,
                    point=nodes.representative[node],
                    tolerance_mm=tolerance,
                )
            )

    indexes = {
        i: _IntersectionIndex([curves[k] for k in contour.curves])
        for i, contour in enumerate(contours)
        if contour.closed
    }
    for index, contour in enumerate(contours):
        if not contour.closed:
            continue
        curve_list = [curves[item] for item in contour.curves]
        for first in range(len(curve_list)):
            for second in indexes[index].candidates(curve_list[first], first + 1):
                if len(curve_list) > 1 and (
                    second == first + 1 or (first == 0 and second == len(curve_list) - 1)
                ):
                    continue
                for kind, point in _intersections(curve_list[first], curve_list[second]):
                    if kind == "touch":
                        categories["tangent"].append(
                            _item(
                                "tangent",
                                [curve_list[first].name, curve_list[second].name],
                                point=point,
                                scope="self",
                            )
                        )
                    else:
                        categories["self_intersecting"].append(
                            _item(
                                "self_intersecting",
                                [curve_list[first].name, curve_list[second].name],
                                point=point,
                                contact=kind,
                            )
                        )
    for first in range(len(contours)):
        if not contours[first].closed:
            continue
        for second in range(first + 1, len(contours)):
            if not contours[second].closed:
                continue
            for a in contours[first].curves:
                for pos in indexes[second].candidates(curves[a]):
                    b = contours[second].curves[pos]
                    for kind, point in _intersections(curves[a], curves[b]):
                        name = "tangent" if kind == "touch" else "intersecting"
                        categories[name].append(
                            _item(
                                name,
                                [curves[a].name, curves[b].name],
                                point=point,
                                contact=kind,
                                contours=[first, second],
                            )
                        )

    closed = [contour for contour in contours if contour.closed]
    for index, contour in enumerate(closed):
        if len(contour.polygon) < 3:
            continue
        point, known = _interior(contour.polygon)
        contour.interior_known = known
        if not known:
            continue
        for other_index, other in enumerate(closed):
            if index == other_index or len(other.polygon) < 3:
                continue
            # A smaller closed region whose interior point lies in the other
            # region is nested inside it; equal-area coincident boundaries are
            # reported by the intersection check instead of nesting twice.
            if abs(contour.area) >= abs(other.area) - ZERO_AREA_MM2:
                continue
            if _inside(point, other.polygon):
                contour.depth += 1

    # BUG-160: an unsupported entity is not a zero-area entity. Returning 0 made
    # a partial analysis look like a measured empty profile, so the area is null
    # and the reason travels with it.
    area_status = "complete" if not unsupported else "unavailable_unsupported_entities"
    # BUG-159: the category lists are truncated for the response, but the
    # admission decision needs every join. These two scalars summarize the full
    # near-tolerance list: its largest gap, and whether every join is a two-arc
    # join (the kernel coincidence rule only covers those).
    near_items = categories["near_tolerance"]
    kinds = {curve.name: curve.kind for curve in curves}
    near_arc_only = bool(near_items) and all(
        len(item.get("entities") or []) == 2
        and all(kinds.get(name) == "arc" for name in item["entities"])
        for item in near_items
    )
    return {
        "method": "analytic-input",
        "analysis": "partial" if unsupported else "complete",
        "closure_tolerance_mm": tolerance,
        "exact_tolerance_mm": EXACT_TOLERANCE_MM,
        "near_tolerance_max_gap_mm": (
            max(item["gap_mm"] for item in near_items) if near_items else None
        ),
        "near_tolerance_arc_only": near_arc_only if near_items else None,
        "arc_geometry": [_arc_echo(curve) for curve in curves if curve.kind == "arc"],
        "entity_count": len(curves),
        "contour_count": len(contours),
        "closed_contour_count": len(closed),
        "open_contour_count": len(contours) - len(closed),
        "area_status": area_status,
        "area_unavailable_reason": (
            None
            if not unsupported
            else "unsupported entities are not modelled; the area would exclude them and is not reported"
        ),
        "unsupported_entities": sorted(unsupported),
        "material_area_mm2": (
            None
            if unsupported
            else sum(
                abs(contour.area) * (1 if contour.depth % 2 == 0 else -1) for contour in closed
            )
        ),
        "material_area_basis": (
            None
            if unsupported or not closed
            else (
                "ring_between_loops"
                if any(contour.depth > 0 for contour in closed)
                else "closed_region"
            )
        ),
        "categories": {
            name: {
                "count": len(items),
                "items": items[:_MAX_ITEMS],
                "truncated": len(items) > _MAX_ITEMS,
            }
            for name, items in categories.items()
        },
        "contours": [
            {
                "index": index,
                "closed": contour.closed,
                "entity_count": len(contour.curves),
                "entities": [curves[item].name for item in contour.curves],
                "area_mm2": contour.area if contour.closed else None,
                "orientation": "ccw" if contour.area > 0 else ("cw" if contour.area < 0 else None),
                "nesting_depth": contour.depth,
                "max_join_gap_mm": contour.max_gap,
                "interior_point_known": contour.interior_known,
            }
            for index, contour in enumerate(contours)
        ],
    }


_CATEGORY_TEXT = {
    "open": "an open contour (endpoints are not closed within {closure:g} mm)",
    "branched": "a branched contour (more than two curves meet at one point)",
    "self_intersecting": "a self-intersecting contour",
    "intersecting": "contours whose boundaries cross",
    "tangent": "contours that touch without crossing",
    "zero_area": "a zero-area contour",
    "near_tolerance": "endpoints joined only by the closure tolerance",
    "no_closed_contour": "no closed contour",
}

# FEAT-176: stable self-healing codes for the structured preflight payload.
_CATEGORY_TO_CODE = {
    "open": "SKETCH_OPEN_CONTOUR",
    "branched": "SKETCH_BRANCHED",
    "self_intersecting": "SKETCH_SELF_INTERSECTION",
    "intersecting": "SKETCH_CONTOUR_INTERSECTION",
    "tangent": "SKETCH_TANGENT_CONTOUR",
    "zero_area": "SKETCH_ZERO_AREA",
    "near_tolerance": "SKETCH_NEAR_TOLERANCE",
    "no_closed_contour": "SKETCH_NO_CLOSED_CONTOUR",
}


def _check_tolerance(tolerance) -> float:
    if (
        isinstance(tolerance, bool)
        or not isinstance(tolerance, (int, float))
        or not math.isfinite(tolerance)
        or tolerance <= 0
    ):
        raise ValueError("closure_tolerance_mm must be a finite positive number of millimeters")
    return float(tolerance)


def _profile_problems(report: dict, dimensioning: str, tolerance: float) -> list[str]:
    """The fatal category names for this report (shared decision logic)."""
    fatal = ["open", "branched", "self_intersecting", "intersecting", "tangent", "zero_area"]
    near = report["categories"]["near_tolerance"]
    residual_only = bool(near["count"]) and (
        (
            not near["truncated"]
            and all(item["gap_mm"] <= tolerance * RESIDUAL_RATIO for item in near["items"])
        )
        or (
            # BUG-159: every join is a two-arc joint within the kernel
            # coincidence tolerance (the same rule endpoint_welding uses),
            # so a large arc chain whose category list is truncated still
            # resolves to closed contours. Non-arc joins keep the old gate.
            report.get("near_tolerance_arc_only") is True
            and report.get("near_tolerance_max_gap_mm") is not None
            and report["near_tolerance_max_gap_mm"] <= KERNEL_COINCIDENT_TOLERANCE_MM
        )
    )
    if dimensioning == "coordinates" and not (
        residual_only and report["closed_contour_count"] >= 1 and report["open_contour_count"] == 0
    ):
        # Coordinate dimensioning solves with a 1e-9 mm epsilon. Only a profile
        # that resolves to closed contours with no open ones, whose every join
        # gap is a residual next to the requested closure scale, is admitted
        # (DEV-081/F02); larger gaps keep the original kernel-openness guard.
        fatal.append("near_tolerance")
    problems = [name for name in fatal if report["categories"][name]["count"]]
    if not report["closed_contour_count"] and "no_closed_contour" not in problems:
        problems.insert(0, "no_closed_contour")
    return problems


def _profile_suggested_fix(name: str, item: dict) -> dict:
    entities = [str(n) for n in (item.get("entities") or [])]
    if name == "open":
        gap = item.get("min_open_gap_mm")
        move = max(float(gap), 0.001) if isinstance(gap, (int, float)) else 0.01
        return {
            "action": "snap_endpoints",
            "set": {"snap_endpoints": True, "max_endpoint_move_mm": move},
        }
    if name == "near_tolerance":
        fix: dict = {"action": "set_field", "field": "closure_tolerance_mm"}
        gap = item.get("gap_mm")
        if isinstance(gap, (int, float)):
            fix["suggested_value"] = max(float(gap) * 2.0, CLOSURE_TOLERANCE_MM)
        return fix
    if name == "branched" and item.get("cause") == "duplicate_vertex":
        return {"action": "merge_duplicate_vertex", "entities": entities}
    if name == "branched" and item.get("cause") == "duplicate_edge":
        return {"action": "merge_collinear_segment", "entities": entities}
    if name in ("self_intersecting", "intersecting", "tangent"):
        return {"action": "split_entities_or_flip_arc_dir", "entities": entities}
    if name == "zero_area":
        return {"action": "remove_or_resize_entity", "entities": entities}
    return {"action": "add_closing_entities"}


def _profile_issue_dicts(report: dict, problems: list[str]) -> list[dict]:
    """Map fatal categories to structured issues (label/reason/suggested_fix)."""
    issues: list[dict] = []
    for name in problems:
        entry = report["categories"].get(name, {"items": []})
        items = entry.get("items") or [{}]
        for raw in items:
            item = raw if isinstance(raw, dict) else {}
            code = _CATEGORY_TO_CODE[name]
            cause = item.get("cause")
            if name == "branched" and cause == "duplicate_vertex":
                code = "SKETCH_DUPLICATE_VERTEX"
            elif name == "branched" and cause == "duplicate_edge":
                code = "SKETCH_DUPLICATE_EDGE"
            point = item.get("point")
            if point is None and item.get("points"):
                point = item["points"][0]
            reason = _CATEGORY_TEXT[name].format(closure=report["closure_tolerance_mm"])
            if name == "near_tolerance" and "gap_mm" in item:
                reason += (
                    f" (gap {item['gap_mm']:.3g} mm, exact join scale {EXACT_TOLERANCE_MM:.0e} mm)"
                )
            if name == "branched" and cause in ("duplicate_vertex", "duplicate_edge"):
                reason += f" [cause={cause}: {item.get('hint', '')}]"
            issue: dict = {
                "code": code,
                "severity": "error",
                "category": name,
                "entities": [str(n) for n in (item.get("entities") or [])],
                "reason": reason,
                "suggested_fix": _profile_suggested_fix(name, item),
            }
            if point is not None:
                issue["point"] = [float(point[0]), float(point[1])]
            if cause:
                issue["cause"] = cause
            if "gap_mm" in item:
                issue["gap_mm"] = item["gap_mm"]
            issues.append(issue)
    return issues


def solid_profile_issues(
    entities: list[dict],
    dimensioning: str = "auto",
    operation: str = "extrude",
    tolerance: float = CLOSURE_TOLERANCE_MM,
    arc_audit: dict | None = None,
) -> list[dict]:
    """Structured profile problems for one entity list (FEAT-176).

    Returns ``[]`` when the supplied geometry does not prove the profile
    invalid, mirroring :func:`validate_solid_profile` exactly; only the return
    shape differs (issue dicts instead of a raised text message). The
    ``operation``/``arc_audit`` parameters keep the call signature symmetric
    with ``validate_solid_profile``; the verdict never depends on them.
    """
    tolerance = _check_tolerance(tolerance)
    report = analyze_profile(entities, tolerance)
    if report["analysis"] != "complete":
        return []
    problems = _profile_problems(report, dimensioning, tolerance)
    if not problems:
        return []
    return _profile_issue_dicts(report, problems)


def validate_solid_profile(
    entities: list[dict],
    dimensioning: str = "auto",
    operation: str = "extrude",
    tolerance: float = CLOSURE_TOLERANCE_MM,
    arc_audit: dict | None = None,
) -> dict:
    """Reject a solid profile only when the supplied geometry proves it invalid.

    Unsupported entities (ellipse/spline) skip the verdict: their topology is
    checked by the native solver, not guessed here. ``tolerance`` is the
    caller's analytic closure scale; the native epsilon and solve precision are
    never changed by it. ``arc_audit`` is the requested-endpoint audit of a
    profile that the schema has already normalized; without it the audit is
    derived from ``entities`` themselves when they still carry start/end.
    """
    tolerance = _check_tolerance(tolerance)
    report = analyze_profile(entities, tolerance)
    if report["analysis"] != "complete":
        return report
    audit = arc_audit if isinstance(arc_audit, dict) else arc_input_audit(entities, tolerance)
    problems = _profile_problems(report, dimensioning, tolerance)
    if not problems:
        return report
    details = []
    problem_names: set[str] = set()
    for name in problems:
        entry = report["categories"].get(name, {"items": []})
        first = entry["items"][0] if entry["items"] else {}
        names = "/".join(first.get("entities", []))
        # Every reported contour counts for deciding whether the arc audit
        # explains the whole rejection; only the first item is quoted.
        for item in entry["items"]:
            problem_names.update(item.get("entities") or [])
        point = first.get("point")
        if point is None and first.get("points"):
            point = first["points"][0]
        where = f" near ({point[0]:.9g}, {point[1]:.9g}) mm" if point else ""
        detail = _CATEGORY_TEXT[name].format(closure=report["closure_tolerance_mm"])
        if name == "near_tolerance" and "gap_mm" in first:
            detail += (
                f" (gap {first['gap_mm']:.3g} mm, exact join scale {EXACT_TOLERANCE_MM:.0e} mm)"
            )
        if name == "branched" and first.get("cause") in ("duplicate_vertex", "duplicate_edge"):
            detail += f" [cause={first['cause']}: {first.get('hint', '')}]"
        details.append(f"[{name}] {detail} ({names}){where}" if names else f"[{name}] {detail}")
    # BUG-246 (MCP-7 / MCP-8): when an open contour is present, report the actual
    # unmatched endpoints and check whether an arc omitted dir and swept >180 deg.
    open_endpoint_advice = ""
    if "open" in problems:
        raw_entities = [e for e in entities if isinstance(e, dict) and not e.get("construction")]
        end_list: list[tuple[str, str, tuple[float, float]]] = []
        large_default_arcs: list[tuple[str, float]] = []
        for ent in raw_entities:
            etype = ent.get("type")
            ename = str(ent.get("name") or etype or "entity")
            if etype == "line" and "start" in ent and "end" in ent:
                s, e = ent["start"], ent["end"]
                end_list.append((ename, "start", (float(s[0]), float(s[1]))))
                end_list.append((ename, "end", (float(e[0]), float(e[1]))))
            elif etype == "arc" and all(
                k in ent for k in ("center", "radius", "start_angle", "end_angle")
            ):
                cx, cy = float(ent["center"][0]), float(ent["center"][1])
                r = float(ent["radius"])
                sa = float(ent["start_angle"])
                ea = float(ent["end_angle"])
                d = int(ent.get("dir", 1))
                p_start = (cx + r * math.cos(math.radians(sa)), cy + r * math.sin(math.radians(sa)))
                p_end = (cx + r * math.cos(math.radians(ea)), cy + r * math.sin(math.radians(ea)))
                end_list.append((ename, "start", p_start))
                end_list.append((ename, "end", p_end))
                sweep = (ea - sa) % 360.0 if d == 1 else (sa - ea) % 360.0
                if d == 1 and sweep > 180.0 + 1e-6:
                    large_default_arcs.append((ename, sweep))
        unmatched_notes: list[str] = []
        for idx_a, (name_a, end_a, pt_a) in enumerate(end_list):
            nearest_dist = math.inf
            nearest_label = ""
            nearest_pt = None
            for idx_b, (name_b, end_b, pt_b) in enumerate(end_list):
                if idx_a == idx_b:
                    continue
                dist = math.dist(pt_a, pt_b)
                if dist < nearest_dist:
                    nearest_dist = dist
                    nearest_label = f"{name_b}.{end_b}"
                    nearest_pt = pt_b
            if nearest_dist > tolerance and nearest_pt is not None:
                unmatched_notes.append(
                    f"{name_a}.{end_a} built=[{pt_a[0]:.6g}, {pt_a[1]:.6g}] vs "
                    f"{nearest_label}=[{nearest_pt[0]:.6g}, {nearest_pt[1]:.6g}] "
                    f"(delta_mm={nearest_dist:.6g})"
                )
        if unmatched_notes:
            open_endpoint_advice += " Open endpoints: " + "; ".join(unmatched_notes[:4]) + "."
        if large_default_arcs:
            arc_hints = ", ".join(
                f"{n} (sweep={sw:.1f} deg, dir=+1)" for n, sw in large_default_arcs[:3]
            )
            open_endpoint_advice += (
                f" Arc direction hint: {arc_hints} swept >180 deg with dir=+1 (CCW); "
                "if a clockwise arc was intended, set dir=-1 explicitly."
            )
    # BUG-283 (P1-1): when self-intersection occurs (often caused by a flipped
    # three_points/endpoint arc sweeping >180 deg), explicitly name every arc
    # whose sweep exceeds 180 deg so callers do not chase phantom endpoint gaps.
    major_arc_advice = ""
    if "self_intersecting" in problems:
        self_int_names = {
            str(n)
            for item in (report["categories"].get("self_intersecting", {}).get("items") or [])
            for n in (item.get("entities") or [])
        }
        major_arcs: list[tuple[bool, str, float, int]] = []
        for ent in entities:
            if not isinstance(ent, dict) or ent.get("construction") or ent.get("type") != "arc":
                continue
            if not all(k in ent for k in ("start_angle", "end_angle")):
                continue
            ename = str(ent.get("name") or "arc")
            sa = float(ent["start_angle"])
            ea = float(ent["end_angle"])
            d = int(ent.get("dir", 1))
            sweep = (ea - sa) % 360.0 if d == 1 else (sa - ea) % 360.0
            if sweep > 180.0 + 1e-6:
                major_arcs.append((ename not in self_int_names, ename, sweep, d))
        if major_arcs:
            major_arcs.sort()
            arc_summary = ", ".join(
                f"{n} (sweep={sw:.1f} deg, dir={d:+d})" for _, n, sw, d in major_arcs[:5]
            )
            major_arc_advice = (
                f" Major-arc hint (>180 deg sweep): {arc_summary}; "
                "a reversed endpoint or misplaced three_points midpoint can flip a minor arc "
                "into a >180 deg major arc and cause self-intersection. Prefer "
                "center+radius+start+end with arc_policy='minor', flip dir, or check "
                "three_points order."
            )
    seat_advice = ""
    seat_covers_problem = False
    if audit is not None and {"open", "near_tolerance", "no_closed_contour"}.intersection(problems):
        seat_advice = _arc_seat_advice(audit)
        audit_names = {
            str(name) for join in audit.get("joins") or [] for name in join.get("entities") or []
        }
        seat_covers_problem = bool(problem_names) and problem_names <= audit_names
    weld_advice = (
        " " + _weld_verdict(entities, tolerance=tolerance, report=report)
        if {"open", "near_tolerance"}.intersection(problems) and not seat_covers_problem
        else ""
    )
    if {"intersecting", "tangent"}.intersection(problems) and not {
        "open",
        "near_tolerance",
        "branched",
        "self_intersecting",
    }.intersection(problems):
        remediation = (
            " Disjoint or nested closed loops are supported in one sketch, but Creo's solid "
            "extrude kernel rejects crossing or tangent loops. Trim crossing curves into a single "
            "non-self-intersecting outer boundary, or split overlapping loops into separate "
            "extrude operations that union onto the solid body."
        )
    else:
        remediation = (
            " Supply disjoint or nested closed loops. For adjacent contours sharing edges, "
            "combine them into a single outer polyline and omit internal shared edges. "
            "The native solver remains authoritative "
            "for anything this check cannot confirm. Remediation: pass snap_endpoints=true on the "
            "sketch op (with max_endpoint_move_mm if the gap exceeds 1e-3 mm), set "
            "closure_tolerance_mm, or merge the arcs into one polyline; snap_endpoints / "
            "endpoint_policy=weld only helps when the joins named below are actually weldable, "
            "and welding is applied at submission time, not during plan validation."
        )
    if seat_covers_problem:
        # The measured joins are explained by the per-arc radius mismatch; a
        # wider geometry_tolerance_mm would only admit the wrong shape, so the
        # closure-tolerance advice must not be offered here.
        remediation = (
            " The rejected joins are input seat errors, not a closure-tolerance setting: apply "
            "the arc fix above before resubmitting."
        )
    raise PreflightError(
        f"Solid {operation} profile rejected: detected "
        f"{report['closed_contour_count']} closed contour(s), "
        f"{report['open_contour_count']} open contour(s) and "
        f"{report['entity_count']} curve entities; "
        + "; ".join(details)
        + "."
        + open_endpoint_advice
        + major_arc_advice
        + seat_advice
        + remediation
        + weld_advice,
        errors=_profile_issue_dicts(report, problems),
    )


def _weld_verdict(
    entities: list, tolerance: float | None = None, report: dict | None = None
) -> str:
    """Quote what welding can actually do, so the advice is not self-contradictory.

    ``endpoint_welding`` imports this module, so the qualification is imported
    lazily here; the function only formats text and never changes the decision.

    BUG-207: a seam below ``KERNEL_COINCIDENT_TOLERANCE_MM`` (measured live
    2026-11-29: 2.78e-7 mm, line/arc) is "already one point" for welding, so the
    eligibility verdict is ``not_needed`` and the generic sentence claimed the
    contour was structurally open or wider than the 1e-4 mm diagnostic scale -
    while the same profile closed with ``snap_endpoints=true``. Name the real
    situation instead.
    """

    try:
        from creo_mechdog import endpoint_welding
    except ImportError:  # pragma: no cover - defensive, the module is a sibling
        return ""
    eligibility = endpoint_welding.weld_eligibility(entities, cluster_tolerance_mm=tolerance)
    near = ((report or {}).get("categories") or {}).get("near_tolerance") or {}
    items = near.get("items") or []
    if eligibility.get("verdict") == "not_needed" and items:
        gaps = ", ".join(f"{item['gap_mm']:.3e}" for item in items[:3] if "gap_mm" in item)
        return (
            "For this profile: the near-tolerance seam(s) ("
            f"{gaps} mm) sit below the {KERNEL_COINCIDENT_TOLERANCE_MM:.0e} mm endpoint "
            "coincidence tolerance, so endpoint_policy='weld' has nothing to move; in "
            "coordinates dimensioning (1e-9 mm epsilon) such a seam still stays open. Close "
            "it with snap_endpoints=true (bounded by max_endpoint_move_mm) or exact "
            "endpoint coordinates."
        )
    return "For this profile: " + endpoint_welding.eligibility_summary(eligibility)
