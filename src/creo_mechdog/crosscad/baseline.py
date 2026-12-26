"""C3-lite cross-CAD geometric and physical baseline comparator (MIT).

Compares a Creo-rebuilt part's measured mass properties and inspection data
against an authentic SolidWorks ``.analysis.json`` baseline using relative
tolerances and principal moments of inertia (avoiding product-of-inertia sign
ambiguities and Creo's default absolute volume assertion).

Pure Python with zero numpy dependency.
"""

from __future__ import annotations

import json
import math
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from creo_mechdog.crosscad.profile import locate_sibling_baseline
from creo_mechdog.crosscad.units import is_finite_number, is_vec3


@dataclass(frozen=True)
class ToleranceProfile:
    """Relative/absolute tolerance thresholds for cross-CAD equivalence."""

    name: str
    volume_rel: float
    surface_area_rel: float
    bbox_abs_m: float
    cg_dist_m: float
    principal_inertia_rel: float
    principal_axis_deg: float
    principal_degeneracy_rel: float = 1e-3

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


# §8.2 suggested strict tolerances (reference baseline for §8.4 freezing).
SECTION_8_2_CORE_TOLERANCES = ToleranceProfile(
    name="core_strict",
    volume_rel=1e-4,
    surface_area_rel=1e-4,
    bbox_abs_m=1e-5,
    cg_dist_m=1e-5,
    principal_inertia_rel=1e-4,
    principal_axis_deg=0.01,
    principal_degeneracy_rel=1e-3,
)

# Active strict profile: equals §8.2 until §8.4 SW 2026 ↔ Creo 10 calibration freezes it.
DEFAULT_CORE_TOLERANCES = ToleranceProfile(**SECTION_8_2_CORE_TOLERANCES.to_dict())

APPROX_TOLERANCES = ToleranceProfile(
    name="approximated",
    volume_rel=2e-3,
    surface_area_rel=3e-3,
    bbox_abs_m=5e-5,
    cg_dist_m=5e-5,
    principal_inertia_rel=2e-3,
    principal_axis_deg=0.5,
    principal_degeneracy_rel=1e-3,
)

CALIBRATION_METADATA: dict[str, Any] = {
    "status": "calibrated_sw2026_creo10",
    "sw_version": "34.0.0",
    "sw_build_version": "34.0.0.5070",
    "creo_version": "Creo Parametric 10.0.0.0 (release_numeric=42)",
    "calibrated_at": "2026-12-23T11:09:51.626682+00:00",
    "multiplier": 3.0,
    # Max cross-kernel noise floor over 12/12 representative parts (SW STEP save+reload
    # authoritative measurement vs Creo STEP final_reload measurement), unit SI / m / deg.
    "noise_floor": {
        "volume_rel": 8.790608226695507e-08,
        "surface_area_rel": 3.1140685493025314e-09,
        "bbox_abs_m": 1.3732910156202816e-06,
        "cg_dist_m": 2.245198616840831e-09,
        "principal_inertia_rel": 2.5385417955011527e-07,
        "principal_axis_deg": 5.263014220319208e-06,
    },
    "frozen_strict_tolerances": {
        "name": "core_strict",
        "volume_rel": 0.0001,
        "surface_area_rel": 0.0001,
        "bbox_abs_m": 1e-05,
        "cg_dist_m": 1e-05,
        "principal_inertia_rel": 0.0001,
        "principal_axis_deg": 0.01,
        "principal_degeneracy_rel": 0.001,
    },
    "precision_settings": {
        "sw_analyze_precision_param": 9,
        "sw_mass_area_cg_inertia_format": "G9",
        "sw_bbox_format": "R6 formatted :G6",
        "sw_fixed_density_kg_m3": 1000.0,
        "creo_inertia_unit": "mm^5 (unit_density_geometric)",
        "creo_bbox_basis": "tessellated_solid_union",
        "sw_saved_reload_baseline": True,
    },
    "report_path": (
        r"D:\机械三维软件互通项目研究\crosscad_bridge\reports\p3"
        r"\noise_floor_calibration_sw2026_creo10.json"
    ),
}


def compute_frozen_core_tolerances(
    noise_floor_max: dict[str, Any], *, multiplier: float = 3.0
) -> ToleranceProfile:
    """Compute §8.4 frozen strict tolerances ``max(§8.2, multiplier * noise_floor_max)``.

    Fail-closed: every required metric must be present, finite and >= 0.
    """
    base = SECTION_8_2_CORE_TOLERANCES.to_dict()
    values: dict[str, Any] = dict(base)
    for key in (
        "volume_rel",
        "surface_area_rel",
        "bbox_abs_m",
        "cg_dist_m",
        "principal_inertia_rel",
        "principal_axis_deg",
    ):
        raw = noise_floor_max.get(key)
        if not is_finite_number(raw) or float(raw) < 0.0:
            raise ValueError(f"Invalid noise_floor_max[{key!r}]: {raw!r}")
        values[key] = max(float(base[key]), float(multiplier) * float(raw))
    return ToleranceProfile(**values)


def build_sw_mode_b_baseline(
    creo_baseline: dict[str, Any],
    *,
    sw_density_kg_m3: float,
    tolerances: ToleranceProfile | None = None,
    approximated: bool = False,
) -> dict[str, Any]:
    """Adapt ``build_creo_external_baseline`` output for SW Mode B ``baseline_path``.

    Creo's baseline stores unit-density inertia in ``m^5`` with physics/ISO off-diagonals
    (``T01 = -∫xy dV``). SW ``analyze_model(mass_properties)`` reports ``kg*m^2`` products
    with engineering sign (``Ixy = +∫xy dm``). We scale by ``sw_density_kg_m3`` (set on the
    rebuilt SW part via ``density_override``) and negate off-diagonals accordingly.
    """
    if not is_finite_number(sw_density_kg_m3) or float(sw_density_kg_m3) <= 0.0:
        raise ValueError(f"sw_density_kg_m3 must be positive finite, got {sw_density_kg_m3!r}")
    rho = float(sw_density_kg_m3)
    tol = tolerances or DEFAULT_CORE_TOLERANCES

    ic = creo_baseline.get("inertia_com_kg_m2")
    inertia_kg_m2: dict[str, Any] | None = None
    max_moment = 1.0
    if isinstance(ic, dict) and all(is_finite_number(ic.get(k)) for k in ("Ixx", "Iyy", "Izz")):
        ixx, iyy, izz = float(ic["Ixx"]), float(ic["Iyy"]), float(ic["Izz"])
        ixy, ixz, iyz = (float(ic.get(k) or 0.0) for k in ("Ixy", "Ixz", "Iyz"))
        inertia_kg_m2 = {
            "Ixx": ixx * rho,
            "Iyy": iyy * rho,
            "Izz": izz * rho,
            "Ixy": -ixy * rho,
            "Ixz": -ixz * rho,
            "Iyz": -iyz * rho,
            "inertia_product_sign": "solidworks_engineering",
        }
        moments, _ = symmetric_eigen_3x3([[ixx, ixy, ixz], [ixy, iyy, iyz], [ixz, iyz, izz]])
        max_moment = max(abs(m) for m in moments) * rho

    bb = (
        creo_baseline.get("bounding_box")
        if isinstance(creo_baseline.get("bounding_box"), dict)
        else {}
    )
    bmin, bmax = bb.get("min"), bb.get("max")
    tight_bbox = None
    if is_vec3(bmin) and is_vec3(bmax):
        tight_bbox = {
            "min": [float(v) for v in bmin],
            "max": [float(v) for v in bmax],
            "size": [float(bmax[i]) - float(bmin[i]) for i in range(3)],
            "basis": bb.get("basis") or "tessellated_solid_union",
        }

    cg = creo_baseline.get("cg_m") or creo_baseline.get("cg")
    vol = creo_baseline.get("volume_m3")
    area = creo_baseline.get("surface_area_m2")
    mass_props: dict[str, Any] = {
        "volume_m3": vol,
        "surface_area_m2": area,
        "center_of_mass_m": list(cg) if is_vec3(cg) else cg,
        "inertia_com_kg_m2": inertia_kg_m2,
    }

    return {
        "schema": "crosscad-baseline/1.0-mode-b-creo-adapter",
        "source_cad": "creo",
        "source_sha256": creo_baseline.get("source_sha256"),
        "source_model_name": creo_baseline.get("source_model_name"),
        "approximated": bool(approximated),
        "mass_properties": mass_props,
        "tight_bbox_m": tight_bbox,
        "topology": dict(creo_baseline.get("topology") or {}),
        "acceptance_thresholds": {
            "volume_rel_diff_max": tol.volume_rel,
            "area_rel_diff_max": tol.surface_area_rel,
            "cg_m_max": tol.cg_dist_m,
            "bbox_m_max": tol.bbox_abs_m,
            "inertia_diag_rel_diff_max": tol.principal_inertia_rel,
            "inertia_prod_abs_diff_max": max_moment * tol.principal_inertia_rel,
            "principal_moments_rel_diff_max": tol.principal_inertia_rel,
            "principal_axis_angle_deg_max": tol.principal_axis_deg,
            "per_body_volume_rel_diff_max": tol.volume_rel,
        },
        "density_basis_kg_m3": rho,
        "inertia_conversion": "m^5 unit-density physics tensor × sw_density_kg_m3; Ixy=-T01*rho for SW engineering",
    }


# SW bbox basis values compatible with Creo's tight tessellated_solid_union AABB.
# Raw tight labels ("extreme_point_tight", "solidworks_GetExtremePoint_tight (faces<=300)",
# bbox_method="extreme_point_tight" with bbox_is_conservative=false) normalize to "extreme_point".
COMPATIBLE_SW_BBOX_BASES = frozenset({"extreme_point"})


def _to_int(value: Any) -> int | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if isinstance(value, int):
        return value
    if math.isfinite(value) and value.is_integer():
        return int(value)
    return None


def _to_float(value: Any) -> float | None:
    return float(value) if is_finite_number(value) else None


def _vec_dot(a: list[float], b: list[float]) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _vec_norm(a: list[float]) -> float:
    return math.sqrt(max(0.0, _vec_dot(a, a)))


def symmetric_eigen_3x3(
    matrix: list[list[float]], *, max_sweeps: int = 50, tol: float = 1e-15
) -> tuple[list[float], list[list[float]]]:
    """Compute eigenvalues and unit eigenvectors of a real symmetric 3x3 matrix.

    Uses cyclic Jacobi rotations. Returns ``(values_asc, cols_asc)`` where
    ``cols_asc[k]`` is the normalized 3-vector corresponding to ``values_asc[k]``.
    """
    if len(matrix) != 3 or any(len(row) != 3 for row in matrix):
        raise ValueError("symmetric_eigen_3x3 requires a 3x3 matrix")
    a = [
        [
            float(matrix[0][0]),
            0.5 * (float(matrix[0][1]) + float(matrix[1][0])),
            0.5 * (float(matrix[0][2]) + float(matrix[2][0])),
        ],
        [
            0.5 * (float(matrix[0][1]) + float(matrix[1][0])),
            float(matrix[1][1]),
            0.5 * (float(matrix[1][2]) + float(matrix[2][1])),
        ],
        [
            0.5 * (float(matrix[0][2]) + float(matrix[2][0])),
            0.5 * (float(matrix[1][2]) + float(matrix[2][1])),
            float(matrix[2][2]),
        ],
    ]
    v = [
        [1.0, 0.0, 0.0],
        [0.0, 1.0, 0.0],
        [0.0, 0.0, 1.0],
    ]
    # Geometric inertia is in m^5. A 1.0 floor discards meaningful products of
    # inertia on small parts. Use the full matrix norm, including off-diagonals.
    scale = max(abs(value) for row in a for value in row)
    abs_tol = tol * scale

    for _ in range(max_sweeps):
        max_off = max(abs(a[0][1]), abs(a[0][2]), abs(a[1][2]))
        if max_off <= abs_tol:
            break
        for p, q in ((0, 1), (0, 2), (1, 2)):
            apq = a[p][q]
            if abs(apq) <= abs_tol:
                continue
            app = a[p][p]
            aqq = a[q][q]
            tau = (aqq - app) / (2.0 * apq)
            if tau >= 0.0:
                t = 1.0 / (tau + math.sqrt(1.0 + tau * tau))
            else:
                t = -1.0 / (-tau + math.sqrt(1.0 + tau * tau))
            c = 1.0 / math.sqrt(1.0 + t * t)
            s = t * c
            a[p][p] = app - t * apq
            a[q][q] = aqq + t * apq
            a[p][q] = 0.0
            a[q][p] = 0.0
            for r in range(3):
                if r != p and r != q:
                    arp = a[r][p]
                    arq = a[r][q]
                    a[r][p] = c * arp - s * arq
                    a[p][r] = a[r][p]
                    a[r][q] = s * arp + c * arq
                    a[q][r] = a[r][q]
            for r in range(3):
                vrp = v[r][p]
                vrq = v[r][q]
                v[r][p] = c * vrp - s * vrq
                v[r][q] = s * vrp + c * vrq

    pairs: list[tuple[float, list[float]]] = []
    for col in range(3):
        vec = [v[0][col], v[1][col], v[2][col]]
        norm = _vec_norm(vec)
        if norm > 0.0:
            vec = [x / norm for x in vec]
        pairs.append((a[col][col], vec))
    pairs.sort(key=lambda item: item[0])
    return [p[0] for p in pairs], [p[1] for p in pairs]


@dataclass
class GeometricBaseline:
    """Normalized SI geometric & physical measurements (units: m, m^2, m^3, m^5)."""

    source: str
    source_hash: str | None = None
    source_filename: str | None = None
    volume_m3: float | None = None
    surface_area_m2: float | None = None
    cg_m: list[float] | None = None
    density_kg_m3: float | None = None
    mass_kg: float | None = None
    bbox_min_m: list[float] | None = None
    bbox_max_m: list[float] | None = None
    bbox_size_m: list[float] | None = None
    bbox_basis: str | None = None
    inertia_tensor_m5: list[list[float]] | None = None
    principal_moments_m5: list[float] | None = None
    principal_axes: list[list[float]] | None = None
    inertia_product_sign: str | None = None
    inertia_unavailable_reason: str | None = None
    topology: dict[str, int | None] = field(
        default_factory=lambda: {"bodies": None, "faces": None, "edges": None, "vertices": None}
    )
    has_approximated_nodes: bool = False
    omitted_features: list[str] = field(default_factory=list)
    per_body_volumes_m3_sorted: list[float] | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _unwrap_analysis_doc(
    analysis_doc: dict[str, Any],
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    """Return ``(identity, recipe, ir_graph_or_empty)`` from an analysis envelope."""
    root = analysis_doc
    if "recipe" not in root and isinstance(root.get("artifact"), dict):
        root = root["artifact"]
    identity = root.get("identity") if isinstance(root.get("identity"), dict) else {}
    recipe = root.get("recipe") if isinstance(root.get("recipe"), dict) else {}
    ir_env = root.get("ir")
    graph: dict[str, Any] = {}
    if isinstance(ir_env, dict):
        if isinstance(ir_env.get("graph"), dict):
            graph = ir_env["graph"]
        elif isinstance(ir_env.get("nodes"), list):
            graph = ir_env
    elif isinstance(root.get("nodes"), list):
        graph = root
    return identity, recipe, graph


def _extract_sw_inertia(
    mass_props: dict[str, Any], density_kg_m3: float | None
) -> tuple[
    list[list[float]] | None, list[float] | None, list[list[float]] | None, str | None, str | None
]:
    raw_i = mass_props.get("inertia_com_kg_m2")
    sign_mode = mass_props.get("inertia_product_sign")
    if not isinstance(sign_mode, str) and isinstance(raw_i, dict):
        # crosscad-package/1 writes inertia_product_sign inside inertia_com_kg_m2.
        sign_mode = raw_i.get("inertia_product_sign")
    if not isinstance(raw_i, dict):
        return (
            None,
            None,
            None,
            sign_mode if isinstance(sign_mode, str) else None,
            "inertia_missing",
        )
    req_keys = ("Ixx", "Iyy", "Izz", "Ixy", "Ixz", "Iyz")
    vals: dict[str, float] = {}
    for key in req_keys:
        if key not in raw_i:
            return (
                None,
                None,
                None,
                sign_mode if isinstance(sign_mode, str) else None,
                f"inertia_key_missing:{key}",
            )
        num = _to_float(raw_i.get(key))
        if num is None:
            return (
                None,
                None,
                None,
                sign_mode if isinstance(sign_mode, str) else None,
                f"inertia_key_invalid:{key}",
            )
        vals[key] = num

    off_diag_nonzero = any(abs(vals[k]) > 1e-18 for k in ("Ixy", "Ixz", "Iyz"))
    if sign_mode == "solidworks_engineering":
        off_sign = -1.0
    elif sign_mode == "physics_iso":
        off_sign = 1.0
    elif not off_diag_nonzero:
        # Purely diagonal tensor is invariant to off-diagonal sign convention.
        off_sign = 1.0
    else:
        return (
            None,
            None,
            None,
            sign_mode if isinstance(sign_mode, str) else None,
            "inertia_product_sign_unknown",
        )

    if density_kg_m3 is None or density_kg_m3 <= 0.0:
        return (
            None,
            None,
            None,
            sign_mode if isinstance(sign_mode, str) else None,
            "density_unavailable",
        )

    ixx = vals["Ixx"] / density_kg_m3
    iyy = vals["Iyy"] / density_kg_m3
    izz = vals["Izz"] / density_kg_m3
    ixy = off_sign * vals["Ixy"] / density_kg_m3
    ixz = off_sign * vals["Ixz"] / density_kg_m3
    iyz = off_sign * vals["Iyz"] / density_kg_m3
    tensor = [
        [ixx, ixy, ixz],
        [ixy, iyy, iyz],
        [ixz, iyz, izz],
    ]
    evals, evecs = symmetric_eigen_3x3(tensor)
    return tensor, evals, evecs, sign_mode if isinstance(sign_mode, str) else None, None


def _as_bool_flag(value: Any) -> bool | None:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        low = value.strip().lower()
        if low == "true":
            return True
        if low == "false":
            return False
    return None


def _normalize_sw_bbox_basis(
    raw_basis: Any,
    *,
    bbox_method: Any = None,
    bbox_is_conservative: Any = None,
) -> str | None:
    """Normalize SW bbox basis / bbox_method labels to a canonical comparison basis.

    Tight labels map to ``"extreme_point"`` (compatible with Creo's tight AABB).
    Conservative labels (``body_box``, ``body_box_conservative``, ``GetBodyBox`` or
    ``bbox_is_conservative=true``) are preserved as non-tight strings so the
    cross-basis guard reports ``UNKNOWN`` instead of mixing envelopes.
    """
    basis_str = raw_basis.strip() if isinstance(raw_basis, str) and raw_basis.strip() else ""
    method_str = bbox_method.strip() if isinstance(bbox_method, str) and bbox_method.strip() else ""
    basis_low, method_low = basis_str.lower(), method_str.lower()
    cons_flag = _as_bool_flag(bbox_is_conservative)

    is_conservative = (
        cons_flag is True
        or method_low in ("body_box", "body_box_conservative")
        or "getbodybox" in basis_low
        or basis_low in ("body_box", "body_box_conservative")
    )
    if is_conservative:
        # An explicit conservative flag overrides even a stale "extreme_point".
        return "body_box_conservative"

    is_tight = (
        basis_low in ("extreme_point", "extreme_point_tight")
        or "getextremepoint_tight" in basis_low
        or basis_low.startswith("solidworks_getextremepoint")
        or method_low == "extreme_point_tight"
    )
    if is_tight:
        return "extreme_point"
    return basis_str or method_str or None


def _package_bbox_dict(raw_bbox: Any) -> dict[str, Any] | None:
    """Convert package ``tight_bbox_m`` ({min, max, size}) to SW bbox min_x..max_z form."""
    if not isinstance(raw_bbox, dict):
        return None
    out = dict(raw_bbox)
    bmin, bmax = raw_bbox.get("min"), raw_bbox.get("max")
    if is_vec3(bmin) and is_vec3(bmax):
        out["min_x"], out["min_y"], out["min_z"] = float(bmin[0]), float(bmin[1]), float(bmin[2])
        out["max_x"], out["max_y"], out["max_z"] = float(bmax[0]), float(bmax[1]), float(bmax[2])
    return out


def _is_package_baseline_dict(doc: Any) -> bool:
    if not isinstance(doc, dict) or "recipe" in doc or "artifact" in doc:
        return False
    return (
        "tight_bbox_m" in doc
        or "bbox_meters" in doc
        or "material_density_kg_m3" in doc
        or ("mass_properties" in doc and "source_cad" in doc)
    )


def extract_sw_baseline(
    analysis_doc: dict[str, Any] | str | Path,
    *,
    baseline_doc: dict[str, Any] | None = None,
) -> GeometricBaseline:
    """Extract a normalized SI baseline from a SW ``.analysis.json`` or ``crosscad-package/1`` baseline.

    Accepts:
      - an ``.analysis.json`` envelope dict (``recipe.mass_properties`` / ``recipe.bbox``);
      - a ``crosscad-package/1`` ``<key>.baseline.json`` dict (``mass_properties.center_of_mass_m``,
        ``tight_bbox_m``, ``topology``, ``per_body_volumes_m3_sorted``, ``inertia_product_sign``,
        ``bbox_method`` / ``bbox_is_conservative``), or a ``{"baseline": ..., "graph"/"ir": ...}`` wrapper;
      - a filesystem path to ``<key>.ir.json`` (auto-locates sibling ``<key>.baseline.json``),
        ``<key>.baseline.json``, or ``.analysis.json``.
    """
    doc: dict[str, Any]
    graph_from_path: dict[str, Any] | None = None
    if isinstance(analysis_doc, (str, Path)):
        p = Path(analysis_doc)
        loaded = json.loads(p.read_text(encoding="utf-8-sig"))
        if not isinstance(loaded, dict):
            raise ValueError(f"Baseline/IR file must contain a JSON object: {p}")
        if "nodes" in loaded and "recipe" not in loaded and "ir" not in loaded:
            graph_from_path = loaded
            sibling_path = locate_sibling_baseline(p)
            sibling = baseline_doc or (
                json.loads(sibling_path.read_text(encoding="utf-8-sig"))
                if sibling_path is not None
                else None
            )
            if sibling is None:
                raise ValueError(f"Missing sibling <key>.baseline.json for IR file: {p}")
            doc = {}
            baseline_doc = sibling
        else:
            doc = loaded
    else:
        doc = analysis_doc

    if baseline_doc is None and isinstance(doc.get("baseline"), dict):
        baseline_doc = doc["baseline"]

    graph_part: dict[str, Any] = graph_from_path or {}
    if isinstance(doc.get("nodes"), list) and not graph_part:
        graph_part = doc
    if isinstance(doc.get("ir"), dict) and isinstance(doc["ir"].get("graph"), dict):
        graph_part = doc["ir"]["graph"]
    if isinstance(doc.get("graph"), dict) and isinstance(doc["graph"].get("nodes"), list):
        graph_part = doc["graph"]

    identity, recipe, analysis_graph = _unwrap_analysis_doc(doc)
    if analysis_graph and not graph_part:
        graph_part = analysis_graph

    package_mode = _is_package_baseline_dict(baseline_doc) or _is_package_baseline_dict(doc)
    if _is_package_baseline_dict(doc):
        baseline_doc = doc
        package_mode = True

    mass_props = dict(recipe.get("mass_properties") or {})
    geometry = dict(recipe.get("geometry") or {})
    bbox = recipe.get("bbox") if isinstance(recipe.get("bbox"), dict) else None
    if bbox is None and isinstance(geometry.get("bounding_box"), dict):
        bbox = geometry["bounding_box"]

    bbox_method: Any = geometry.get("bbox_method")
    bbox_is_cons: Any = geometry.get("bbox_is_conservative")
    source_hash = (
        identity.get("source_hash") if isinstance(identity.get("source_hash"), str) else None
    )
    source_filename = (
        identity.get("source_filename")
        if isinstance(identity.get("source_filename"), str)
        else None
    )
    per_body_volumes: list[float] | None = None

    if package_mode and isinstance(baseline_doc, dict):
        b = baseline_doc
        bmp = b.get("mass_properties") if isinstance(b.get("mass_properties"), dict) else {}
        for key in ("volume_m3", "surface_area_m2", "density_kg_m3", "mass_kg"):
            if bmp.get(key) is not None:
                mass_props[key] = bmp[key]
        if mass_props.get("volume_m3") is None and bmp.get("volume") is not None:
            mass_props["volume_m3"] = bmp.get("volume")
        if mass_props.get("surface_area_m2") is None and bmp.get("surface_area") is not None:
            mass_props["surface_area_m2"] = bmp.get("surface_area")
        cg_b = bmp.get("center_of_mass_m") or b.get("center_of_mass_m")
        if cg_b is not None:
            mass_props["center_of_mass_m"] = cg_b
        inertia_b = bmp.get("inertia_com_kg_m2") or b.get("inertia_com_kg_m2")
        if isinstance(inertia_b, dict):
            mass_props["inertia_com_kg_m2"] = inertia_b
        if b.get("inertia_product_sign") is not None:
            mass_props["inertia_product_sign"] = b.get("inertia_product_sign")
        if mass_props.get("density_kg_m3") is None and b.get("material_density_kg_m3") is not None:
            mass_props["density_kg_m3"] = b.get("material_density_kg_m3")

        bb_raw = (
            b.get("tight_bbox_m")
            or b.get("bbox_meters")
            or b.get("bbox")
            or (b.get("geometry") or {}).get("bounding_box")
        )
        pb = _package_bbox_dict(bb_raw)
        if pb is not None:
            bbox = pb
        if b.get("bbox_method") is not None:
            bbox_method = b.get("bbox_method")
        if b.get("bbox_is_conservative") is not None:
            bbox_is_cons = b.get("bbox_is_conservative")

        topo_b = b.get("topology")
        if isinstance(topo_b, dict):
            geometry = {**geometry, **topo_b}

        if source_hash is None and isinstance(b.get("source_sha256"), str):
            source_hash = b.get("source_sha256")
        if source_filename is None and isinstance(b.get("source_filename"), str):
            source_filename = b.get("source_filename")

    raw_pbvols = (
        (baseline_doc or {}).get("per_body_volumes_m3_sorted")
        if package_mode and isinstance(baseline_doc, dict)
        else doc.get("per_body_volumes_m3_sorted")
    )
    if isinstance(raw_pbvols, list):
        nums = [_to_float(v) for v in raw_pbvols]
        if all(v is not None for v in nums):
            per_body_volumes = [float(v) for v in nums if v is not None]

    volume_m3 = _to_float(mass_props.get("volume_m3"))
    surface_area_m2 = _to_float(mass_props.get("surface_area_m2"))
    mass_kg = _to_float(mass_props.get("mass_kg"))
    density_kg_m3 = _to_float(mass_props.get("density_kg_m3"))
    if (
        (density_kg_m3 is None or density_kg_m3 <= 0.0)
        and mass_kg is not None
        and mass_kg > 0.0
        and volume_m3 is not None
        and volume_m3 > 0.0
    ):
        density_kg_m3 = mass_kg / volume_m3

    cg_raw = mass_props.get("center_of_mass_m")
    if cg_raw is None:
        cg_raw = mass_props.get("cg")
    cg_m: list[float] | None = None
    if isinstance(cg_raw, dict):
        cx, cy, cz = (
            _to_float(cg_raw.get("x")),
            _to_float(cg_raw.get("y")),
            _to_float(cg_raw.get("z")),
        )
        if cx is not None and cy is not None and cz is not None:
            cg_m = [cx, cy, cz]
    elif is_vec3(cg_raw):
        cg_m = [float(c) for c in cg_raw]

    bbox_min_m: list[float] | None = None
    bbox_max_m: list[float] | None = None
    bbox_size_m: list[float] | None = None
    bbox_basis: str | None = None
    if isinstance(bbox, dict):
        bkeys = ("min_x", "min_y", "min_z", "max_x", "max_y", "max_z")
        vals = [_to_float(bbox.get(k)) for k in bkeys]
        if all(v is not None for v in vals):
            bbox_min_m = [vals[0], vals[1], vals[2]]  # type: ignore[list-item]
            bbox_max_m = [vals[3], vals[4], vals[5]]  # type: ignore[list-item]
            dx, dy, dz = (
                _to_float(bbox.get("dx")),
                _to_float(bbox.get("dy")),
                _to_float(bbox.get("dz")),
            )
            if dx is not None and dy is not None and dz is not None:
                bbox_size_m = [dx, dy, dz]
            else:
                bbox_size_m = [bbox_max_m[i] - bbox_min_m[i] for i in range(3)]
        raw_basis = bbox.get("basis") or geometry.get("bbox_basis")
        b_method = bbox.get("bbox_method", bbox_method)
        b_cons = bbox.get("bbox_is_conservative", bbox_is_cons)
        bbox_basis = _normalize_sw_bbox_basis(
            raw_basis, bbox_method=b_method, bbox_is_conservative=b_cons
        )
    elif bbox_is_cons is not None or bbox_method is not None:
        bbox_basis = _normalize_sw_bbox_basis(
            geometry.get("bbox_basis"),
            bbox_method=bbox_method,
            bbox_is_conservative=bbox_is_cons,
        )

    tensor, evals, evecs, sign_mode, inertia_reason = _extract_sw_inertia(mass_props, density_kg_m3)

    topology = {
        "bodies": _to_int(geometry.get("bodies")),
        "faces": _to_int(geometry.get("faces")),
        "edges": _to_int(geometry.get("edges")),
        "vertices": _to_int(geometry.get("vertices")),
    }

    nodes = graph_part.get("nodes") if isinstance(graph_part.get("nodes"), list) else []
    has_approx = any(isinstance(n, dict) and bool(n.get("approximated")) for n in nodes)
    if baseline_doc and isinstance(baseline_doc.get("approximated"), bool):
        has_approx = has_approx or baseline_doc["approximated"]
    omitted: list[str] = []
    raw_omitted = doc.get("omitted_features")
    if isinstance(raw_omitted, list):
        omitted = [str(item) for item in raw_omitted]
    elif isinstance(graph_part.get("omitted_features"), list):
        omitted = [str(item) for item in graph_part["omitted_features"]]

    return GeometricBaseline(
        source="solidworks_analysis" if not package_mode else "crosscad_package_baseline",
        source_hash=source_hash,
        source_filename=source_filename,
        volume_m3=volume_m3,
        surface_area_m2=surface_area_m2,
        cg_m=cg_m,
        density_kg_m3=density_kg_m3,
        mass_kg=mass_kg,
        bbox_min_m=bbox_min_m,
        bbox_max_m=bbox_max_m,
        bbox_size_m=bbox_size_m,
        bbox_basis=bbox_basis,
        inertia_tensor_m5=tensor,
        principal_moments_m5=evals,
        principal_axes=evecs,
        inertia_product_sign=sign_mode,
        inertia_unavailable_reason=inertia_reason,
        topology=topology,
        has_approximated_nodes=has_approx,
        omitted_features=omitted,
        per_body_volumes_m3_sorted=per_body_volumes,
    )


def _extract_creo_inertia(
    mass_props: dict[str, Any],
) -> tuple[list[list[float]] | None, list[float] | None, list[list[float]] | None, str | None]:
    inertia = mass_props.get("inertia")
    if not isinstance(inertia, dict):
        return None, None, None, "inertia_missing"
    unit = inertia.get("unit")
    if unit == "mm^5":
        scale = 1e-15
    elif unit == "g*mm^2":
        density_g_cm3 = _to_float(mass_props.get("density_g_cm3"))
        if density_g_cm3 is None or density_g_cm3 <= 0.0:
            return None, None, None, "density_unavailable_for_g_mm2"
        # 1 g*mm^2 = 1e-9 kg*m^2; density in kg/m^3 = density_g_cm3 * 1000
        # => (g*mm^2) / (kg/m^3) = 1e-12 / density_g_cm3  [m^5]
        scale = 1e-12 / density_g_cm3
    else:
        return None, None, None, f"unsupported_inertia_unit:{unit}"

    tensor_m5: list[list[float]] | None = None
    about_cg = inertia.get("about_cg")
    if isinstance(about_cg, dict) and isinstance(about_cg.get("tensor"), list):
        raw_t = about_cg["tensor"]
        if len(raw_t) == 3 and all(
            isinstance(r, list) and len(r) == 3 and all(is_finite_number(x) for x in r)
            for r in raw_t
        ):
            tensor_m5 = [[float(x) * scale for x in row] for row in raw_t]

    # Prefer Pro/TOOLKIT's direct principal_moments/principal_axes (sign-convention-free).
    pm_raw = inertia.get("principal_moments")
    pa_raw = inertia.get("principal_axes")
    if isinstance(pm_raw, list) and len(pm_raw) == 3 and all(is_finite_number(x) for x in pm_raw):
        pairs: list[tuple[float, list[float]]] = []
        valid_axes = (
            isinstance(pa_raw, list) and len(pa_raw) == 3 and all(is_vec3(row) for row in pa_raw)
        )
        for i in range(3):
            axis: list[float]
            if valid_axes:
                # ProMassProperty.principal_axes is column-major: column i is the
                # unit eigenvector corresponding to principal_moments[i] (verified
                # live on Creo 10 nf10_asymmetric_l_bracket: COL dot=1.0 vs ROW dot=0.494).
                raw_ax = [float(pa_raw[r][i]) for r in range(3)]  # type: ignore[index]
                norm = _vec_norm(raw_ax)
                axis = [x / norm for x in raw_ax] if norm > 0.0 else [0.0, 0.0, 0.0]
            else:
                axis = [0.0, 0.0, 0.0]
            pairs.append((float(pm_raw[i]) * scale, axis))
        pairs.sort(key=lambda item: item[0])
        evals = [p[0] for p in pairs]
        evecs = [p[1] for p in pairs] if valid_axes else None
        if evecs is None and tensor_m5 is not None:
            _tv, evecs = symmetric_eigen_3x3(tensor_m5)
        return tensor_m5, evals, evecs, None

    if tensor_m5 is not None:
        evals, evecs = symmetric_eigen_3x3(tensor_m5)
        return tensor_m5, evals, evecs, None

    return None, None, None, "principal_moments_missing"


def extract_creo_measurement(
    mass_props: dict[str, Any] | None,
    inspect_data: dict[str, Any] | None = None,
) -> GeometricBaseline:
    """Extract normalized SI measurements from Creo mass properties and inspection output."""
    mp = mass_props if isinstance(mass_props, dict) else {}
    raw_insp = inspect_data if isinstance(inspect_data, dict) else {}
    # Unwrap full creo_inspect_model MCP receipt (`{"inspection": {...}}`).
    insp = (
        raw_insp["inspection"]
        if "bounding_box_mm" not in raw_insp and isinstance(raw_insp.get("inspection"), dict)
        else raw_insp
    )

    vol_mm3 = _to_float(mp.get("volume_mm3"))
    if vol_mm3 is None:
        vol_mm3 = _to_float(insp.get("volume_mm3"))
    volume_m3 = vol_mm3 * 1e-9 if vol_mm3 is not None else None

    area_mm2 = _to_float(mp.get("surface_area_mm2"))
    if area_mm2 is None:
        area_mm2 = _to_float(insp.get("total_surface_area_mm2"))
    surface_area_m2 = area_mm2 * 1e-6 if area_mm2 is not None else None

    cg_mm = mp.get("center_of_volume_mm")
    if not is_vec3(cg_mm):
        cg_mm = mp.get("center_of_mass_mm")
    if not is_vec3(cg_mm):
        cg_mm = insp.get("center_of_gravity_mm")
    if not is_vec3(cg_mm):
        cg_mm = insp.get("center_of_gravity")
    cg_m = [float(c) * 1e-3 for c in cg_mm] if is_vec3(cg_mm) else None

    density_g_cm3 = _to_float(mp.get("density_g_cm3"))
    density_kg_m3 = density_g_cm3 * 1000.0 if density_g_cm3 is not None else None
    mass_g = _to_float(mp.get("mass_g"))
    mass_kg = mass_g * 1e-3 if mass_g is not None else None

    bbox_min_m: list[float] | None = None
    bbox_max_m: list[float] | None = None
    bbox_size_m: list[float] | None = None
    bbox_basis: str | None = None
    bbox_raw = insp.get("bounding_box_mm")
    if isinstance(bbox_raw, dict) and is_vec3(bbox_raw.get("min")) and is_vec3(bbox_raw.get("max")):
        bbox_min_m = [float(c) * 1e-3 for c in bbox_raw["min"]]
        bbox_max_m = [float(c) * 1e-3 for c in bbox_raw["max"]]
        if is_vec3(bbox_raw.get("size")):
            bbox_size_m = [float(c) * 1e-3 for c in bbox_raw["size"]]
        else:
            bbox_size_m = [bbox_max_m[i] - bbox_min_m[i] for i in range(3)]
    bbox_status = insp.get("bounding_box_status")
    if isinstance(bbox_status, dict) and isinstance(bbox_status.get("basis"), str):
        bbox_basis = bbox_status["basis"].strip() or None
    elif isinstance(insp.get("bounding_box_source"), str):
        bbox_basis = str(insp["bounding_box_source"]).strip() or None

    tensor_m5, evals, evecs, inertia_reason = _extract_creo_inertia(mp)
    if evals is None and isinstance(insp.get("inertia"), dict):
        tensor_m5, evals, evecs, inertia_reason = _extract_creo_inertia(insp)

    counts = insp.get("counts") if isinstance(insp.get("counts"), dict) else {}
    bodies_val = _to_int(insp.get("body_count"))
    if bodies_val is None:
        bodies_val = _to_int(counts.get("bodies"))
    if bodies_val is None and isinstance(insp.get("bodies"), list):
        bodies_val = len(insp["bodies"])
    faces_val = _to_int(insp.get("face_count"))
    if faces_val is None:
        faces_val = _to_int(counts.get("surfaces"))
    if faces_val is None and isinstance(insp.get("surfaces"), list):
        faces_val = len(insp["surfaces"])
    edges_val = _to_int(insp.get("edge_count"))
    if edges_val is None:
        edges_val = _to_int(counts.get("edges"))
    if edges_val is None and isinstance(insp.get("edges"), list):
        edges_val = len(insp["edges"])
    verts_val = _to_int(insp.get("vertex_count"))
    if verts_val is None:
        verts_val = _to_int(counts.get("vertices"))

    return GeometricBaseline(
        source="creo_measured",
        volume_m3=volume_m3,
        surface_area_m2=surface_area_m2,
        cg_m=cg_m,
        density_kg_m3=density_kg_m3,
        mass_kg=mass_kg,
        bbox_min_m=bbox_min_m,
        bbox_max_m=bbox_max_m,
        bbox_size_m=bbox_size_m,
        bbox_basis=bbox_basis,
        inertia_tensor_m5=tensor_m5,
        principal_moments_m5=evals,
        principal_axes=evecs,
        inertia_product_sign="creo_toolkit_principal",
        inertia_unavailable_reason=inertia_reason,
        topology={
            "bodies": bodies_val,
            "faces": faces_val,
            "edges": edges_val,
            "vertices": verts_val,
        },
    )


def _axis_angle_deg(u: list[float], v: list[float]) -> float:
    dot = abs(_vec_dot(u, v))
    dot = min(1.0, max(0.0, dot))
    return math.degrees(math.acos(dot))


def _compare_principal_inertia(
    sw: GeometricBaseline,
    creo: GeometricBaseline,
    tol: ToleranceProfile,
) -> dict[str, Any]:
    if sw.principal_moments_m5 is None or creo.principal_moments_m5 is None:
        reasons = []
        if sw.principal_moments_m5 is None:
            reasons.append(f"sw:{sw.inertia_unavailable_reason or 'missing'}")
        if creo.principal_moments_m5 is None:
            reasons.append(f"creo:{creo.inertia_unavailable_reason or 'missing'}")
        return {
            "status": "UNKNOWN",
            "reason": "; ".join(reasons),
            "sw": sw.principal_moments_m5,
            "creo": creo.principal_moments_m5,
            "max_rel_error": None,
            "axis_max_deg": None,
            "axis_skipped_degenerate": False,
        }

    rel_errors = [
        abs(creo.principal_moments_m5[i] - sw.principal_moments_m5[i])
        / max(abs(sw.principal_moments_m5[i]), 1e-30)
        for i in range(3)
    ]
    max_rel = max(rel_errors)

    axis_angles: list[float] = []
    skipped_degenerate = False
    if sw.principal_axes is not None and creo.principal_axes is not None:
        ref_vals = sw.principal_moments_m5
        for i in range(3):
            # Skip eigenvector angle if eigenvalue i is nearly degenerate with either neighbor.
            near_deg = False
            for j in range(3):
                if i == j:
                    continue
                denom = max(abs(ref_vals[i]), abs(ref_vals[j]), 1e-30)
                if abs(ref_vals[i] - ref_vals[j]) / denom < tol.principal_degeneracy_rel:
                    near_deg = True
                    break
            if near_deg:
                skipped_degenerate = True
                continue
            axis_angles.append(_axis_angle_deg(sw.principal_axes[i], creo.principal_axes[i]))

    max_axis_deg = max(axis_angles) if axis_angles else None
    moments_ok = max_rel <= tol.principal_inertia_rel
    axes_ok = (max_axis_deg is None) or (max_axis_deg <= tol.principal_axis_deg)
    return {
        "status": "PASS" if (moments_ok and axes_ok) else "FAIL",
        "reason": None
        if (moments_ok and axes_ok)
        else ("principal_moments_exceeded" if not moments_ok else "principal_axis_angle_exceeded"),
        "sw": sw.principal_moments_m5,
        "creo": creo.principal_moments_m5,
        "rel_errors": rel_errors,
        "max_rel_error": max_rel,
        "tolerance_rel": tol.principal_inertia_rel,
        "axis_angles_deg": axis_angles,
        "axis_max_deg": max_axis_deg,
        "tolerance_axis_deg": tol.principal_axis_deg,
        "axis_skipped_degenerate": skipped_degenerate,
    }


def _evaluate_metrics(
    sw: GeometricBaseline,
    creo: GeometricBaseline,
    tol: ToleranceProfile,
) -> dict[str, dict[str, Any]]:
    metrics: dict[str, dict[str, Any]] = {}

    # 1. Volume
    if sw.volume_m3 is None or creo.volume_m3 is None:
        metrics["volume"] = {
            "status": "UNKNOWN",
            "reason": "volume_missing",
            "sw": sw.volume_m3,
            "creo": creo.volume_m3,
            "rel_error": None,
            "tolerance_rel": tol.volume_rel,
        }
    else:
        rel_v = abs(creo.volume_m3 - sw.volume_m3) / max(abs(sw.volume_m3), 1e-30)
        metrics["volume"] = {
            "status": "PASS" if rel_v <= tol.volume_rel else "FAIL",
            "reason": None if rel_v <= tol.volume_rel else "volume_rel_exceeded",
            "sw": sw.volume_m3,
            "creo": creo.volume_m3,
            "rel_error": rel_v,
            "tolerance_rel": tol.volume_rel,
        }

    # 2. Surface area
    if sw.surface_area_m2 is None or creo.surface_area_m2 is None:
        metrics["surface_area"] = {
            "status": "UNKNOWN",
            "reason": "surface_area_missing",
            "sw": sw.surface_area_m2,
            "creo": creo.surface_area_m2,
            "rel_error": None,
            "tolerance_rel": tol.surface_area_rel,
        }
    else:
        rel_a = abs(creo.surface_area_m2 - sw.surface_area_m2) / max(abs(sw.surface_area_m2), 1e-30)
        metrics["surface_area"] = {
            "status": "PASS" if rel_a <= tol.surface_area_rel else "FAIL",
            "reason": None if rel_a <= tol.surface_area_rel else "surface_area_rel_exceeded",
            "sw": sw.surface_area_m2,
            "creo": creo.surface_area_m2,
            "rel_error": rel_a,
            "tolerance_rel": tol.surface_area_rel,
        }

    # 3. Bounding box (per-axis abs error + basis consistency guard per R13)
    if (
        sw.bbox_min_m is None
        or sw.bbox_max_m is None
        or creo.bbox_min_m is None
        or creo.bbox_max_m is None
    ):
        metrics["bbox"] = {
            "status": "UNKNOWN",
            "reason": "bbox_missing",
            "sw_basis": sw.bbox_basis,
            "creo_basis": creo.bbox_basis,
            "per_axis_abs_m": None,
            "max_abs_m": None,
            "tolerance_abs_m": tol.bbox_abs_m,
        }
    else:
        per_axis = [
            max(
                abs(creo.bbox_min_m[i] - sw.bbox_min_m[i]),
                abs(creo.bbox_max_m[i] - sw.bbox_max_m[i]),
            )
            for i in range(3)
        ]
        max_axis = max(per_axis)
        if sw.bbox_basis is None:
            metrics["bbox"] = {
                "status": "UNKNOWN",
                "reason": "bbox_basis_missing",
                "sw_basis": sw.bbox_basis,
                "creo_basis": creo.bbox_basis,
                "per_axis_abs_m": per_axis,
                "max_abs_m": max_axis,
                "tolerance_abs_m": tol.bbox_abs_m,
            }
        elif sw.bbox_basis not in COMPATIBLE_SW_BBOX_BASES and not (
            creo.bbox_basis is not None and sw.bbox_basis == creo.bbox_basis
        ):
            metrics["bbox"] = {
                "status": "UNKNOWN",
                "reason": f"bbox_basis_mismatch:{sw.bbox_basis}",
                "sw_basis": sw.bbox_basis,
                "creo_basis": creo.bbox_basis,
                "per_axis_abs_m": per_axis,
                "max_abs_m": max_axis,
                "tolerance_abs_m": tol.bbox_abs_m,
            }
        else:
            metrics["bbox"] = {
                "status": "PASS" if max_axis <= tol.bbox_abs_m else "FAIL",
                "reason": None if max_axis <= tol.bbox_abs_m else "bbox_abs_exceeded",
                "sw_basis": sw.bbox_basis,
                "creo_basis": creo.bbox_basis,
                "per_axis_abs_m": per_axis,
                "max_abs_m": max_axis,
                "tolerance_abs_m": tol.bbox_abs_m,
            }

    # 4. Center of gravity distance
    if sw.cg_m is None or creo.cg_m is None:
        metrics["cg"] = {
            "status": "UNKNOWN",
            "reason": "cg_missing",
            "sw": sw.cg_m,
            "creo": creo.cg_m,
            "distance_m": None,
            "tolerance_m": tol.cg_dist_m,
        }
    else:
        dist = math.sqrt(sum((creo.cg_m[i] - sw.cg_m[i]) ** 2 for i in range(3)))
        metrics["cg"] = {
            "status": "PASS" if dist <= tol.cg_dist_m else "FAIL",
            "reason": None if dist <= tol.cg_dist_m else "cg_distance_exceeded",
            "sw": sw.cg_m,
            "creo": creo.cg_m,
            "distance_m": dist,
            "tolerance_m": tol.cg_dist_m,
        }

    # 5. Principal moments of inertia (+ non-degenerate axes)
    metrics["principal_inertia"] = _compare_principal_inertia(sw, creo, tol)
    return metrics


def _compare_topology(sw: GeometricBaseline, creo: GeometricBaseline) -> dict[str, Any]:
    missing: list[str] = []
    mismatches: list[str] = []
    detail: dict[str, dict[str, int | None]] = {}
    for key in ("bodies", "faces", "edges", "vertices"):
        s_val = sw.topology.get(key)
        c_val = creo.topology.get(key)
        detail[key] = {"sw": s_val, "creo": c_val}
        if s_val is None or c_val is None:
            missing.append(key)
        elif s_val != c_val:
            mismatches.append(key)
    exact = (not missing) and (not mismatches)
    return {
        "exact": exact,
        "missing_fields": missing,
        "mismatches": mismatches,
        "counts": detail,
    }


def compare_against_baseline(
    sw_baseline: GeometricBaseline | None,
    creo_measured: GeometricBaseline | None,
    *,
    has_approximated: bool = False,
    omitted_features: list[str] | None = None,
    native_executed: bool = False,
    saved_reloaded: bool = False,
    core_tolerances: ToleranceProfile | None = None,
    approx_tolerances: ToleranceProfile | None = None,
    gap_blocked: bool = False,
    gap_reasons: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Produce a four-tier cross-CAD verdict comparing Creo output to a SW baseline."""
    strict_tol = core_tolerances or DEFAULT_CORE_TOLERANCES
    approx_tol = approx_tolerances or APPROX_TOLERANCES
    omitted = list(omitted_features or [])
    if sw_baseline is not None:
        has_approximated = has_approximated or sw_baseline.has_approximated_nodes
        if not omitted and sw_baseline.omitted_features:
            omitted = list(sw_baseline.omitted_features)
    is_approx_case = bool(has_approximated or omitted)

    base: dict[str, Any] = {
        "native_executed": bool(native_executed),
        "saved_reloaded": bool(saved_reloaded),
        "has_approximated": bool(has_approximated),
        "omitted_features": omitted,
        "source_hash": sw_baseline.source_hash if sw_baseline else None,
        "tolerance_profile_strict": strict_tol.to_dict(),
        "tolerance_profile_approx": approx_tol.to_dict(),
        "calibration": dict(CALIBRATION_METADATA),
    }

    if gap_blocked:
        base.update(
            {
                "verdict": "gap_blocked",
                "reason_code": "GAP_BLOCKED",
                "reasons": list(gap_reasons or []),
                "metrics": {},
                "topology": None,
            }
        )
        return base

    if not (native_executed and saved_reloaded):
        base.update(
            {
                "verdict": "failed",
                "reason_code": "NOT_SAVED_RELOADED",
                "reasons": [
                    {
                        "code": "NOT_SAVED_RELOADED",
                        "message": "Anti-fake-PASS rule requires both native_executed=true and saved_reloaded=true.",
                    }
                ],
                "metrics": {},
                "topology": None,
            }
        )
        return base

    if sw_baseline is None or creo_measured is None:
        base.update(
            {
                "verdict": "failed",
                "reason_code": "BASELINE_OR_MEASUREMENT_MISSING",
                "reasons": [
                    {
                        "code": "BASELINE_OR_MEASUREMENT_MISSING",
                        "message": "Both SW baseline and Creo measurement are required.",
                    }
                ],
                "metrics": {},
                "topology": None,
            }
        )
        return base

    strict_metrics = _evaluate_metrics(sw_baseline, creo_measured, strict_tol)
    topology = _compare_topology(sw_baseline, creo_measured)

    unknown_keys = [k for k, v in strict_metrics.items() if v["status"] == "UNKNOWN"]
    if unknown_keys:
        base.update(
            {
                "verdict": "failed",
                "reason_code": "METRIC_UNKNOWN",
                "unknown_metrics": unknown_keys,
                "reasons": [
                    {
                        "code": "METRIC_UNKNOWN",
                        "metric": k,
                        "message": strict_metrics[k].get("reason") or "metric unavailable",
                    }
                    for k in unknown_keys
                ],
                "metrics": strict_metrics,
                "topology": topology,
            }
        )
        return base

    strict_failed = [k for k, v in strict_metrics.items() if v["status"] != "PASS"]
    if not strict_failed:
        if is_approx_case:
            verdict = "approximated_geometry"
            reason_code = "APPROXIMATED_CAP"
        elif topology["exact"]:
            verdict = "strict_topology_pass"
            reason_code = None
        else:
            verdict = "geometry_equivalent"
            reason_code = None
        base.update(
            {
                "verdict": verdict,
                "reason_code": reason_code,
                "reasons": [],
                "metrics": strict_metrics,
                "topology": topology,
            }
        )
        return base

    if is_approx_case:
        approx_metrics = _evaluate_metrics(sw_baseline, creo_measured, approx_tol)
        approx_failed = [k for k, v in approx_metrics.items() if v["status"] != "PASS"]
        if not approx_failed:
            base.update(
                {
                    "verdict": "approximated_geometry",
                    "reason_code": "WITHIN_APPROX_TOLERANCE",
                    "reasons": [],
                    "metrics": approx_metrics,
                    "topology": topology,
                }
            )
            return base
        metrics_out = approx_metrics
        failed_out = approx_failed
    else:
        metrics_out = strict_metrics
        failed_out = strict_failed

    base.update(
        {
            "verdict": "failed",
            "reason_code": "METRIC_OUT_OF_TOLERANCE",
            "failed_metrics": failed_out,
            "reasons": [
                {
                    "code": "METRIC_OUT_OF_TOLERANCE",
                    "metric": k,
                    "message": metrics_out[k].get("reason") or "exceeded tolerance",
                }
                for k in failed_out
            ],
            "metrics": metrics_out,
            "topology": topology,
        }
    )
    return base
