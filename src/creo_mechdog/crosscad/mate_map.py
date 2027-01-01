"""SW -> Creo staged assembly mate compiler grounded in live D8 calibration (MIT).

Translates SW assembly ``mate`` nodes into validated, cumulative per-component
``component_constraints`` operations across four ordered stages:
  - Stage 1 (``concentric``): ``insert`` with ``radius_mm`` + ``coaxial="any"``
  - Stage 2 (``coincident``): ``mate`` (anti_aligned) / ``align`` (aligned)
  - Stage 3 (``distance_parallel_perp``): ``mate_offset`` / ``align_offset``
    (including D8-verified baseline-gap ``parallel``) and ``perpendicular``
  - Stage 4 (``ext``): ``lock`` (FEAT-225 ``semantic_lock_as_fixed``),
    ``width`` (``approximated_mate``), ``tangent`` (single cylinder selector),
    ``angle`` (fail-closed gap per D8 Creo 10 readback finding),
    ``gear`` (``GEAR_MATE_GAP_V1``, keep ``fixed``).

Enforces MECHDOG_EXCHANGE_PROFILE §5 anchor rules on every side:
  - ``anchor_unresolved=true`` -> ``ANCHOR_UNRESOLVED`` gap
  - missing ``near`` on solid selector -> ``MISSING_ANCHOR`` gap
  - ``[0, 0, 0]`` without ``origin_anchor_verified=true`` -> ``FAKE_ZERO_ANCHOR`` gap
"""

from __future__ import annotations

import copy
import math
from dataclasses import dataclass, field
from typing import Any

from creo_mechdog.crosscad.refs_map import DATUM_TO_NORMAL_AXIS, DATUM_TO_NORMAL_VEC
from creo_mechdog.crosscad.units import (
    is_finite_number,
    is_vec3,
    m_to_mm,
    normalize_vec3,
    pt3_m_to_mm,
    vec_norm,
)
from creo_mechdog.schema import validate_operations

STAGE_NAMES: dict[int, str] = {
    1: "concentric",
    2: "coincident",
    3: "distance_parallel_perp",
    4: "ext",
}

MAX_CONSTRAINTS_PER_COMPONENT = 20
DEFAULT_ANCHOR_TOL_MM = 0.5
ZERO_ANCHOR_EPS = 1e-12
WIDTH_SYMMETRY_TOL_MM = 1e-2

_SUPPORTED_DATUM_MAP: dict[str, str] = {
    "front": "front",
    "top": "top",
    "right": "right",
    "xy": "front",
    "xz": "top",
    "yz": "right",
}


@dataclass(frozen=True)
class MateMappingResult:
    """Compiled staged mate operations, semantic annotations, and structured gaps."""

    component_stages: dict[int, dict[str, list[dict[str, Any]]]] = field(default_factory=dict)
    staged_operations: list[dict[str, Any]] = field(default_factory=list)
    annotations: list[dict[str, Any]] = field(default_factory=list)
    mate_gaps: list[dict[str, Any]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def _dot3(a: list[float], b: list[float]) -> float:
    return float(a[0] * b[0] + a[1] * b[1] + a[2] * b[2])


def _matvec3(r: list[list[float]], v: list[float]) -> list[float]:
    return [
        float(r[0][0] * v[0] + r[0][1] * v[1] + r[0][2] * v[2]),
        float(r[1][0] * v[0] + r[1][1] * v[1] + r[1][2] * v[2]),
        float(r[2][0] * v[0] + r[2][1] * v[1] + r[2][2] * v[2]),
    ]


def _world_pt_mm(plan_entry: dict[str, Any] | None, local_mm: list[float]) -> list[float] | None:
    if plan_entry is None:
        return None
    r = plan_entry.get("rotation_matrix_col_vec")
    t = plan_entry.get("translation_mm")
    if r is None or t is None:
        return None
    rv = _matvec3(r, local_mm)
    return [rv[0] + float(t[0]), rv[1] + float(t[1]), rv[2] + float(t[2])]


def _world_vec(plan_entry: dict[str, Any] | None, local_vec: list[float]) -> list[float] | None:
    if plan_entry is None:
        return None
    r = plan_entry.get("rotation_matrix_col_vec")
    if r is None:
        return None
    return normalize_vec3(_matvec3(r, local_vec))


def _make_gap(
    *,
    node_id: str,
    mate_type: str,
    reason_code: str,
    message: str,
    components: list[str] | None = None,
    stage: int | None = None,
    candidate_anchors: list[dict[str, Any]] | None = None,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    gap: dict[str, Any] = {
        "node_id": node_id,
        "mate_type": mate_type,
        "reason_code": reason_code,
        "message": message,
        "components": list(components or []),
        "candidate_anchors": list(candidate_anchors or []),
    }
    if stage is not None:
        gap["stage"] = stage
    if extra:
        gap.update(extra)
    return gap


def _validate_side_name(val: Any, default: str = "yellow") -> str:
    if isinstance(val, str) and val in ("yellow", "red", "none"):
        return val
    return default


def _infer_origin_datum_from_dir(anchor: dict[str, Any]) -> tuple[str | None, int]:
    """Infer canonical datum name and sign from a unit principal ``dir`` on an origin datum."""
    near = anchor.get("near")
    if near is not None:
        if (
            not is_vec3(near)
            or vec_norm([float(c) for c in near]) > ZERO_ANCHOR_EPS
            or anchor.get("origin_anchor_verified") is not True
        ):
            return None, 1
    raw_dir = anchor.get("dir")
    if raw_dir is None:
        raw_dir = anchor.get("normal") or anchor.get("axis")
    if not is_vec3(raw_dir):
        return None, 1
    unit = normalize_vec3([float(c) for c in raw_dir])
    if unit is None:
        return None, 1
    axis_tol = 1.0 - 1e-6
    if abs(unit[0]) >= axis_tol:
        return "right", (1 if unit[0] > 0.0 else -1)
    if abs(unit[1]) >= axis_tol:
        return "top", (1 if unit[1] > 0.0 else -1)
    if abs(unit[2]) >= axis_tol:
        return "front", (1 if unit[2] > 0.0 else -1)
    return None, 1


def _extract_ir_rotation_translation(
    node: dict[str, Any],
) -> tuple[list[list[float]], list[float]] | None:
    """Return ``(R_col_vec, t_m)`` from a CrossCAD-IR component node transform."""
    raw = node.get("transform")
    if not isinstance(raw, list) or len(raw) not in (12, 13):
        return None
    if not all(is_finite_number(v) for v in raw):
        return None
    vals = [float(v) for v in raw]
    order = str(node.get("rotation_order") or "row_major").lower()
    if order == "column_major":
        r = [
            [vals[0], vals[3], vals[6]],
            [vals[1], vals[4], vals[7]],
            [vals[2], vals[5], vals[8]],
        ]
    else:
        r = [
            [vals[0], vals[1], vals[2]],
            [vals[3], vals[4], vals[5]],
            [vals[6], vals[7], vals[8]],
        ]
    return r, [vals[9], vals[10], vals[11]]


def _mat_mul3(a: list[list[float]], b: list[list[float]]) -> list[list[float]]:
    return [[sum(a[i][k] * b[k][j] for k in range(3)) for j in range(3)] for i in range(3)]


def _resolve_nested_mate_side(
    side: dict[str, Any],
    rank: dict[str, int],
    plan_by_label: dict[str, dict[str, Any]],
    subassembly_graphs: dict[str, dict[str, Any]] | None,
) -> dict[str, Any]:
    """Rewrite a nested ``sub/leaf`` origin datum mate side into ``sub``'s own datum plane."""
    comp = side.get("component")
    if not isinstance(comp, str) or comp in rank or comp == "@assembly" or "/" not in comp:
        return side
    if not subassembly_graphs:
        return side
    parts = comp.split("/")
    top_comp, leaf_path = parts[0], parts[1:]
    if top_comp not in rank or not all(leaf_path):
        return side
    entry = plan_by_label.get(top_comp) or {}
    sub_graph = None
    for key in (top_comp, entry.get("source_path"), entry.get("part_key")):
        if isinstance(key, str) and key in subassembly_graphs:
            sub_graph = subassembly_graphs[key]
            break
    if not isinstance(sub_graph, dict):
        return side
    anchor = side.get("anchor")
    if not isinstance(anchor, dict):
        return side
    kind = str(anchor.get("kind") or "").lower()
    if kind not in ("datum_plane", "datum"):
        return side

    # Determine leaf datum normal in the leaf component frame.
    raw_name = str(anchor.get("datum") or anchor.get("name") or "").lower()
    canonical = _SUPPORTED_DATUM_MAP.get(raw_name)
    if canonical is not None:
        n_leaf = list(DATUM_TO_NORMAL_VEC[canonical])
    else:
        inferred, sign = _infer_origin_datum_from_dir(anchor)
        if inferred is None:
            return side
        n_leaf = [c * sign for c in DATUM_TO_NORMAL_VEC[inferred]]

    # Compose transforms down leaf_path into top_comp's local frame.
    r_acc = [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]]
    t_acc = [0.0, 0.0, 0.0]
    cur_graph = sub_graph
    for step_idx, seg in enumerate(leaf_path):
        comp_node = next(
            (
                n
                for n in (cur_graph.get("nodes") or [])
                if isinstance(n, dict) and n.get("type") == "component" and n.get("id") == seg
            ),
            None,
        )
        if comp_node is None:
            return side
        rt = _extract_ir_rotation_translation(comp_node)
        if rt is None:
            return side
        r_step, t_step = rt
        rt_step = _matvec3(r_acc, t_step)
        t_acc = [t_acc[i] + rt_step[i] for i in range(3)]
        r_acc = _mat_mul3(r_acc, r_step)
        if step_idx + 1 < len(leaf_path):
            src = comp_node.get("source") if isinstance(comp_node.get("source"), dict) else {}
            src_path = src.get("path")
            next_graph = None
            for k in (seg, src_path):
                if isinstance(k, str) and k in subassembly_graphs:
                    next_graph = subassembly_graphs[k]
                    break
            if not isinstance(next_graph, dict):
                return side
            cur_graph = next_graph

    n_top = normalize_vec3(_matvec3(r_acc, n_leaf))
    if n_top is None:
        return side
    # The transformed plane must pass through top_comp's origin and align with a principal axis.
    if abs(_dot3(t_acc, n_top)) > 1e-6:
        return side
    axis_tol = 1.0 - 1e-6
    if max(abs(n_top[0]), abs(n_top[1]), abs(n_top[2])) < axis_tol:
        return side
    rewritten = copy.deepcopy(side)
    rewritten["component"] = top_comp
    rewritten["anchor"] = {
        "kind": "datum_plane",
        "near": [0.0, 0.0, 0.0],
        "dir": n_top,
        "origin_anchor_verified": True,
    }
    return rewritten


def validate_mate_anchor(
    anchor: Any,
    *,
    node_id: str,
    mate_type: str,
    role: str,
    allow_coaxial_any: bool = False,
    require_cylinder: bool = False,
    default_tol_mm: float = DEFAULT_ANCHOR_TOL_MM,
) -> tuple[dict[str, Any] | None, dict[str, Any] | None, dict[str, Any] | None]:
    """Validate one SW mate side anchor and build a Creo reference dict.

    Returns ``(creo_ref, meta, gap)``. On rejection, ``creo_ref`` is ``None``.
    ``meta`` holds local ``point_mm``, ``normal``, ``kind``, and ``is_datum``.
    """
    if not isinstance(anchor, dict):
        return (
            None,
            None,
            _make_gap(
                node_id=node_id,
                mate_type=mate_type,
                reason_code="MISSING_ANCHOR",
                message=f"{role}: mate anchor must be an object.",
            ),
        )

    if anchor.get("anchor_unresolved") is True:
        return (
            None,
            None,
            _make_gap(
                node_id=node_id,
                mate_type=mate_type,
                reason_code="ANCHOR_UNRESOLVED",
                message=f"{role}: anchor_unresolved=true; refusing guessed reference.",
                candidate_anchors=list(anchor.get("candidates") or []),
            ),
        )

    kind = str(anchor.get("kind") or "").lower()
    if kind in ("datum_plane", "datum"):
        if require_cylinder:
            return (
                None,
                None,
                _make_gap(
                    node_id=node_id,
                    mate_type=mate_type,
                    reason_code="MISSING_CYLINDER_ANCHOR",
                    message=f"{role}: datum_plane cannot satisfy a cylindrical constraint.",
                ),
            )
        raw_name = str(anchor.get("datum") or anchor.get("name") or "").lower()
        canonical = _SUPPORTED_DATUM_MAP.get(raw_name)
        dir_sign = 1
        if canonical is None and not raw_name:
            canonical, dir_sign = _infer_origin_datum_from_dir(anchor)
        if canonical is None:
            return (
                None,
                None,
                _make_gap(
                    node_id=node_id,
                    mate_type=mate_type,
                    reason_code="MISSING_ANCHOR",
                    message=f"{role}: unknown datum plane {raw_name!r}.",
                ),
            )
        axis_char = DATUM_TO_NORMAL_AXIS[canonical]
        normal_vec = [c * dir_sign for c in DATUM_TO_NORMAL_VEC[canonical]]
        return (
            {"kind": "datum_plane", "axis": axis_char},
            {
                "kind": "datum_plane",
                "is_datum": True,
                "point_mm": [0.0, 0.0, 0.0],
                "normal": normal_vec,
                "datum": canonical,
                "dir_flipped": (dir_sign < 0),
            },
            None,
        )

    near = anchor.get("near")
    if not is_vec3(near):
        return (
            None,
            None,
            _make_gap(
                node_id=node_id,
                mate_type=mate_type,
                reason_code="MISSING_ANCHOR",
                message=f"{role}: solid anchor requires a 3D 'near' point in meters.",
            ),
        )

    near_f = [float(c) for c in near]
    if vec_norm(near_f) <= ZERO_ANCHOR_EPS and anchor.get("origin_anchor_verified") is not True:
        return (
            None,
            None,
            _make_gap(
                node_id=node_id,
                mate_type=mate_type,
                reason_code="FAKE_ZERO_ANCHOR",
                message=(
                    f"{role}: [0,0,0] anchor rejected per §5 unless origin_anchor_verified=true."
                ),
            ),
        )

    near_mm = pt3_m_to_mm(near_f)
    raw_tol = anchor.get("tolerance_mm", anchor.get("snap_tol_mm", default_tol_mm))
    tol_mm = float(raw_tol) if is_finite_number(raw_tol) and float(raw_tol) > 0 else default_tol_mm

    raw_dir = anchor.get("dir")
    if raw_dir is None:
        raw_dir = anchor.get("axis") or anchor.get("normal")
    unit_dir: list[float] | None = None
    if raw_dir is not None:
        if not is_vec3(raw_dir):
            return (
                None,
                None,
                _make_gap(
                    node_id=node_id,
                    mate_type=mate_type,
                    reason_code="INVALID_ANCHOR_DIR",
                    message=f"{role}: anchor 'dir' must be a 3D finite vector.",
                ),
            )
        unit_dir = normalize_vec3([float(c) for c in raw_dir])
        if unit_dir is None:
            return (
                None,
                None,
                _make_gap(
                    node_id=node_id,
                    mate_type=mate_type,
                    reason_code="INVALID_ANCHOR_DIR",
                    message=f"{role}: anchor 'dir' must be non-zero.",
                ),
            )

    if kind == "circle":
        if mate_type not in ("coincident", "concentric"):
            return (
                None,
                None,
                _make_gap(
                    node_id=node_id,
                    mate_type=mate_type,
                    reason_code="UNSUPPORTED_ANCHOR_KIND",
                    message=(
                        f"{role}: circle anchor is only supported for 'coincident'/'concentric' "
                        f"mates, not {mate_type!r}; refusing silent plane fallback."
                    ),
                ),
            )
        radius_m = anchor.get("radius")
        if not is_finite_number(radius_m) or float(radius_m) <= 0.0:
            return (
                None,
                None,
                _make_gap(
                    node_id=node_id,
                    mate_type=mate_type,
                    reason_code="MISSING_CYLINDER_ANCHOR",
                    message=f"{role}: circle anchor requires positive 'radius' in meters.",
                ),
            )
        if unit_dir is None:
            return (
                None,
                None,
                _make_gap(
                    node_id=node_id,
                    mate_type=mate_type,
                    reason_code="MISSING_CYLINDER_ANCHOR",
                    message=f"{role}: circle anchor requires non-zero 'dir'/'axis'.",
                ),
            )
        radius_mm = m_to_mm(float(radius_m))
        sel = {
            "kind": "geometry_selector",
            "target": "surface",
            "center_mm": near_mm,
            "axis": unit_dir,
            "radius_mm": radius_mm,
            "coaxial": "any",
            "tolerance_mm": tol_mm,
        }
        return (
            sel,
            {
                "kind": "circle",
                "is_datum": False,
                "point_mm": near_mm,
                "normal": unit_dir,
                "radius_mm": radius_mm,
            },
            None,
        )

    if kind == "cylinder" or require_cylinder:
        if kind != "cylinder":
            return (
                None,
                None,
                _make_gap(
                    node_id=node_id,
                    mate_type=mate_type,
                    reason_code="MISSING_CYLINDER_ANCHOR",
                    message=f"{role}: expected cylindrical anchor, got {kind!r}.",
                ),
            )
        radius_m = anchor.get("radius")
        if not is_finite_number(radius_m) or float(radius_m) <= 0.0:
            return (
                None,
                None,
                _make_gap(
                    node_id=node_id,
                    mate_type=mate_type,
                    reason_code="MISSING_CYLINDER_ANCHOR",
                    message=f"{role}: cylinder anchor requires positive 'radius' in meters.",
                ),
            )
        if unit_dir is None:
            return (
                None,
                None,
                _make_gap(
                    node_id=node_id,
                    mate_type=mate_type,
                    reason_code="MISSING_CYLINDER_ANCHOR",
                    message=f"{role}: cylinder anchor requires non-zero 'dir'/'axis'.",
                ),
            )
        radius_mm = m_to_mm(float(radius_m))
        if allow_coaxial_any:
            sel: dict[str, Any] = {
                "kind": "geometry_selector",
                "target": "surface",
                "center_mm": near_mm,
                "axis": unit_dir,
                "radius_mm": radius_mm,
                "coaxial": "any",
                "tolerance_mm": tol_mm,
            }
        else:
            # D8 live proof: tangent forbids coaxial='any'; use points_mm + radius_mm + axis.
            # When an upstream axis-center anchor is enriched with a verified wall point,
            # use that wall point so geometry_selector hits the cylindrical surface, not end caps.
            wall_pt = anchor.get("surface_point")
            sel_pt_mm = pt3_m_to_mm([float(c) for c in wall_pt]) if is_vec3(wall_pt) else near_mm
            sel = {
                "kind": "geometry_selector",
                "target": "surface",
                "points_mm": [sel_pt_mm],
                "axis": unit_dir,
                "radius_mm": radius_mm,
                "tolerance_mm": tol_mm,
            }
        return (
            sel,
            {
                "kind": "cylinder",
                "is_datum": False,
                "point_mm": near_mm,
                "normal": unit_dir,
                "radius_mm": radius_mm,
            },
            None,
        )

    sel = {
        "kind": "geometry_selector",
        "target": "surface",
        "points_mm": [near_mm],
        "tolerance_mm": tol_mm,
    }
    if unit_dir is not None:
        sel["axis"] = unit_dir
    return (
        sel,
        {
            "kind": kind or "plane",
            "is_datum": False,
            "point_mm": near_mm,
            "normal": unit_dir,
        },
        None,
    )


def _resolve_pair_roles(
    side_0: dict[str, Any],
    side_1: dict[str, Any],
    *,
    rank: dict[str, int],
    grounded: set[str],
    node_id: str,
    mate_type: str,
) -> tuple[tuple[str | None, dict[str, Any]], tuple[str, dict[str, Any]], dict[str, Any] | None]:
    """Order two mate sides into ``(asm_side, moving_side, gap)`` honoring DAG order."""
    c0 = side_0.get("component")
    c1 = side_1.get("component")
    if not isinstance(c0, str) or not isinstance(c1, str):
        return (
            (None, {}),
            ("", {}),
            _make_gap(
                node_id=node_id,
                mate_type=mate_type,
                reason_code="UNKNOWN_MATE_COMPONENT",
                message="Both mate sides must specify string component ids.",
            ),
        )
    if c0 == c1:
        return (
            (None, {}),
            ("", {}),
            _make_gap(
                node_id=node_id,
                mate_type=mate_type,
                reason_code="SELF_MATE_UNSUPPORTED",
                message=f"Self-mate on component {c0!r} is unsupported.",
                components=[c0],
            ),
        )
    if c0 == "@assembly":
        if c1 not in rank:
            return (
                (None, {}),
                ("", {}),
                _make_gap(
                    node_id=node_id,
                    mate_type=mate_type,
                    reason_code="UNKNOWN_MATE_COMPONENT",
                    message=f"Unknown component {c1!r} in mate.",
                    components=[c1],
                ),
            )
        return (None, side_0), (c1, side_1), None
    if c1 == "@assembly":
        if c0 not in rank:
            return (
                (None, {}),
                ("", {}),
                _make_gap(
                    node_id=node_id,
                    mate_type=mate_type,
                    reason_code="UNKNOWN_MATE_COMPONENT",
                    message=f"Unknown component {c0!r} in mate.",
                    components=[c0],
                ),
            )
        return (None, side_1), (c0, side_0), None

    missing = [c for c in (c0, c1) if c not in rank]
    if missing:
        return (
            (None, {}),
            ("", {}),
            _make_gap(
                node_id=node_id,
                mate_type=mate_type,
                reason_code="UNKNOWN_MATE_COMPONENT",
                message=f"Mate references unknown component(s): {missing}.",
                components=missing,
            ),
        )

    c0_fixed = c0 in grounded
    c1_fixed = c1 in grounded
    if c0_fixed and c1_fixed:
        # Keep the earlier grounded component as reference, warn on downstream check.
        if rank[c0] <= rank[c1]:
            return (c0, side_0), (c1, side_1), None
        return (c1, side_1), (c0, side_0), None
    if c0_fixed:
        return (c0, side_0), (c1, side_1), None
    if c1_fixed:
        return (c1, side_1), (c0, side_0), None
    if rank[c0] < rank[c1]:
        return (c0, side_0), (c1, side_1), None
    return (c1, side_1), (c0, side_0), None


def _resolve_alignment(
    node: dict[str, Any],
    asm_plan: dict[str, Any] | None,
    comp_plan: dict[str, Any] | None,
    asm_meta: dict[str, Any],
    comp_meta: dict[str, Any],
    warnings: list[str],
    node_id: str,
) -> bool:
    """Return ``True`` for aligned (same outward normal) or ``False`` for anti_aligned (mate)."""
    raw = str(node.get("alignment") or "closest").lower()
    if raw == "aligned":
        return True
    if raw == "anti_aligned":
        return False
    na = _world_vec(asm_plan, asm_meta["normal"]) if asm_meta.get("normal") else None
    nc = _world_vec(comp_plan, comp_meta["normal"]) if comp_meta.get("normal") else None
    if na is not None and nc is not None:
        return _dot3(na, nc) >= 0.0
    warnings.append(
        f"{node_id}: alignment={raw!r} lacked baseline normals; defaulting to anti_aligned (mate)."
    )
    return False


def _datum_default_side(is_datum: bool, requested: Any, *, flipped: bool = False) -> str:
    if requested is None and is_datum and flipped:
        return "red"
    val = _validate_side_name(requested, default="yellow")
    if is_datum and val == "none":
        return "red" if flipped else "yellow"
    return val


def _entry_label(entry: dict[str, Any]) -> str | None:
    val = entry.get("label") or entry.get("node_id")
    return val if isinstance(val, str) and val else None


def compile_assembly_mates(
    graph: dict[str, Any],
    component_plan: list[dict[str, Any]],
    *,
    grounded_components: set[str] | None = None,
    subassembly_graphs: dict[str, dict[str, Any]] | None = None,
) -> MateMappingResult:
    """Compile all SW ``mate`` nodes in ``graph`` into staged Creo operations."""
    plan_by_label: dict[str, dict[str, Any]] = {}
    rank: dict[str, int] = {}
    first_label: str | None = None
    for idx, entry in enumerate(component_plan):
        lbl = _entry_label(entry)
        if lbl is None:
            continue
        if first_label is None:
            first_label = lbl
        plan_by_label[lbl] = entry
        rank[lbl] = idx
    grounded = (
        set(grounded_components)
        if grounded_components is not None
        else ({first_label} if first_label is not None else set())
    )

    stage_buckets: dict[int, dict[str, list[dict[str, Any]]]] = {s: {} for s in STAGE_NAMES}
    stage_meta: dict[int, dict[str, list[dict[str, Any]]]] = {s: {} for s in STAGE_NAMES}
    lock_components: set[str] = set()
    annotations: list[dict[str, Any]] = []
    mate_gaps: list[dict[str, Any]] = []
    warnings: list[str] = []

    def _add(
        stage: int,
        comp: str,
        constraint: dict[str, Any],
        node_id: str,
        mate_type: str,
        candidate_anchors: list[dict[str, Any]] | None = None,
    ) -> None:
        stage_buckets[stage].setdefault(comp, []).append(constraint)
        stage_meta[stage].setdefault(comp, []).append(
            {
                "node_id": node_id,
                "mate_type": mate_type,
                "stage": stage,
                "component": comp,
                "creo_type": constraint["type"],
                "candidate_anchors": list(candidate_anchors or []),
            }
        )

    for node in graph.get("nodes") or []:
        if not isinstance(node, dict) or node.get("type") != "mate":
            continue
        node_id = str(node.get("id") or "unknown_mate")
        mate_type = str(node.get("mate_type") or "").lower()
        sides = node.get("sides") or []

        # Gear: GAP-v1 explicit keep-fixed annotation.
        if mate_type == "gear":
            comps = [
                s.get("component") for s in sides if isinstance(s, dict) and s.get("component")
            ]
            mate_gaps.append(
                _make_gap(
                    node_id=node_id,
                    mate_type="gear",
                    stage=4,
                    reason_code="GEAR_MATE_GAP_V1",
                    message="SW gear mate has no native Creo write mapping in v1; kept fixed.",
                    components=comps,
                    extra={"kinematic_relation_unbuilt": True, "fallback": "fixed"},
                )
            )
            annotations.append(
                {
                    "node_id": node_id,
                    "mate_type": "gear",
                    "tag": "gap_v1_kept_fixed",
                    "kinematic_relation_unbuilt": True,
                }
            )
            continue

        # Width: symmetric approximation or explicit fixed fallback (never silent drop).
        if mate_type == "width":
            comps = [
                s.get("component") for s in sides if isinstance(s, dict) and s.get("component")
            ]
            tab_faces = node.get("tab_faces") or []
            width_faces = node.get("width_faces") or []
            if len(tab_faces) == 2 and len(width_faces) == 2:
                w0_ref, w0_meta, g0 = validate_mate_anchor(
                    width_faces[0].get("anchor"),
                    node_id=node_id,
                    mate_type="width",
                    role="width_faces[0]",
                )
                w1_ref, w1_meta, g1 = validate_mate_anchor(
                    width_faces[1].get("anchor"),
                    node_id=node_id,
                    mate_type="width",
                    role="width_faces[1]",
                )
                t0_ref, t0_meta, g2 = validate_mate_anchor(
                    tab_faces[0].get("anchor"),
                    node_id=node_id,
                    mate_type="width",
                    role="tab_faces[0]",
                )
                t1_ref, t1_meta, g3 = validate_mate_anchor(
                    tab_faces[1].get("anchor"),
                    node_id=node_id,
                    mate_type="width",
                    role="tab_faces[1]",
                )
                if not any((g0, g1, g2, g3)) and w0_meta and w1_meta and t0_meta and t1_meta:
                    wc = width_faces[0].get("component")
                    tc = tab_faces[0].get("component")
                    wp = plan_by_label.get(wc) if isinstance(wc, str) else None
                    tp = plan_by_label.get(tc) if isinstance(tc, str) else None
                    if (
                        wp is not None
                        and tp is not None
                        and w0_meta.get("normal")
                        and w1_meta.get("normal")
                    ):
                        pw0 = _world_pt_mm(wp, w0_meta["point_mm"])
                        pw1 = _world_pt_mm(wp, w1_meta["point_mm"])
                        pt0 = _world_pt_mm(tp, t0_meta["point_mm"])
                        pt1 = _world_pt_mm(tp, t1_meta["point_mm"])
                        nw0 = _world_vec(wp, w0_meta["normal"])
                        nw1 = _world_vec(wp, w1_meta["normal"])
                        if all(x is not None for x in (pw0, pw1, pt0, pt1, nw0, nw1)):
                            d0 = _dot3([pt0[i] - pw0[i] for i in range(3)], nw0)  # type: ignore[index]
                            d1 = _dot3([pt1[i] - pw1[i] for i in range(3)], nw1)  # type: ignore[index]
                            if abs(abs(d0) - abs(d1)) <= WIDTH_SYMMETRY_TOL_MM:
                                nt0 = (
                                    _world_vec(tp, t0_meta["normal"])
                                    if t0_meta.get("normal")
                                    else None
                                )
                                aligned = _dot3(nw0, nt0) >= 0.0 if nt0 else False  # type: ignore[arg-type]
                                _add(
                                    4,
                                    tc,
                                    {
                                        "type": "align_offset" if aligned else "mate_offset",
                                        "assembly_component": wc,
                                        "assembly_reference": w0_ref,
                                        "component_reference": t0_ref,
                                        "assembly_side": "yellow",
                                        "component_side": "yellow",
                                        "offset": round(d0, 6),
                                    },
                                    node_id,
                                    "width",
                                )
                                annotations.append(
                                    {
                                        "node_id": node_id,
                                        "mate_type": "width",
                                        "tag": "approximated_mate",
                                        "strategy": "symmetric_offset_pair",
                                        "half_gap_mm": round(d0, 6),
                                        "note": "Width mate approximated via symmetric offset constraint from M3 baseline.",
                                    }
                                )
                                continue
            mate_gaps.append(
                _make_gap(
                    node_id=node_id,
                    mate_type="width",
                    stage=4,
                    reason_code="WIDTH_MATE_APPROXIMATED_AS_FIXED",
                    message=(
                        "Width mate lacks 4 symmetric planar anchors with equal baseline gap; "
                        "kept fixed and tagged approximated_mate."
                    ),
                    components=comps,
                    extra={"fallback": "fixed"},
                )
            )
            annotations.append(
                {
                    "node_id": node_id,
                    "mate_type": "width",
                    "tag": "approximated_mate",
                    "strategy": "fixed_fallback",
                }
            )
            continue

        # Lock: FEAT-225 semantic_lock_as_fixed (works with 1 or 2 sides).
        if mate_type == "lock":
            target_comp = None
            if len(sides) >= 2:
                # Lock the later / non-grounded component.
                c0 = sides[0].get("component") if isinstance(sides[0], dict) else None
                c1 = sides[1].get("component") if isinstance(sides[1], dict) else None
                if isinstance(c0, str) and isinstance(c1, str) and c0 in rank and c1 in rank:
                    target_comp = c1 if rank[c1] >= rank[c0] else c0
            elif len(sides) == 1 and isinstance(sides[0], dict):
                c0 = sides[0].get("component")
                if isinstance(c0, str) and c0 in rank:
                    target_comp = c0
            if target_comp is None:
                mate_gaps.append(
                    _make_gap(
                        node_id=node_id,
                        mate_type="lock",
                        stage=4,
                        reason_code="UNKNOWN_MATE_COMPONENT",
                        message="Lock mate could not resolve a target component.",
                    )
                )
                continue
            lock_components.add(target_comp)
            _add(4, target_comp, {"type": "lock"}, node_id, "lock")
            annotations.append(
                {
                    "node_id": node_id,
                    "mate_type": "lock",
                    "component": target_comp,
                    "tag": "semantic_lock_as_fixed",
                    "note": (
                        "FEAT-225 folds lock into PRO_ASM_FIX; cannot be unlocked independently "
                        "without replacing the component constraint group."
                    ),
                }
            )
            continue

        if mate_type not in (
            "concentric",
            "coincident",
            "distance",
            "parallel",
            "perpendicular",
            "angle",
            "tangent",
        ):
            mate_gaps.append(
                _make_gap(
                    node_id=node_id,
                    mate_type=mate_type or "unknown",
                    reason_code="UNSUPPORTED_MATE_TYPE",
                    message=f"Unsupported SW mate_type {mate_type!r}.",
                )
            )
            continue

        if len(sides) != 2 or not all(isinstance(s, dict) for s in sides):
            mate_gaps.append(
                _make_gap(
                    node_id=node_id,
                    mate_type=mate_type,
                    reason_code="INVALID_MATE_SIDES",
                    message=f"Mate {node_id!r} requires exactly 2 side objects.",
                )
            )
            continue

        resolved_s0 = _resolve_nested_mate_side(sides[0], rank, plan_by_label, subassembly_graphs)
        resolved_s1 = _resolve_nested_mate_side(sides[1], rank, plan_by_label, subassembly_graphs)
        (asm_comp, asm_side), (mov_comp, mov_side), role_gap = _resolve_pair_roles(
            resolved_s0,
            resolved_s1,
            rank=rank,
            grounded=grounded,
            node_id=node_id,
            mate_type=mate_type,
        )
        if role_gap is not None:
            mate_gaps.append(role_gap)
            continue

        asm_plan = plan_by_label.get(asm_comp) if asm_comp is not None else None
        mov_plan = plan_by_label.get(mov_comp)

        if mate_type == "concentric":
            a_ref, a_meta, a_gap = validate_mate_anchor(
                asm_side.get("anchor"),
                node_id=node_id,
                mate_type=mate_type,
                role="assembly_reference",
                allow_coaxial_any=True,
                require_cylinder=True,
            )
            b_ref, b_meta, b_gap = validate_mate_anchor(
                mov_side.get("anchor"),
                node_id=node_id,
                mate_type=mate_type,
                role="component_reference",
                allow_coaxial_any=True,
                require_cylinder=True,
            )
            if a_gap or b_gap or a_ref is None or b_ref is None:
                mate_gaps.append(a_gap or b_gap)  # type: ignore[arg-type]
                continue
            constr: dict[str, Any] = {
                "type": "insert",
                "assembly_reference": a_ref,
                "component_reference": b_ref,
                "assembly_side": _validate_side_name(node.get("assembly_side"), "yellow"),
                "component_side": _validate_side_name(node.get("component_side"), "yellow"),
                "offset": 0.0,
            }
            if asm_comp is not None:
                constr["assembly_component"] = asm_comp
            _add(1, mov_comp, constr, node_id, mate_type, [asm_side, mov_side])
            continue

        if mate_type == "coincident":
            asm_anchor = asm_side.get("anchor")
            mov_anchor = mov_side.get("anchor")
            asm_kind = (
                str(asm_anchor.get("kind") or "").lower() if isinstance(asm_anchor, dict) else ""
            )
            mov_kind = (
                str(mov_anchor.get("kind") or "").lower() if isinstance(mov_anchor, dict) else ""
            )
            involves_circle = asm_kind == "circle" or mov_kind == "circle"
            a_ref, a_meta, a_gap = validate_mate_anchor(
                asm_anchor,
                node_id=node_id,
                mate_type=mate_type,
                role="assembly_reference",
                allow_coaxial_any=involves_circle,
            )
            b_ref, b_meta, b_gap = validate_mate_anchor(
                mov_anchor,
                node_id=node_id,
                mate_type=mate_type,
                role="component_reference",
                allow_coaxial_any=involves_circle,
            )
            if a_gap or b_gap or a_ref is None or b_ref is None or not a_meta or not b_meta:
                mate_gaps.append(a_gap or b_gap)  # type: ignore[arg-type]
                continue
            if involves_circle:
                if a_meta.get("kind") not in ("circle", "cylinder") or b_meta.get("kind") not in (
                    "circle",
                    "cylinder",
                ):
                    mate_gaps.append(
                        _make_gap(
                            node_id=node_id,
                            mate_type=mate_type,
                            reason_code="UNSUPPORTED_ANCHOR_KIND",
                            message=(
                                "coincident mate mixes a circle anchor with a non-cylindrical "
                                f"anchor ({a_meta.get('kind')!r} vs {b_meta.get('kind')!r}); "
                                "refusing silent plane fallback."
                            ),
                            components=[c for c in (asm_comp, mov_comp) if c],
                        )
                    )
                    continue
                constr = {
                    "type": "insert",
                    "assembly_reference": a_ref,
                    "component_reference": b_ref,
                    "assembly_side": _validate_side_name(node.get("assembly_side"), "yellow"),
                    "component_side": _validate_side_name(node.get("component_side"), "yellow"),
                    "offset": 0.0,
                }
                if asm_comp is not None:
                    constr["assembly_component"] = asm_comp
                _add(1, mov_comp, constr, node_id, mate_type, [asm_side, mov_side])
                continue
            aligned = _resolve_alignment(
                node, asm_plan, mov_plan, a_meta, b_meta, warnings, node_id
            )
            constr = {
                "type": "align" if aligned else "mate",
                "assembly_reference": a_ref,
                "component_reference": b_ref,
                "assembly_side": _datum_default_side(
                    bool(a_meta.get("is_datum")),
                    node.get("assembly_side"),
                    flipped=bool(a_meta.get("dir_flipped")),
                ),
                "component_side": _datum_default_side(
                    bool(b_meta.get("is_datum")),
                    node.get("component_side"),
                    flipped=bool(b_meta.get("dir_flipped")),
                ),
                "offset": 0.0,
            }
            if asm_comp is not None:
                constr["assembly_component"] = asm_comp
            _add(2, mov_comp, constr, node_id, mate_type, [asm_side, mov_side])
            continue

        if mate_type == "distance":
            val_m = node.get("value")
            if not is_finite_number(val_m):
                mate_gaps.append(
                    _make_gap(
                        node_id=node_id,
                        mate_type=mate_type,
                        stage=3,
                        reason_code="INVALID_DISTANCE_VALUE",
                        message="Distance mate requires finite numeric 'value' in meters.",
                        components=[c for c in (asm_comp, mov_comp) if c],
                    )
                )
                continue
            a_ref, a_meta, a_gap = validate_mate_anchor(
                asm_side.get("anchor"),
                node_id=node_id,
                mate_type=mate_type,
                role="assembly_reference",
            )
            b_ref, b_meta, b_gap = validate_mate_anchor(
                mov_side.get("anchor"),
                node_id=node_id,
                mate_type=mate_type,
                role="component_reference",
            )
            if a_gap or b_gap or a_ref is None or b_ref is None or not a_meta or not b_meta:
                mate_gaps.append(a_gap or b_gap)  # type: ignore[arg-type]
                continue
            aligned = _resolve_alignment(
                node, asm_plan, mov_plan, a_meta, b_meta, warnings, node_id
            )
            dist_mm = m_to_mm(float(val_m))
            signed_mm = -dist_mm if node.get("flip") is True else dist_mm
            constr = {
                "type": "align_offset" if aligned else "mate_offset",
                "assembly_reference": a_ref,
                "component_reference": b_ref,
                "assembly_side": _datum_default_side(
                    bool(a_meta.get("is_datum")),
                    node.get("assembly_side"),
                    flipped=bool(a_meta.get("dir_flipped")),
                ),
                "component_side": _datum_default_side(
                    bool(b_meta.get("is_datum")),
                    node.get("component_side"),
                    flipped=bool(b_meta.get("dir_flipped")),
                ),
                "offset": signed_mm,
            }
            if asm_comp is not None:
                constr["assembly_component"] = asm_comp
            _add(3, mov_comp, constr, node_id, mate_type, [asm_side, mov_side])
            continue

        if mate_type == "parallel":
            # D8 live-verified mapping: align_offset / mate_offset with baseline normal gap.
            a_ref, a_meta, a_gap = validate_mate_anchor(
                asm_side.get("anchor"),
                node_id=node_id,
                mate_type=mate_type,
                role="assembly_reference",
            )
            b_ref, b_meta, b_gap = validate_mate_anchor(
                mov_side.get("anchor"),
                node_id=node_id,
                mate_type=mate_type,
                role="component_reference",
            )
            if a_gap or b_gap or a_ref is None or b_ref is None or not a_meta or not b_meta:
                mate_gaps.append(a_gap or b_gap)  # type: ignore[arg-type]
                continue
            pa_w = _world_pt_mm(asm_plan, a_meta["point_mm"])
            pb_w = _world_pt_mm(mov_plan, b_meta["point_mm"])
            na_w = _world_vec(asm_plan, a_meta["normal"]) if a_meta.get("normal") else None
            if pa_w is None or pb_w is None or na_w is None:
                mate_gaps.append(
                    _make_gap(
                        node_id=node_id,
                        mate_type=mate_type,
                        stage=3,
                        reason_code="PARALLEL_MISSING_BASELINE_POSE",
                        message=(
                            "Parallel mate uses D8-verified align_offset/mate_offset with "
                            "baseline gap, which requires world points & assembly normal."
                        ),
                        components=[c for c in (asm_comp, mov_comp) if c],
                    )
                )
                continue
            gap_mm = _dot3([pb_w[i] - pa_w[i] for i in range(3)], na_w)
            aligned = _resolve_alignment(
                node, asm_plan, mov_plan, a_meta, b_meta, warnings, node_id
            )
            constr = {
                "type": "align_offset" if aligned else "mate_offset",
                "assembly_reference": a_ref,
                "component_reference": b_ref,
                "assembly_side": _datum_default_side(
                    bool(a_meta.get("is_datum")), node.get("assembly_side")
                ),
                "component_side": _datum_default_side(
                    bool(b_meta.get("is_datum")), node.get("component_side")
                ),
                "offset": round(gap_mm, 6),
            }
            if asm_comp is not None:
                constr["assembly_component"] = asm_comp
            _add(3, mov_comp, constr, node_id, mate_type, [asm_side, mov_side])
            annotations.append(
                {
                    "node_id": node_id,
                    "mate_type": "parallel",
                    "tag": "d8_parallel_as_offset",
                    "creo_type": constr["type"],
                    "offset_mm": constr["offset"],
                }
            )
            continue

        if mate_type == "perpendicular":
            a_ref, a_meta, a_gap = validate_mate_anchor(
                asm_side.get("anchor"),
                node_id=node_id,
                mate_type=mate_type,
                role="assembly_reference",
            )
            b_ref, b_meta, b_gap = validate_mate_anchor(
                mov_side.get("anchor"),
                node_id=node_id,
                mate_type=mate_type,
                role="component_reference",
            )
            if a_gap or b_gap or a_ref is None or b_ref is None or not a_meta or not b_meta:
                mate_gaps.append(a_gap or b_gap)  # type: ignore[arg-type]
                continue
            na_w = _world_vec(asm_plan, a_meta["normal"]) if a_meta.get("normal") else None
            nb_w = _world_vec(mov_plan, b_meta["normal"]) if b_meta.get("normal") else None
            if na_w is not None and nb_w is not None and abs(_dot3(na_w, nb_w)) > 0.01:
                warnings.append(
                    f"{node_id}: perpendicular (PRO_ASM_LINE_NORMAL) did not correct initial "
                    "plane misalignment in D8 Creo 10 calibration; baseline is not orthogonal."
                )
            constr = {
                "type": "perpendicular",
                "assembly_reference": a_ref,
                "component_reference": b_ref,
                "assembly_side": _datum_default_side(
                    bool(a_meta.get("is_datum")), node.get("assembly_side")
                ),
                "component_side": _datum_default_side(
                    bool(b_meta.get("is_datum")), node.get("component_side")
                ),
                "offset": 0.0,
            }
            if asm_comp is not None:
                constr["assembly_component"] = asm_comp
            _add(3, mov_comp, constr, node_id, mate_type, [asm_side, mov_side])
            continue

        if mate_type == "angle":
            val_rad = node.get("value")
            a_ref, a_meta, a_gap = validate_mate_anchor(
                asm_side.get("anchor"),
                node_id=node_id,
                mate_type=mate_type,
                role="assembly_reference",
            )
            b_ref, b_meta, b_gap = validate_mate_anchor(
                mov_side.get("anchor"),
                node_id=node_id,
                mate_type=mate_type,
                role="component_reference",
            )
            if (
                a_gap
                or b_gap
                or a_ref is None
                or b_ref is None
                or not a_meta
                or not b_meta
                or not is_finite_number(val_rad)
                or a_meta["kind"] not in ("plane", "datum_plane")
                or b_meta["kind"] not in ("plane", "datum_plane")
            ):
                mate_gaps.append(
                    a_gap
                    or b_gap
                    or _make_gap(
                        node_id=node_id,
                        mate_type="angle",
                        stage=4,
                        reason_code="ANGLE_WHITELIST_UNMET",
                        message="Angle mate requires two planar anchors and finite value in radians.",
                        components=[c for c in (asm_comp, mov_comp) if c],
                    )
                )
                continue
            angle_deg = round(math.degrees(float(val_rad)), 6)
            constr = {
                "type": "angle",
                "assembly_reference": a_ref,
                "component_reference": b_ref,
                "assembly_side": _datum_default_side(
                    bool(a_meta.get("is_datum")),
                    node.get("assembly_side"),
                    flipped=bool(a_meta.get("dir_flipped")),
                ),
                "component_side": _datum_default_side(
                    bool(b_meta.get("is_datum")),
                    node.get("component_side"),
                    flipped=bool(b_meta.get("dir_flipped")),
                ),
                "offset": angle_deg,
            }
            if asm_comp is not None:
                constr["assembly_component"] = asm_comp
            _add(4, mov_comp, constr, node_id, mate_type, [asm_side, mov_side])
            continue

        if mate_type == "tangent":
            a_kind = str((asm_side.get("anchor") or {}).get("kind") or "").lower()
            b_kind = str((mov_side.get("anchor") or {}).get("kind") or "").lower()
            valid_kinds = (
                (a_kind in ("plane", "datum_plane") and b_kind == "cylinder")
                or (a_kind == "cylinder" and b_kind in ("plane", "datum_plane"))
                or (a_kind == "cylinder" and b_kind == "cylinder")
            )
            if not valid_kinds:
                mate_gaps.append(
                    _make_gap(
                        node_id=node_id,
                        mate_type="tangent",
                        stage=4,
                        reason_code="TANGENT_WHITELIST_UNMET",
                        message=(
                            f"Tangent mate requires plane-cylinder or cylinder-cylinder anchors, "
                            f"got ({a_kind!r}, {b_kind!r})."
                        ),
                        components=[c for c in (asm_comp, mov_comp) if c],
                    )
                )
                continue
            # D8 live proof: tangent MUST NOT pass coaxial='any'.
            a_ref, a_meta, a_gap = validate_mate_anchor(
                asm_side.get("anchor"),
                node_id=node_id,
                mate_type="tangent",
                role="assembly_reference",
                allow_coaxial_any=False,
                require_cylinder=(a_kind == "cylinder"),
            )
            b_ref, b_meta, b_gap = validate_mate_anchor(
                mov_side.get("anchor"),
                node_id=node_id,
                mate_type="tangent",
                role="component_reference",
                allow_coaxial_any=False,
                require_cylinder=(b_kind == "cylinder"),
            )
            if a_gap or b_gap or a_ref is None or b_ref is None or not a_meta or not b_meta:
                mate_gaps.append(a_gap or b_gap)  # type: ignore[arg-type]
                continue
            constr = {
                "type": "tangent",
                "assembly_reference": a_ref,
                "component_reference": b_ref,
                "assembly_side": _datum_default_side(
                    bool(a_meta.get("is_datum")), node.get("assembly_side")
                ),
                "component_side": _datum_default_side(
                    bool(b_meta.get("is_datum")), node.get("component_side")
                ),
                "offset": 0.0,
            }
            if asm_comp is not None:
                constr["assembly_component"] = asm_comp
            _add(4, mov_comp, constr, node_id, mate_type, [asm_side, mov_side])

    # Build cumulative per-component staged operations, strictly validated via schema.
    cumulative_by_comp: dict[str, list[dict[str, Any]]] = {}
    cumulative_meta_by_comp: dict[str, list[dict[str, Any]]] = {}
    staged_operations: list[dict[str, Any]] = []

    for stage_idx in sorted(STAGE_NAMES):
        comps_in_stage = stage_buckets[stage_idx]
        if not comps_in_stage:
            continue
        stage_name = STAGE_NAMES[stage_idx]
        for comp_label in sorted(comps_in_stage):
            prev = cumulative_by_comp.get(comp_label, [])
            added = comps_in_stage[comp_label]
            combined = list(prev) + list(added)
            if len(combined) > MAX_CONSTRAINTS_PER_COMPONENT:
                mate_gaps.append(
                    _make_gap(
                        node_id=comp_label,
                        mate_type="group_limit",
                        stage=stage_idx,
                        reason_code="CONSTRAINT_GROUP_LIMIT_EXCEEDED",
                        message=(
                            f"Component {comp_label!r} exceeds Creo cap of "
                            f"{MAX_CONSTRAINTS_PER_COMPONENT} constraints ({len(combined)})."
                        ),
                        components=[comp_label],
                    )
                )
                continue
            op: dict[str, Any] = {
                "op": "component_constraints",
                "component": comp_label,
                "constraints": combined,
            }
            if comp_label in lock_components and any(c.get("type") == "lock" for c in combined):
                op["preserve_fixed_pose"] = True
            validate_operations([op])
            cumulative_by_comp[comp_label] = combined
            cumulative_meta_by_comp.setdefault(comp_label, []).extend(
                stage_meta[stage_idx][comp_label]
            )
            staged_operations.append(
                {
                    "stage": stage_idx,
                    "stage_name": stage_name,
                    "component": comp_label,
                    "operation": op,
                    "items": list(stage_meta[stage_idx][comp_label]),
                }
            )

    return MateMappingResult(
        component_stages=stage_buckets,
        staged_operations=staged_operations,
        annotations=annotations,
        mate_gaps=mate_gaps,
        warnings=warnings,
    )


_PRO_SRF_PLANE = 34
_PRO_SRF_CYL = 36


def _point_to_axis_dist(point: list[float], origin: list[float], unit_axis: list[float]) -> float:
    rel = [point[i] - origin[i] for i in range(3)]
    proj = rel[0] * unit_axis[0] + rel[1] * unit_axis[1] + rel[2] * unit_axis[2]
    perp = [rel[i] - proj * unit_axis[i] for i in range(3)]
    return math.sqrt(perp[0] * perp[0] + perp[1] * perp[1] + perp[2] * perp[2])


def enrich_mate_anchors_from_inspections(
    graph: dict[str, Any],
    component_inspections: dict[str, dict[str, Any]],
    *,
    tolerance_mm: float = 0.5,
) -> dict[str, Any]:
    """Return a copy of ``graph`` with incomplete cylinder & plane mate anchors enriched.

    - ``anchor.kind == "cylinder"`` carrying 3D ``near`` (meters) but missing
      ``radius`` or ``dir``/``axis``: matches the nearest ``PRO_SRF_CYL`` (36 /
      ``"cylinder"``) surface in ``component_inspections[component]["surfaces"]``
      whose axis lies within ``tolerance_mm`` of ``near`` (and within ``bbox``
      padded by ``tolerance_mm`` when present).
    - ``anchor.kind == "plane"`` carrying 3D ``near`` (meters) but missing
      ``normal``/``dir``/``axis``: matches the nearest ``PRO_SRF_PLANE`` (34 /
      ``"plane"``) surface whose unbounded plane distance from ``near`` is
      within ``tolerance_mm`` (and within ``bbox`` padded by ``tolerance_mm``
      when present), filling ``anchor["normal"]``.

    Ties break deterministically by ``(round(dist_mm, 9), surface_id)``.
    """
    out = copy.deepcopy(graph)
    nodes = out.get("nodes")
    if not isinstance(nodes, list):
        return out

    tol = float(tolerance_mm)
    for node in nodes:
        if not isinstance(node, dict) or node.get("type") != "mate":
            continue
        sides = node.get("sides")
        if not isinstance(sides, list):
            continue
        for side in sides:
            if not isinstance(side, dict):
                continue
            comp = side.get("component")
            anchor = side.get("anchor")
            if not isinstance(comp, str) or not isinstance(anchor, dict):
                continue
            kind = str(anchor.get("kind") or "").lower()
            if kind not in ("cylinder", "plane"):
                continue
            near = anchor.get("near")
            if not is_vec3(near):
                continue
            insp = component_inspections.get(comp)
            if not isinstance(insp, dict):
                continue
            surfaces = insp.get("surfaces")
            if not isinstance(surfaces, list):
                continue
            mm_scale_raw = insp.get("mm_scale")
            mm_scale = (
                float(mm_scale_raw)
                if is_finite_number(mm_scale_raw) and float(mm_scale_raw) > 0.0
                else 1.0
            )
            near_mm = pt3_m_to_mm([float(c) for c in near])

            if kind == "cylinder":
                has_radius = (
                    is_finite_number(anchor.get("radius")) and float(anchor["radius"]) > 0.0
                )
                raw_dir = anchor.get("dir")
                if raw_dir is None:
                    raw_dir = anchor.get("axis") or anchor.get("normal")
                has_dir = (
                    is_vec3(raw_dir) and normalize_vec3([float(c) for c in raw_dir]) is not None
                )
                if has_radius and has_dir:
                    continue

                candidates: list[tuple[float, int, float, list[float], list[float], Any]] = []
                for surf in surfaces:
                    if not isinstance(surf, dict):
                        continue
                    stype = surf.get("type")
                    if stype != _PRO_SRF_CYL and str(stype or "").lower() != "cylinder":
                        continue
                    raw_axis = surf.get("axis")
                    raw_radius = surf.get("radius")
                    if not is_vec3(raw_axis) or not is_finite_number(raw_radius):
                        continue
                    unit_axis = normalize_vec3([float(c) for c in raw_axis])
                    radius_mm = float(raw_radius) * mm_scale
                    if unit_axis is None or radius_mm <= 0.0:
                        continue

                    if is_vec3(surf.get("axis_midpoint_mm")):
                        axis_origin_mm = [float(c) for c in surf["axis_midpoint_mm"]]
                    elif is_vec3(surf.get("origin")):
                        axis_origin_mm = [float(c) * mm_scale for c in surf["origin"]]
                    else:
                        continue

                    bbox = surf.get("bbox")
                    if (
                        isinstance(bbox, list)
                        and len(bbox) == 2
                        and is_vec3(bbox[0])
                        and is_vec3(bbox[1])
                    ):
                        lo = [float(c) * mm_scale - tol for c in bbox[0]]
                        hi = [float(c) * mm_scale + tol for c in bbox[1]]
                        if not all(lo[i] <= near_mm[i] <= hi[i] for i in range(3)):
                            continue

                    dist_mm = _point_to_axis_dist(near_mm, axis_origin_mm, unit_axis)
                    if dist_mm > tol:
                        continue
                    raw_id = surf.get("id")
                    surf_id = (
                        int(raw_id)
                        if isinstance(raw_id, int) and not isinstance(raw_id, bool)
                        else 2**31 - 1
                    )
                    candidates.append(
                        (dist_mm, surf_id, radius_mm, unit_axis, axis_origin_mm, bbox)
                    )

                if not candidates:
                    continue
                candidates.sort(key=lambda item: (round(item[0], 9), item[1]))
                _, _, best_radius_mm, best_axis, best_origin_mm, best_bbox = candidates[0]
                if not has_radius:
                    anchor["radius"] = best_radius_mm / 1000.0
                if not has_dir:
                    anchor["dir"] = best_axis
                # For tangent mates whose upstream anchor lies on the cylinder axis,
                # derive a deterministic point strictly on the matched cylindrical wall,
                # maximizing separation from any sibling coaxial half-cylinder bbox.
                if str(node.get("mate_type") or "").lower() == "tangent" and not is_vec3(
                    anchor.get("surface_point")
                ):
                    seed = [1.0, 0.0, 0.0] if abs(best_axis[0]) < 0.9 else [0.0, 1.0, 0.0]
                    ux = normalize_vec3(
                        [
                            best_axis[1] * seed[2] - best_axis[2] * seed[1],
                            best_axis[2] * seed[0] - best_axis[0] * seed[2],
                            best_axis[0] * seed[1] - best_axis[1] * seed[0],
                        ]
                    )
                    if ux is not None:
                        vx = normalize_vec3(
                            [
                                best_axis[1] * ux[2] - best_axis[2] * ux[1],
                                best_axis[2] * ux[0] - best_axis[0] * ux[2],
                                best_axis[0] * ux[1] - best_axis[1] * ux[0],
                            ]
                        )
                        dirs = [ux, [-c for c in ux]]
                        if vx is not None:
                            dirs.extend([vx, [-c for c in vx]])
                        _, best_sid, _, _, _, _ = candidates[0]
                        sibling_bboxes = [
                            c[5]
                            for c in candidates
                            if c[1] != best_sid
                            and isinstance(c[5], list)
                            and len(c[5]) == 2
                            and is_vec3(c[5][0])
                            and is_vec3(c[5][1])
                        ]

                        def _pt_to_bbox_dist(pt: list[float], box: list[Any]) -> float:
                            sq = 0.0
                            for i in range(3):
                                lo_i = float(box[0][i]) * mm_scale
                                hi_i = float(box[1][i]) * mm_scale
                                if pt[i] < lo_i:
                                    sq += (lo_i - pt[i]) ** 2
                                elif pt[i] > hi_i:
                                    sq += (pt[i] - hi_i) ** 2
                            return math.sqrt(sq)

                        best_wall = None
                        best_sep = -1.0
                        for dvec in dirs:
                            wp = [best_origin_mm[i] + best_radius_mm * dvec[i] for i in range(3)]
                            if (
                                isinstance(best_bbox, list)
                                and len(best_bbox) == 2
                                and is_vec3(best_bbox[0])
                                and is_vec3(best_bbox[1])
                            ):
                                lo_w = [float(c) * mm_scale - 1e-6 for c in best_bbox[0]]
                                hi_w = [float(c) * mm_scale + 1e-6 for c in best_bbox[1]]
                                if not all(lo_w[i] <= wp[i] <= hi_w[i] for i in range(3)):
                                    continue
                            sep = (
                                min(_pt_to_bbox_dist(wp, sb) for sb in sibling_bboxes)
                                if sibling_bboxes
                                else best_radius_mm
                            )
                            if sep > best_sep:
                                best_sep = sep
                                best_wall = wp
                        if best_wall is not None:
                            anchor["surface_point"] = [best_wall[i] / 1000.0 for i in range(3)]
                continue

            # kind == "plane": fill missing normal from nearest PRO_SRF_PLANE surface.
            raw_norm = anchor.get("normal")
            if raw_norm is None:
                raw_norm = anchor.get("dir") or anchor.get("axis")
            if is_vec3(raw_norm) and normalize_vec3([float(c) for c in raw_norm]) is not None:
                continue

            plane_candidates: list[tuple[float, int, list[float]]] = []
            for surf in surfaces:
                if not isinstance(surf, dict):
                    continue
                stype = surf.get("type")
                if stype != _PRO_SRF_PLANE and str(stype or "").lower() != "plane":
                    continue
                raw_sn = surf.get("normal")
                raw_origin = surf.get("origin")
                if not is_vec3(raw_sn) or not is_vec3(raw_origin):
                    continue
                unit_norm = normalize_vec3([float(c) for c in raw_sn])
                if unit_norm is None:
                    continue
                origin_mm = [float(c) * mm_scale for c in raw_origin]
                bbox = surf.get("bbox")
                if (
                    isinstance(bbox, list)
                    and len(bbox) == 2
                    and is_vec3(bbox[0])
                    and is_vec3(bbox[1])
                ):
                    lo = [float(c) * mm_scale - tol for c in bbox[0]]
                    hi = [float(c) * mm_scale + tol for c in bbox[1]]
                    if not all(lo[i] <= near_mm[i] <= hi[i] for i in range(3)):
                        continue
                dist_mm = abs(sum((near_mm[i] - origin_mm[i]) * unit_norm[i] for i in range(3)))
                if dist_mm > tol:
                    continue
                raw_id = surf.get("id")
                surf_id = (
                    int(raw_id)
                    if isinstance(raw_id, int) and not isinstance(raw_id, bool)
                    else 2**31 - 1
                )
                plane_candidates.append((dist_mm, surf_id, unit_norm))

            if not plane_candidates:
                continue
            plane_candidates.sort(key=lambda item: (round(item[0], 9), item[1]))
            anchor["normal"] = plane_candidates[0][2]
    return out


def enrich_cylinder_anchors_from_inspections(
    graph: dict[str, Any],
    component_inspections: dict[str, dict[str, Any]],
    *,
    tolerance_mm: float = 0.5,
) -> dict[str, Any]:
    """Backward-compatible wrapper around :func:`enrich_mate_anchors_from_inspections`."""
    return enrich_mate_anchors_from_inspections(
        graph, component_inspections, tolerance_mm=tolerance_mm
    )
