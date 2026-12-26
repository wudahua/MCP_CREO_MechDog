"""Clean-room MechDog Exchange Profile validator and GAP reporter (MIT).

Implements the interoperability contract defined in
``docs/interop/MECHDOG_EXCHANGE_PROFILE.md`` and ``contracts/mapping_matrix.json``
without importing or copying any AGPL source/schema artifacts.
"""

from __future__ import annotations

import functools
import hashlib
import json
import math
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from creo_mechdog.crosscad.units import (
    det3,
    is_finite_number,
    is_positive_number,
    is_vec3,
    vec_dot,
    vec_norm,
)

MATRIX_PATH = Path(__file__).resolve().parents[1] / "contracts" / "mapping_matrix.json"
SURFACE_SCHEMA = "crosscad-ir/1.1"
ALLOWED_SCHEMA_VERSIONS = frozenset({"0.8.0-mechdog-draft", "crosscad-ir/1.0", SURFACE_SCHEMA})
PROFILE_VERSION = "1.1.0"
LEGACY_PROFILE = "1.0.0"
NEW_SURFACES = frozenset({"surface_revolve", "surface_sweep", "surface_offset", "surface_fill"})
MAX_IR_FILE_BYTES = 16 * 1024 * 1024

NODE_ID_RE = re.compile(r"^[a-z][a-z0-9_]{0,27}$")
FRAME_ORTHO_TOL = 1e-6
TRANSFORM_ORTHO_TOL = 1e-5
ZERO_ANCHOR_TOL = 1e-12

CANONICAL_DATUMS = frozenset({"front", "top", "right"})
ASSEMBLY_NODES = frozenset({"component", "mate"})
PATTERN_DIRECTIONS = frozenset({"x", "y", "z"})
EXTRUDE_ENDS = frozenset(
    {
        "blind",
        "through_all",
        "up_to_surface",
        "offset_from_surface",
        "up_to_body",
        "mid_plane",
        "up_to_next",
        "through_all_both",
    }
)
THIN_TYPES = frozenset({"one_direction", "opposite_direction", "mid_plane", "two_direction"})
PROFILE_2D_KINDS = frozenset(
    {
        "rectangle",
        "circle",
        "line",
        "arc",
        "arc_3point",
        "ellipse",
        "spline",
        "slot",
        "slot_arc",
        "point",
    }
)
PROFILE_3D_KINDS = frozenset({"line", "spline", "arc_3point", "point"})
MATE_TYPES = frozenset(
    {
        "coincident",
        "concentric",
        "perpendicular",
        "parallel",
        "tangent",
        "distance",
        "angle",
        "gear",
        "width",
        "lock",
    }
)
ADJACENT_SKETCH_CONSUMERS = frozenset(
    {
        "extrude",
        "revolve",
        "rib",
        "helix",
        "sheet_metal",
        "sketched_bend",
        "surface_revolve",
        "surface_extrude",
    }
)
BODY_PRODUCERS = frozenset({"box", "extrude", "revolve", "sweep", "move_copy_body"})
SURFACE_PRODUCERS = frozenset(
    {
        *NEW_SURFACES,
        "surface_extrude",
        "surface_loft",
        "surface_planar",
        "knit_surface",
        "mirror_body",
        "trim_surface",
        "move_copy_body",
    }
)
FEATURE_PRODUCERS = frozenset(
    {
        *NEW_SURFACES,
        "box",
        "extrude",
        "revolve",
        "sweep",
        "rib",
        "hole",
        "fillet",
        "chamfer",
        "shell",
        "loft",
        "linear_pattern",
        "circular_pattern",
        "curve_pattern",
        "sheet_metal",
        "sketched_bend",
        "mirror",
        "edge_flange",
        "hem",
        "surface_extrude",
        "surface_loft",
        "surface_planar",
        "knit_surface",
        "thicken",
        "mirror_body",
        "combine",
        "trim_surface",
        "move_copy_body",
    }
)
SOLID_OR_SURFACE_PRODUCERS = (
    BODY_PRODUCERS | SURFACE_PRODUCERS | frozenset({"loft", "thicken", "combine"})
)


def default_profile_version(schema_version: str | None) -> str:
    return PROFILE_VERSION if schema_version == SURFACE_SCHEMA else LEGACY_PROFILE


@functools.lru_cache(maxsize=1)
def load_mapping_matrix() -> dict[str, Any]:
    """Load the checked-in MIT mapping matrix indexed by node_type."""
    raw = json.loads(MATRIX_PATH.read_text(encoding="utf-8"))
    by_type = {entry["node_type"]: entry for entry in raw["nodes"]}
    return {
        "matrix_version": raw["matrix_version"],
        "profile_version": raw["profile_version"],
        "ir_schema_versions": list(raw["ir_schema_versions"]),
        "nodes": raw["nodes"],
        "by_type": by_type,
    }


@dataclass
class ProfileReport:
    """Result of one full-pass MechDog Exchange Profile validation."""

    ok: bool
    schema_version: str | None
    profile_version: str
    errors: list[dict[str, Any]] = field(default_factory=list)
    gaps: list[dict[str, Any]] = field(default_factory=list)
    warnings: list[dict[str, Any]] = field(default_factory=list)
    compatibility: list[dict[str, Any]] = field(default_factory=list)


def _reject_json_constant(token: str) -> Any:
    raise ValueError(f"ir_file contains non-finite JSON number {token}; use finite values")


def _no_duplicate_json_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"ir_file has duplicate JSON key {key!r}; repeated keys are rejected")
        result[key] = value
    return result


def load_ir_with_envelope(
    path: str | Path, *, require_absolute: bool = True
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    """Read, hash, and parse a graph JSON, SW ``.analysis.json``, or IR package once.

    Returns ``(graph, raw_parsed_doc, file_record)`` so downstream baseline
    comparators can read both ``ir.graph`` and ``recipe``/``identity`` from a
    single hashed read.

    Extraction priority:
      1. Bare graph JSON (top-level ``nodes`` key present).
      2. Real SW ``.analysis.json`` / ``mechdog-ir-package/1`` envelope
         (top-level ``ir`` key present without top-level ``nodes``):
         - ``ir=None`` -> raises ValueError (no embedded parametric IR).
         - ``ir["graph"]`` dict -> unwraps ``ir["graph"]``.
         - ``ir["graph"]`` None/non-dict -> raises ValueError citing
           ``verification.detail.reason`` when available.
         - ``ir["nodes"]`` present -> uses ``ir`` directly.
      3. Legacy M1 envelope (``artifact["ir"]`` dict, unwrapping nested
         ``artifact["ir"]["graph"]`` when present).
    """
    if not isinstance(path, (str, Path)) or not str(path).strip():
        raise ValueError("ir_file must be a non-empty file path")
    text_path = str(path).strip()
    if text_path.startswith(("\\\\?\\", "\\\\.\\")):
        raise ValueError("ir_file must be a normal local file; device/verbatim paths are refused")
    if text_path.startswith(("\\\\", "//")):
        raise ValueError("ir_file must be a local path; UNC/network paths are refused")
    candidate = Path(text_path)
    if require_absolute and not candidate.is_absolute():
        raise ValueError(
            "ir_file must be an absolute local path; relative paths depend on working directory"
        )
    if not candidate.exists():
        raise ValueError(f"ir_file does not exist: {candidate}")
    if not candidate.is_file():
        raise ValueError(f"ir_file must be a regular file, not a directory: {candidate}")

    raw = candidate.read_bytes()
    if len(raw) > MAX_IR_FILE_BYTES:
        raise ValueError(f"ir_file is {len(raw)} bytes; limit is {MAX_IR_FILE_BYTES} bytes")
    try:
        decoded = raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ValueError(f"ir_file must be UTF-8 text: {exc}") from None
    try:
        parsed = json.loads(
            decoded,
            object_pairs_hook=_no_duplicate_json_keys,
            parse_constant=_reject_json_constant,
        )
    except json.JSONDecodeError as exc:
        raise ValueError(f"ir_file is not valid JSON: {exc}") from None
    if not isinstance(parsed, dict):
        raise ValueError("ir_file top-level JSON must be an object (graph or .analysis.json)")

    source_format = "graph_json"
    graph = parsed
    if parsed.get("schema_version") == "creo-analysis/1":
        from creo_mechdog.crosscad.analysis_doc import extract_graph_from_creo_analysis

        inner_graph, env_meta = extract_graph_from_creo_analysis(parsed)
        record = {
            "path": str(candidate),
            "resolved_path": str(candidate.resolve()),
            "bytes": len(raw),
            "sha256": hashlib.sha256(raw).hexdigest(),
            **env_meta,
        }
        return inner_graph, parsed, record
    if "nodes" in parsed:
        source_format = "graph_json"
        graph = parsed
    elif "ir" in parsed:
        ir_env = parsed.get("ir")
        if ir_env is None:
            raise ValueError("ir_file has ir=null (no parametric Feature Graph IR embedded)")
        if not isinstance(ir_env, dict):
            raise ValueError("ir_file field 'ir' must be a JSON object or null")
        if "graph" in ir_env:
            inner_graph = ir_env.get("graph")
            if isinstance(inner_graph, dict) and isinstance(inner_graph.get("nodes"), list):
                graph = inner_graph
                source_format = (
                    "analysis_json"
                    if ("recipe" in parsed or "out2_recipe" in parsed)
                    else "ir_package_json"
                )
            elif (
                isinstance(parsed.get("out2_recipe"), dict)
                and isinstance(parsed["out2_recipe"].get("graph"), dict)
                and isinstance(parsed["out2_recipe"]["graph"].get("nodes"), list)
            ):
                graph = parsed["out2_recipe"]["graph"]
                source_format = "analysis_json"
            elif isinstance(inner_graph, dict):
                graph = inner_graph
                source_format = (
                    "analysis_json"
                    if ("recipe" in parsed or "out2_recipe" in parsed)
                    else "ir_package_json"
                )
            else:
                verif = (
                    ir_env.get("verification")
                    if isinstance(ir_env.get("verification"), dict)
                    else {}
                )
                detail = verif.get("detail") if isinstance(verif.get("detail"), dict) else {}
                reason = detail.get("reason") or verif.get("status") or "missing_graph"
                raise ValueError(f"ir_file envelope has no valid ir.graph (reason: {reason})")
        elif "nodes" in ir_env:
            graph = ir_env
            source_format = "analysis_json"
        else:
            raise ValueError("ir_file field 'ir' contains neither 'graph' nor 'nodes'")
    elif isinstance(parsed.get("out2_recipe"), dict) and isinstance(
        parsed["out2_recipe"].get("graph"), dict
    ):
        graph = parsed["out2_recipe"]["graph"]
        source_format = "analysis_json"
    else:
        artifact = parsed.get("artifact")
        if isinstance(artifact, dict) and isinstance(artifact.get("ir"), dict):
            art_ir = artifact["ir"]
            if "graph" in art_ir:
                inner_graph = art_ir.get("graph")
                if not isinstance(inner_graph, dict):
                    raise ValueError("ir_file artifact.ir.graph is missing or not a JSON object")
                graph = inner_graph
            else:
                graph = art_ir
            source_format = "analysis_json"

    normalized_sv: dict[str, str] | None = None
    if (
        source_format in ("analysis_json", "ir_package_json")
        and graph.get("schema_version") == "0.8.0-draft"
    ):
        graph = dict(graph)
        graph["schema_version"] = "0.8.0-mechdog-draft"
        normalized_sv = {"from": "0.8.0-draft", "to": "0.8.0-mechdog-draft"}

    record = {
        "path": str(candidate),
        "resolved_path": str(candidate.resolve()),
        "bytes": len(raw),
        "sha256": hashlib.sha256(raw).hexdigest(),
        "source_format": source_format,
    }
    if normalized_sv is not None:
        record["normalized_schema_version"] = normalized_sv
    if "nodes" in graph:
        baseline_path = locate_sibling_baseline(candidate)
        if baseline_path is not None:
            record["baseline_path"] = str(baseline_path.resolve())
            record["baseline_sha256"] = hashlib.sha256(baseline_path.read_bytes()).hexdigest()
        package_schema = _detect_package_schema(candidate)
        if package_schema is not None:
            record["package_schema"] = package_schema
        source_cad = _detect_source_cad(graph, candidate, baseline_path)
        if source_cad is not None:
            record["source_cad"] = source_cad
    return graph, parsed, record


def locate_sibling_baseline(ir_path: Path) -> Path | None:
    """Locate ``<key>.baseline.json`` next to ``parts/<key>.ir.json`` (crosscad-package/1)."""
    name = ir_path.name
    if name.endswith(".ir.json"):
        candidate = ir_path.with_name(name[: -len(".ir.json")] + ".baseline.json")
    elif name.endswith(".json"):
        candidate = ir_path.with_name(name[: -len(".json")] + ".baseline.json")
    else:
        candidate = ir_path.with_name(name + ".baseline.json")
    return candidate if candidate.is_file() else None


def _detect_source_cad(
    graph: dict[str, Any], ir_path: Path, baseline_path: Path | None
) -> str | None:
    """Detect ``source_cad`` from graph root, sibling baseline, or package manifest."""
    raw = graph.get("source_cad")
    if isinstance(raw, str) and raw.strip():
        return raw.strip()
    if baseline_path is not None:
        try:
            baseline = json.loads(baseline_path.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            baseline = None
        if isinstance(baseline, dict):
            b_src = baseline.get("source_cad")
            if isinstance(b_src, str) and b_src.strip():
                return b_src.strip()
    for manifest_path in (
        ir_path.parent / "manifest.json",
        ir_path.parent.parent / "manifest.json",
    ):
        if not manifest_path.is_file():
            continue
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            continue
        if isinstance(manifest, dict):
            m_src = manifest.get("source_cad")
            if isinstance(m_src, str) and m_src.strip():
                return m_src.strip()
    return None


def _detect_package_schema(ir_path: Path) -> str | None:
    """Best-effort check of a nearby manifest.json for ``crosscad-package/1``."""
    for manifest_path in (
        ir_path.parent / "manifest.json",
        ir_path.parent.parent / "manifest.json",
    ):
        if not manifest_path.is_file():
            continue
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            continue
        if isinstance(manifest, dict) and isinstance(manifest.get("package_schema"), str):
            return manifest["package_schema"]
    return None


def load_ir_document(
    path: str | Path, *, require_absolute: bool = True
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Read, hash, and parse a graph JSON or SW ``.analysis.json`` file once."""
    graph, _parsed, record = load_ir_with_envelope(path, require_absolute=require_absolute)
    return graph, record


def _issue(
    bucket: list[dict[str, Any]],
    *,
    code: str,
    path: str,
    message: str,
    node_id: str | None = None,
    hint: str | None = None,
) -> None:
    entry: dict[str, Any] = {"code": code, "path": path, "message": message}
    if node_id is not None:
        entry["node_id"] = node_id
    if hint is not None:
        entry["hint"] = hint
    bucket.append(entry)


def _check_anchor(
    anchor: Any,
    *,
    path: str,
    node_id: str | None,
    errors: list[dict[str, Any]],
    gaps: list[dict[str, Any]],
    coord_key: str = "near",
) -> None:
    if not isinstance(anchor, dict):
        return
    if anchor.get("anchor_unresolved") is True:
        _issue(
            gaps,
            code="ANCHOR_UNRESOLVED",
            path=path,
            node_id=node_id,
            message=str(anchor.get("reason") or "Anchor is marked unresolved."),
            hint="Re-sample the edge/face anchor on the source model or patch the graph before retrying.",
        )
    is_circle = anchor.get("kind") == "circle" or "center" in anchor or "center_mm" in anchor
    if is_circle and anchor.get(coord_key) is None:
        if "center_mm" in anchor:
            if not is_vec3(anchor.get("center_mm")):
                _issue(
                    errors,
                    code="INVALID_NUMBER",
                    path=f"{path}.center_mm",
                    node_id=node_id,
                    message="Circle anchor 'center_mm' must be 3 finite numbers in mm.",
                )
        elif "center" in anchor:
            if not is_vec3(anchor.get("center")):
                _issue(
                    errors,
                    code="INVALID_NUMBER",
                    path=f"{path}.center",
                    node_id=node_id,
                    message="Circle anchor 'center' must be 3 finite numbers in meters.",
                )
        else:
            _issue(
                errors,
                code="MISSING_REQUIRED_FIELD",
                path=f"{path}.center",
                node_id=node_id,
                message="Circle anchor requires 'center' (m) or 'center_mm' (mm).",
            )
        if "radius_mm" in anchor and not is_positive_number(anchor.get("radius_mm")):
            _issue(
                errors,
                code="INVALID_NUMBER",
                path=f"{path}.radius_mm",
                node_id=node_id,
                message="Circle anchor 'radius_mm' must be > 0.",
            )
        if "radius" in anchor and not is_positive_number(anchor.get("radius")):
            _issue(
                errors,
                code="INVALID_NUMBER",
                path=f"{path}.radius",
                node_id=node_id,
                message="Circle anchor 'radius' must be > 0 (meters).",
            )
        if "axis" in anchor:
            ax = anchor.get("axis")
            if not is_vec3(ax) or vec_norm(ax) <= 1e-12:
                _issue(
                    errors,
                    code="INVALID_NUMBER",
                    path=f"{path}.axis",
                    node_id=node_id,
                    message="Circle anchor 'axis' must be a non-zero 3D vector.",
                )
        return
    pt = anchor.get(coord_key)
    if pt is None:
        return
    if not is_vec3(pt):
        _issue(
            errors,
            code="INVALID_NUMBER",
            path=f"{path}.{coord_key}",
            node_id=node_id,
            message=f"Anchor '{coord_key}' must be 3 finite numbers in meters.",
        )
        return
    if vec_norm(pt) <= ZERO_ANCHOR_TOL and anchor.get("origin_anchor_verified") is not True:
        _issue(
            errors,
            code="FAKE_ZERO_ANCHOR",
            path=f"{path}.{coord_key}",
            node_id=node_id,
            message="Anchor coordinate [0,0,0] is forbidden unless origin_anchor_verified=true.",
            hint=(
                "Provide a non-origin interior sample point, or for a verified symmetric/planar "
                "face centered at the world origin explicitly set origin_anchor_verified=true."
            ),
        )


def _check_frame(
    frame: Any,
    *,
    path: str,
    node_id: str | None,
    errors: list[dict[str, Any]],
) -> bool:
    if not isinstance(frame, dict):
        _issue(
            errors,
            code="INVALID_SKETCH_FRAME",
            path=path,
            node_id=node_id,
            message="sketch.frame must be an object with origin, xdir, and ydir.",
        )
        return False
    for key in ("origin", "xdir", "ydir"):
        if not is_vec3(frame.get(key)):
            _issue(
                errors,
                code="INVALID_SKETCH_FRAME",
                path=f"{path}.{key}",
                node_id=node_id,
                message=f"frame.{key} must be 3 finite numbers.",
            )
            return False
    xdir = frame["xdir"]
    ydir = frame["ydir"]
    nx = vec_norm(xdir)
    ny = vec_norm(ydir)
    dot_xy = vec_dot(xdir, ydir)
    ok = True
    if abs(nx - 1.0) > FRAME_ORTHO_TOL:
        _issue(
            errors,
            code="INVALID_SKETCH_FRAME",
            path=f"{path}.xdir",
            node_id=node_id,
            message=f"frame.xdir must be a unit vector (norm={nx:.9f}).",
        )
        ok = False
    if abs(ny - 1.0) > FRAME_ORTHO_TOL:
        _issue(
            errors,
            code="INVALID_SKETCH_FRAME",
            path=f"{path}.ydir",
            node_id=node_id,
            message=f"frame.ydir must be a unit vector (norm={ny:.9f}).",
        )
        ok = False
    if abs(dot_xy) > FRAME_ORTHO_TOL:
        _issue(
            errors,
            code="INVALID_SKETCH_FRAME",
            path=path,
            node_id=node_id,
            message=f"frame.xdir and frame.ydir must be orthogonal (dot={dot_xy:.9e}).",
        )
        ok = False
    return ok


def _check_frame_ref_consistency(
    frame: dict[str, Any],
    ref: Any,
    *,
    path: str,
    node_id: str | None,
    warnings: list[dict[str, Any]],
) -> None:
    if not isinstance(ref, dict):
        return
    datum = ref.get("datum")
    # BUG-358: match canonical SW/Creo Y-up datum normals in refs_map.DATUM_TO_NORMAL_VEC
    # (front = XY / +Z, top = XZ / +Y, right = YZ / +X).
    expected_normals = {
        "front": [0.0, 0.0, 1.0],
        "top": [0.0, 1.0, 0.0],
        "right": [1.0, 0.0, 0.0],
    }
    if datum not in expected_normals:
        return
    xdir, ydir = frame["xdir"], frame["ydir"]
    normal = [
        xdir[1] * ydir[2] - xdir[2] * ydir[1],
        xdir[2] * ydir[0] - xdir[0] * ydir[2],
        xdir[0] * ydir[1] - xdir[1] * ydir[0],
    ]
    align = abs(vec_dot(normal, expected_normals[datum]))
    if align < 1.0 - 1e-3:
        _issue(
            warnings,
            code="FRAME_REF_CONFLICT",
            path=path,
            node_id=node_id,
            message=(
                f"sketch.frame normal conflicts with ref.datum={datum!r}; "
                "per D4, sketch.frame is authoritative and ref is audit-only."
            ),
        )


def _check_profile_2d(
    profile: Any,
    *,
    path: str,
    node_id: str | None,
    errors: list[dict[str, Any]],
    gaps: list[dict[str, Any]],
) -> None:
    if not isinstance(profile, list) or not profile:
        _issue(
            errors,
            code="MISSING_REQUIRED_FIELD",
            path=path,
            node_id=node_id,
            message="sketch.profile must be a non-empty array of primitives.",
        )
        return
    for idx, prim in enumerate(profile):
        ppath = f"{path}[{idx}]"
        if not isinstance(prim, dict):
            _issue(
                errors,
                code="INVALID_PROFILE_PRIMITIVE",
                path=ppath,
                node_id=node_id,
                message="Profile primitive must be an object.",
            )
            continue
        kind = prim.get("kind")
        if kind not in PROFILE_2D_KINDS:
            _issue(
                errors,
                code="INVALID_PROFILE_PRIMITIVE",
                path=f"{ppath}.kind",
                node_id=node_id,
                message=f"Unsupported 2D profile primitive kind: {kind!r}.",
            )
            continue
        if prim.get("construction") is not None and not isinstance(prim.get("construction"), bool):
            _issue(
                errors,
                code="INVALID_FIELD_TYPE",
                path=f"{ppath}.construction",
                node_id=node_id,
                message="construction must be a boolean.",
            )
        if kind == "rectangle":
            for k in ("width", "height"):
                if not is_positive_number(prim.get(k)):
                    _issue(
                        errors,
                        code="INVALID_PROFILE_PRIMITIVE",
                        path=f"{ppath}.{k}",
                        node_id=node_id,
                        message=f"rectangle.{k} must be > 0 (meters).",
                    )
            for k in ("cx", "cy"):
                if prim.get(k) is not None and not is_finite_number(prim.get(k)):
                    _issue(
                        errors,
                        code="INVALID_PROFILE_PRIMITIVE",
                        path=f"{ppath}.{k}",
                        node_id=node_id,
                        message=f"rectangle.{k} must be a finite number.",
                    )
        elif kind == "circle":
            # Align with source-side normalize_crosscad_ir: diameter takes precedence when
            # present; otherwise accept radius (meters) and derive diameter = 2 * radius.
            if prim.get("diameter") is not None:
                if not is_positive_number(prim.get("diameter")):
                    _issue(
                        errors,
                        code="INVALID_PROFILE_PRIMITIVE",
                        path=f"{ppath}.diameter",
                        node_id=node_id,
                        message="circle.diameter must be > 0 (meters).",
                    )
            elif not is_positive_number(prim.get("radius")):
                _issue(
                    errors,
                    code="INVALID_PROFILE_PRIMITIVE",
                    path=f"{ppath}.radius",
                    node_id=node_id,
                    message="circle requires diameter > 0 or radius > 0 (meters).",
                )
            for k in ("cx", "cy"):
                if prim.get(k) is not None and not is_finite_number(prim.get(k)):
                    _issue(
                        errors,
                        code="INVALID_PROFILE_PRIMITIVE",
                        path=f"{ppath}.{k}",
                        node_id=node_id,
                        message=f"circle.{k} must be a finite number.",
                    )
        elif kind == "line":
            for k in ("x1", "y1", "x2", "y2"):
                if not is_finite_number(prim.get(k)):
                    _issue(
                        errors,
                        code="INVALID_PROFILE_PRIMITIVE",
                        path=f"{ppath}.{k}",
                        node_id=node_id,
                        message=f"line.{k} must be a finite number.",
                    )
        elif kind == "arc":
            for k in ("cx", "cy", "x1", "y1", "x2", "y2"):
                if not is_finite_number(prim.get(k)):
                    _issue(
                        errors,
                        code="INVALID_PROFILE_PRIMITIVE",
                        path=f"{ppath}.{k}",
                        node_id=node_id,
                        message=f"arc.{k} must be a finite number.",
                    )
            if prim.get("dir") not in (1, -1) or isinstance(prim.get("dir"), bool):
                _issue(
                    errors,
                    code="INVALID_PROFILE_PRIMITIVE",
                    path=f"{ppath}.dir",
                    node_id=node_id,
                    message="arc.dir must be strict integer 1 (CCW) or -1 (CW).",
                )
        elif kind == "arc_3point":
            for k in ("x1", "y1", "xm", "ym", "x2", "y2"):
                if not is_finite_number(prim.get(k)):
                    _issue(
                        errors,
                        code="INVALID_PROFILE_PRIMITIVE",
                        path=f"{ppath}.{k}",
                        node_id=node_id,
                        message=f"arc_3point.{k} must be a finite number.",
                    )
        elif kind == "ellipse":
            for k in ("cx", "cy", "x1", "y1", "x2", "y2"):
                if not is_finite_number(prim.get(k)):
                    _issue(
                        errors,
                        code="INVALID_PROFILE_PRIMITIVE",
                        path=f"{ppath}.{k}",
                        node_id=node_id,
                        message=f"ellipse.{k} must be a finite number.",
                    )
        elif kind == "slot":
            for k in ("x1", "y1", "x2", "y2"):
                if not is_finite_number(prim.get(k)):
                    _issue(
                        errors,
                        code="INVALID_PROFILE_PRIMITIVE",
                        path=f"{ppath}.{k}",
                        node_id=node_id,
                        message=f"slot.{k} must be a finite number.",
                    )
            if not is_positive_number(prim.get("width")):
                _issue(
                    errors,
                    code="INVALID_PROFILE_PRIMITIVE",
                    path=f"{ppath}.width",
                    node_id=node_id,
                    message="slot.width must be > 0 (meters).",
                )
        elif kind == "slot_arc":
            for k in ("x1", "y1", "xm", "ym", "x2", "y2"):
                if not is_finite_number(prim.get(k)):
                    _issue(
                        errors,
                        code="INVALID_PROFILE_PRIMITIVE",
                        path=f"{ppath}.{k}",
                        node_id=node_id,
                        message=f"slot_arc.{k} must be a finite number.",
                    )
            if not is_positive_number(prim.get("width")):
                _issue(
                    errors,
                    code="INVALID_PROFILE_PRIMITIVE",
                    path=f"{ppath}.width",
                    node_id=node_id,
                    message="slot_arc.width must be > 0 (meters).",
                )
        elif kind == "spline":
            has_deg_or_order = prim.get("degree") is not None or (
                isinstance(prim.get("order"), int)
                and not isinstance(prim.get("order"), bool)
                and prim["order"] >= 2
            )
            has_nurbs = (
                prim.get("control_points") is not None
                and prim.get("knots") is not None
                and has_deg_or_order
            )
            has_pts = prim.get("points") is not None
            if not (has_nurbs or has_pts):
                _issue(
                    errors,
                    code="INVALID_PROFILE_PRIMITIVE",
                    path=ppath,
                    node_id=node_id,
                    message="spline requires either NURBS triplet (control_points/knots/degree|order) or points.",
                )
            if has_pts:
                pts = prim.get("points")
                if (
                    not isinstance(pts, list)
                    or len(pts) < 4
                    or len(pts) % 2 != 0
                    or not all(is_finite_number(v) for v in pts)
                ):
                    _issue(
                        errors,
                        code="INVALID_PROFILE_PRIMITIVE",
                        path=f"{ppath}.points",
                        node_id=node_id,
                        message="spline.points must be a flat even-length numeric list (>= 4).",
                    )
            if prim.get("closed") is True and prim.get("periodic") is not True:
                _issue(
                    gaps,
                    code="GAP_PERIODIC_SPLINE",
                    path=f"{ppath}.closed",
                    node_id=node_id,
                    message="Closed periodic spline is not directly supported in v1.",
                    hint="Split into open clamped B-spline segments, or pass periodic=true with NURBS control_points/knots.",
                )
        elif kind == "point":
            for k in ("x", "y"):
                if not is_finite_number(prim.get(k)):
                    _issue(
                        errors,
                        code="INVALID_PROFILE_PRIMITIVE",
                        path=f"{ppath}.{k}",
                        node_id=node_id,
                        message=f"point.{k} must be a finite number.",
                    )


def _check_transform_13(
    tr: Any,
    rot_order: Any,
    *,
    path: str,
    node_id: str | None,
    errors: list[dict[str, Any]],
) -> None:
    if not isinstance(tr, list) or len(tr) != 13 or not all(is_finite_number(v) for v in tr):
        _issue(
            errors,
            code="INVALID_TRANSFORM",
            path=path,
            node_id=node_id,
            message="component.transform must be 13 finite numbers.",
        )
        return
    if rot_order is not None and rot_order not in ("row_major", "column_major"):
        _issue(
            errors,
            code="INVALID_ENUM",
            path=path,
            node_id=node_id,
            message=f"Unsupported rotation_order: {rot_order!r}.",
        )
        return
    vals = [float(v) for v in tr]
    if rot_order == "column_major":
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
    for i in range(3):
        for j in range(3):
            expected = 1.0 if i == j else 0.0
            dot_col = r[0][i] * r[0][j] + r[1][i] * r[1][j] + r[2][i] * r[2][j]
            if abs(dot_col - expected) > TRANSFORM_ORTHO_TOL:
                _issue(
                    errors,
                    code="INVALID_TRANSFORM",
                    path=path,
                    node_id=node_id,
                    message="Rotation matrix is not orthonormal.",
                )
                return
    det = det3(r)
    if abs(det - 1.0) > TRANSFORM_ORTHO_TOL:
        _issue(
            errors,
            code="INVALID_TRANSFORM",
            path=path,
            node_id=node_id,
            message=f"Rotation matrix determinant must be +1 (got {det:.6f}).",
        )
    if vals[12] <= 0.0:
        _issue(
            errors,
            code="INVALID_TRANSFORM",
            path=path,
            node_id=node_id,
            message=f"Transform scale factor must be positive (got {vals[12]}).",
        )


def _check_ref(
    ref_id: Any,
    *,
    seen: dict[str, str],
    all_positions: dict[str, int],
    pos: int,
    allowed_types: frozenset[str],
    allow_external_refs: bool,
    path: str,
    node_id: str | None,
    errors: list[dict[str, Any]],
) -> None:
    if not isinstance(ref_id, str) or not ref_id:
        _issue(
            errors,
            code="MISSING_REQUIRED_FIELD",
            path=path,
            node_id=node_id,
            message="Reference node id must be a non-empty string.",
        )
        return
    if ref_id not in seen:
        if allow_external_refs and ref_id not in all_positions:
            return
        _issue(
            errors,
            code="FORWARD_OR_UNKNOWN_REF",
            path=path,
            node_id=node_id,
            message=f"Node '{ref_id}' is not declared earlier in tree order (index {pos}).",
        )
        return
    if seen[ref_id] not in allowed_types:
        _issue(
            errors,
            code="INVALID_REF_TYPE",
            path=path,
            node_id=node_id,
            message=f"Node '{ref_id}' has type '{seen[ref_id]}', expected {sorted(allowed_types)}.",
        )


def _check_thin(
    node: dict[str, Any],
    *,
    path: str,
    node_id: str | None,
    errors: list[dict[str, Any]],
) -> None:
    thin = node.get("thin")
    if thin is None or thin is False:
        return
    if not isinstance(thin, bool):
        _issue(
            errors,
            code="INVALID_FIELD_TYPE",
            path=f"{path}.thin",
            node_id=node_id,
            message="thin must be a boolean.",
        )
        return
    ttype = node.get("thin_type", "one_direction")
    if ttype not in THIN_TYPES:
        _issue(
            errors,
            code="INVALID_ENUM",
            path=f"{path}.thin_type",
            node_id=node_id,
            message=f"Unsupported thin_type {ttype!r}.",
        )
    if not is_positive_number(node.get("thin_thickness")):
        _issue(
            errors,
            code="MISSING_REQUIRED_FIELD",
            path=f"{path}.thin_thickness",
            node_id=node_id,
            message="thin=true requires positive thin_thickness (meters).",
        )
    if ttype == "two_direction" and not is_positive_number(node.get("thin_thickness2")):
        _issue(
            errors,
            code="MISSING_REQUIRED_FIELD",
            path=f"{path}.thin_thickness2",
            node_id=node_id,
            message="thin_type='two_direction' requires positive thin_thickness2 (meters).",
        )


def _base_origin_is_interior(nodes: list[Any], face: Any) -> bool:
    """Prove the origin lies strictly inside the sole rectangular boss's back face."""
    if not isinstance(face, dict) or face != {"near": [0, 0, 0], "normal": [0, 0, -1]}:
        return False
    if not all(isinstance(n, dict) for n in nodes[:4]):
        return False
    sk, boss, second, target = nodes[:4]
    if (
        sk.get("type") != "sketch"
        or second.get("type") != "sketch"
        or target.get("end") != "up_to_surface"
        or target.get("sketch") != second.get("id")
        or boss.get("type") != "extrude"
        or boss.get("operation") != "boss"
        or boss.get("end") != "blind"
        or boss.get("sketch") != sk.get("id")
        or set(boss) - {"type", "operation", "end", "sketch", "depth", "id", "reversed"}
        or boss.get("reversed")
        or not is_positive_number(boss.get("depth"))
    ):
        return False
    for sketch, z in ((sk, 0), (second, boss["depth"])):
        if sketch.get("frame") != {"origin": [0, 0, z], "xdir": [1, 0, 0], "ydir": [0, 1, 0]}:
            return False
    if not isinstance(sk.get("profile"), list):
        return False
    edges = set()
    for e in sk["profile"]:
        if not isinstance(e, dict):
            return False
        if e.get("construction"):
            continue
        if e.get("kind") != "line" or not all(
            is_finite_number(e.get(k)) for k in ("x1", "y1", "x2", "y2")
        ):
            return False
        a, b = (e["x1"], e["y1"]), (e["x2"], e["y2"])
        if a == b or (a[0] != b[0] and a[1] != b[1]) or frozenset((a, b)) in edges:
            return False
        edges.add(frozenset((a, b)))
    corners = set().union(*edges)
    return len(edges) == len(corners) == 4 and all(
        len(values) == 2 and min(values) < -1e-5 and max(values) > 1e-5
        for values in ({p[0] for p in corners}, {p[1] for p in corners})
    )


_CANONICAL_DATUM_FRAMES: dict[str, tuple[list[float], list[float], int]] = {
    "front": ([1.0, 0.0, 0.0], [0.0, 1.0, 0.0], 2),
    "top": ([1.0, 0.0, 0.0], [0.0, 0.0, -1.0], 1),
    "right": ([0.0, 0.0, -1.0], [0.0, 1.0, 0.0], 0),
}


def infer_datum_frame(ref: Any) -> dict[str, Any] | None:
    """Return the canonical Y-up meter-space frame for a datum-only sketch ref.

    Returns ``None`` for face/plane anchors, missing/unknown datum names, or
    non-finite offsets so non-datum sketches remain fail-closed.
    """
    if not isinstance(ref, dict):
        return None
    if ref.get("face") is not None or ref.get("plane") is not None:
        return None
    datum = ref.get("datum")
    if datum not in _CANONICAL_DATUM_FRAMES:
        return None
    raw_offset = ref.get("offset", 0.0)
    if raw_offset is None:
        offset = 0.0
    elif is_finite_number(raw_offset):
        offset = float(raw_offset)
    else:
        return None
    xdir, ydir, axis_idx = _CANONICAL_DATUM_FRAMES[datum]
    origin = [0.0, 0.0, 0.0]
    origin[axis_idx] = offset
    return {"origin": origin, "xdir": list(xdir), "ydir": list(ydir)}


def validate_profile(
    graph: Any,
    *,
    allow_external_refs: bool = False,
    infer_missing_datum_frames: bool = False,
) -> ProfileReport:
    """Validate a SW Feature Graph IR document against the MechDog Exchange Profile."""
    matrix = load_mapping_matrix()
    by_type: dict[str, dict[str, Any]] = matrix["by_type"]
    registered_types = frozenset(by_type.keys())

    errors: list[dict[str, Any]] = []
    gaps: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []
    compatibility: list[dict[str, Any]] = []

    if not isinstance(graph, dict):
        _issue(
            errors, code="INVALID_ROOT", path="$", message="Root document must be a JSON object."
        )
        return ProfileReport(
            ok=False,
            schema_version=None,
            profile_version=PROFILE_VERSION,
            errors=errors,
            gaps=gaps,
            warnings=warnings,
            compatibility=compatibility,
        )

    sv = graph.get("schema_version")
    if not isinstance(sv, str) or not sv.strip():
        _issue(
            errors,
            code="MISSING_SCHEMA_VERSION",
            path="$.schema_version",
            message="schema_version is required.",
        )
        schema_version = None
    elif sv not in ALLOWED_SCHEMA_VERSIONS:
        _issue(
            errors,
            code="UNSUPPORTED_SCHEMA_VERSION",
            path="$.schema_version",
            message=f"schema_version {sv!r} is not in allowlist {sorted(ALLOWED_SCHEMA_VERSIONS)}.",
        )
        schema_version = sv
    else:
        schema_version = sv

    pv = graph.get("profile_version", default_profile_version(schema_version))
    if pv not in (LEGACY_PROFILE, PROFILE_VERSION) or (
        schema_version == SURFACE_SCHEMA and pv != PROFILE_VERSION
    ):
        _issue(
            errors,
            code="INVALID_PROFILE_VERSION",
            path="$.profile_version",
            message="Use Profile 1.0.0 or 1.1.0. crosscad-ir/1.1 requires 1.1.0.",
        )
    profile_version = pv if isinstance(pv, str) else default_profile_version(schema_version)

    if graph.get("units") != "meters":
        _issue(
            errors,
            code="INVALID_UNITS",
            path="$.units",
            message=f"units must be 'meters' (got {graph.get('units')!r}).",
        )

    if graph.get("prefer_plane") is not None and not isinstance(graph.get("prefer_plane"), bool):
        _issue(
            errors,
            code="INVALID_FIELD_TYPE",
            path="$.prefer_plane",
            message="prefer_plane must be a boolean when present.",
        )

    if graph.get("source_cad") is not None and not isinstance(graph.get("source_cad"), str):
        _issue(
            errors,
            code="INVALID_FIELD_TYPE",
            path="$.source_cad",
            message="source_cad must be a string when present.",
        )

    basis = graph.get("extrude_direction_basis")
    if basis is not None and basis not in ("sketch_frame", "canonical_datum"):
        _issue(
            errors,
            code="INVALID_ENUM",
            path="$.extrude_direction_basis",
            message=(
                f"extrude_direction_basis must be 'sketch_frame' or 'canonical_datum' "
                f"(got {basis!r})."
            ),
        )

    nodes = graph.get("nodes")
    if not isinstance(nodes, list) or not nodes:
        _issue(
            errors,
            code="MISSING_OR_EMPTY_NODES",
            path="$.nodes",
            message="nodes must be a non-empty array.",
        )
        return ProfileReport(
            ok=False,
            schema_version=schema_version,
            profile_version=profile_version,
            errors=errors,
            gaps=gaps,
            warnings=warnings,
            compatibility=compatibility,
        )

    domains: set[str] = set()
    all_positions: dict[str, int] = {}
    for pos, node in enumerate(nodes):
        if isinstance(node, dict):
            nt = node.get("type")
            if isinstance(nt, str) and nt in registered_types:
                domains.add("assembly" if nt in ASSEMBLY_NODES else "part")
            nid_raw = node.get("id")
            if isinstance(nid_raw, str) and nid_raw not in all_positions:
                all_positions[nid_raw] = pos
    if len(domains) > 1:
        _issue(
            errors,
            code="MIXED_VOCABULARY",
            path="$.nodes",
            message="Part and assembly node types must not mix in one graph.",
        )

    material = graph.get("material")
    if material is not None:
        if (
            not isinstance(material, dict)
            or not isinstance(material.get("name"), str)
            or not material.get("name")
        ):
            _issue(
                errors,
                code="INVALID_MATERIAL",
                path="$.material",
                message="material must be an object with a non-empty 'name'.",
            )
        elif "assembly" in domains:
            _issue(
                errors,
                code="MATERIAL_IN_ASSEMBLY",
                path="$.material",
                message="material is only valid on part graphs.",
            )

    seen: dict[str, str] = {}
    seen_mate = False

    for pos, node in enumerate(nodes):
        npath = f"$.nodes[{pos}]"
        if not isinstance(node, dict):
            _issue(errors, code="INVALID_FIELD_TYPE", path=npath, message="Node must be an object.")
            continue

        nid = node.get("id")
        if not isinstance(nid, str) or not NODE_ID_RE.match(nid):
            _issue(
                errors,
                code="INVALID_NODE_ID",
                path=f"{npath}.id",
                node_id=str(nid) if nid is not None else None,
                message=f"Node id {nid!r} must match ^[a-z][a-z0-9_]{{0,27}}$.",
            )
            nid_key = None
        elif nid in seen:
            _issue(
                errors,
                code="DUPLICATE_NODE_ID",
                path=f"{npath}.id",
                node_id=nid,
                message=f"Duplicate node id '{nid}'.",
            )
            nid_key = None
        else:
            nid_key = nid

        node_err_start = len(errors)
        node_gap_start = len(gaps)

        if node.get("anchor_unresolved") is True:
            _issue(
                gaps,
                code="ANCHOR_UNRESOLVED",
                path=npath,
                node_id=nid_key,
                message=str(node.get("reason") or "Node carries anchor_unresolved=true."),
                hint="Re-sample unresolved anchor(s) in the source CAD model or patch the graph.",
            )

        ntype = node.get("type")
        if not isinstance(ntype, str) or ntype not in registered_types:
            _issue(
                errors,
                code="UNKNOWN_NODE_TYPE",
                path=f"{npath}.type",
                node_id=nid_key,
                message=f"Unknown node type {ntype!r}.",
            )
            compatibility.append(
                {
                    "node_id": nid_key or str(nid),
                    "node_type": ntype,
                    "tier": "UNKNOWN",
                    "status": "error",
                    "reason_code": "UNKNOWN_NODE_TYPE",
                    "hint": "Use a node type registered in mapping_matrix.json.",
                }
            )
            if nid_key:
                seen[nid_key] = str(ntype)
            continue

        meta = by_type[ntype]

        if ntype in NEW_SURFACES and profile_version != PROFILE_VERSION:
            _issue(
                gaps,
                code="GAP_EXT_PRECONDITION_FAILED",
                node_id=nid_key,
                path=npath,
                message=f"{ntype} requires Profile 1.1.0.",
                hint="Opt into crosscad-ir/1.1 or declare profile_version=1.1.0.",
            )

        if ntype in ADJACENT_SKETCH_CONSUMERS:
            sk_id = node.get("sketch")
            _check_ref(
                sk_id,
                seen=seen,
                all_positions=all_positions,
                pos=pos,
                allowed_types=frozenset({"sketch"}),
                allow_external_refs=allow_external_refs,
                path=f"{npath}.sketch",
                node_id=nid_key,
                errors=errors,
            )
            prev_id = (
                nodes[pos - 1].get("id") if pos > 0 and isinstance(nodes[pos - 1], dict) else None
            )
            if isinstance(sk_id, str) and sk_id in seen and prev_id != sk_id:
                _issue(
                    errors,
                    code="SKETCH_NOT_PRECEDING",
                    path=f"{npath}.sketch",
                    node_id=nid_key,
                    message=f"Node '{ntype}' must immediately follow its sketch '{sk_id}'.",
                )

        if ntype == "sketch":
            _check_profile_2d(
                node.get("profile"),
                path=f"{npath}.profile",
                node_id=nid_key,
                errors=errors,
                gaps=gaps,
            )
            frame = node.get("frame")
            if frame is None and isinstance(node.get("ref"), dict):
                frame = node["ref"].get("frame")
            if frame is None and infer_missing_datum_frames:
                inferred = infer_datum_frame(node.get("ref"))
                if inferred is not None:
                    frame = inferred
                    ref_dict = node["ref"]
                    offset_m = float(ref_dict.get("offset") or 0.0)
                    warnings.append(
                        {
                            "code": "CROSSCAD_SKETCH_FRAME_INFERRED",
                            "node_id": nid_key,
                            "datum": ref_dict.get("datum"),
                            "offset_m": offset_m,
                            "frame": inferred,
                            "message": (
                                f"Sketch '{nid_key}' omitted frame; inferred canonical Y-up "
                                f"datum frame from ref.datum='{ref_dict.get('datum')}' "
                                f"(offset={offset_m} m)."
                            ),
                        }
                    )
            if frame is None:
                _issue(
                    errors,
                    code="MISSING_SKETCH_FRAME",
                    path=f"{npath}.frame",
                    node_id=nid_key,
                    message="sketch.frame {origin, xdir, ydir} is mandatory.",
                    hint=(
                        "Provide explicit orthonormal meter-space frame vectors matching the SW "
                        "datum plane (front: xdir=[1,0,0], ydir=[0,1,0], origin=[0,0,offset]; "
                        "top: xdir=[1,0,0], ydir=[0,0,-1], origin=[0,offset,0]; "
                        "right: xdir=[0,0,-1], ydir=[0,1,0], origin=[offset,0,0])."
                    ),
                )
            elif _check_frame(frame, path=f"{npath}.frame", node_id=nid_key, errors=errors):
                _check_frame_ref_consistency(
                    frame,
                    node.get("ref"),
                    path=f"{npath}.frame",
                    node_id=nid_key,
                    warnings=warnings,
                )
            if isinstance(node.get("ref"), dict) and node["ref"].get("face") is not None:
                _check_anchor(
                    node["ref"]["face"],
                    path=f"{npath}.ref.face",
                    node_id=nid_key,
                    errors=errors,
                    gaps=gaps,
                )
            # FEAT-235: optional design-intent layer (sketch_mode, constraints[], dimensions[])
            if node.get("sketch_mode") is not None:
                if node["sketch_mode"] not in (
                    "geometry_first",
                    "design_intent",
                    "hybrid",
                    "profile_only",
                ):
                    _issue(
                        errors,
                        code="INVALID_ENUM",
                        path=f"{npath}.sketch_mode",
                        node_id=nid_key,
                        message=(
                            f"sketch.sketch_mode {node['sketch_mode']!r} must be one of "
                            "'geometry_first', 'design_intent', 'hybrid', 'profile_only'."
                        ),
                    )
            if node.get("constraints") is not None:
                if not isinstance(node["constraints"], list):
                    _issue(
                        errors,
                        code="INVALID_FIELD_TYPE",
                        path=f"{npath}.constraints",
                        node_id=nid_key,
                        message="sketch.constraints must be an array.",
                    )
                else:
                    for cidx, constr in enumerate(node["constraints"]):
                        if not isinstance(constr, dict) or not isinstance(constr.get("type"), str):
                            _issue(
                                errors,
                                code="INVALID_FIELD_TYPE",
                                path=f"{npath}.constraints[{cidx}]",
                                node_id=nid_key,
                                message="Each sketch constraint must be an object with string 'type'.",
                            )
            if node.get("dimensions") is not None:
                if not isinstance(node["dimensions"], list):
                    _issue(
                        errors,
                        code="INVALID_FIELD_TYPE",
                        path=f"{npath}.dimensions",
                        node_id=nid_key,
                        message="sketch.dimensions must be an array.",
                    )
                else:
                    for didx, dim in enumerate(node["dimensions"]):
                        if (
                            not isinstance(dim, dict)
                            or not isinstance(dim.get("type"), str)
                            or not is_finite_number(dim.get("value"))
                        ):
                            _issue(
                                errors,
                                code="INVALID_FIELD_TYPE",
                                path=f"{npath}.dimensions[{didx}]",
                                node_id=nid_key,
                                message=(
                                    "Each sketch dimension must be an object with string 'type' "
                                    "and finite numeric 'value' (meters/radians)."
                                ),
                            )

        elif ntype == "box":
            for k in ("width", "depth", "height"):
                if not is_positive_number(node.get(k)):
                    _issue(
                        errors,
                        code="MISSING_REQUIRED_FIELD",
                        path=f"{npath}.{k}",
                        node_id=nid_key,
                        message=f"box.{k} must be > 0 (meters).",
                    )
            if isinstance(node.get("ref"), dict) and node["ref"].get("face") is not None:
                _check_anchor(
                    node["ref"]["face"],
                    path=f"{npath}.ref.face",
                    node_id=nid_key,
                    errors=errors,
                    gaps=gaps,
                )

        elif ntype == "extrude":
            op = node.get("operation")
            if op not in ("boss", "cut"):
                _issue(
                    errors,
                    code="INVALID_ENUM",
                    path=f"{npath}.operation",
                    node_id=nid_key,
                    message=f"extrude.operation must be 'boss' or 'cut' (got {op!r}).",
                )
            if node.get("both_sides") is not None and not isinstance(node.get("both_sides"), bool):
                _issue(
                    errors,
                    code="INVALID_FIELD_TYPE",
                    path=f"{npath}.both_sides",
                    node_id=nid_key,
                    message="extrude.both_sides must be a boolean when present.",
                )
            end = node.get("end")
            if end is not None and end not in EXTRUDE_ENDS:
                _issue(
                    errors,
                    code="INVALID_ENUM",
                    path=f"{npath}.end",
                    node_id=nid_key,
                    message=f"Unsupported extrude end {end!r}.",
                )
            if end == "mid_plane" and not is_positive_number(node.get("depth")):
                _issue(
                    errors,
                    code="MISSING_REQUIRED_FIELD",
                    path=f"{npath}.depth",
                    node_id=nid_key,
                    message="mid_plane extrude requires positive total depth (meters).",
                )
            if end in (None, "blind"):
                is_through = node.get("through") is True or node.get("depth") in (
                    "through_all",
                    "through",
                )
                if not is_through and not is_positive_number(node.get("depth")):
                    _issue(
                        errors,
                        code="MISSING_REQUIRED_FIELD",
                        path=f"{npath}.depth",
                        node_id=nid_key,
                        message="extrude requires positive depth (meters) or through.",
                    )
            da = node.get("draft_angle")
            if da is not None and not (is_finite_number(da) and 0.0 <= float(da) < math.pi / 2.0):
                _issue(
                    errors,
                    code="INVALID_ANGLE_RANGE",
                    path=f"{npath}.draft_angle",
                    node_id=nid_key,
                    message="draft_angle must be in [0, pi/2) radians.",
                )
            if isinstance(node.get("up_to"), dict) and node["up_to"].get("face") is not None:
                face = node["up_to"]["face"]
                if pos == 3 and _base_origin_is_interior(nodes, face):
                    face = dict(face, origin_anchor_verified=True)
                _check_anchor(
                    face,
                    path=f"{npath}.up_to.face",
                    node_id=nid_key,
                    errors=errors,
                    gaps=gaps,
                )
            if isinstance(node.get("region_anchors"), list):
                for ai, ra in enumerate(node["region_anchors"]):
                    if not isinstance(ra, dict):
                        _issue(
                            errors,
                            code="INVALID_FIELD_TYPE",
                            path=f"{npath}.region_anchors[{ai}]",
                            node_id=nid_key,
                            message="region_anchors entry must be an object.",
                        )
                        continue
                    is_interior = any(k in ra for k in ("point_2d", "point_3d", "near")) and not (
                        "center" in ra and "edge_count" in ra and "perimeter" in ra
                    )
                    if is_interior:
                        if "point_2d" in ra and ra["point_2d"] is not None:
                            p2 = ra["point_2d"]
                            if not (
                                isinstance(p2, list)
                                and len(p2) == 2
                                and is_finite_number(p2[0])
                                and is_finite_number(p2[1])
                            ):
                                _issue(
                                    errors,
                                    code="INVALID_NUMBER",
                                    path=f"{npath}.region_anchors[{ai}].point_2d",
                                    node_id=nid_key,
                                    message="region_anchor 'point_2d' must be 2 finite numbers.",
                                )
                        for p3k in ("point_3d", "near"):
                            if p3k in ra and ra[p3k] is not None and not is_vec3(ra[p3k]):
                                _issue(
                                    errors,
                                    code="INVALID_NUMBER",
                                    path=f"{npath}.region_anchors[{ai}].{p3k}",
                                    node_id=nid_key,
                                    message=f"region_anchor '{p3k}' must be 3 finite numbers.",
                                )
                        if isinstance(ra.get("excluded_regions"), list):
                            for ei, ex in enumerate(ra["excluded_regions"]):
                                if not isinstance(ex, dict):
                                    _issue(
                                        errors,
                                        code="INVALID_FIELD_TYPE",
                                        path=f"{npath}.region_anchors[{ai}].excluded_regions[{ei}]",
                                        node_id=nid_key,
                                        message="excluded_regions entry must be an object.",
                                    )
                                    continue
                                if "point_2d" in ex and ex["point_2d"] is not None:
                                    ep2 = ex["point_2d"]
                                    if not (
                                        isinstance(ep2, list)
                                        and len(ep2) == 2
                                        and is_finite_number(ep2[0])
                                        and is_finite_number(ep2[1])
                                    ):
                                        _issue(
                                            errors,
                                            code="INVALID_NUMBER",
                                            path=(
                                                f"{npath}.region_anchors[{ai}]"
                                                f".excluded_regions[{ei}].point_2d"
                                            ),
                                            node_id=nid_key,
                                            message="excluded point_2d must be 2 finite numbers.",
                                        )
                                for p3k in ("point_3d", "near"):
                                    if p3k in ex and ex[p3k] is not None and not is_vec3(ex[p3k]):
                                        _issue(
                                            errors,
                                            code="INVALID_NUMBER",
                                            path=(
                                                f"{npath}.region_anchors[{ai}]"
                                                f".excluded_regions[{ei}].{p3k}"
                                            ),
                                            node_id=nid_key,
                                            message=f"excluded '{p3k}' must be 3 finite numbers.",
                                        )
                    else:
                        ck = "center" if "center" in ra else "near"
                        _check_anchor(
                            ra,
                            path=f"{npath}.region_anchors[{ai}]",
                            node_id=nid_key,
                            errors=errors,
                            gaps=gaps,
                            coord_key=ck,
                        )
            _check_thin(node, path=npath, node_id=nid_key, errors=errors)

        elif ntype == "revolve":
            axis = node.get("axis")
            axis_ref = node.get("axis_ref")
            if axis is not None and axis_ref is not None:
                _issue(
                    errors,
                    code="MUTUALLY_EXCLUSIVE_FIELDS",
                    path=npath,
                    node_id=nid_key,
                    message="revolve axis and axis_ref are mutually exclusive.",
                )
            elif axis_ref is None:
                if not isinstance(axis, dict) or not all(
                    is_finite_number(axis.get(k)) for k in ("x1", "y1", "x2", "y2")
                ):
                    _issue(
                        errors,
                        code="MISSING_REQUIRED_FIELD",
                        path=f"{npath}.axis",
                        node_id=nid_key,
                        message="revolve requires axis {x1,y1,x2,y2} or axis_ref.",
                    )
                elif axis["x1"] == axis["x2"] and axis["y1"] == axis["y2"]:
                    _issue(
                        errors,
                        code="INVALID_FIELD_TYPE",
                        path=f"{npath}.axis",
                        node_id=nid_key,
                        message="revolve axis endpoints must not coincide.",
                    )
            for ak in ("angle", "angle2"):
                ang = node.get(ak)
                if ang is not None and not is_positive_number(ang):
                    _issue(
                        errors,
                        code="INVALID_ANGLE_RANGE",
                        path=f"{npath}.{ak}",
                        node_id=nid_key,
                        message=f"revolve.{ak} must be > 0 radians.",
                    )
            _check_thin(node, path=npath, node_id=nid_key, errors=errors)

        elif ntype == "fillet":
            if node.get("mode") == "full_round":
                fsets = node.get("face_sets")
                if not isinstance(fsets, list) or len(fsets) != 3:
                    _issue(
                        errors,
                        code="MISSING_REQUIRED_FIELD",
                        path=f"{npath}.face_sets",
                        node_id=nid_key,
                        message="full_round fillet requires 3 face_sets.",
                    )
                else:
                    for si, fset in enumerate(fsets):
                        if isinstance(fset, list):
                            for fi, fa in enumerate(fset):
                                _check_anchor(
                                    fa,
                                    path=f"{npath}.face_sets[{si}][{fi}]",
                                    node_id=nid_key,
                                    errors=errors,
                                    gaps=gaps,
                                )
            else:
                if not is_positive_number(node.get("radius")):
                    _issue(
                        errors,
                        code="MISSING_REQUIRED_FIELD",
                        path=f"{npath}.radius",
                        node_id=nid_key,
                        message="fillet.radius must be > 0 (meters).",
                    )
                if isinstance(node.get("edges"), list):
                    for ei, edge in enumerate(node["edges"]):
                        _check_anchor(
                            edge,
                            path=f"{npath}.edges[{ei}]",
                            node_id=nid_key,
                            errors=errors,
                            gaps=gaps,
                        )
                cond = node.get("edge_conditions")
                if isinstance(cond, dict):
                    _check_anchor(
                        cond,
                        path=f"{npath}.edge_conditions",
                        node_id=nid_key,
                        errors=errors,
                        gaps=gaps,
                    )
                    if isinstance(cond.get("face"), dict):
                        _check_anchor(
                            cond["face"],
                            path=f"{npath}.edge_conditions.face",
                            node_id=nid_key,
                            errors=errors,
                            gaps=gaps,
                        )

        elif ntype == "chamfer":
            ctype = node.get("chamfer_type", "distance_angle")
            if ctype not in ("distance_angle", "distance_distance"):
                _issue(
                    errors,
                    code="INVALID_ENUM",
                    path=f"{npath}.chamfer_type",
                    node_id=nid_key,
                    message=f"Unsupported chamfer_type {ctype!r}.",
                )
            if not is_positive_number(node.get("distance")):
                _issue(
                    errors,
                    code="MISSING_REQUIRED_FIELD",
                    path=f"{npath}.distance",
                    node_id=nid_key,
                    message="chamfer.distance must be > 0 (meters).",
                )
            if ctype == "distance_distance":
                if not is_positive_number(node.get("distance2")):
                    _issue(
                        errors,
                        code="MISSING_REQUIRED_FIELD",
                        path=f"{npath}.distance2",
                        node_id=nid_key,
                        message="distance_distance chamfer requires distance2 > 0 (meters).",
                    )
            else:
                ang = node.get("angle")
                if ang is not None and not is_positive_number(ang):
                    _issue(
                        errors,
                        code="INVALID_ANGLE_RANGE",
                        path=f"{npath}.angle",
                        node_id=nid_key,
                        message="chamfer.angle must be > 0 radians.",
                    )
            if isinstance(node.get("edges"), list):
                for ei, edge in enumerate(node["edges"]):
                    _check_anchor(
                        edge,
                        path=f"{npath}.edges[{ei}]",
                        node_id=nid_key,
                        errors=errors,
                        gaps=gaps,
                    )
            cond = node.get("edge_conditions")
            if isinstance(cond, dict):
                _check_anchor(
                    cond,
                    path=f"{npath}.edge_conditions",
                    node_id=nid_key,
                    errors=errors,
                    gaps=gaps,
                )
                if isinstance(cond.get("face"), dict):
                    _check_anchor(
                        cond["face"],
                        path=f"{npath}.edge_conditions.face",
                        node_id=nid_key,
                        errors=errors,
                        gaps=gaps,
                    )

        elif ntype == "hole":
            if not is_positive_number(node.get("diameter")):
                _issue(
                    errors,
                    code="MISSING_REQUIRED_FIELD",
                    path=f"{npath}.diameter",
                    node_id=nid_key,
                    message="hole.diameter must be > 0 (meters).",
                )
            if node.get("point") is not None:
                if not is_vec3(node.get("point")):
                    _issue(
                        errors,
                        code="INVALID_NUMBER",
                        path=f"{npath}.point",
                        node_id=nid_key,
                        message="hole.point must be 3 finite numbers (meters).",
                    )
                ax = node.get("axis")
                if not is_vec3(ax) or vec_norm(ax) <= ZERO_ANCHOR_TOL:
                    _issue(
                        errors,
                        code="INVALID_NUMBER",
                        path=f"{npath}.axis",
                        node_id=nid_key,
                        message="hole.axis must be a non-zero 3D vector.",
                    )
                if node.get("through") is not True and not is_positive_number(node.get("depth")):
                    _issue(
                        errors,
                        code="MISSING_REQUIRED_FIELD",
                        path=f"{npath}.depth",
                        node_id=nid_key,
                        message="3D hole requires through=true or positive depth (meters).",
                    )
            elif isinstance(node.get("on"), dict):
                on = node["on"]
                if on.get("face") is not None:
                    _check_anchor(
                        on["face"],
                        path=f"{npath}.on.face",
                        node_id=nid_key,
                        errors=errors,
                        gaps=gaps,
                    )
                elif on.get("datum") not in CANONICAL_DATUMS:
                    _issue(
                        errors,
                        code="INVALID_ENUM",
                        path=f"{npath}.on.datum",
                        node_id=nid_key,
                        message="hole.on.datum must be one of front/top/right.",
                    )
                ctr = node.get("center")
                if not (
                    isinstance(ctr, list)
                    and len(ctr) == 2
                    and all(is_finite_number(v) for v in ctr)
                ):
                    _issue(
                        errors,
                        code="MISSING_REQUIRED_FIELD",
                        path=f"{npath}.center",
                        node_id=nid_key,
                        message="planar hole requires center [cx, cy] (meters).",
                    )
                if node.get("through") is not True and not is_positive_number(node.get("depth")):
                    _issue(
                        errors,
                        code="MISSING_REQUIRED_FIELD",
                        path=f"{npath}.depth",
                        node_id=nid_key,
                        message="planar hole requires through=true or positive depth (meters).",
                    )
            elif isinstance(node.get("ref"), dict):
                nf = node["ref"].get("node_face") or {}
                _check_ref(
                    nf.get("node"),
                    seen=seen,
                    all_positions=all_positions,
                    pos=pos,
                    allowed_types=BODY_PRODUCERS,
                    allow_external_refs=allow_external_refs,
                    path=f"{npath}.ref.node_face.node",
                    node_id=nid_key,
                    errors=errors,
                )
            else:
                _issue(
                    errors,
                    code="MISSING_REQUIRED_FIELD",
                    path=npath,
                    node_id=nid_key,
                    message="hole requires point, on, or ref.",
                )

        elif ntype == "shell":
            if not is_positive_number(node.get("thickness")):
                _issue(
                    errors,
                    code="MISSING_REQUIRED_FIELD",
                    path=f"{npath}.thickness",
                    node_id=nid_key,
                    message="shell.thickness must be > 0 (meters).",
                )
            if isinstance(node.get("remove_faces"), list):
                for ri, rf in enumerate(node["remove_faces"]):
                    if isinstance(rf, dict):
                        _check_anchor(
                            rf,
                            path=f"{npath}.remove_faces[{ri}]",
                            node_id=nid_key,
                            errors=errors,
                            gaps=gaps,
                        )

        elif ntype == "mirror":
            plane = node.get("plane")
            if not isinstance(plane, dict):
                _issue(
                    errors,
                    code="MISSING_REQUIRED_FIELD",
                    path=f"{npath}.plane",
                    node_id=nid_key,
                    message="mirror requires a plane object.",
                )
            elif plane.get("face") is not None:
                _check_anchor(
                    plane["face"],
                    path=f"{npath}.plane.face",
                    node_id=nid_key,
                    errors=errors,
                    gaps=gaps,
                )
            elif plane.get("datum") not in CANONICAL_DATUMS:
                _issue(
                    errors,
                    code="INVALID_ENUM",
                    path=f"{npath}.plane.datum",
                    node_id=nid_key,
                    message="mirror.plane.datum must be one of front/top/right.",
                )
            feats = node.get("features")
            bodies = node.get("bodies")
            if feats is not None and bodies is not None:
                _issue(
                    errors,
                    code="MUTUALLY_EXCLUSIVE_FIELDS",
                    path=npath,
                    node_id=nid_key,
                    message="mirror features and bodies are mutually exclusive.",
                )
            elif isinstance(feats, list) and feats:
                for fi, fid in enumerate(feats):
                    _check_ref(
                        fid,
                        seen=seen,
                        all_positions=all_positions,
                        pos=pos,
                        allowed_types=FEATURE_PRODUCERS,
                        allow_external_refs=allow_external_refs,
                        path=f"{npath}.features[{fi}]",
                        node_id=nid_key,
                        errors=errors,
                    )
            elif bodies is None:
                _issue(
                    errors,
                    code="MISSING_REQUIRED_FIELD",
                    path=f"{npath}.features",
                    node_id=nid_key,
                    message="mirror requires non-empty features or bodies.",
                )

        elif ntype == "linear_pattern":
            if node.get("feature") is not None and node.get("bodies") is not None:
                _issue(
                    errors,
                    code="MUTUALLY_EXCLUSIVE_FIELDS",
                    path=npath,
                    node_id=nid_key,
                    message="linear_pattern feature and bodies are mutually exclusive.",
                )
            elif node.get("bodies") is None:
                _check_ref(
                    node.get("feature"),
                    seen=seen,
                    all_positions=all_positions,
                    pos=pos,
                    allowed_types=FEATURE_PRODUCERS,
                    allow_external_refs=allow_external_refs,
                    path=f"{npath}.feature",
                    node_id=nid_key,
                    errors=errors,
                )
            if node.get("direction") not in PATTERN_DIRECTIONS:
                _issue(
                    errors,
                    code="INVALID_ENUM",
                    path=f"{npath}.direction",
                    node_id=nid_key,
                    message="linear_pattern.direction must be x, y, or z.",
                )
            if not is_positive_number(node.get("spacing")):
                _issue(
                    errors,
                    code="MISSING_REQUIRED_FIELD",
                    path=f"{npath}.spacing",
                    node_id=nid_key,
                    message="linear_pattern.spacing must be > 0 (meters).",
                )
            cnt = node.get("count")
            if not (isinstance(cnt, int) and not isinstance(cnt, bool) and cnt >= 2):
                _issue(
                    errors,
                    code="INVALID_FIELD_TYPE",
                    path=f"{npath}.count",
                    node_id=nid_key,
                    message="linear_pattern.count must be integer >= 2.",
                )

        elif ntype == "circular_pattern":
            if node.get("bodies") is None:
                if node.get("features") is not None:
                    for fi, fid in enumerate(node["features"]):
                        _check_ref(
                            fid,
                            seen=seen,
                            all_positions=all_positions,
                            pos=pos,
                            allowed_types=FEATURE_PRODUCERS,
                            allow_external_refs=allow_external_refs,
                            path=f"{npath}.features[{fi}]",
                            node_id=nid_key,
                            errors=errors,
                        )
                else:
                    _check_ref(
                        node.get("feature"),
                        seen=seen,
                        all_positions=all_positions,
                        pos=pos,
                        allowed_types=FEATURE_PRODUCERS,
                        allow_external_refs=allow_external_refs,
                        path=f"{npath}.feature",
                        node_id=nid_key,
                        errors=errors,
                    )
            axis = node.get("axis")
            datums = axis.get("datums") if isinstance(axis, dict) else None
            if (
                not isinstance(datums, list)
                or len(datums) != 2
                or any(d not in CANONICAL_DATUMS for d in datums)
                or datums[0] == datums[1]
            ):
                _issue(
                    errors,
                    code="INVALID_FIELD_TYPE",
                    path=f"{npath}.axis.datums",
                    node_id=nid_key,
                    message="circular_pattern axis.datums must be 2 distinct canonical datums.",
                )
            cnt = node.get("count")
            if not (isinstance(cnt, int) and not isinstance(cnt, bool) and cnt >= 2):
                _issue(
                    errors,
                    code="INVALID_FIELD_TYPE",
                    path=f"{npath}.count",
                    node_id=nid_key,
                    message="circular_pattern.count must be integer >= 2.",
                )
            # D9 exception: circular_pattern.angle_deg is DEGREES in (0, 360].
            ang_deg = node.get("angle_deg")
            if not is_positive_number(ang_deg) or float(ang_deg) > 360.0:
                _issue(
                    errors,
                    code="INVALID_ANGLE_RANGE",
                    path=f"{npath}.angle_deg",
                    node_id=nid_key,
                    message="circular_pattern.angle_deg must be in (0, 360] DEGREES (D9).",
                )

        elif ntype == "rib":
            if not is_positive_number(node.get("thickness")):
                _issue(
                    errors,
                    code="MISSING_REQUIRED_FIELD",
                    path=f"{npath}.thickness",
                    node_id=nid_key,
                    message="rib.thickness must be > 0 (meters).",
                )

        elif ntype == "sketch_3d":
            primitives = node.get("profile")
            if not isinstance(primitives, list) or not primitives:
                _issue(
                    gaps,
                    code="GAP_EXT_PRECONDITION_FAILED",
                    node_id=nid_key,
                    path=f"{npath}.profile",
                    message="Missing spatial sketch profile.",
                    hint="Supply a non-empty 3D profile in meters.",
                )
            else:
                for index, primitive in enumerate(primitives):
                    if not isinstance(primitive, dict) or primitive.get("kind") not in (
                        "line",
                        "point",
                        "arc_3point",
                        "spline",
                    ):
                        _issue(
                            gaps,
                            code="GAP_EXT_PRECONDITION_FAILED",
                            node_id=nid_key,
                            path=f"{npath}.profile[{index}]",
                            message="Unknown 3D primitive.",
                            hint="Use a Profile 3D primitive. C1 accepts one spatial line.",
                        )
                    elif primitive["kind"] == "line" and not all(
                        is_finite_number(primitive.get(f"{axis}{end}"))
                        for end in (1, 2)
                        for axis in "xyz"
                    ):
                        _issue(
                            gaps,
                            code="GAP_EXT_PRECONDITION_FAILED",
                            node_id=nid_key,
                            path=f"{npath}.profile[{index}]",
                            message="Invalid 3D line endpoints.",
                            hint="Supply finite x1,y1,z1,x2,y2,z2 in meters.",
                        )

        elif ntype == "surface_loft":
            refs = node.get("profiles")
            if not isinstance(refs, list) or len(refs) < 2:
                _issue(
                    gaps,
                    code="GAP_EXT_PRECONDITION_FAILED",
                    node_id=nid_key,
                    path=f"{npath}.profiles",
                    message="Missing surface loft sections.",
                    hint="Reference at least two earlier sketches.",
                )
            if isinstance(refs, list):
                for index, ref in enumerate(refs):
                    _check_ref(
                        ref,
                        seen=seen,
                        all_positions=all_positions,
                        pos=pos,
                        allowed_types=frozenset({"sketch"}),
                        allow_external_refs=allow_external_refs,
                        path=f"{npath}.profiles[{index}]",
                        node_id=nid_key,
                        errors=errors,
                    )

        elif ntype in NEW_SURFACES or ntype == "trim_surface":
            refs: list[tuple[str, Any, frozenset[str]]] = []
            problem = None
            if ntype == "trim_surface":
                picks = node.get("pick_points")
                tool = node.get("trim_tool")
                bodies = node.get("surface_bodies")
                if isinstance(bodies, list):
                    refs.extend(
                        (f"surface_bodies[{i}]", v, SURFACE_PRODUCERS) for i, v in enumerate(bodies)
                    )
                if node.get("mutual", False) is not False:
                    problem = "Use non-mutual trim of one sheet."
                elif (
                    not isinstance(picks, list) or not picks or not all(is_vec3(pt) for pt in picks)
                ):
                    problem = "Supply finite 3D pick_points in meters."
                elif isinstance(tool, dict):
                    pass
                elif isinstance(tool, str) and tool:
                    if tool not in ("front", "top", "right"):
                        refs.append(("trim_tool", tool, SURFACE_PRODUCERS | {"sketch"}))
                else:
                    problem = "Name one earlier trim tool by id or supply a datum trim_tool."
                if node.get("keep_or_remove", "keep") not in ("keep", "remove"):
                    problem = "Choose keep or remove. Only keep is automatic."
            elif ntype == "surface_revolve":
                angle = node.get("angle", math.tau)
                axis = node.get("axis")
                if not is_positive_number(angle) or angle > math.tau:
                    problem = "Use an angle in (0,2*pi] radians."
                elif (
                    not isinstance(axis, dict)
                    or not all(is_finite_number(axis.get(k)) for k in ("x1", "y1", "x2", "y2"))
                    or (axis["x1"], axis["y1"]) == (axis["x2"], axis["y2"])
                ):
                    problem = "Specify two distinct finite sketch-axis endpoints in meters."
            elif ntype == "surface_sweep":
                refs = [
                    ("sketch", node.get("sketch"), frozenset({"sketch", "sketch_3d"})),
                    ("path", node.get("path"), frozenset({"sketch", "sketch_3d", "helix"})),
                ]
                if node.get("sketch") == node.get("path"):
                    problem = "Use different sketch and path ids."
            elif ntype == "surface_fill":
                bounds = node.get("boundaries")
                if not isinstance(bounds, list) or not bounds:
                    problem = "Specify boundaries as earlier sketch ids."
                else:
                    refs = [
                        (f"boundaries[{i}]", v, frozenset({"sketch", "sketch_3d"}))
                        for i, v in enumerate(bounds)
                    ]
            else:
                if not is_positive_number(node.get("distance")):
                    problem = (
                        "Use a positive distance in meters. Zero-distance copies are unsupported."
                    )
                if "surface" in node:
                    refs = [("surface", node["surface"], SURFACE_PRODUCERS)]
                else:
                    problem = "Reference an earlier surface by id instead of a face index."
            if any(k in node for k in ("face_indices", "edge_indices")):
                problem = "Replace nonportable indices with named sketch or surface references."
            for flag in ("reversed", "merge_result", "try_to_form_solid", "sew_surface"):
                if flag in node and not isinstance(node[flag], bool):
                    problem = f"Supply {flag} as a boolean."
            if problem:
                _issue(
                    gaps,
                    code="GAP_EXT_PRECONDITION_FAILED",
                    node_id=nid_key,
                    path=npath,
                    message=f"Invalid {ntype} parameters.",
                    hint=problem,
                )
            for key, value, allowed in refs:
                _check_ref(
                    value,
                    seen=seen,
                    all_positions=all_positions,
                    pos=pos,
                    allowed_types=allowed,
                    allow_external_refs=allow_external_refs,
                    path=f"{npath}.{key}",
                    node_id=nid_key,
                    errors=errors,
                )

        elif ntype == "surface_extrude":
            if not is_positive_number(node.get("depth")):
                _issue(
                    errors,
                    code="MISSING_REQUIRED_FIELD",
                    path=f"{npath}.depth",
                    node_id=nid_key,
                    message="surface_extrude.depth must be > 0 (meters).",
                )

        elif ntype == "surface_planar":
            _check_ref(
                node.get("sketch"),
                seen=seen,
                all_positions=all_positions,
                pos=pos,
                allowed_types=frozenset({"sketch"}),
                allow_external_refs=allow_external_refs,
                path=f"{npath}.sketch",
                node_id=nid_key,
                errors=errors,
            )

        elif ntype == "knit_surface":
            surfs = node.get("surfaces")
            if not isinstance(surfs, list) or not surfs:
                _issue(
                    errors,
                    code="MISSING_REQUIRED_FIELD",
                    path=f"{npath}.surfaces",
                    node_id=nid_key,
                    message="knit_surface.surfaces must be a non-empty array.",
                )
            else:
                for si, sid in enumerate(surfs):
                    _check_ref(
                        sid,
                        seen=seen,
                        all_positions=all_positions,
                        pos=pos,
                        allowed_types=SURFACE_PRODUCERS,
                        allow_external_refs=allow_external_refs,
                        path=f"{npath}.surfaces[{si}]",
                        node_id=nid_key,
                        errors=errors,
                    )

        elif ntype == "thicken":
            _check_ref(
                node.get("surface"),
                seen=seen,
                all_positions=all_positions,
                pos=pos,
                allowed_types=SURFACE_PRODUCERS,
                allow_external_refs=allow_external_refs,
                path=f"{npath}.surface",
                node_id=nid_key,
                errors=errors,
            )
            if not is_positive_number(node.get("thickness")):
                _issue(
                    errors,
                    code="MISSING_REQUIRED_FIELD",
                    path=f"{npath}.thickness",
                    node_id=nid_key,
                    message="thicken.thickness must be > 0 (meters).",
                )
            side = node.get("side")
            if side is not None and side not in ("side1", "side2", "both"):
                _issue(
                    errors,
                    code="INVALID_ENUM",
                    path=f"{npath}.side",
                    node_id=nid_key,
                    message=f"Unsupported thicken.side {side!r}.",
                )

        elif ntype == "combine":
            ctype = node.get("combine_type", "add")
            if ctype not in ("add", "subtract", "common"):
                _issue(
                    errors,
                    code="INVALID_ENUM",
                    path=f"{npath}.combine_type",
                    node_id=nid_key,
                    message=f"Unsupported combine_type {ctype!r}.",
                )
            main_b = node.get("main_body")
            _check_ref(
                main_b,
                seen=seen,
                all_positions=all_positions,
                pos=pos,
                allowed_types=SOLID_OR_SURFACE_PRODUCERS,
                allow_external_refs=allow_external_refs,
                path=f"{npath}.main_body",
                node_id=nid_key,
                errors=errors,
            )
            tools = node.get("tool_bodies")
            if not isinstance(tools, list) or not tools:
                _issue(
                    errors,
                    code="MISSING_REQUIRED_FIELD",
                    path=f"{npath}.tool_bodies",
                    node_id=nid_key,
                    message="combine.tool_bodies must be a non-empty array.",
                )
            else:
                for ti, tid in enumerate(tools):
                    _check_ref(
                        tid,
                        seen=seen,
                        all_positions=all_positions,
                        pos=pos,
                        allowed_types=SOLID_OR_SURFACE_PRODUCERS,
                        allow_external_refs=allow_external_refs,
                        path=f"{npath}.tool_bodies[{ti}]",
                        node_id=nid_key,
                        errors=errors,
                    )
                    if tid == main_b:
                        _issue(
                            errors,
                            code="INVALID_REF_TYPE",
                            path=f"{npath}.tool_bodies[{ti}]",
                            node_id=nid_key,
                            message=f"combine.tool_bodies cannot include main_body '{main_b}'.",
                        )

        elif ntype == "move_copy_body":
            bodies = node.get("bodies")
            if not isinstance(bodies, list) or not bodies:
                _issue(
                    errors,
                    code="MISSING_REQUIRED_FIELD",
                    path=f"{npath}.bodies",
                    node_id=nid_key,
                    message="move_copy_body.bodies must be a non-empty array.",
                )
            else:
                for bi, bid in enumerate(bodies):
                    _check_ref(
                        bid,
                        seen=seen,
                        all_positions=all_positions,
                        pos=pos,
                        allowed_types=SOLID_OR_SURFACE_PRODUCERS,
                        allow_external_refs=allow_external_refs,
                        path=f"{npath}.bodies[{bi}]",
                        node_id=nid_key,
                        errors=errors,
                    )

        elif ntype == "hem":
            _issue(
                gaps,
                code=meta.get("gap_reason_code") or "GAP_UNSUPPORTED_NODE_V1",
                path=npath,
                node_id=nid_key,
                message="Node 'hem' has no native v1 Creo operation.",
                hint="Replace with an explicit flange/bend approximation marked approximated.",
            )
            if isinstance(node.get("edges"), list):
                for ei, edge in enumerate(node["edges"]):
                    _check_anchor(
                        edge,
                        path=f"{npath}.edges[{ei}]",
                        node_id=nid_key,
                        errors=errors,
                        gaps=gaps,
                    )

        elif ntype == "sheet_metal":
            if not is_positive_number(node.get("thickness")):
                _issue(
                    gaps,
                    code="GAP_EXT_PRECONDITION_FAILED",
                    path=f"{npath}.thickness",
                    node_id=nid_key,
                    message="Invalid sheet thickness.",
                    hint="Specify a finite positive thickness in meters.",
                )
            k = node.get("k_factor", 0.5)
            if not is_positive_number(k) or k >= 1:
                _issue(
                    gaps,
                    code="GAP_EXT_PRECONDITION_FAILED",
                    path=f"{npath}.k_factor",
                    node_id=nid_key,
                    message="Invalid sheet K-factor.",
                    hint="Use a finite K-factor strictly between zero and one.",
                )

        elif ntype == "sketched_bend":
            _check_anchor(
                node.get("fixed"),
                path=f"{npath}.fixed",
                node_id=nid_key,
                errors=errors,
                gaps=gaps,
            )

        elif ntype == "edge_flange":
            if isinstance(node.get("edge"), dict):
                _check_anchor(
                    node["edge"],
                    path=f"{npath}.edge",
                    node_id=nid_key,
                    errors=errors,
                    gaps=gaps,
                )
            if isinstance(node.get("edges"), list):
                for ei, edge in enumerate(node["edges"]):
                    _check_anchor(
                        edge,
                        path=f"{npath}.edges[{ei}]",
                        node_id=nid_key,
                        errors=errors,
                        gaps=gaps,
                    )
            if node.get("frame") is not None:
                _check_frame(node["frame"], path=f"{npath}.frame", node_id=nid_key, errors=errors)

        elif ntype == "component":
            if seen_mate:
                _issue(
                    errors,
                    code="COMPONENT_AFTER_MATE",
                    path=npath,
                    node_id=nid_key,
                    message="All component nodes must precede mate nodes.",
                )
            _check_transform_13(
                node.get("transform"),
                node.get("rotation_order"),
                path=f"{npath}.transform",
                node_id=nid_key,
                errors=errors,
            )

        elif ntype == "mate":
            seen_mate = True
            _issue(
                gaps,
                code=meta.get("gap_reason_code") or "GAP_DEFERRED_ASSEMBLY_MATE",
                path=npath,
                node_id=nid_key,
                message="Assembly mates are deferred past the v1 fixed-pose milestone.",
                hint=(
                    "Use creo_execute_plan with assemble_component "
                    "(placement='fixed', transform_13=...) and component_constraints."
                ),
            )
            if node.get("mate_type") not in MATE_TYPES:
                _issue(
                    errors,
                    code="INVALID_ENUM",
                    path=f"{npath}.mate_type",
                    node_id=nid_key,
                    message=f"Unsupported mate_type {node.get('mate_type')!r}.",
                )
            if isinstance(node.get("sides"), list):
                for si, side in enumerate(node["sides"]):
                    if isinstance(side, dict) and isinstance(side.get("anchor"), dict):
                        anc = side["anchor"]
                        if anc.get("kind") not in ("datum_plane", "origin"):
                            _check_anchor(
                                anc,
                                path=f"{npath}.sides[{si}].anchor",
                                node_id=nid_key,
                                errors=errors,
                                gaps=gaps,
                            )

        node_errs = errors[node_err_start:]
        node_gaps = gaps[node_gap_start:]
        if node_errs:
            status = "error"
            reason_code = node_errs[0]["code"]
            hint = node_errs[0].get("hint") or node_errs[0]["message"]
        elif node_gaps:
            status = "gap"
            reason_code = node_gaps[0]["code"]
            hint = node_gaps[0].get("hint") or node_gaps[0]["message"]
        else:
            status = "validated"
            reason_code = None
            hint = None
        compatibility.append(
            {
                "node_id": nid_key or str(nid),
                "node_type": ntype,
                "tier": meta["tier"],
                "status": status,
                "reason_code": reason_code,
                "hint": hint,
            }
        )

        if nid_key:
            seen[nid_key] = ntype

    return ProfileReport(
        ok=(not errors and not gaps),
        schema_version=schema_version,
        profile_version=profile_version,
        errors=errors,
        gaps=gaps,
        warnings=warnings,
        compatibility=compatibility,
    )
