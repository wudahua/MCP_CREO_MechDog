"""FEAT-271 Task 2.2: Private offline VSS (`trajpar`) contract & validator.

This module is strictly private and offline-only. Native Variable Section Sweep
(VSS) is NOT exposed in public MCP tools, ``schema.OPERATIONS``, or capability
maps until live Creo 10 hardware probes verify the undocumented SDK branches.
"""

from __future__ import annotations

import ast
import math
import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Annotated, Literal

from pydantic import ConfigDict, Field, field_validator, model_validator
from pydantic_core import PydanticCustomError

from creo_mechdog.schema_base import Label, Point3, StrictModel

#: Canonical 5 parameter stations required by FEAT-271 Task 2.2.
VSS_STATIONS: tuple[float, ...] = (0.0, 0.25, 0.5, 0.75, 1.0)

#: Undocumented / Toolkit-unsupported SDK branches that MUST be proved live on
#: Creo 10 before native VSS can be opened in any public schema or tool.
VSS_PROBE_BRANCHES: tuple[str, ...] = (
    "variable_section_enum",
    "multiple_selected_chains",
    "origin_and_guide_order",
    "frame_direction_reference",
    "section_relation_binding",
    "trajpar_station_mapping",
)

#: Structured Fail-Closed error codes for VSS offline validation.
VSS_ERROR_CODES: tuple[str, ...] = (
    "VSS_NO_AUXILIARY_TRAJECTORY",
    "VSS_TRAJECTORY_DUPLICATE",
    "VSS_TRAJECTORY_NON_MONOTONIC",
    "VSS_TRAJECTORIES_DISJOINT",
    "VSS_RELATION_SYNTAX",
    "VSS_RELATION_TARGET",
    "VSS_RELATION_OWNER_MISMATCH",
    "VSS_RELATION_VARIABLE",
    "VSS_RELATION_MISSING_TRAJPAR",
    "VSS_RELATION_CONSTANT",
    "VSS_SECTION_DEGENERATE",
    "VSS_TRAJPAR_RANGE",
    "VSS_NOT_VERIFIED_LIVE",
)

_MAX_RELATION_LEN = 200
_MAX_SECTION_DIM_MM = 100_000.0
_MIN_COINCIDENT_TOL_MM = 1e-3
_DEGENERACY_GRID_COUNT = 101
_SD_SYMBOL_RE = re.compile(r"^sd(?:0|[1-9][0-9]{0,8})$")

# Creo relations evaluate trig functions in degrees (e.g. sin(trajpar * 180)).
_ALLOWED_FUNCTIONS: dict[str, Callable[[float], float]] = {
    "sin": lambda deg: math.sin(math.radians(deg)),
    "cos": lambda deg: math.cos(math.radians(deg)),
    "abs": abs,
    "sqrt": lambda v: _safe_sqrt(v),
}


def _safe_sqrt(value: float) -> float:
    if value < 0.0:
        raise PydanticCustomError(
            "VSS_SECTION_DEGENERATE",
            "sqrt() argument became negative ({value})",
            {"value": value},
        )
    return math.sqrt(value)


def _eval_ast_node(node: ast.AST, trajpar: float) -> float:
    if isinstance(node, ast.Constant):
        if isinstance(node.value, bool) or not isinstance(node.value, (int, float)):
            raise PydanticCustomError("VSS_RELATION_SYNTAX", "Only numeric literals are allowed")
        val = float(node.value)
        if not math.isfinite(val):
            raise PydanticCustomError("VSS_RELATION_SYNTAX", "Numeric literal must be finite")
        return val

    if isinstance(node, ast.Name):
        ident = node.id.lower()
        if ident == "trajpar":
            return trajpar
        raise PydanticCustomError(
            "VSS_RELATION_VARIABLE",
            "Unknown variable '{name}' in VSS relation; only 'trajpar' is permitted",
            {"name": node.id},
        )

    if isinstance(node, ast.UnaryOp):
        operand = _eval_ast_node(node.operand, trajpar)
        if isinstance(node.op, ast.UAdd):
            return +operand
        if isinstance(node.op, ast.USub):
            return -operand
        raise PydanticCustomError("VSS_RELATION_SYNTAX", "Unsupported unary operator in relation")

    if isinstance(node, ast.BinOp):
        left = _eval_ast_node(node.left, trajpar)
        right = _eval_ast_node(node.right, trajpar)
        if isinstance(node.op, ast.Add):
            return left + right
        if isinstance(node.op, ast.Sub):
            return left - right
        if isinstance(node.op, ast.Mult):
            return left * right
        if isinstance(node.op, ast.Div):
            if abs(right) <= 1e-15:
                raise PydanticCustomError(
                    "VSS_RELATION_SYNTAX",
                    "Division by zero in VSS relation at trajpar={t}",
                    {"t": trajpar},
                )
            return left / right
        raise PydanticCustomError(
            "VSS_RELATION_SYNTAX",
            "Unsupported binary operator in VSS relation; use +, -, *, /",
        )

    if isinstance(node, ast.Call):
        if not isinstance(node.func, ast.Name) or node.keywords or len(node.args) != 1:
            raise PydanticCustomError(
                "VSS_RELATION_SYNTAX",
                "Function calls in VSS relation must be single-argument calls",
            )
        fname = node.func.id.lower()
        func = _ALLOWED_FUNCTIONS.get(fname)
        if func is None:
            raise PydanticCustomError(
                "VSS_RELATION_VARIABLE",
                "Disallowed function '{name}' in VSS relation; allowed: {allowed}",
                {"name": node.func.id, "allowed": ", ".join(sorted(_ALLOWED_FUNCTIONS))},
            )
        arg_val = _eval_ast_node(node.args[0], trajpar)
        return float(func(arg_val))

    raise PydanticCustomError("VSS_RELATION_SYNTAX", "Unsupported syntax element in VSS relation")


def _collect_ast_identifiers(node: ast.AST) -> tuple[set[str], set[str]]:
    """Return (variable_names, function_names) referenced in an expression AST."""
    variables: set[str] = set()
    functions: set[str] = set()
    for child in ast.walk(node):
        if isinstance(child, ast.Call):
            if isinstance(child.func, ast.Name):
                functions.add(child.func.id.lower())
        elif isinstance(child, ast.Name):
            variables.add(child.id.lower())
    # Remove function names that also appeared as ast.Name children of ast.Call.func
    variables -= functions
    return variables, functions


@dataclass(frozen=True)
class VssRelationLaw:
    """Parsed, side-effect-free Creo section relation over ``trajpar in [0, 1]``."""

    dimension: str
    expression: str
    raw_relation: str
    _compiled_ast: ast.AST

    def evaluate(self, trajpar: float) -> float:
        """Evaluate the section dimension (mm) at ``trajpar in [0, 1]``."""
        if (
            isinstance(trajpar, bool)
            or not isinstance(trajpar, (int, float))
            or not math.isfinite(float(trajpar))
            or not (0.0 <= float(trajpar) <= 1.0)
        ):
            raise PydanticCustomError(
                "VSS_TRAJPAR_RANGE",
                "trajpar must be a finite number in [0, 1]",
            )
        value = _eval_ast_node(self._compiled_ast, float(trajpar))
        if not math.isfinite(value):
            raise PydanticCustomError(
                "VSS_SECTION_DEGENERATE",
                "Relation evaluated to non-finite value at trajpar={t}",
                {"t": trajpar},
            )
        return value

    def evaluate_stations(self, stations: tuple[float, ...] = VSS_STATIONS) -> dict[float, float]:
        """Evaluate the section dimension across the requested parameter stations."""
        return {float(t): self.evaluate(t) for t in stations}


def parse_vss_relation(relation: str) -> VssRelationLaw:
    """Parse and validate a single-line Creo VSS section relation safely.

    Checks:
    - Printable single-line ASCII, length bounded;
    - Exactly one ``=`` assignment;
    - LHS is a section dimension symbol ``sd<N>`` (not part-level ``d<N>``);
    - RHS uses only ``trajpar``, numeric literals, ``+ - * /``, and safe degree-trig/math calls;
    - RHS depends on ``trajpar`` and is non-constant on ``[0, 1]``;
    - Evaluated dimension stays strictly positive and <= 100000 mm across ``[0, 1]``.
    """
    if (
        not isinstance(relation, str)
        or not relation.strip()
        or len(relation) > _MAX_RELATION_LEN
        or not relation.isascii()
        or not relation.isprintable()
    ):
        raise PydanticCustomError(
            "VSS_RELATION_SYNTAX",
            "VSS relation must be a single printable ASCII line (<=200 chars)",
        )

    lhs, sep, rhs = relation.partition("=")
    if not sep or "=" in rhs or not rhs.strip():
        raise PydanticCustomError(
            "VSS_RELATION_SYNTAX",
            "VSS relation must contain exactly one '=' assignment (e.g. sd3 = 25 + 10 * sin(trajpar * 180))",
        )

    target = lhs.strip().lower()
    if not _SD_SYMBOL_RE.fullmatch(target):
        raise PydanticCustomError(
            "VSS_RELATION_TARGET",
            "VSS relation target '{target}' must be a section dimension symbol 'sd<N>'",
            {"target": lhs.strip()},
        )

    rhs_clean = rhs.strip()
    try:
        parsed = ast.parse(rhs_clean, mode="eval")
    except SyntaxError as exc:
        raise PydanticCustomError(
            "VSS_RELATION_SYNTAX",
            "Invalid VSS relation expression syntax: {detail}",
            {"detail": exc.msg or "syntax error"},
        ) from exc

    variables, functions = _collect_ast_identifiers(parsed.body)
    unknown_vars = sorted(variables - {"trajpar"})
    if unknown_vars:
        raise PydanticCustomError(
            "VSS_RELATION_VARIABLE",
            "Unknown variable(s) in VSS relation: {names}; only 'trajpar' is allowed",
            {"names": ", ".join(unknown_vars)},
        )
    unknown_funcs = sorted(functions - set(_ALLOWED_FUNCTIONS))
    if unknown_funcs:
        raise PydanticCustomError(
            "VSS_RELATION_VARIABLE",
            "Disallowed function(s) in VSS relation: {names}",
            {"names": ", ".join(unknown_funcs)},
        )
    if "trajpar" not in variables:
        raise PydanticCustomError(
            "VSS_RELATION_MISSING_TRAJPAR",
            "VSS relation must reference 'trajpar' in [0, 1]; use constant-section sweep otherwise",
        )

    law = VssRelationLaw(
        dimension=target,
        expression=rhs_clean,
        raw_relation=relation.strip(),
        _compiled_ast=parsed.body,
    )

    # Sample canonical stations + fine interior grid to detect degeneration or constant laws.
    grid = sorted(
        {*VSS_STATIONS, *(i / (_DEGENERACY_GRID_COUNT - 1) for i in range(_DEGENERACY_GRID_COUNT))}
    )
    samples = [law.evaluate(t) for t in grid]
    min_val = min(samples)
    max_val = max(samples)
    if min_val <= 0.0 or max_val > _MAX_SECTION_DIM_MM:
        raise PydanticCustomError(
            "VSS_SECTION_DEGENERATE",
            "Evaluated section dimension must remain in (0, {max_mm}] mm across trajpar in [0, 1] "
            "(got min={min_v:.6g}, max={max_v:.6g})",
            {"max_mm": _MAX_SECTION_DIM_MM, "min_v": min_val, "max_v": max_val},
        )
    if (max_val - min_val) <= 1e-12:
        raise PydanticCustomError(
            "VSS_RELATION_CONSTANT",
            "VSS relation evaluates to a constant ({val:.6g} mm) across trajpar in [0, 1]; "
            "use constant-section sweep instead",
            {"val": min_val},
        )
    return law


def _dist3(a: SequencePoint, b: SequencePoint) -> float:
    return math.sqrt((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2 + (a[2] - b[2]) ** 2)


SequencePoint = tuple[float, float, float] | list[float]


def _interpolate_xy_at_z(points: list[list[float]], z_val: float) -> tuple[float, float]:
    """Interpolate (x, y) on a strictly Z-increasing polyline at plane z = z_val."""
    for a, b in zip(points, points[1:]):
        if a[2] <= z_val <= b[2]:
            dz = b[2] - a[2]
            frac = 0.0 if dz <= 0.0 else (z_val - a[2]) / dz
            return (a[0] + frac * (b[0] - a[0]), a[1] + frac * (b[1] - a[1]))
    raise PydanticCustomError(
        "VSS_TRAJECTORIES_DISJOINT",
        "Trajectory does not intersect section plane z={z}",
        {"z": z_val},
    )


class VssTrajectorySpec(StrictModel):
    """Ordered 3D polyline describing one VSS trajectory (origin or auxiliary)."""

    model_config = ConfigDict(strict=True)
    label: Label
    points_mm: Annotated[list[Point3], Field(min_length=2, max_length=256)]

    @model_validator(mode="after")
    def check_non_degenerate_segments(self):
        for idx, (a, b) in enumerate(zip(self.points_mm, self.points_mm[1:])):
            if _dist3(a, b) <= 1e-6:
                raise PydanticCustomError(
                    "VSS_TRAJECTORY_NON_MONOTONIC",
                    "Trajectory '{label}' has degenerate zero-length segment at index {idx}",
                    {"label": self.label, "idx": idx},
                )
        return self


class VssProbeRequest(StrictModel):
    """Private offline schema for FEAT-271 Task 2.2 native VSS probing.

    Never registered in public ``schema.OPERATIONS`` before live Creo 10 proof.
    """

    model_config = ConfigDict(strict=True)
    op: Literal["variable_section_sweep"]
    label: Label
    origin_trajectory: VssTrajectorySpec
    auxiliary_trajectories: list[VssTrajectorySpec] = Field(default_factory=list)
    section_plane: Literal["constant_z", "normal_to_origin"] = "constant_z"
    section_orientation: Literal["automatic", "normal_to_surface", "constant"] = "automatic"
    mode: Literal["surface", "solid"] = "surface"
    profile_kind: Literal["circle", "ellipse", "custom"] = "circle"
    target_dimension: Annotated[str, Field(pattern=r"^sd(?:0|[1-9][0-9]{0,8})$")]
    relation: Annotated[str, Field(max_length=_MAX_RELATION_LEN)]

    @field_validator("auxiliary_trajectories")
    @classmethod
    def require_auxiliary_trajectories(
        cls, value: list[VssTrajectorySpec]
    ) -> list[VssTrajectorySpec]:
        if not value:
            raise PydanticCustomError(
                "VSS_NO_AUXILIARY_TRAJECTORY",
                "Native VSS probe requires at least one auxiliary trajectory",
            )
        return value

    @model_validator(mode="after")
    def validate_vss_geometry_and_relation(self):
        law = parse_vss_relation(self.relation)
        if law.dimension != self.target_dimension:
            raise PydanticCustomError(
                "VSS_RELATION_OWNER_MISMATCH",
                "Relation drives '{actual}', expected target_dimension '{expected}'",
                {"actual": law.dimension, "expected": self.target_dimension},
            )

        labels = {self.label, self.origin_trajectory.label}
        if len(labels) != 2:
            raise PydanticCustomError(
                "VSS_TRAJECTORY_DUPLICATE",
                "Feature label and origin_trajectory label must be distinct",
            )

        spine = self.origin_trajectory.points_mm
        seen_paths = {tuple(tuple(pt) for pt in spine)}

        if self.section_plane == "constant_z":
            if any(a[2] >= b[2] for a, b in zip(spine, spine[1:])):
                raise PydanticCustomError(
                    "VSS_TRAJECTORY_NON_MONOTONIC",
                    "Origin trajectory '{label}' must have strictly increasing Z for constant_z",
                    {"label": self.origin_trajectory.label},
                )

        spine_z_min = min(pt[2] for pt in spine)
        spine_z_max = max(pt[2] for pt in spine)

        for guide in self.auxiliary_trajectories:
            path = guide.points_mm
            path_key = tuple(tuple(pt) for pt in path)
            if guide.label in labels or path_key in seen_paths:
                raise PydanticCustomError(
                    "VSS_TRAJECTORY_DUPLICATE",
                    "Duplicate trajectory label or identical polyline: '{label}'",
                    {"label": guide.label},
                )
            labels.add(guide.label)
            seen_paths.add(path_key)

            if self.section_plane == "constant_z":
                if any(a[2] >= b[2] for a, b in zip(path, path[1:])):
                    raise PydanticCustomError(
                        "VSS_TRAJECTORY_NON_MONOTONIC",
                        "Auxiliary trajectory '{label}' must have strictly increasing Z for constant_z",
                        {"label": guide.label},
                    )
                if path[0][2] > spine_z_min or path[-1][2] < spine_z_max:
                    raise PydanticCustomError(
                        "VSS_TRAJECTORIES_DISJOINT",
                        "Auxiliary trajectory '{label}' Z-span [{g0}, {g1}] does not cover "
                        "origin_trajectory Z-span [{s0}, {s1}]",
                        {
                            "label": guide.label,
                            "g0": path[0][2],
                            "g1": path[-1][2],
                            "s0": spine_z_min,
                            "s1": spine_z_max,
                        },
                    )
                # Ensure guide never collapses onto origin at any canonical Z station.
                for t in VSS_STATIONS:
                    z_station = spine_z_min + t * (spine_z_max - spine_z_min)
                    sx, sy = _interpolate_xy_at_z(spine, z_station)
                    gx, gy = _interpolate_xy_at_z(path, z_station)
                    if math.hypot(gx - sx, gy - sy) < _MIN_COINCIDENT_TOL_MM:
                        raise PydanticCustomError(
                            "VSS_SECTION_DEGENERATE",
                            "Auxiliary trajectory '{label}' coincides with origin at station {t}",
                            {"label": guide.label, "t": t},
                        )
            else:
                # normal_to_origin: verify 1D projection onto origin chord overlaps full origin span.
                dx = spine[-1][0] - spine[0][0]
                dy = spine[-1][1] - spine[0][1]
                dz = spine[-1][2] - spine[0][2]
                chord_len = math.sqrt(dx * dx + dy * dy + dz * dz)
                if chord_len <= 1e-6:
                    raise PydanticCustomError(
                        "VSS_TRAJECTORY_NON_MONOTONIC",
                        "Origin trajectory chord is degenerate",
                    )
                ux, uy, uz = dx / chord_len, dy / chord_len, dz / chord_len
                projs = [
                    (pt[0] - spine[0][0]) * ux
                    + (pt[1] - spine[0][1]) * uy
                    + (pt[2] - spine[0][2]) * uz
                    for pt in path
                ]
                if min(projs) > 1e-3 or max(projs) < chord_len - 1e-3:
                    raise PydanticCustomError(
                        "VSS_TRAJECTORIES_DISJOINT",
                        "Auxiliary trajectory '{label}' does not span origin trajectory chord",
                        {"label": guide.label},
                    )
        return self


def refuse_public_vss_execution() -> None:
    """Explicit Fail-Closed guard: native VSS cannot run publicly before live proof."""
    raise RuntimeError(
        "VSS_NOT_VERIFIED_LIVE: Native variable_section_sweep is not verified on live Creo 10. "
        "Use the multi-section Loft fallback recipe (creo_get_recipe(topic='variable_section_sweep')) "
        "or run tools/live_tests/test_feat271_task22_vss_probe.py --live --confirm-session-usable "
        "on a Creo 10 host."
    )
