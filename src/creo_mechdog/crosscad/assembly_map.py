"""SW -> Creo fixed-pose assembly compiler and pose comparator (MIT).

Implements M3 fixed-pose assembly translation per ``MECHDOG_EXCHANGE_PROFILE.md``
§3.4 (D5) and §4.2:
  - Parses 13-element SW ``component.transform`` tuples (row-major ``R`` by default;
    transposes only when legacy ``rotation_order="column_major"`` is explicitly set).
  - Enforces orthogonality and ``det(R) = +1``; NEVER repairs ``det = -1`` chiral
    reflections (rejects fail-closed with ``CHIRAL_MIRROR_TRANSFORM``).
  - Emits ``assemble_component(placement="fixed", rotation_convention="column")``
    operations validated via ``creo_mechdog.schema.validate_operations()``.
  - Defers ``mate`` nodes in M3 fixed-only mode without emitting constraints.
  - Compares read-back Creo assembly poses, instance counts, and bounding boxes.
"""

from __future__ import annotations

import math
import re
import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import PurePath
from typing import Any

from creo_mechdog.crosscad.profile import (
    ALLOWED_SCHEMA_VERSIONS,
    NODE_ID_RE,
)
from creo_mechdog.crosscad.units import is_finite_number, is_vec3
from creo_mechdog.schema import validate_operations

MODEL_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9_]{0,30}$")
MODEL_ID_RE = re.compile(r"^[a-f0-9]{32}$")

STRICT_ROT_ADMISSION_TOL = 1e-7
PROFILE_ROT_ORTHO_TOL = 1e-5
CHIRAL_DET_TOL = 0.1
SCALE_TOL = 1e-4

# Explicit transliteration for common non-ASCII characters (e.g. Turkish MechDog names).
_EXTRA_TRANSLIT = str.maketrans(
    {
        "ı": "i",
        "İ": "i",
        "ğ": "g",
        "Ğ": "g",
        "ş": "s",
        "Ş": "s",
        "ç": "c",
        "Ç": "c",
        "ö": "o",
        "Ö": "o",
        "ü": "u",
        "Ü": "u",
        "ß": "ss",
    }
)


class AssemblyTransformError(ValueError):
    """Structured rejection for invalid or chiral component transforms."""

    def __init__(self, message: str, *, code: str = "INVALID_TRANSFORM") -> None:
        self.code = code
        super().__init__(message)


class AssemblyCompilationError(ValueError):
    """Fail-closed offline compilation rejection for an assembly graph."""

    def __init__(
        self,
        message: str,
        *,
        code: str = "ASSEMBLY_COMPILATION_REJECTED",
        errors: list[dict[str, Any]] | None = None,
        gaps: list[dict[str, Any]] | None = None,
    ) -> None:
        self.code = code
        self.errors = list(errors or [])
        self.gaps = list(gaps or [])
        self.payload = {
            "status": "rejected",
            "error_code": code,
            "message": message,
            "errors": self.errors,
            "gaps": self.gaps,
            "native_called": False,
        }
        super().__init__(message)


@dataclass(frozen=True)
class ParsedTransform:
    """Validated rigid-body transform satisfying P_parent = R * P_local + T."""

    rotation_matrix_col_vec: list[list[float]]
    translation_mm: list[float]
    scale: float
    determinant: float
    orthogonality_residual: float
    needs_orthonormalize: bool
    source_rotation_order: str


@dataclass(frozen=True)
class CompiledAssemblyFixed:
    """Validated fixed-pose Creo assembly plan compiled from a SW assembly graph."""

    operations: list[dict[str, Any]]
    raw_operations: list[dict[str, Any]]
    component_plan: list[dict[str, Any]]
    deferred_mates: list[dict[str, Any]] = field(default_factory=list)
    warnings: list[dict[str, Any]] = field(default_factory=list)
    assembly_name: str | None = None


def validate_part_key(key: str) -> str:
    """Validate that a part_key / Creo model_name satisfies 1..31 [a-z0-9_]."""
    if not isinstance(key, str) or not MODEL_NAME_RE.match(key):
        raise ValueError(
            f"Invalid part_key/model_name {key!r}: must be 1-31 lowercase ASCII "
            "letters, digits, or underscores starting with a letter or digit."
        )
    return key


def derive_part_key(source_name: str, existing_keys: set[str] | None = None) -> str:
    """Deterministically derive a Creo-safe 1..31 char part_key from a CAD filename."""
    stem = PurePath(source_name).name
    low = stem.lower()
    for ext in (
        ".sldprt",
        ".sldasm",
        ".prt",
        ".asm",
        ".step",
        ".stp",
        ".ir.json",
        ".analysis.json",
    ):
        if low.endswith(ext):
            stem = stem[: len(stem) - len(ext)]
            low = stem.lower()
            break
    if low.endswith("_rebuild"):
        stem = stem[: len(stem) - len("_rebuild")]

    translated = stem.translate(_EXTRA_TRANSLIT)
    ascii_text = unicodedata.normalize("NFKD", translated).encode("ascii", "ignore").decode("ascii")
    slug = re.sub(r"[^a-z0-9]+", "_", ascii_text.lower()).strip("_")
    if not slug:
        slug = "part"
    if not slug[0].isalnum():
        slug = f"p_{slug}"
    base = slug[:31].rstrip("_") or "part"
    if existing_keys is None:
        return base
    if base not in existing_keys:
        existing_keys.add(base)
        return base
    idx = 2
    while True:
        suffix = f"_{idx}"
        cand = f"{base[: 31 - len(suffix)].rstrip('_')}{suffix}"
        if cand not in existing_keys:
            existing_keys.add(cand)
            return cand
        idx += 1


def _det3(m: list[list[float]]) -> float:
    return (
        m[0][0] * (m[1][1] * m[2][2] - m[1][2] * m[2][1])
        - m[0][1] * (m[1][0] * m[2][2] - m[1][2] * m[2][0])
        + m[0][2] * (m[1][0] * m[2][1] - m[1][1] * m[2][0])
    )


def _ortho_residual(m: list[list[float]]) -> float:
    """Return max |R^T * R - I| across all 9 entries."""
    max_err = 0.0
    for i in range(3):
        for j in range(3):
            dot = sum(m[k][i] * m[k][j] for k in range(3))
            target = 1.0 if i == j else 0.0
            err = abs(dot - target)
            if err > max_err:
                max_err = err
    return max_err


def _transpose3(m: list[list[float]]) -> list[list[float]]:
    return [[m[j][i] for j in range(3)] for i in range(3)]


def parse_component_transform(
    transform: Any, *, rotation_order: str | None = None
) -> ParsedTransform:
    """Validate and normalize a 13-element SW component transform tuple (D5).

    Per ``MECHDOG_EXCHANGE_PROFILE.md`` §3.4:
      - Default ``rotation_order="row_major"``: ``t[0:9]`` is row-major ``R``
        such that ``P_parent = R * P_local + T``.
      - Legacy ``rotation_order="column_major"``: transposes ``R`` once.
      - ``t[9:12]`` is translation in meters (converted to mm here).
      - ``t[12]`` is uniform scale (must be ~1.0 for Creo assemblies).
      - Chiral reflections (``det(R) < 0``) are rejected with
        ``CHIRAL_MIRROR_TRANSFORM`` and never repaired.
    """
    order = "row_major" if rotation_order is None else rotation_order
    if order not in ("row_major", "column_major"):
        raise AssemblyTransformError(
            f"Unsupported rotation_order {rotation_order!r}; expected 'row_major' or 'column_major'.",
            code="INVALID_TRANSFORM",
        )
    if not isinstance(transform, list) or len(transform) != 13:
        raise AssemblyTransformError(
            "component.transform must be a 13-element array [r00..r22, tx, ty, tz, scale].",
            code="INVALID_TRANSFORM",
        )
    if any(not is_finite_number(v) for v in transform):
        raise AssemblyTransformError(
            "component.transform must contain 13 finite real numbers (no bool/NaN/Inf).",
            code="INVALID_TRANSFORM",
        )
    vals = [float(v) for v in transform]
    scale = vals[12]
    if scale <= 0.0 or abs(scale - 1.0) > SCALE_TOL:
        raise AssemblyTransformError(
            f"component.transform scale must be 1.0 within {SCALE_TOL} (got {scale:.9g}).",
            code="INVALID_TRANSFORM",
        )
    mat = [
        [vals[0], vals[1], vals[2]],
        [vals[3], vals[4], vals[5]],
        [vals[6], vals[7], vals[8]],
    ]
    if order == "column_major":
        mat = _transpose3(mat)

    det = _det3(mat)
    ortho_res = _ortho_residual(mat)

    if det < 0.0 and abs(det + 1.0) <= CHIRAL_DET_TOL:
        raise AssemblyTransformError(
            f"CHIRAL_MIRROR_TRANSFORM: component rotation matrix has det={det:.9g} "
            "(left-handed reflection). Creo assemblies forbid improper rotations; "
            "create a separate mirrored part instead of repairing the matrix.",
            code="CHIRAL_MIRROR_TRANSFORM",
        )
    if det < 0.0:
        raise AssemblyTransformError(
            f"CHIRAL_MIRROR_TRANSFORM: component rotation matrix has negative det={det:.9g}.",
            code="CHIRAL_MIRROR_TRANSFORM",
        )
    if ortho_res > PROFILE_ROT_ORTHO_TOL:
        raise AssemblyTransformError(
            f"component.transform rotation is not orthogonal (max |R^T*R - I|={ortho_res:.9g} "
            f"> {PROFILE_ROT_ORTHO_TOL}).",
            code="INVALID_TRANSFORM",
        )
    if abs(det - 1.0) > PROFILE_ROT_ORTHO_TOL:
        raise AssemblyTransformError(
            f"component.transform determinant must be +1 within {PROFILE_ROT_ORTHO_TOL} "
            f"(got {det:.9g}).",
            code="INVALID_TRANSFORM",
        )

    translation_mm = [vals[9] * 1000.0, vals[10] * 1000.0, vals[11] * 1000.0]
    return ParsedTransform(
        rotation_matrix_col_vec=mat,
        translation_mm=translation_mm,
        scale=scale,
        determinant=det,
        orthogonality_residual=ortho_res,
        needs_orthonormalize=(ortho_res > STRICT_ROT_ADMISSION_TOL),
        source_rotation_order=order,
    )


def _resolve_part_key(
    source: Any,
    source_to_part_key: Mapping[str, str] | None,
) -> tuple[str | None, str | None]:
    if not isinstance(source, dict):
        return None, "component.source must be an object containing 'part_key' or 'path'."
    raw_key = source.get("part_key")
    if isinstance(raw_key, str) and raw_key.strip():
        return raw_key.strip(), None
    raw_doc_key = source.get("doc_key")
    if isinstance(raw_doc_key, str) and raw_doc_key.strip():
        return raw_doc_key.strip(), None
    raw_path = source.get("path")
    if isinstance(raw_path, str) and raw_path.strip():
        base = PurePath(raw_path).name
        if source_to_part_key is not None:
            if base in source_to_part_key:
                return source_to_part_key[base], None
            if raw_path in source_to_part_key:
                return source_to_part_key[raw_path], None
        return derive_part_key(base), None
    return None, "component.source must specify 'part_key' or 'path'."


def compile_assembly_fixed(
    graph: dict[str, Any],
    part_registry: Mapping[str, Mapping[str, Any]],
    *,
    source_to_part_key: Mapping[str, str] | None = None,
    assembly_name: str | None = None,
) -> CompiledAssemblyFixed:
    """Compile a SW assembly Feature Graph IR to fixed-pose Creo operations (M3).

    Collects all errors and GAPs in a single pass and raises
    ``AssemblyCompilationError`` before emitting any invalid operation.
    ``mate`` nodes are recorded in ``deferred_mates`` (no constraints emitted).
    """
    errors: list[dict[str, Any]] = []
    gaps: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []

    if not isinstance(graph, dict):
        raise AssemblyCompilationError(
            "Assembly graph must be a JSON object.",
            code="INVALID_ASSEMBLY_GRAPH",
            errors=[{"code": "INVALID_ASSEMBLY_GRAPH", "message": "Graph is not a dict."}],
        )

    schema_version = graph.get("schema_version")
    if not isinstance(schema_version, str) or schema_version not in ALLOWED_SCHEMA_VERSIONS:
        errors.append(
            {
                "code": "UNSUPPORTED_SCHEMA_VERSION",
                "message": f"Unsupported schema_version {schema_version!r}; allowed={sorted(ALLOWED_SCHEMA_VERSIONS)}.",
            }
        )
    if graph.get("units") != "meters":
        errors.append(
            {
                "code": "INVALID_UNITS",
                "message": f"Expected units='meters', got {graph.get('units')!r}.",
            }
        )
    nodes = graph.get("nodes")
    if not isinstance(nodes, list) or not nodes:
        errors.append(
            {
                "code": "MISSING_OR_EMPTY_NODES",
                "message": "Assembly graph 'nodes' must be a non-empty array.",
            }
        )
        raise AssemblyCompilationError(
            f"Assembly graph rejected offline ({len(errors)} error(s)).",
            code="ASSEMBLY_COMPILATION_REJECTED",
            errors=errors,
            gaps=gaps,
        )

    seen_ids: set[str] = set()
    seen_mate = False
    raw_ops: list[dict[str, Any]] = []
    component_plan: list[dict[str, Any]] = []
    deferred_mates: list[dict[str, Any]] = []

    for idx, node in enumerate(nodes):
        if not isinstance(node, dict):
            errors.append(
                {"code": "INVALID_NODE", "index": idx, "message": "Node entry must be an object."}
            )
            continue
        nid = node.get("id")
        ntype = node.get("type")
        if not isinstance(nid, str) or not NODE_ID_RE.match(nid):
            errors.append(
                {
                    "code": "INVALID_NODE_ID",
                    "index": idx,
                    "node_id": nid,
                    "message": f"Invalid node id {nid!r}; must match ^[a-z][a-z0-9_]{{0,27}}$.",
                }
            )
            continue
        if nid in seen_ids:
            errors.append(
                {
                    "code": "DUPLICATE_NODE_ID",
                    "index": idx,
                    "node_id": nid,
                    "message": f"Duplicate node id {nid!r}.",
                }
            )
            continue
        seen_ids.add(nid)

        if ntype not in ("component", "mate"):
            errors.append(
                {
                    "code": "MIXED_VOCABULARY",
                    "index": idx,
                    "node_id": nid,
                    "message": f"Assembly graph cannot contain non-assembly node type {ntype!r}.",
                }
            )
            continue

        if ntype == "mate":
            seen_mate = True
            deferred_mates.append(
                {
                    "node_id": nid,
                    "mate_type": node.get("mate_type"),
                    "reason": "M3_FIXED_ONLY_DEFERRED",
                }
            )
            continue

        # ntype == "component"
        if seen_mate:
            errors.append(
                {
                    "code": "COMPONENT_AFTER_MATE",
                    "index": idx,
                    "node_id": nid,
                    "message": "All component nodes must precede mate nodes.",
                }
            )
            continue

        part_key, key_err = _resolve_part_key(node.get("source"), source_to_part_key)
        if key_err or not part_key:
            errors.append(
                {
                    "code": "MISSING_PART_SOURCE",
                    "index": idx,
                    "node_id": nid,
                    "message": key_err or "Missing part source.",
                }
            )
            continue
        try:
            validate_part_key(part_key)
        except ValueError as exc:
            errors.append(
                {
                    "code": "INVALID_PART_KEY",
                    "index": idx,
                    "node_id": nid,
                    "message": str(exc),
                }
            )
            continue

        reg_entry = part_registry.get(part_key)
        if not isinstance(reg_entry, Mapping):
            gaps.append(
                {
                    "node_id": nid,
                    "code": "MISSING_PART_REGISTRATION",
                    "part_key": part_key,
                    "message": f"Part key {part_key!r} is not registered in part_registry.",
                    "hint": "Build and register this part/subassembly before assembling parent.",
                }
            )
            continue
        model_id = reg_entry.get("model_id")
        if not isinstance(model_id, str) or not MODEL_ID_RE.match(model_id):
            errors.append(
                {
                    "code": "INVALID_MODEL_ID",
                    "index": idx,
                    "node_id": nid,
                    "part_key": part_key,
                    "message": f"Registered model_id {model_id!r} for {part_key!r} must be 32-char lowercase hex.",
                }
            )
            continue

        try:
            parsed = parse_component_transform(
                node.get("transform"),
                rotation_order=node.get("rotation_order"),
            )
        except AssemblyTransformError as exc:
            bucket = gaps if exc.code == "CHIRAL_MIRROR_TRANSFORM" else errors
            bucket.append(
                {
                    "node_id": nid,
                    "code": exc.code,
                    "part_key": part_key,
                    "message": str(exc),
                }
            )
            continue

        op_dict: dict[str, Any] = {
            "op": "assemble_component",
            "label": nid,
            "source_model_id": model_id,
            "placement": "fixed",
            "rotation_matrix": parsed.rotation_matrix_col_vec,
            "rotation_convention": "column",
            "translation": parsed.translation_mm,
        }
        if parsed.needs_orthonormalize:
            op_dict["rotation_input"] = "orthonormalize"
            warnings.append(
                {
                    "node_id": nid,
                    "code": "ROTATION_ORTHONORMALIZED",
                    "message": (
                        f"Component {nid!r} rotation residual {parsed.orthogonality_residual:.3e} "
                        "exceeded 1e-7; enabled rotation_input='orthonormalize'."
                    ),
                }
            )
        raw_ops.append(op_dict)
        component_plan.append(
            {
                "node_id": nid,
                "part_key": part_key,
                "model_id": model_id,
                "rotation_matrix_col_vec": parsed.rotation_matrix_col_vec,
                "translation_mm": parsed.translation_mm,
                "source_rotation_order": parsed.source_rotation_order,
                "orthonormalized": parsed.needs_orthonormalize,
            }
        )

    if errors or gaps:
        code = (
            "CHIRAL_MIRROR_TRANSFORM"
            if (not errors and any(g.get("code") == "CHIRAL_MIRROR_TRANSFORM" for g in gaps))
            else ("ASSEMBLY_GAP_REJECTED" if not errors else "ASSEMBLY_COMPILATION_REJECTED")
        )
        raise AssemblyCompilationError(
            f"Assembly graph rejected offline ({len(errors)} error(s), {len(gaps)} gap(s)).",
            code=code,
            errors=errors,
            gaps=gaps,
        )

    validated = validate_operations(raw_ops)
    dumped = [
        dict(op) if isinstance(op, dict) else op.model_dump(exclude_none=True) for op in validated
    ]
    return CompiledAssemblyFixed(
        operations=dumped,
        raw_operations=raw_ops,
        component_plan=component_plan,
        deferred_mates=deferred_mates,
        warnings=warnings,
        assembly_name=assembly_name,
    )


def _unwrap_inspection(inspect_data: dict[str, Any]) -> dict[str, Any]:
    if "components" in inspect_data and isinstance(inspect_data["components"], list):
        return inspect_data
    if isinstance(inspect_data.get("data"), dict):
        data = inspect_data["data"]
        if isinstance(data.get("components"), list) or "bounding_box_mm" in data:
            return data
    if isinstance(inspect_data.get("inspection"), dict):
        return inspect_data["inspection"]
    return inspect_data


def extract_creo_assembly_poses(inspect_data: dict[str, Any]) -> list[dict[str, Any]]:
    """Extract column-vector rotation and mm translation from Creo assembly inspection.

    Creo ``assembly_inspection()`` stores a 4x4 row-vector matrix where
    ``p_parent = p_local * M + T`` (translation in row 3). We transpose the 3x3
    linear block to match D5 column-vector convention ``P_parent = R * P_local + T``.
    """
    inner = _unwrap_inspection(inspect_data)
    raw_comps = inner.get("components")
    if not isinstance(raw_comps, list):
        return []
    out: list[dict[str, Any]] = []
    for item in raw_comps:
        if not isinstance(item, dict):
            continue
        mat = item.get("transform")
        if (
            not isinstance(mat, list)
            or len(mat) != 4
            or any(not isinstance(r, list) or len(r) != 4 for r in mat)
        ):
            out.append(
                {
                    "feature_id": item.get("feature_id"),
                    "model_name": item.get("model_name"),
                    "model_type": item.get("model_type"),
                    "missing": True,
                    "rotation_matrix_col_vec": None,
                    "translation_mm": None,
                }
            )
            continue
        # Transpose 3x3 row-vector block -> column-vector R
        rot_col = [[float(mat[j][i]) for j in range(3)] for i in range(3)]
        trans_mm = [float(mat[3][0]), float(mat[3][1]), float(mat[3][2])]
        out.append(
            {
                "feature_id": item.get("feature_id"),
                "model_name": item.get("model_name"),
                "model_type": item.get("model_type"),
                "packaged": bool(item.get("packaged", False)),
                "underconstrained": bool(item.get("underconstrained", False)),
                "missing": False,
                "rotation_matrix_col_vec": rot_col,
                "translation_mm": trans_mm,
            }
        )
    return out


def extract_creo_assembly_bbox(inspect_data: dict[str, Any]) -> dict[str, Any]:
    """Extract both tight tessellated bbox and OBB-corner bbox from Creo inspection."""
    inner = _unwrap_inspection(inspect_data)
    result: dict[str, Any] = {}
    tight = inner.get("bounding_box_mm")
    if isinstance(tight, dict) and is_vec3(tight.get("min")) and is_vec3(tight.get("max")):
        status = (
            inner.get("bounding_box_status")
            if isinstance(inner.get("bounding_box_status"), dict)
            else {}
        )
        result["tight"] = {
            "min": [float(v) for v in tight["min"]],
            "max": [float(v) for v in tight["max"]],
            "size": [float(v) for v in tight["size"]]
            if is_vec3(tight.get("size"))
            else [float(tight["max"][i]) - float(tight["min"][i]) for i in range(3)],
            "basis": status.get("basis")
            or inner.get("bounding_box_source")
            or "tessellated_solid_union",
        }
    obb = inner.get("obb_corners_bounding_box_mm")
    if isinstance(obb, dict) and is_vec3(obb.get("min")) and is_vec3(obb.get("max")):
        result["obb_corners"] = {
            "min": [float(v) for v in obb["min"]],
            "max": [float(v) for v in obb["max"]],
            "size": [float(v) for v in obb["size"]]
            if is_vec3(obb.get("size"))
            else [float(obb["max"][i]) - float(obb["min"][i]) for i in range(3)],
            "basis": obb.get("basis") or "transformed_component_local_aabb_corners",
        }
    return result


def _rotation_angle_err_deg(r_exp: list[list[float]], r_act: list[list[float]]) -> float:
    # trace(R_exp^T * R_act) = sum_{i,j} R_exp[i][j] * R_act[i][j]
    trace = sum(r_exp[i][j] * r_act[i][j] for i in range(3) for j in range(3))
    cos_theta = min(1.0, max(-1.0, 0.5 * (trace - 1.0)))
    return math.degrees(math.acos(cos_theta))


def compare_assembly_poses(
    expected_components: list[dict[str, Any]],
    creo_components: list[dict[str, Any]],
    *,
    expected_bbox_mm: dict[str, Any] | None = None,
    creo_bbox: dict[str, Any] | None = None,
    rot_tol: float = 1e-5,
    trans_tol_mm: float = 1e-2,
    bbox_tol_mm: float = 5e-2,
    native_executed: bool = False,
    saved_reloaded: bool = False,
) -> dict[str, Any]:
    """Compare expected SW component poses and assembly bbox against Creo readback."""
    base: dict[str, Any] = {
        "native_executed": bool(native_executed),
        "saved_reloaded": bool(saved_reloaded),
        "instance_count_expected": len(expected_components),
        "instance_count_actual": len(creo_components),
        "tolerances": {
            "rot_max_abs": rot_tol,
            "trans_mm": trans_tol_mm,
            "bbox_mm": bbox_tol_mm,
        },
    }

    if not (native_executed and saved_reloaded):
        base.update(
            {
                "verdict": "failed",
                "reason_code": "NOT_SAVED_RELOADED",
                "max_rot_err": None,
                "max_rot_angle_deg": None,
                "max_trans_err_mm": None,
                "bbox_check": None,
                "components": [],
            }
        )
        return base

    if len(creo_components) != len(expected_components):
        base.update(
            {
                "verdict": "failed",
                "reason_code": "INSTANCE_COUNT_MISMATCH",
                "max_rot_err": None,
                "max_rot_angle_deg": None,
                "max_trans_err_mm": None,
                "bbox_check": None,
                "components": [],
            }
        )
        return base

    comp_reports: list[dict[str, Any]] = []
    max_rot_err = 0.0
    max_rot_deg = 0.0
    max_trans_err = 0.0
    any_comp_fail = False

    for exp, act in zip(expected_components, creo_components):
        r_exp = exp["rotation_matrix_col_vec"]
        t_exp = exp["translation_mm"]
        r_act = act.get("rotation_matrix_col_vec")
        t_act = act.get("translation_mm")
        if r_act is None or t_act is None or act.get("missing"):
            any_comp_fail = True
            comp_reports.append(
                {
                    "node_id": exp.get("node_id"),
                    "part_key": exp.get("part_key"),
                    "feature_id": act.get("feature_id"),
                    "status": "MISSING",
                }
            )
            continue
        rot_err = max(abs(r_act[i][j] - r_exp[i][j]) for i in range(3) for j in range(3))
        rot_deg = _rotation_angle_err_deg(r_exp, r_act)
        trans_err = math.sqrt(sum((t_act[i] - t_exp[i]) ** 2 for i in range(3)))
        ok = (rot_err <= rot_tol) and (trans_err <= trans_tol_mm)
        if not ok:
            any_comp_fail = True
        max_rot_err = max(max_rot_err, rot_err)
        max_rot_deg = max(max_rot_deg, rot_deg)
        max_trans_err = max(max_trans_err, trans_err)
        comp_reports.append(
            {
                "node_id": exp.get("node_id"),
                "part_key": exp.get("part_key"),
                "feature_id": act.get("feature_id"),
                "model_name": act.get("model_name"),
                "status": "PASS" if ok else "FAIL",
                "rot_max_abs_err": rot_err,
                "rot_angle_err_deg": rot_deg,
                "trans_err_mm": trans_err,
            }
        )

    bbox_check: dict[str, Any] | None = None
    bbox_ok = True
    if expected_bbox_mm is not None:
        exp_min = expected_bbox_mm.get("min")
        exp_max = expected_bbox_mm.get("max")
        exp_basis = expected_bbox_mm.get("basis", "unknown")
        act_block = None
        if isinstance(creo_bbox, dict):
            if exp_basis == "transformed_component_local_aabb_corners":
                act_block = creo_bbox.get("obb_corners")
            elif "tight" in creo_bbox:
                act_block = creo_bbox["tight"]
            elif "min" in creo_bbox and "max" in creo_bbox:
                act_block = creo_bbox
        if act_block is None or not is_vec3(exp_min) or not is_vec3(exp_max):
            bbox_ok = False
            bbox_check = {
                "status": "UNKNOWN",
                "expected_basis": exp_basis,
                "actual_basis": act_block.get("basis") if isinstance(act_block, dict) else None,
            }
        else:
            per_axis = [
                max(
                    abs(float(act_block["min"][i]) - float(exp_min[i])),
                    abs(float(act_block["max"][i]) - float(exp_max[i])),
                )
                for i in range(3)
            ]
            max_abs = max(per_axis)
            bbox_ok = max_abs <= bbox_tol_mm
            bbox_check = {
                "status": "PASS" if bbox_ok else "FAIL",
                "expected_basis": exp_basis,
                "actual_basis": act_block.get("basis"),
                "expected_min_mm": [float(v) for v in exp_min],
                "expected_max_mm": [float(v) for v in exp_max],
                "actual_min_mm": [float(v) for v in act_block["min"]],
                "actual_max_mm": [float(v) for v in act_block["max"]],
                "per_axis_abs_err_mm": per_axis,
                "max_abs_err_mm": max_abs,
                "tolerance_mm": bbox_tol_mm,
            }

    if any_comp_fail:
        verdict = "failed"
        reason_code: str | None = "COMPONENT_POSE_OUT_OF_TOLERANCE"
    elif not bbox_ok:
        verdict = "failed"
        reason_code = "ASSEMBLY_BBOX_MISMATCH"
    else:
        verdict = "assembly_fixed_pass"
        reason_code = None

    base.update(
        {
            "verdict": verdict,
            "reason_code": reason_code,
            "max_rot_err": max_rot_err,
            "max_rot_angle_deg": max_rot_deg,
            "max_trans_err_mm": max_trans_err,
            "bbox_check": bbox_check,
            "components": comp_reports,
        }
    )
    return base


def _as_vec3_xyz(value: Any) -> list[float] | None:
    if is_vec3(value):
        return [float(value[0]), float(value[1]), float(value[2])]
    if isinstance(value, Mapping):
        x, y, z = value.get("x"), value.get("y"), value.get("z")
        if is_finite_number(x) and is_finite_number(y) and is_finite_number(z):
            return [float(x), float(y), float(z)]
    return None


def _extract_part_mass_props(entry: Any) -> dict[str, Any] | None:
    if not isinstance(entry, Mapping):
        return None
    cg_direct = _as_vec3_xyz(entry.get("cg_m"))
    if is_finite_number(entry.get("volume_m3")) and cg_direct is not None:
        vol = float(entry["volume_m3"])
        mass = float(entry["mass_kg"]) if is_finite_number(entry.get("mass_kg")) else vol * 1000.0
        return {
            "volume_m3": vol,
            "mass_kg": mass,
            "cg_m": cg_direct,
            "density_kg_m3": (
                float(entry["density_kg_m3"])
                if is_finite_number(entry.get("density_kg_m3"))
                else (mass / vol if vol > 0.0 else None)
            ),
        }
    recipe = entry.get("recipe") if isinstance(entry.get("recipe"), Mapping) else entry
    mp = (
        recipe.get("mass_properties")
        if isinstance(recipe.get("mass_properties"), Mapping)
        else None
    )
    if mp is None:
        return None
    vol_raw = mp.get("volume_m3")
    cg_raw = _as_vec3_xyz(mp.get("cg") if mp.get("cg") is not None else mp.get("center_of_mass_m"))
    if not (is_finite_number(vol_raw) and cg_raw is not None):
        return None
    vol = float(vol_raw)
    if is_finite_number(mp.get("mass_kg")) and float(mp["mass_kg"]) > 0.0:
        mass = float(mp["mass_kg"])
    elif is_finite_number(mp.get("density_kg_m3")) and float(mp["density_kg_m3"]) > 0.0:
        mass = vol * float(mp["density_kg_m3"])
    else:
        mass = vol * 1000.0
    dens = (
        float(mp["density_kg_m3"])
        if is_finite_number(mp.get("density_kg_m3"))
        else (mass / vol if vol > 0.0 else None)
    )
    return {
        "volume_m3": vol,
        "mass_kg": mass,
        "cg_m": cg_raw,
        "density_kg_m3": dens,
    }


def _strip_cad_stem(raw_name: str) -> str:
    stem = PurePath(raw_name.replace("\\", "/")).name
    low = stem.lower()
    for ext in (".analysis.json", ".graph.json", ".sldprt", ".sldasm", ".prt", ".asm"):
        if low.endswith(ext):
            stem = stem[: len(stem) - len(ext)]
            low = stem.lower()
    return stem


def audit_assembly_transforms_against_recipe(
    asm_graph: Mapping[str, Any],
    asm_recipe: Mapping[str, Any],
    part_baselines: Mapping[str, Any],
    *,
    cg_tol_m: float = 1e-3,
    vol_rel_tol: float = 1e-2,
) -> dict[str, Any]:
    """Cross-check assembly ``component.transform`` poses against mass-weighted recipe CG.

    Detects two high-risk silent cross-CAD failure modes that volume equality hides:
      - ``TRANSFORM_ROTATION_ORDER_MISMATCH``: row-major vs column-major 9-element matrix
        transposition (e.g. SW ``gen_asm.py`` column-major 13-tuples).
      - ``SUSPECTED_UNCOMPOSED_SUBASSEMBLY_TRANSFORM``: volume closes tightly yet BOTH
        rotation conventions fail CG matching (e.g. flattened leaf translations double-added
        with their parent subassembly origin).
    """
    recipe_obj = (
        asm_recipe.get("recipe") if isinstance(asm_recipe.get("recipe"), Mapping) else asm_recipe
    )
    asm_mp = (
        recipe_obj.get("mass_properties")
        if isinstance(recipe_obj.get("mass_properties"), Mapping)
        else {}
    )
    exp_vol = float(asm_mp["volume_m3"]) if is_finite_number(asm_mp.get("volume_m3")) else None
    exp_cg = _as_vec3_xyz(
        asm_mp.get("cg") if asm_mp.get("cg") is not None else asm_mp.get("center_of_mass_m")
    )

    lookup: dict[str, dict[str, Any]] = {}
    lookup_lower: dict[str, dict[str, Any]] = {}
    for k, v in part_baselines.items():
        if not isinstance(k, str):
            continue
        parsed = _extract_part_mass_props(v)
        if parsed is None:
            continue
        for key in (k, PurePath(k.replace("\\", "/")).name, _strip_cad_stem(k)):
            lookup[key] = parsed
            lookup_lower[key.lower()] = parsed

    total_vol = 0.0
    total_mass = 0.0
    row_cg_num = [0.0, 0.0, 0.0]
    col_cg_num = [0.0, 0.0, 0.0]
    densities: list[float] = []
    matched = 0
    unmatched: list[str] = []

    for node in asm_graph.get("nodes") or []:
        if not isinstance(node, Mapping) or node.get("type") != "component":
            continue
        src = node.get("source")
        raw_ref = ""
        if isinstance(src, Mapping):
            raw_ref = str(src.get("path") or src.get("doc_key") or "")
        elif isinstance(src, str):
            raw_ref = src
        stem = _strip_cad_stem(raw_ref)
        bp = (
            lookup.get(raw_ref)
            or lookup.get(stem)
            or lookup_lower.get(raw_ref.lower())
            or lookup_lower.get(stem.lower())
        )
        t = node.get("transform")
        if (
            bp is None
            or not isinstance(t, list)
            or len(t) != 13
            or any(not is_finite_number(x) for x in t)
        ):
            unmatched.append(str(node.get("id") or raw_ref or "unknown"))
            continue
        vals = [float(x) for x in t]
        tx, ty, tz = vals[9], vals[10], vals[11]
        lx, ly, lz = bp["cg_m"]
        # Row-major R: R[i][j] = vals[3*i + j]
        r_row = [
            vals[0] * lx + vals[1] * ly + vals[2] * lz + tx,
            vals[3] * lx + vals[4] * ly + vals[5] * lz + ty,
            vals[6] * lx + vals[7] * ly + vals[8] * lz + tz,
        ]
        # Column-major R: R[i][j] = vals[3*j + i]
        r_col = [
            vals[0] * lx + vals[3] * ly + vals[6] * lz + tx,
            vals[1] * lx + vals[4] * ly + vals[7] * lz + ty,
            vals[2] * lx + vals[5] * ly + vals[8] * lz + tz,
        ]
        m = bp["mass_kg"]
        total_vol += bp["volume_m3"]
        total_mass += m
        for i in range(3):
            row_cg_num[i] += m * r_row[i]
            col_cg_num[i] += m * r_col[i]
        if bp["density_kg_m3"] is not None:
            densities.append(bp["density_kg_m3"])
        matched += 1

    vol_rel_err = (
        abs(total_vol - exp_vol) / max(abs(exp_vol), 1e-30)
        if (exp_vol is not None and matched > 0)
        else None
    )
    row_cg = [v / total_mass for v in row_cg_num] if total_mass > 0.0 else None
    col_cg = [v / total_mass for v in col_cg_num] if total_mass > 0.0 else None

    def _dist(a: list[float] | None, b: list[float] | None) -> float | None:
        if a is None or b is None:
            return None
        return math.sqrt(sum((a[i] - b[i]) ** 2 for i in range(3)))

    row_err = _dist(row_cg, exp_cg)
    col_err = _dist(col_cg, exp_cg)
    density_non_uniform = len(densities) >= 2 and (max(densities) - min(densities)) > 1e-3 * max(
        abs(d) for d in densities
    )

    diagnostics: list[dict[str, Any]] = []
    recommended_order: str | None = None
    status = "unknown"
    if unmatched:
        diagnostics.append(
            {
                "code": "AUDIT_INCOMPLETE_PART_BASELINES",
                "message": f"{len(unmatched)} component(s) lack matching part baselines or valid 13-element transforms.",
                "unmatched_components": unmatched[:20],
            }
        )
    elif row_err is not None and col_err is not None:
        row_ok = row_err <= cg_tol_m
        col_ok = col_err <= cg_tol_m
        if col_ok and (not row_ok or row_err > max(cg_tol_m, 10.0 * col_err)):
            recommended_order = "column_major"
            status = "mismatch"
            diagnostics.append(
                {
                    "code": "TRANSFORM_ROTATION_ORDER_MISMATCH",
                    "recommended_rotation_order": "column_major",
                    "message": (
                        f"Column-major transform matches mass-weighted CG (err={col_err:.3e} m) "
                        f"whereas row-major deviates by {row_err:.3e} m. Pass rotation_order='column_major' "
                        "(or transpose into rotation_matrix with rotation_convention='column')."
                    ),
                }
            )
        elif row_ok and (not col_ok or col_err > max(cg_tol_m, 10.0 * row_err)):
            recommended_order = "row_major"
            status = "ok"
        elif row_ok and col_ok:
            recommended_order = "symmetric_or_both_ok"
            status = "ok"
        elif vol_rel_err is not None and vol_rel_err <= vol_rel_tol:
            status = "suspect"
            diagnostics.append(
                {
                    "code": "SUSPECTED_UNCOMPOSED_SUBASSEMBLY_TRANSFORM",
                    "message": (
                        f"Assembly volume matches closely (rel_err={vol_rel_err:.3e}), yet BOTH "
                        f"row_major (cg_err={row_err:.3e} m) and column_major (cg_err={col_err:.3e} m) "
                        "fail mass-weighted CG matching. Suspect flattened subassembly leaf transforms "
                        "with double-added parent origin translation."
                    ),
                }
            )
        else:
            status = "mismatch"
            diagnostics.append(
                {
                    "code": "ASSEMBLY_CG_MISMATCH",
                    "message": (
                        f"Both rotation orders exceed CG tolerance {cg_tol_m:.3e} m "
                        f"(row={row_err:.3e} m, col={col_err:.3e} m)."
                    ),
                }
            )

    return {
        "status": status,
        "recommended_rotation_order": recommended_order,
        "matched_components": matched,
        "unmatched_components": unmatched,
        "expected_volume_m3": exp_vol,
        "computed_volume_m3": total_vol if matched else None,
        "volume_rel_error": vol_rel_err,
        "expected_cg_m": exp_cg,
        "row_major_cg_m": row_cg,
        "column_major_cg_m": col_cg,
        "row_major_cg_error_m": row_err,
        "column_major_cg_error_m": col_err,
        "density_non_uniform": density_non_uniform,
        "diagnostics": diagnostics,
    }


def _matmul3(a: list[list[float]], b: list[list[float]]) -> list[list[float]]:
    return [[sum(a[i][k] * b[k][j] for k in range(3)) for j in range(3)] for i in range(3)]


def _matvec3(m: list[list[float]], v: list[float]) -> list[float]:
    return [sum(m[i][k] * v[k] for k in range(3)) for i in range(3)]


def compose_world_instances(
    doc: Mapping[str, Any], *, doc_key: str | None = None
) -> list[dict[str, Any]]:
    """Compose column-vector world poses along every instance path in ``creo-analysis/1``.

    Uses ``P_parent = R * P_local + T`` strictly (meters -> mm applied once per
    local component via ``parse_component_transform``):
      ``R_world = R_parent @ R_local``
      ``T_world_mm = R_parent @ T_local_mm + T_parent_mm``
    """
    payload = doc.get("payload") if isinstance(doc, Mapping) else None
    if not isinstance(payload, Mapping):
        raise ValueError("Invalid creo-analysis/1 document: missing payload.")
    docs = payload.get("documents")
    root_key = doc_key or payload.get("root")
    if not isinstance(docs, Mapping) or not isinstance(root_key, str) or root_key not in docs:
        raise ValueError(f"Root document {root_key!r} not found in payload.documents.")

    eye: list[list[float]] = [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]]
    zero_t: list[float] = [0.0, 0.0, 0.0]
    instances: list[dict[str, Any]] = []

    def _walk(
        cur_key: str,
        parent_r: list[list[float]],
        parent_t_mm: list[float],
        path_prefix: list[str],
        depth: int,
        active: set[str],
    ) -> None:
        if cur_key in active:
            raise ValueError(f"ASSEMBLY_CYCLE_DETECTED: cycle at {cur_key!r}")
        entry = docs.get(cur_key)
        if not isinstance(entry, Mapping):
            raise ValueError(f"Missing document definition {cur_key!r}")
        graph = (
            (entry.get("ir") or {}).get("graph") if isinstance(entry.get("ir"), Mapping) else None
        )
        if not isinstance(graph, Mapping):
            raise ValueError(f"Document {cur_key!r} has ir.graph=null")
        active.add(cur_key)
        try:
            for node in graph.get("nodes") or []:
                if not isinstance(node, Mapping) or node.get("type") != "component":
                    continue
                nid = str(node.get("id") or "")
                src = node.get("source")
                ck = src.get("doc_key") if isinstance(src, Mapping) else None
                if not isinstance(ck, str) or ck not in docs:
                    raise ValueError(
                        f"Component {nid!r} in {cur_key!r} references missing doc_key {ck!r}"
                    )
                parsed = parse_component_transform(
                    node.get("transform"),
                    rotation_order=node.get("rotation_order"),
                )
                r_world = _matmul3(parent_r, parsed.rotation_matrix_col_vec)
                t_rot = _matvec3(parent_r, parsed.translation_mm)
                t_world_mm = [parent_t_mm[i] + t_rot[i] for i in range(3)]
                inst_path = "/".join([*path_prefix, nid])
                child_entry = docs[ck]
                child_kind = str(child_entry.get("kind") or "part")
                instances.append(
                    {
                        "instance_path": inst_path,
                        "doc_key": ck,
                        "kind": child_kind,
                        "parent_doc_key": cur_key,
                        "node_id": nid,
                        "depth": depth,
                        "rotation_matrix_col_vec": r_world,
                        "translation_mm": t_world_mm,
                    }
                )
                if child_kind == "assembly":
                    _walk(ck, r_world, t_world_mm, [*path_prefix, nid], depth + 1, active)
        finally:
            active.discard(cur_key)

    _walk(root_key, eye, zero_t, [root_key], 1, set())
    return instances


def verify_reopened_assembly_instances(
    doc: Mapping[str, Any],
    reopened_inspections: Mapping[str, Any],
    *,
    built_registry: Mapping[str, Mapping[str, Any]],
    trans_tol_mm: float = 0.01,
    rot_deg_tol: float = 0.01,
    saved_reloaded: bool = True,
    require_mates: bool = False,
) -> dict[str, Any]:
    """Verify every instance's definition, revision, and composed world pose after reopen.

    ``reopened_inspections`` may be either a single Creo assembly inspection dict
    (for a 1-level assembly) or a mapping ``{doc_key: inspection_dict}`` covering
    the root and every reachable subassembly.
    """
    payload = doc.get("payload") if isinstance(doc, Mapping) else None
    if not isinstance(payload, Mapping):
        return {"status": "failed", "reason": "INVALID_ANALYSIS_DOC", "instances": []}
    docs = payload.get("documents") or {}
    root_key = str(payload.get("root") or "")
    mates_state = "unverified" if require_mates else "not_requested"

    if not saved_reloaded:
        return {
            "status": "built_unverified",
            "reason": "SAVED_RELOAD_NOT_VERIFIED",
            "root": root_key,
            "mates": mates_state,
            "instances": [],
        }

    # Normalize reopened_inspections into {doc_key: inspection_dict}
    if (
        "components" in reopened_inspections
        or "inspection" in reopened_inspections
        or "data" in reopened_inspections
    ):
        insp_map: dict[str, Mapping[str, Any]] = {root_key: reopened_inspections}
    else:
        insp_map = {str(k): v for k, v in reopened_inspections.items() if isinstance(v, Mapping)}

    expected_all = compose_world_instances(doc, doc_key=root_key)
    eye: list[list[float]] = [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]]
    zero_t: list[float] = [0.0, 0.0, 0.0]

    actual_by_path: dict[str, dict[str, Any]] = {}
    errors: list[dict[str, Any]] = []

    def _walk_actual(
        asm_key: str,
        parent_r: list[list[float]],
        parent_t_mm: list[float],
        path_prefix: list[str],
    ) -> None:
        insp = insp_map.get(asm_key)
        if insp is None:
            errors.append(
                {
                    "code": "MISSING_SUBASSEMBLY_INSPECTION",
                    "doc_key": asm_key,
                    "message": f"Reopened inspection missing for assembly '{asm_key}'.",
                }
            )
            return
        asm_entry = docs.get(asm_key) or {}
        asm_graph = (asm_entry.get("ir") or {}).get("graph") or {}
        exp_nodes = [
            n
            for n in (asm_graph.get("nodes") or [])
            if isinstance(n, Mapping) and n.get("type") == "component"
        ]
        act_comps = extract_creo_assembly_poses(dict(insp))
        if len(act_comps) != len(exp_nodes):
            errors.append(
                {
                    "code": "INSTANCE_COUNT_MISMATCH",
                    "doc_key": asm_key,
                    "expected": len(exp_nodes),
                    "actual": len(act_comps),
                    "message": (
                        f"Assembly '{asm_key}' expected {len(exp_nodes)} components, "
                        f"found {len(act_comps)} after reopen."
                    ),
                }
            )
            return
        for exp_n, act_c in zip(exp_nodes, act_comps):
            nid = str(exp_n.get("id") or "")
            child_key = str(((exp_n.get("source") or {}).get("doc_key")) or "")
            inst_path = "/".join([*path_prefix, nid])
            r_loc = act_c.get("rotation_matrix_col_vec")
            t_loc = act_c.get("translation_mm")
            if r_loc is None or t_loc is None or act_c.get("missing"):
                actual_by_path[inst_path] = {"missing": True, "act": act_c}
                continue
            r_world = _matmul3(parent_r, r_loc)
            t_rot = _matvec3(parent_r, t_loc)
            t_world = [parent_t_mm[i] + t_rot[i] for i in range(3)]
            actual_by_path[inst_path] = {
                "missing": False,
                "rotation_matrix_col_vec": r_world,
                "translation_mm": t_world,
                "model_name": act_c.get("model_name"),
                "model_id": act_c.get("model_id"),
                "revision": act_c.get("revision"),
                "feature_id": act_c.get("feature_id"),
            }
            if str((docs.get(child_key) or {}).get("kind") or "") == "assembly":
                _walk_actual(child_key, r_world, t_world, [*path_prefix, nid])

    _walk_actual(root_key, eye, zero_t, [root_key])

    inst_reports: list[dict[str, Any]] = []
    max_trans_mm = 0.0
    max_rot_deg = 0.0
    failed_count = 0

    for exp in expected_all:
        ipath = exp["instance_path"]
        dk = exp["doc_key"]
        reg = built_registry.get(dk) or {}
        act = actual_by_path.get(ipath)
        if act is None or act.get("missing"):
            failed_count += 1
            inst_reports.append(
                {
                    "instance_path": ipath,
                    "doc_key": dk,
                    "status": "FAIL",
                    "reason": "INSTANCE_MISSING",
                }
            )
            continue

        # Check definition reference identity & revision when provided
        ref_issue: str | None = None
        exp_mname = reg.get("model_name")
        allowed_mnames = reg.get("allowed_model_names")
        act_mname = act.get("model_name")
        if act_mname and isinstance(allowed_mnames, (list, tuple, set)):
            allowed_low = {str(x).lower() for x in allowed_mnames if x}
            if allowed_low and str(act_mname).lower() not in allowed_low:
                ref_issue = (
                    f"INSTANCE_REFERENCE_MISMATCH: model_name={act_mname} not in "
                    f"allowed={sorted(allowed_low)}"
                )
        elif exp_mname and act_mname and str(act_mname).lower() != str(exp_mname).lower():
            ref_issue = (
                f"INSTANCE_REFERENCE_MISMATCH: expected model_name={exp_mname}, got {act_mname}"
            )
        exp_mid = reg.get("model_id")
        act_mid = act.get("model_id")
        if ref_issue is None and exp_mid and act_mid and str(act_mid) != str(exp_mid):
            ref_issue = f"INSTANCE_REFERENCE_MISMATCH: expected model_id={exp_mid}, got {act_mid}"
        exp_rev = reg.get("revision")
        act_rev = act.get("revision")
        if (
            ref_issue is None
            and exp_rev is not None
            and act_rev is not None
            and int(act_rev) != int(exp_rev)
        ):
            ref_issue = f"INSTANCE_REVISION_MISMATCH: expected rev={exp_rev}, got {act_rev}"

        t_err = math.sqrt(
            sum((act["translation_mm"][i] - exp["translation_mm"][i]) ** 2 for i in range(3))
        )
        r_err_deg = _rotation_angle_err_deg(
            exp["rotation_matrix_col_vec"], act["rotation_matrix_col_vec"]
        )
        max_trans_mm = max(max_trans_mm, t_err)
        max_rot_deg = max(max_rot_deg, r_err_deg)
        pose_ok = (t_err <= trans_tol_mm) and (r_err_deg <= rot_deg_tol)
        if ref_issue is not None:
            failed_count += 1
            inst_reports.append(
                {
                    "instance_path": ipath,
                    "doc_key": dk,
                    "status": "FAIL",
                    "reason": ref_issue.split(":", 1)[0],
                    "detail": ref_issue,
                    "trans_err_mm": round(t_err, 6),
                    "rot_angle_err_deg": round(r_err_deg, 6),
                }
            )
        elif not pose_ok:
            failed_count += 1
            inst_reports.append(
                {
                    "instance_path": ipath,
                    "doc_key": dk,
                    "status": "FAIL",
                    "reason": (
                        "INSTANCE_TRANSLATION_OUT_OF_TOLERANCE"
                        if t_err > trans_tol_mm
                        else "INSTANCE_ROTATION_OUT_OF_TOLERANCE"
                    ),
                    "trans_err_mm": round(t_err, 6),
                    "rot_angle_err_deg": round(r_err_deg, 6),
                }
            )
        else:
            inst_reports.append(
                {
                    "instance_path": ipath,
                    "doc_key": dk,
                    "status": "PASS",
                    "reason": None,
                    "model_name": act_mname,
                    "trans_err_mm": round(t_err, 6),
                    "rot_angle_err_deg": round(r_err_deg, 6),
                }
            )

    if errors or failed_count:
        status = "failed"
        reason = errors[0]["code"] if errors else "INSTANCE_VERIFICATION_FAILED"
    else:
        status = "geometry_verified"
        reason = None

    return {
        "status": status,
        "reason": reason,
        "root": root_key,
        "mates": mates_state,
        "instance_count_expected": len(expected_all),
        "instance_count_checked": len(inst_reports),
        "failed_instance_count": failed_count,
        "max_trans_err_mm": round(max_trans_mm, 6),
        "max_rot_angle_err_deg": round(max_rot_deg, 6),
        "tolerances": {"trans_mm": trans_tol_mm, "rot_deg": rot_deg_tol},
        "errors": errors,
        "instances": inst_reports,
    }
