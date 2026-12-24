"""P3 cross-CAD live interop orchestrator (SW 2026 <-> Creo 10), offline-authorable.

Runs in Creo's .venv (asyncio + mcp.Client stdio to Creo server.py) and drives the
SW-side worker (``tools/crosscad_p3_sw_worker.py``) inside SW's .venv python ``-B``
subprocesses. Strictly serial: never runs an SW subprocess while a Creo job is
active and never runs concurrent Creo jobs (no asyncio.gather / create_task on CAD
operations; blocking subprocess.run only after every Creo job reached terminal).

Modes:
  --phase sw_to_creo   -> <report-dir>/conversion_report.json
  --phase creo_to_sw   -> <report-dir>/creo_to_sw_report.json
  --phase roundtrip    -> <report-dir>/roundtrip_report.json
  --phase all          -> runs all three phases serially and writes all three reports.

Exit code: 0 only when every executed phase had no infrastructure failure and all
watched source SHA-256 hashes remained unchanged. DoD quality pass rates are
reported in report JSON fields (e.g. ``core_geometry_equivalent_or_better_rate``),
never by dropping failed cases from denominators or fabricating pass flags.
"""

from __future__ import annotations

import argparse
import asyncio
import copy
import hashlib
import json
import math
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from typing import Any, Mapping

from mcp import Client
from mcp.client.stdio import StdioServerParameters

REPO_ROOT = Path(__file__).resolve().parents[1]
TOOLS_DIR = Path(__file__).resolve().parent
BRIDGE_ROOT = Path(r"D:\机械三维软件互通项目研究\crosscad_bridge")
POS_FIXTURES_DIR = BRIDGE_ROOT / "tests" / "fixtures" / "positive"
MECHDOG_PARTS_DIR = Path(r"C:\Users\Administrator\Downloads\out_IR_小小机器狗\parts")
M2_CONVERSION_REPORT = BRIDGE_ROOT / "reports" / "m2" / "conversion_report.json"

DEFAULT_SW_REPO = Path(r"D:\my\MCP_Solidworks_Mechdog")
DEFAULT_SW_EXE = Path(r"D:\crosscad_p3_runtime\sw_exec_0_17_4\MCP_Solidworks_Mechdog.exe")
DEFAULT_REPORT_DIR = BRIDGE_ROOT / "reports" / "p3"
DEFAULT_SW_BASE_URL = "http://localhost:5001"
CREO_VERSION_STR = "Creo Parametric 10.0.0.0 (release_numeric=42)"
SW_DENSITY_KG_M3 = 1000.0
TERMINAL_STATUSES = frozenset({"succeeded", "failed", "unknown_outcome", "cancelled", "aborted"})
FOUR_TIER_VERDICTS = frozenset(
    {"strict_topology_pass", "geometry_equivalent", "approximated_geometry", "failed"}
)
GEOMETRY_EQUIVALENT_VERDICTS = frozenset({"strict_topology_pass", "geometry_equivalent"})

for _p in (str(REPO_ROOT / "src"), str(TOOLS_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import crosscad_p3_sw_worker as sw_worker  # noqa: E402

from creo_mechdog.crosscad import baseline as _baseline_mod  # noqa: E402
from creo_mechdog.crosscad.assembly_map import derive_part_key  # noqa: E402
from creo_mechdog.crosscad.baseline import (  # noqa: E402
    GeometricBaseline,
    build_sw_mode_b_baseline,
    compare_against_baseline,
    extract_creo_measurement,
    extract_sw_baseline,
)
from creo_mechdog.crosscad.exporter import (  # noqa: E402
    creo_baseline_to_geometric,
    normalize_creo_ir_source,
)
from creo_mechdog.crosscad.profile import validate_profile  # noqa: E402

extract_graph_from_envelope = sw_worker.extract_graph_from_envelope


# ---------------------------------------------------------------------------
# Pure helpers (unit-tested offline; never touch network/CAD/subprocess)
# ---------------------------------------------------------------------------


def _active_core_tolerances() -> Any:
    """Read DEFAULT_CORE_TOLERANCES at call time (supports calibration freeze rebind)."""
    return _baseline_mod.DEFAULT_CORE_TOLERANCES


def _calibration_metadata() -> dict[str, Any]:
    return copy.deepcopy(dict(_baseline_mod.CALIBRATION_METADATA))


def _active_tolerances_dict() -> dict[str, Any]:
    return _active_core_tolerances().to_dict()


def _gb_field(obj: Any, key: str) -> Any:
    if obj is None:
        return None
    if isinstance(obj, dict):
        return obj.get(key)
    return getattr(obj, key, None)


def _vec3_floats(val: Any) -> list[float] | None:
    if isinstance(val, (list, tuple)) and len(val) == 3:
        try:
            vals = [float(v) for v in val]
        except (TypeError, ValueError):
            return None
        if all(math.isfinite(v) for v in vals):
            return vals
    return None


def _bbox_bounds(obj: Any) -> tuple[list[float] | None, list[float] | None, str | None]:
    bmin = _vec3_floats(_gb_field(obj, "bbox_min_m"))
    bmax = _vec3_floats(_gb_field(obj, "bbox_max_m"))
    basis = _gb_field(obj, "bbox_basis")
    if bmin is None or bmax is None:
        bb = _gb_field(obj, "bbox")
        if isinstance(bb, dict):
            bmin = bmin or _vec3_floats(bb.get("min"))
            bmax = bmax or _vec3_floats(bb.get("max"))
            if bmin is None or bmax is None:
                try:
                    bmin = [float(bb[k]) for k in ("min_x", "min_y", "min_z")]
                    bmax = [float(bb[k]) for k in ("max_x", "max_y", "max_z")]
                except (KeyError, TypeError, ValueError):
                    pass
            basis = basis or bb.get("basis")
    return bmin, bmax, (str(basis) if basis is not None else None)


def _sorted_pm_and_axes(pm: Any, pa: Any) -> tuple[list[float] | None, list[list[float]] | None]:
    """Order principal moments descending paired with eigenvectors (GeometricBaseline shape).

    ``GeometricBaseline.principal_axes[i]`` is eigenvector ``i`` (a 3-vector list),
    matching ``baseline.py`` ``_axis_angle_deg(a.principal_axes[i], b.principal_axes[i])``.
    """
    if not (isinstance(pm, (list, tuple)) and len(pm) == 3):
        return None, None
    try:
        p = [float(x) for x in pm]
    except (TypeError, ValueError):
        return None, None
    vecs: list[list[float]] | None = None
    if (
        isinstance(pa, (list, tuple))
        and len(pa) == 3
        and all(isinstance(r, (list, tuple)) for r in pa)
    ):
        if all(len(r) == 3 for r in pa):
            try:
                vecs = [[float(x) for x in row] for row in pa]
            except (TypeError, ValueError):
                vecs = None
    order = sorted(range(3), key=lambda i: p[i], reverse=True)
    p_sorted = [p[i] for i in order]
    vecs_sorted = [vecs[i] for i in order] if vecs is not None else None
    return p_sorted, vecs_sorted


def _axis_is_degenerate(pm: list[float], i: int, rel_tol: float) -> bool:
    """Match baseline.py rule: skip axis i if near-degenerate with any neighbor eigenvalue."""
    for j in range(3):
        if i == j:
            continue
        denom = max(abs(pm[i]), abs(pm[j]), 1e-30)
        if abs(pm[i] - pm[j]) / denom < rel_tol:
            return True
    return False


def _axis_angle_deg(a: list[float], b: list[float]) -> float | None:
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(x * x for x in b))
    if na <= 1e-12 or nb <= 1e-12:
        return None
    dot = abs(sum(a[k] * b[k] for k in range(3)) / (na * nb))
    dot = max(0.0, min(1.0, dot))
    return math.degrees(math.acos(dot))


def pairwise_metric_diffs(a: Any, b: Any, tolerances: Any = None) -> dict[str, Any]:
    """Pure unit-density metric diffs between two baselines (dicts or GeometricBaseline).

    ``a`` is the reference for relative denominators; both inputs are expected in SI
    (volume m^3, area m^2, CG/bbox m, principal moments m^5). Returns the canonical
    diff fields ``volume_rel``, ``surface_area_rel``, ``bbox_abs_m``, ``cg_dist_m``,
    ``principal_inertia_rel``, ``principal_axis_deg`` plus per-metric status and
    ``all_within_tolerances`` evaluated with frozen Core tolerances.
    """
    tol = tolerances or _active_core_tolerances()
    if a is None or b is None:
        return {
            "status": "unavailable",
            "volume_rel": None,
            "surface_area_rel": None,
            "bbox_abs_m": None,
            "cg_dist_m": None,
            "principal_inertia_rel": None,
            "principal_axis_deg": None,
            "all_within_tolerances": False,
            "metrics": {},
        }

    def _cg_vec(obj: Any) -> list[float] | None:
        for key in ("cg_m", "center_of_mass_m", "cg"):
            v = _gb_field(obj, key)
            if v is not None:
                return _vec3_floats(v)
        return None

    av, bv = _gb_field(a, "volume_m3"), _gb_field(b, "volume_m3")
    aa, ba = _gb_field(a, "surface_area_m2"), _gb_field(b, "surface_area_m2")
    ac, bc = _cg_vec(a), _cg_vec(b)
    apm_raw, apa_raw = _gb_field(a, "principal_moments_m5"), _gb_field(a, "principal_axes")
    bpm_raw, bpa_raw = _gb_field(b, "principal_moments_m5"), _gb_field(b, "principal_axes")
    apm, apa = _sorted_pm_and_axes(apm_raw, apa_raw)
    bpm, bpa = _sorted_pm_and_axes(bpm_raw, bpa_raw)
    abmin, abmax, ab_basis = _bbox_bounds(a)
    bbmin, bbmax, bb_basis = _bbox_bounds(b)

    def _rel_diff(x: Any, y: Any) -> float | None:
        if x is None or y is None:
            return None
        xf, yf = float(x), float(y)
        if not (math.isfinite(xf) and math.isfinite(yf)):
            return None
        return abs(yf - xf) / max(abs(xf), 1e-30)

    vol_rel = _rel_diff(av, bv)
    area_rel = _rel_diff(aa, ba)

    bbox_abs_m = None
    bbox_axis_abs = None
    if abmin is not None and abmax is not None and bbmin is not None and bbmax is not None:
        bbox_axis_abs = [max(abs(bbmin[i] - abmin[i]), abs(bbmax[i] - abmax[i])) for i in range(3)]
        bbox_abs_m = max(bbox_axis_abs)

    cg_dist = None
    if ac is not None and bc is not None:
        cg_dist = math.sqrt(sum((bc[i] - ac[i]) ** 2 for i in range(3)))

    pm_rel = None
    pm_rel_per = None
    if apm is not None and bpm is not None:
        pm_rel_per = [abs(bpm[i] - apm[i]) / max(abs(apm[i]), 1e-30) for i in range(3)]
        pm_rel = max(pm_rel_per)

    pa_deg = None
    pa_angles: list[float] = []
    pa_skipped_degenerate = 0
    if apa is not None and bpa is not None and apm is not None and bpm is not None:
        for i in range(3):
            if _axis_is_degenerate(apm, i, tol.principal_degeneracy_rel) or _axis_is_degenerate(
                bpm, i, tol.principal_degeneracy_rel
            ):
                pa_skipped_degenerate += 1
                continue
            ang = _axis_angle_deg(apa[i], bpa[i])
            if ang is not None:
                pa_angles.append(ang)
        if pa_angles:
            pa_deg = max(pa_angles)

    def _st(val: float | None, limit: float) -> str:
        if val is None:
            return "UNKNOWN"
        return "PASS" if val <= limit else "FAIL"

    # Match baseline.py: axis check is skipped (axes_ok=True) when no angles computed.
    pa_status = "PASS" if pa_deg is None or pa_deg <= tol.principal_axis_deg else "FAIL"

    metrics = {
        "volume": {
            "value": vol_rel,
            "tolerance": tol.volume_rel,
            "status": _st(vol_rel, tol.volume_rel),
        },
        "surface_area": {
            "value": area_rel,
            "tolerance": tol.surface_area_rel,
            "status": _st(area_rel, tol.surface_area_rel),
        },
        "bbox": {
            "value": bbox_abs_m,
            "tolerance": tol.bbox_abs_m,
            "status": _st(bbox_abs_m, tol.bbox_abs_m),
            "basis_a": ab_basis,
            "basis_b": bb_basis,
            "basis_mismatch": bool(ab_basis and bb_basis and ab_basis != bb_basis),
        },
        "cg": {"value": cg_dist, "tolerance": tol.cg_dist_m, "status": _st(cg_dist, tol.cg_dist_m)},
        "principal_inertia": {
            "value": pm_rel,
            "tolerance": tol.principal_inertia_rel,
            "status": _st(pm_rel, tol.principal_inertia_rel),
        },
        "principal_axis": {
            "value": pa_deg,
            "tolerance": tol.principal_axis_deg,
            "status": pa_status,
            "compared_axis_count": len(pa_angles),
            "skipped_degenerate_count": pa_skipped_degenerate,
        },
    }
    all_pass = all(m["status"] == "PASS" for m in metrics.values())
    return {
        "status": "ok",
        "reference": "first_argument_a",
        "candidate": "second_argument_b",
        "volume_rel": vol_rel,
        "surface_area_rel": area_rel,
        "bbox_abs_m": bbox_abs_m,
        "bbox_per_axis_abs_m": bbox_axis_abs,
        "cg_dist_m": cg_dist,
        "principal_inertia_rel": pm_rel,
        "principal_inertia_rel_per_axis": pm_rel_per,
        "principal_axis_deg": pa_deg,
        "principal_axis_angles_deg": pa_angles,
        "all_within_tolerances": all_pass,
        "conservative_geometry_equivalent_verdict": "geometry_equivalent" if all_pass else "failed",
        "metrics": metrics,
        "tolerances": tol.to_dict(),
    }


def parse_mode_b_result(report: dict[str, Any] | None, summary: str | None) -> dict[str, Any]:
    """Extract Mode B verdict / crosscad_verdict from report JSON and summary string."""
    kv: dict[str, str] = {}
    if isinstance(summary, str):
        for tok in summary.split("|"):
            tok = tok.strip()
            if "=" in tok:
                k, v = tok.split("=", 1)
                kv[k.strip()] = v.strip()
        if "crosscad_verdict" not in kv:
            m = re.search(r"crosscad_verdict=([A-Za-z0-9_]+)", summary)
            if m:
                kv["crosscad_verdict"] = m.group(1)
        if "verdict" not in kv:
            m = re.search(r"(?:^|[|\s])(?<!crosscad_)verdict=([A-Za-z0-9_]+)", summary)
            if m:
                kv["verdict"] = m.group(1)

    rep = report if isinstance(report, dict) else {}
    mode = rep.get("mode") or kv.get("mode")
    verdict = rep.get("verdict") if rep.get("verdict") is not None else kv.get("verdict")
    crosscad_verdict = (
        rep.get("crosscad_verdict")
        if rep.get("crosscad_verdict") is not None
        else kv.get("crosscad_verdict")
    )

    failed_metrics: list[str] = []
    unknown_metrics: list[str] = []
    metrics_raw = rep.get("metrics")
    total_metrics = 0
    if isinstance(metrics_raw, list):
        total_metrics = len(metrics_raw)
        for m in metrics_raw:
            if isinstance(m, dict):
                st = str(m.get("status") or "").upper()
                name = str(m.get("metric") or m.get("name") or "?")
                if st == "FAIL":
                    failed_metrics.append(name)
                elif st == "UNKNOWN":
                    unknown_metrics.append(name)
    elif isinstance(metrics_raw, dict):
        total_metrics = len(metrics_raw)
        for name, m in metrics_raw.items():
            if isinstance(m, dict):
                st = str(m.get("status") or "").upper()
                if st == "FAIL":
                    failed_metrics.append(str(name))
                elif st == "UNKNOWN":
                    unknown_metrics.append(str(name))

    tier = crosscad_verdict if crosscad_verdict in FOUR_TIER_VERDICTS else None
    if tier is None and isinstance(verdict, str) and verdict in FOUR_TIER_VERDICTS:
        tier = verdict
    tier_derived = False
    if tier is None and metrics_raw and not unknown_metrics:
        if not failed_metrics and str(verdict or "").upper() in ("PASS", ""):
            tier = "geometry_equivalent"
            tier_derived = True
        elif str(verdict or "").upper() == "FAIL":
            tier = "failed"
            tier_derived = True

    # Workaround for SW v0.17.4 server.py::_evaluate_crosscad_tier bug (SW repo kept read-only):
    # SW compares m["metric"] against bare names {"bodies","faces","edges","vertices"} while
    # validation.engine emits "topology.faces" etc., turning topology-only differences into
    # non_topo_fail=True and forcing crosscad_verdict="failed". Recompute SW's intended 4-tier
    # rule from the untouched Mode B metrics + crosscad_extra_checks (same frozen tolerances
    # already applied by SW when producing each metric status). Raw fields stay unmodified.
    sw_recomputed_tier: str | None = None
    extra_checks = rep.get("crosscad_extra_checks")
    topo_metric_names = {
        "bodies",
        "faces",
        "edges",
        "vertices",
        "topology.bodies",
        "topology.faces",
        "topology.edges",
        "topology.vertices",
    }
    if isinstance(extra_checks, dict) and isinstance(metrics_raw, (list, dict)):
        entries: list[tuple[str, str]] = []
        if isinstance(metrics_raw, list):
            for m in metrics_raw:
                if isinstance(m, dict):
                    entries.append(
                        (
                            str(m.get("metric") or m.get("name") or ""),
                            str(m.get("status") or "").upper(),
                        )
                    )
        else:
            for name, m in metrics_raw.items():
                if isinstance(m, dict):
                    entries.append((str(name), str(m.get("status") or "").upper()))
        non_topo_fail = any(st == "FAIL" and nm not in topo_metric_names for nm, st in entries)
        topo_fail = any(st == "FAIL" and nm in topo_metric_names for nm, st in entries)
        names = {nm for nm, _ in entries}
        required = {"mass.volume_m3", "mass.surface_area_m2", "topology.bodies"}
        required.update(f"mass.cg.{axis}" for axis in "xyz")
        required.update(f"bbox.{bound}_{axis}" for bound in ("min", "max") for axis in "xyz")
        any_unk = (
            len(entries) != total_metrics
            or len(names) != len(entries)
            or not required.issubset(names)
            or any(st not in {"PASS", "FAIL"} for _nm, st in entries)
        )
        extra_ok = all(
            extra_checks.get(k) is True
            for k in (
                "inertia_diag_ok",
                "inertia_prod_ok",
                "principal_moments_ok",
                "principal_axes_ok",
                "body_volumes_ok",
            )
        )
        if (
            non_topo_fail
            or any_unk
            or not extra_ok
            or ("topology.bodies", "FAIL") in entries
            or (not topo_fail and (str(verdict).upper() != "PASS" or tier == "failed"))
        ):
            sw_recomputed_tier = "failed"
        elif tier == "approximated_geometry":
            sw_recomputed_tier = tier
        elif topo_fail and not any(n.startswith("topology.") for n in failed_metrics):
            sw_recomputed_tier = "failed"
        elif not topo_fail:
            sw_recomputed_tier = "strict_topology_pass"
        else:
            sw_recomputed_tier = "geometry_equivalent"
        tier = sw_recomputed_tier

    if metrics_raw is not None and (not total_metrics or unknown_metrics):
        tier = "failed"
    workaround_used = sw_recomputed_tier == "geometry_equivalent" and tier != crosscad_verdict
    sw_mode_b_pass = str(verdict or "").upper() == "PASS"
    geo_eq = tier in GEOMETRY_EQUIVALENT_VERDICTS
    return {
        "mode": mode,
        "verdict": verdict,
        "crosscad_verdict": crosscad_verdict,
        "sw_reported_crosscad_verdict": crosscad_verdict,
        "sw_recomputed_tier_verdict": sw_recomputed_tier,
        "sw_bug_topology_name_prefix_workaround": workaround_used,
        "effective_tier_verdict": tier,
        "tier_derived_from_metrics": tier_derived,
        "sw_mode_b_pass": sw_mode_b_pass,
        "geometry_equivalent_or_better": geo_eq,
        "report_summary": rep.get("summary"),
        "summary_counts_present": isinstance(rep.get("summary"), dict)
        or isinstance(rep.get("summary"), str),
        "total_metrics": total_metrics,
        "failed_metrics": failed_metrics,
        "unknown_metrics": unknown_metrics,
        "crosscad_extra_checks": rep.get("crosscad_extra_checks"),
        "parsed_summary_kv": kv,
    }


def creo_relative_source_name(model_name: str, model_type: str = "part") -> str:
    """Pure replica of Creo assembly_export._relative_source_path."""
    key = derive_part_key(model_name or "part")
    key = re.sub(r"[^a-z0-9_]", "_", key.lower()).strip("_") or "part"
    ext = ".SLDASM" if model_type == "assembly" else ".SLDPRT"
    return f"{key}{ext}"


def _path_lookup_keys(src: dict[str, Any]) -> list[str]:
    keys: list[str] = []
    pk = src.get("part_key")
    if isinstance(pk, str) and pk:
        keys.append(pk)
    p = src.get("path")
    if isinstance(p, str) and p:
        keys.append(p)
        norm = p.replace("\\", "/")
        posix_name = PurePosixPath(norm).name
        keys.append(posix_name)
        stem = os.path.splitext(posix_name)[0]
        keys.append(stem)
    out: list[str] = []
    seen: set[str] = set()
    for k in keys:
        if k not in seen:
            out.append(k)
            seen.add(k)
    return out


def rewrite_assembly_component_paths(
    graph: dict[str, Any],
    path_map: Mapping[str, str],
    *,
    subasm_save_dir: str | None = None,
    set_fixed: bool = False,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Non-mutating rewrite of component source paths (recursively into subassembly_graph).

    Only used for transient SW live-execution graphs (absolute .SLDPRT paths allowed
    by SW ir_schema.validate); packaged exchange files keep relative paths. Preserves
    ``subassembly_graph`` inline (SW pycompiler builds subassemblies bottom-up and
    optionally writes them to ``save_as`` inside ``subasm_save_dir``).
    """
    if not isinstance(graph, dict):
        raise TypeError("graph must be a dict")
    exact_map = {str(k): str(v) for k, v in path_map.items()}
    lower_map = {str(k).lower(): str(v) for k, v in path_map.items()}

    stats: dict[str, Any] = {
        "rewritten_count": 0,
        "unresolved_count": 0,
        "unresolved": [],
        "unresolved_paths": [],
        "subassembly_node_count": 0,
        "rewrites": [],
        "recursive": True,
    }

    def _rewrite_list(nodes_in: Any, prefix: str) -> list[Any]:
        if not isinstance(nodes_in, list):
            return []
        nodes_out: list[Any] = []
        for idx, n in enumerate(nodes_in):
            if not isinstance(n, dict):
                nodes_out.append(copy.deepcopy(n))
                continue
            nc = copy.deepcopy(n)
            if n.get("type") == "component":
                nid = str(n.get("id") or f"{prefix}{idx}")
                if set_fixed:
                    nc["fixed"] = True
                has_sub = isinstance(n.get("subassembly_graph"), dict)
                if has_sub:
                    stats["subassembly_node_count"] += 1
                    if "source" in nc and isinstance(nc.get("source"), dict):
                        # Mutually exclusive in SW ir_schema; subassembly_graph wins.
                        nc.pop("source", None)
                    sub_in = n["subassembly_graph"]
                    sub_copy = copy.deepcopy(sub_in)
                    sub_copy["nodes"] = _rewrite_list(sub_in.get("nodes") or [], f"{prefix}{nid}.")
                    nc["subassembly_graph"] = sub_copy
                    if subasm_save_dir:
                        safe_id = re.sub(r"[^A-Za-z0-9_]", "_", nid) or "sub"
                        nc["save_as"] = str(Path(subasm_save_dir) / f"{safe_id}_subasm.SLDASM")
                else:
                    src = nc.get("source")
                    if isinstance(src, dict) and (src.get("path") or src.get("part_key")):
                        found_val = None
                        found_key = None
                        for k in _path_lookup_keys(src):
                            if k in exact_map:
                                found_val, found_key = exact_map[k], k
                                break
                            if k.lower() in lower_map:
                                found_val, found_key = lower_map[k.lower()], k
                                break
                        if found_val is not None:
                            old_p = src.get("path")
                            src["path"] = found_val
                            stats["rewritten_count"] += 1
                            stats["rewrites"].append(
                                {
                                    "node_id": nid,
                                    "matched_by": found_key,
                                    "old_path": old_p,
                                    "new_path": found_val,
                                }
                            )
                        else:
                            old_p = src.get("path") or src.get("part_key")
                            stats["unresolved"].append({"node_id": nid, "source": old_p})
                            stats["unresolved_paths"].append(str(old_p))
            nodes_out.append(nc)
        return nodes_out

    new_graph = copy.deepcopy(graph)
    new_graph["nodes"] = _rewrite_list(graph.get("nodes") or [], "")
    if (
        new_graph.get("document_type") is None
        and stats["rewritten_count"] + stats["unresolved_count"] > 0
    ):
        has_comp = any(
            isinstance(n, dict) and n.get("type") in ("component", "mate")
            for n in (new_graph.get("nodes") or [])
        )
        if has_comp:
            new_graph["document_type"] = "assembly"
    stats["unresolved_count"] = len(stats["unresolved"])
    return new_graph, stats


# Friendly alias used by tests/readers.
rewrite_creo_assembly_source_paths = rewrite_assembly_component_paths


def extract_mechdog_graph(doc: Any) -> dict[str, Any] | None:
    """Return only the graph dict from an .ir.json envelope (or None)."""
    g, _ = extract_graph_from_envelope(doc)
    return g


def compute_core_pass_rate(
    records: list[dict[str, Any]], verdict_key: str = "verdict"
) -> dict[str, Any]:
    """Count four-tier verdicts; approximated_geometry NEVER counts as equivalent.

    Denominator is always ``len(records)`` (failed and gap_blocked cases never dropped).
    """
    counts = {
        "strict_topology_pass": 0,
        "geometry_equivalent": 0,
        "approximated_geometry": 0,
        "gap_blocked": 0,
        "failed": 0,
    }
    other = 0
    for rec in records or []:
        v = rec.get(verdict_key) if isinstance(rec, dict) else None
        if v in counts:
            counts[v] += 1
        else:
            other += 1
    total = len(records or [])
    eq_count = counts["strict_topology_pass"] + counts["geometry_equivalent"]
    rate = (eq_count / total) if total else 0.0
    return {
        "total_core": total,
        "strict_topology_pass_count": counts["strict_topology_pass"],
        "geometry_equivalent_count": counts["geometry_equivalent"],
        "geometry_equivalent_or_better_count": eq_count,
        "approximated_geometry_count": counts["approximated_geometry"],
        "gap_blocked_count": counts["gap_blocked"],
        "failed_count": counts["failed"],
        "other_or_missing_verdict_count": other,
        "core_geometry_equivalent_or_better_rate": rate,
        "core_pass_rate": rate,
        "gap_blocked_note": (
            "gap_blocked cases are included in total_core denominator, never hidden or "
            "counted in numerator."
        ),
    }


def count_assembly_instances(
    graph: dict[str, Any], sub_graphs_by_key: Mapping[str, dict[str, Any]] | None = None
) -> dict[str, Any]:
    """Count top-level component occurrences and expanded leaf part instances."""
    subs = sub_graphs_by_key or {}
    acc = {
        "top_level_component_count": 0,
        "top_level_part_instances": 0,
        "top_level_subassembly_instances": 0,
        "leaf_instance_count": 0,
        "subassembly_occurrences_total": 0,
        "leaf_part_key_counts": {},
    }

    def _walk(nodes: Any, depth: int, path_keys: tuple[str, ...]) -> None:
        if not isinstance(nodes, list):
            return
        comps = [n for n in nodes if isinstance(n, dict) and n.get("type") == "component"]
        if depth == 0:
            acc["top_level_component_count"] = len(comps)
        for n in comps:
            src = n.get("source") if isinstance(n.get("source"), dict) else {}
            pk = src.get("part_key") or (
                Path(str(src.get("path"))).stem if src.get("path") else None
            )
            sub_g = (
                n.get("subassembly_graph") if isinstance(n.get("subassembly_graph"), dict) else None
            )
            if sub_g is None and pk is not None and pk in subs:
                sub_g = subs[pk]
            if sub_g is not None:
                if pk is not None and pk in path_keys:
                    continue  # cycle guard
                acc["subassembly_occurrences_total"] += 1
                if depth == 0:
                    acc["top_level_subassembly_instances"] += 1
                _walk(sub_g.get("nodes"), depth + 1, path_keys + ((str(pk),) if pk else ()))
            else:
                acc["leaf_instance_count"] += 1
                if depth == 0:
                    acc["top_level_part_instances"] += 1
                key_label = str(pk or "unknown")
                acc["leaf_part_key_counts"][key_label] = (
                    acc["leaf_part_key_counts"].get(key_label, 0) + 1
                )

    _walk(graph.get("nodes") if isinstance(graph, dict) else None, 0, ())
    return acc


def build_orchestrator_manifest(
    manifest: dict[str, Any],
    assembly_graphs_by_key: Mapping[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Adapt SW crosscad_package manifest (ir_path/flat build_order) for bridge orchestrator.

    Returns a deep-copied manifest with ``file`` on parts/assemblies and ``build_order``
    as ``[{"kind": "part"|"assembly", "key": ...}]`` with parts first and subassemblies
    topologically ordered before assemblies that reference them.
    """
    m = copy.deepcopy(manifest or {})
    parts = []
    for p in m.get("parts") or []:
        if isinstance(p, dict):
            d = dict(p)
            d["file"] = d.get("file") or d.get("ir_path")
            parts.append(d)
    asms = []
    for a in m.get("assemblies") or []:
        if isinstance(a, dict):
            d = dict(a)
            d["file"] = d.get("file") or d.get("ir_path")
            asms.append(d)
    m["parts"] = parts
    m["assemblies"] = asms

    asm_keys = [str(a.get("asm_key") or a.get("part_key")) for a in asms]
    asm_key_set = set(asm_keys)
    graphs = assembly_graphs_by_key or {}

    def _asm_deps(akey: str) -> list[str]:
        g = graphs.get(akey)
        if not isinstance(g, dict):
            return []
        deps: list[str] = []
        for n in g.get("nodes") or []:
            if isinstance(n, dict) and n.get("type") == "component":
                src = n.get("source") if isinstance(n.get("source"), dict) else {}
                ref = src.get("part_key")
                if isinstance(ref, str) and ref in asm_key_set and ref != akey and ref not in deps:
                    deps.append(ref)
        return deps

    ordered_asms: list[str] = []
    visiting: set[str] = set()
    visited: set[str] = set()

    def _visit_asm(k: str) -> None:
        if k in visited:
            return
        if k in visiting:
            return  # cycle guard: preserve remaining order deterministically
        visiting.add(k)
        for dep in _asm_deps(k):
            _visit_asm(dep)
        visiting.discard(k)
        visited.add(k)
        ordered_asms.append(k)

    for k in asm_keys:
        _visit_asm(k)

    order: list[dict[str, str]] = []
    for p in parts:
        pk = p.get("part_key")
        if isinstance(pk, str):
            order.append({"kind": "part", "key": pk})
    for ak in ordered_asms:
        order.append({"kind": "assembly", "key": ak})
    m["build_order"] = order
    return m


def build_sw_to_creo_assembly_graphs() -> dict[str, Any]:
    """Build Core sketch+extrude part IRs and a 2-subassembly-leaf assembly pair.

    Topology: 3 leaf-part instances at top level + 1 subassembly containing 2 pins
    -> 4 top-level component occurrences and 5 leaf part instances, including a
    2-piece subassembly. Both counts are explicitly reported by callers.
    """

    def _rect_sketch(
        nid: str, hx: float, hy: float, extrude_id: str, depth: float
    ) -> list[dict[str, Any]]:
        corners = [(-hx, -hy), (hx, -hy), (hx, hy), (-hx, hy)]
        profile = [
            {
                "kind": "line",
                "x1": corners[i][0],
                "y1": corners[i][1],
                "x2": corners[(i + 1) % 4][0],
                "y2": corners[(i + 1) % 4][1],
            }
            for i in range(4)
        ]
        return [
            {
                "id": nid,
                "type": "sketch",
                "ref": {"datum": "front"},
                "frame": {
                    "origin": [0.0, 0.0, 0.0],
                    "xdir": [1.0, 0.0, 0.0],
                    "ydir": [0.0, 1.0, 0.0],
                },
                "profile": profile,
            },
            {
                "id": extrude_id,
                "type": "extrude",
                "sketch": nid,
                "operation": "boss",
                "end": "blind",
                "depth": depth,
            },
        ]

    part_graphs = {
        "asm_base": {
            "schema_version": "0.8.0-mechdog-draft",
            "units": "meters",
            "document_type": "part",
            "name": "asm_base",
            "nodes": _rect_sketch("s_base", 0.06, 0.04, "e_base", 0.012),
        },
        "asm_pin": {
            "schema_version": "0.8.0-mechdog-draft",
            "units": "meters",
            "document_type": "part",
            "name": "asm_pin",
            "nodes": [
                {
                    "id": "s_pin",
                    "type": "sketch",
                    "ref": {"datum": "front"},
                    "frame": {
                        "origin": [0.0, 0.0, 0.0],
                        "xdir": [1.0, 0.0, 0.0],
                        "ydir": [0.0, 1.0, 0.0],
                    },
                    "profile": [{"kind": "circle", "cx": 0.0, "cy": 0.0, "diameter": 0.016}],
                },
                {
                    "id": "e_pin",
                    "type": "extrude",
                    "sketch": "s_pin",
                    "operation": "boss",
                    "end": "blind",
                    "depth": 0.04,
                },
            ],
        },
        "asm_cap": {
            "schema_version": "0.8.0-mechdog-draft",
            "units": "meters",
            "document_type": "part",
            "name": "asm_cap",
            "nodes": _rect_sketch("s_cap", 0.045, 0.03, "e_cap", 0.01),
        },
        "asm_side": {
            "schema_version": "0.8.0-mechdog-draft",
            "units": "meters",
            "document_type": "part",
            "name": "asm_side",
            "nodes": _rect_sketch("s_side", 0.01, 0.02, "e_side", 0.03),
        },
    }

    def _t13(tx: float, ty: float, tz: float) -> list[float]:
        return [1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0, tx, ty, tz, 1.0]

    sub_ir = {
        "schema_version": "crosscad-ir/1.0",
        "units": "meters",
        "document_type": "assembly",
        "name": "asm_pin_sub",
        "nodes": [
            {
                "id": "s_pin_l",
                "type": "component",
                "source": {"part_key": "asm_pin"},
                "transform": _t13(-0.025, 0.0, 0.0),
                "fixed": True,
            },
            {
                "id": "s_pin_r",
                "type": "component",
                "source": {"part_key": "asm_pin"},
                "transform": _t13(0.025, 0.0, 0.0),
                "fixed": True,
            },
        ],
    }
    top_ir = {
        "schema_version": "crosscad-ir/1.0",
        "units": "meters",
        "document_type": "assembly",
        "name": "asm_unit_top",
        "nodes": [
            {
                "id": "c_base",
                "type": "component",
                "source": {"part_key": "asm_base"},
                "transform": _t13(0.0, 0.0, 0.0),
                "fixed": True,
            },
            {
                "id": "c_side",
                "type": "component",
                "source": {"part_key": "asm_side"},
                "transform": _t13(0.048, 0.0, 0.012),
                "fixed": True,
            },
            {
                "id": "c_cap",
                "type": "component",
                "source": {"part_key": "asm_cap"},
                "transform": _t13(0.0, 0.0, 0.052),
                "fixed": True,
            },
            {
                "id": "c_sub",
                "type": "component",
                "source": {"part_key": "asm_pin_sub"},
                "transform": _t13(0.0, 0.0, 0.012),
                "fixed": True,
            },
        ],
    }
    return {
        "part_graphs": part_graphs,
        "part_keys": list(part_graphs.keys()),
        "sub_asm_key": "asm_pin_sub",
        "top_asm_key": "asm_unit_top",
        "sub_ir": sub_ir,
        "top_ir": top_ir,
        "sub_graphs_by_key": {"asm_pin_sub": sub_ir},
    }


def prescreen_mechdog_graph(
    graph: dict[str, Any], allowed_node_types: set[str] | frozenset[str]
) -> dict[str, Any]:
    """Pure pre-screen of MechDog IR node types against Creo-supported set."""
    nodes = graph.get("nodes") if isinstance(graph, dict) else None
    types = sorted({str(n.get("type")) for n in (nodes or []) if isinstance(n, dict)})
    unsupported = sorted(set(types) - set(allowed_node_types))
    return {
        "ok": not unsupported and bool(nodes),
        "node_count": len(nodes or []),
        "node_types": types,
        "unsupported_types": unsupported,
    }


def creo_compiler_supported_node_types() -> frozenset[str]:
    """Node types compiled by Creo crosscad compiler (Core + known compiled nodes)."""
    try:
        from creo_mechdog.crosscad.compiler import _CORE_COMPILED_NODES

        return frozenset(_CORE_COMPILED_NODES)
    except Exception:
        return frozenset(
            {
                "sketch",
                "extrude",
                "revolve",
                "fillet",
                "chamfer",
                "hole",
                "shell",
                "mirror",
                "linear_pattern",
                "circular_pattern",
                "rib",
                "box",
            }
        )


# ---------------------------------------------------------------------------
# Infrastructure helpers: proxy-disabled SW health probe, SW subprocess bridge
# ---------------------------------------------------------------------------


class SwWorkerInfrastructureError(RuntimeError):
    """Raised when the SW worker subprocess itself failed to run/return a batch."""


def _probe_sw_health(
    url: str = f"{DEFAULT_SW_BASE_URL}/health", timeout_s: float = 3.0
) -> dict[str, Any]:
    """Proxy-disabled HTTP health probe (keeps Host header localhost)."""
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(url, timeout=timeout_s) as resp:
            body = resp.read().decode("utf-8", errors="replace")
            parsed = None
            try:
                parsed = json.loads(body)
            except json.JSONDecodeError:
                parsed = None
            return {
                "ok": 200 <= int(resp.status) < 300,
                "http_status": int(resp.status),
                "url": url,
                "json": parsed,
                "body_preview": body[:400],
            }
    except urllib.error.HTTPError as ex:
        return {"ok": False, "http_status": int(ex.code), "url": url, "error": str(ex)}
    except Exception as ex:
        return {
            "ok": False,
            "http_status": None,
            "url": url,
            "error": f"{type(ex).__name__}: {ex}",
        }


def _run_sw_batch(
    sw_python: Path | str,
    sw_repo: Path | str,
    sw_exe: Path | str | None,
    commands: list[dict[str, Any]],
    *,
    work_root: Path | str,
    report_dir: Path | str,
    base_url: str = DEFAULT_SW_BASE_URL,
    timeout_s: float = 3600.0,
    tag: str = "batch",
) -> dict[str, Any]:
    """Run SW worker subprocess synchronously (blocking -> strictly serial with Creo)."""
    work_root_p = Path(work_root).resolve()
    cwd = work_root_p / "sw_subprocess_cwd"
    cwd.mkdir(parents=True, exist_ok=True)
    audit_dir = work_root_p / "sw_worker_batches"
    audit_dir.mkdir(parents=True, exist_ok=True)

    worker_script = TOOLS_DIR / "crosscad_p3_sw_worker.py"
    cmd = [
        str(sw_python),
        "-B",
        "-u",
        str(worker_script),
        "--sw-repo",
        str(sw_repo),
        "--base-url",
        base_url,
        "--work-dir",
        str(cwd),
    ]
    if sw_exe:
        cmd.extend(["--exe", str(sw_exe)])

    allowed_roots = [str(work_root_p), str(Path(report_dir).resolve())]
    batch = {"commands": commands, "allowed_output_roots": allowed_roots}

    env = dict(os.environ)
    env.update(
        {
            "PYTHONDONTWRITEBYTECODE": "1",
            "EXECUTION_BASE_URL": base_url,
            "P3_SW_REPO": str(sw_repo),
            "P3_SW_WORK_DIR": str(cwd),
        }
    )
    if sw_exe:
        env["EXECUTION_EXE_PATH"] = str(sw_exe)
    if "localhost" not in str(env.get("NO_PROXY", "")).lower():
        env["NO_PROXY"] = "localhost,127.0.0.1," + str(env.get("NO_PROXY") or "")
        env["no_proxy"] = env["NO_PROXY"]

    t0 = time.monotonic()
    try:
        proc = subprocess.run(
            cmd,
            input=json.dumps(batch, ensure_ascii=False),
            cwd=str(cwd),
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_s,
        )
    except subprocess.TimeoutExpired as ex:
        raise SwWorkerInfrastructureError(
            f"SW worker timed out after {timeout_s}s (tag={tag}): {ex}"
        ) from ex
    except Exception as ex:
        raise SwWorkerInfrastructureError(f"Failed launching SW worker (tag={tag}): {ex}") from ex

    elapsed = time.monotonic() - t0
    stdout = proc.stdout or ""
    stderr = proc.stderr or ""
    idx = stdout.rfind(sw_worker.MARKER)
    parsed: dict[str, Any] | None = None
    if idx >= 0:
        tail = stdout[idx + len(sw_worker.MARKER) :].strip()
        try:
            obj = json.loads(tail)
            if isinstance(obj, dict):
                parsed = obj
        except json.JSONDecodeError:
            parsed = None

    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S_%f")
    audit_path = audit_dir / f"{tag}_{stamp}.json"
    try:
        audit_path.write_text(
            json.dumps(
                {
                    "tag": tag,
                    "returncode": proc.returncode,
                    "elapsed_s": elapsed,
                    "batch": parsed if parsed is not None else {"_unparsed_tail": stdout[-3000:]},
                    "stderr_tail": stderr[-4000:],
                    "command_summary": [
                        {"action": c.get("action"), "item_count": len(c.get("items") or [])}
                        for c in commands
                    ],
                },
                ensure_ascii=False,
                indent=2,
                default=str,
            ),
            encoding="utf-8",
        )
    except OSError:
        pass

    if proc.returncode != 0 or parsed is None or parsed.get("batch_status") != "completed":
        raise SwWorkerInfrastructureError(
            f"SW worker batch failed (tag={tag}, rc={proc.returncode}, parsed={parsed is not None}). "
            f"stdout_tail={stdout[-1200:]!r} stderr_tail={stderr[-1200:]!r}"
        )
    parsed["subprocess_elapsed_s"] = round(elapsed, 3)
    parsed["audit_file"] = str(audit_path)
    parsed["stderr_tail"] = stderr[-2000:]
    return parsed


def _ensure_sw_ready_in_batch(
    sw_python: Path | str,
    sw_repo: Path | str,
    sw_exe: Path | str | None,
    commands: list[dict[str, Any]],
    *,
    work_root: Path | str,
    report_dir: Path | str,
    base_url: str = DEFAULT_SW_BASE_URL,
    timeout_s: float = 3600.0,
    tag: str = "batch",
) -> tuple[dict[str, Any], dict[str, Any] | None]:
    """Prepend ensure_ready and run a batch; return (batch_out, ready_dict_or_error).

    When ensure_ready fails or the worker subprocess fails, synthesizes ``status='error'``
    item lists per CAD command so callers NEVER drop cases from denominators.
    """
    full_cmds = [{"action": "ensure_ready"}] + list(commands)
    try:
        out = _run_sw_batch(
            sw_python,
            sw_repo,
            sw_exe,
            full_cmds,
            work_root=work_root,
            report_dir=report_dir,
            base_url=base_url,
            timeout_s=timeout_s,
            tag=tag,
        )
    except SwWorkerInfrastructureError as ex:
        synth_results: list[dict[str, Any]] = [
            {
                "index": 0,
                "action": "ensure_ready",
                "status": "error",
                "com_attached": False,
                "sw_version": None,
                "error": str(ex),
            }
        ]
        for i, c in enumerate(commands, start=1):
            if c.get("action") == "export_assembly_package":
                synth_results.append(
                    {
                        "index": i,
                        "action": c.get("action"),
                        "status": "skipped_sw_batch_infrastructure_error",
                        "error": str(ex),
                    }
                )
            else:
                items = c.get("items") or []
                synth_items = [
                    {
                        "key": it.get("key") or it.get("case_name") or f"item_{j}",
                        "case_name": it.get("case_name") or it.get("key"),
                        "status": "error",
                        "native_executed": False,
                        "saved_reloaded": False,
                        "error": f"SW worker batch infrastructure failure: {ex}",
                    }
                    for j, it in enumerate(items)
                ]
                synth_results.append(
                    {
                        "index": i,
                        "action": c.get("action"),
                        "status": "batch_infrastructure_error",
                        "sw_version": None,
                        "items": synth_items,
                        "error": str(ex),
                    }
                )
        return (
            {
                "batch_status": "infrastructure_error",
                "results": synth_results,
                "command_results": synth_results[1:],
                "ready_result": synth_results[0],
                "error": str(ex),
            },
            synth_results[0],
        )

    results = out.get("results") or []
    ready = results[0] if results and isinstance(results[0], dict) else None
    if not ready or ready.get("status") != "ok" or ready.get("com_attached") is not True:
        # Pure packaging commands after a failed ensure_ready were still safe to run, but
        # CAD items cannot be trusted -> mark any non-packaging CAD command results clearly.
        ready = ready or {
            "action": "ensure_ready",
            "status": "error",
            "com_attached": False,
            "error": "ensure_ready result missing",
        }
    out["ready_result"] = ready
    out["command_results"] = results[1:]
    return out, ready


def _git_info(repo: Path | str) -> dict[str, Any]:
    out: dict[str, Any] = {"repo": str(repo), "commit": None, "branch": None, "dirty": None}
    for key, args in (
        ("commit", ["rev-parse", "HEAD"]),
        ("branch", ["rev-parse", "--abbrev-ref", "HEAD"]),
        ("porcelain", ["status", "--porcelain=v1", "--untracked-files=no"]),
    ):
        try:
            p = subprocess.run(
                ["git", "-C", str(repo), *args],
                capture_output=True,
                text=True,
                timeout=20,
            )
            val = (p.stdout or "").strip()
            if key == "porcelain":
                out["dirty"] = bool(val) if p.returncode == 0 else None
            else:
                out[key] = val if p.returncode == 0 and val else None
        except Exception:
            pass
    return out


def _sha256_file(path: Path | str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _json_write(path: Path, obj: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(obj, ensure_ascii=False, indent=2, default=str) + "\n", encoding="utf-8"
    )


def _utc_now() -> str:
    return datetime.now(UTC).isoformat()


# ---------------------------------------------------------------------------
# Creo MCP adapter & job/read-only helpers
# ---------------------------------------------------------------------------


def _extract_payload(reply: Any) -> dict[str, Any]:
    structured = getattr(reply, "structured_content", None)
    if isinstance(structured, dict):
        return structured
    content = getattr(reply, "content", None) or []
    texts = [c.text for c in content if getattr(c, "text", None)]
    if texts:
        try:
            parsed = json.loads("\n".join(texts))
            if isinstance(parsed, dict):
                return parsed
        except json.JSONDecodeError:
            return {"_raw_text": "\n".join(texts)}
    return {}


def _reloaded_flag(job: dict[str, Any] | None) -> bool:
    if not isinstance(job, dict):
        return False
    res = job.get("result") if isinstance(job.get("result"), dict) else {}
    return bool(
        job.get("saved_file_reloaded_and_verified") or res.get("saved_file_reloaded_and_verified")
    )


class _CreoClientAdapter:
    """Bridge-compatible serial wrapper around an mcp.Client session."""

    def __init__(self, raw_client: Any):
        self.raw_client = raw_client

    async def call_tool(self, name: str, args: dict[str, Any]) -> tuple[bool, dict[str, Any]]:
        rep = await self.raw_client.call_tool(name, args)
        payload = _extract_payload(rep)
        is_err = bool(getattr(rep, "is_error", False))
        return is_err, payload

    async def wait_job_with_recovery(
        self, initial: dict[str, Any], timeout_s: float = 300.0
    ) -> dict[str, Any]:
        # Never blind-resubmit write jobs on timeout: poll creo_get_job only.
        try:
            return await _wait_job(self, initial, timeout_s=timeout_s)
        except TimeoutError as exc:
            if str(BRIDGE_ROOT) not in sys.path:
                sys.path.insert(0, str(BRIDGE_ROOT))
            from orchestrator.creo_client import WriteOutcomeUncertainError

            raise WriteOutcomeUncertainError(
                str(exc),
                job_id=initial.get("job_id"),
                model_id=initial.get("model_id"),
                last_status=initial.get("status"),
            ) from exc


async def _wait_creo_ready(client: Any, timeout_s: float = 180.0) -> None:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        if isinstance(client, _CreoClientAdapter):
            _, payload = await client.call_tool("creo_startup_status", {})
        else:
            payload = _extract_payload(await client.call_tool("creo_startup_status", {}))
        state = payload.get("state")
        if payload.get("connected") is True or state == "ready":
            return
        if state in ("failed", "blocked", "error"):
            raise RuntimeError(f"Creo startup failed: {payload}")
        await asyncio.sleep(2.0)
    raise TimeoutError(f"Creo startup did not become ready within {timeout_s}s")


async def _wait_job(client: Any, init: dict[str, Any], timeout_s: float = 300.0) -> dict[str, Any]:
    job_id = init.get("job_id")
    if not job_id or init.get("status") in TERMINAL_STATUSES:
        return init
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        if isinstance(client, _CreoClientAdapter):
            _, payload = await client.call_tool(
                "creo_get_job", {"job_id": job_id, "detail": "full", "wait_seconds": 30}
            )
        else:
            payload = _extract_payload(
                await client.call_tool(
                    "creo_get_job", {"job_id": job_id, "detail": "full", "wait_seconds": 30}
                )
            )
        if payload.get("status") in TERMINAL_STATUSES:
            return payload
        await asyncio.sleep(1.0)
    raise TimeoutError(f"Job {job_id} did not reach terminal state within {timeout_s}s")


def _read_native_result(job_id: str) -> dict[str, Any]:
    p = REPO_ROOT / "jobs" / str(job_id) / "native_result.json"
    if p.is_file():
        try:
            obj = json.loads(p.read_text(encoding="utf-8"))
            return obj if isinstance(obj, dict) else {}
        except Exception:
            return {}
    return {}


def _find_ir_source(
    job_payload: dict[str, Any], job_id: str | None = None
) -> dict[str, Any] | None:
    jid = job_id or job_payload.get("job_id")
    nr = _read_native_result(str(jid)) if jid else {}
    for op in nr.get("operations") or []:
        if isinstance(op, dict) and isinstance(op.get("ir_source"), dict):
            return op["ir_source"]
    for key in ("operations_result", "operations"):
        ops = job_payload.get(key)
        if isinstance(ops, list):
            for op in ops:
                if isinstance(op, dict) and isinstance(op.get("ir_source"), dict):
                    return op["ir_source"]
    res = job_payload.get("result")
    if isinstance(res, dict):
        return _find_ir_source(res, jid)
    return None


async def _measure_creo_part(
    client: _CreoClientAdapter, model_id: str
) -> tuple[dict[str, Any], dict[str, Any]]:
    _e1, mp = await client.call_tool("creo_get_mass_properties", {"model_id": model_id})
    _e2, insp = await client.call_tool(
        "creo_inspect_model", {"model_id": model_id, "detail": "full"}
    )
    if "volume_mm3" not in mp and isinstance(mp.get("mass_properties"), dict):
        mp = mp["mass_properties"]
    return mp, insp


async def _model_file_path(client: _CreoClientAdapter, model_id: str) -> Path | None:
    _e, insp = await client.call_tool(
        "creo_inspect_model", {"model_id": model_id, "detail": "compact"}
    )
    inner = insp.get("inspection") if isinstance(insp.get("inspection"), dict) else insp
    p = (
        inner.get("part_file")
        or inner.get("model_file")
        or inner.get("asm_file")
        or insp.get("part_file")
    )
    if not p:
        ctrl = REPO_ROOT / "models" / str(model_id) / "control.json"
        if ctrl.is_file():
            try:
                d = json.loads(ctrl.read_text(encoding="utf-8"))
                p = (
                    d.get("part_file")
                    or d.get("model_file")
                    or d.get("asm_file")
                    or d.get("file_path")
                )
            except Exception:
                p = None
    return Path(str(p)).resolve() if p else None


async def _export_creo_ir_source(
    client: _CreoClientAdapter, model_id: str, out_stem: str, out_dir: Path
) -> dict[str, Any]:
    """Read-only export_ir_source with SHA-256 before/after verification."""
    t0 = time.monotonic()
    part_path = await _model_file_path(client, model_id)
    if not part_path or not part_path.is_file():
        return {
            "ok": False,
            "model_id": model_id,
            "error": "Could not resolve source model file path from inspect/control.json",
            "elapsed_s": round(time.monotonic() - t0, 3),
        }
    sha_before = _sha256_file(part_path)
    is_err, init = await client.call_tool(
        "creo_execute_plan",
        {
            "model_id": model_id,
            "operations": [{"op": "export_ir_source"}],
            "wait_seconds": 30,
        },
    )
    job = await _wait_job(client, init, timeout_s=300.0)
    sha_after = _sha256_file(part_path)
    unchanged = sha_before == sha_after
    job_id = job.get("job_id") or init.get("job_id")
    ir_source = _find_ir_source(job, str(job_id) if job_id else None)
    ok = (
        not is_err
        and job.get("status") == "succeeded"
        and isinstance(ir_source, dict)
        and unchanged
    )
    out_dir.mkdir(parents=True, exist_ok=True)
    rec: dict[str, Any] = {
        "ok": ok,
        "model_id": model_id,
        "source_path": str(part_path),
        "source_sha256_before": sha_before,
        "source_sha256_after": sha_after,
        "source_sha256_unchanged": unchanged,
        "job_status": job.get("status"),
        "job_id": job_id,
        "is_error": is_err,
        "elapsed_s": round(time.monotonic() - t0, 3),
    }
    if isinstance(ir_source, dict):
        exported = normalize_creo_ir_source(ir_source, source_sha256=sha_before)
        raw_p = out_dir / f"{out_stem}.ir_source.json"
        graph_p = out_dir / f"{out_stem}.graph.json"
        bl_p = out_dir / f"{out_stem}.baseline.json"
        _json_write(raw_p, ir_source)
        _json_write(graph_p, exported.graph)
        _json_write(bl_p, exported.baseline)
        rec.update(
            {
                "ir_source": ir_source,
                "exported": exported,
                "graph_path": str(graph_p),
                "baseline_path": str(bl_p),
                "ir_source_path": str(raw_p),
            }
        )
    else:
        rec["error"] = (
            "export_ir_source job did not return ir_source"
            if job.get("status") == "succeeded"
            else str(job.get("error") or job.get("message") or f"job status {job.get('status')}")
        )
    return rec


async def _build_creo_from_ir(
    client: _CreoClientAdapter,
    *,
    ir_file: str | Path | None = None,
    ir_dict: dict[str, Any] | None = None,
    timeout_s: float = 360.0,
) -> dict[str, Any]:
    t0 = time.monotonic()
    params: dict[str, Any] = {
        "verify_mode": "final_reload",
        "wait_seconds": 30,
        "replace_if_exists": True,
    }
    if ir_file is not None:
        params["ir_file"] = str(Path(ir_file).resolve())
    elif ir_dict is not None:
        params["ir"] = ir_dict
    else:
        raise ValueError("Either ir_file or ir_dict is required.")

    is_err, init = await client.call_tool("creo_execute_ir", params)
    final = await _wait_job(client, init, timeout_s=timeout_s)
    job = final if final.get("job_id") else init
    status = job.get("status")
    model_id = job.get("model_id") or init.get("model_id")
    reloaded = _reloaded_flag(job)
    status_ok = (not is_err) and status == "succeeded" and bool(model_id)
    native_executed = bool(status_ok)
    saved_reloaded = bool(status_ok and reloaded)

    receipt_bl: dict[str, Any] = {}
    for cand in (
        job.get("baseline_comparison"),
        (job.get("result") or {}).get("baseline_comparison")
        if isinstance(job.get("result"), dict)
        else None,
        init.get("baseline_comparison"),
        job.get("ir_file") if isinstance(job.get("ir_file"), dict) else None,
    ):
        if isinstance(cand, dict) and cand:
            receipt_bl = cand
            break

    err_detail = None
    if not status_ok:
        err_detail = (
            job.get("error")
            or job.get("message")
            or init.get("error")
            or init.get("message")
            or json.dumps(init, ensure_ascii=False)[:1000]
        )

    return {
        "ok": status_ok and saved_reloaded,
        "status_ok": status_ok,
        "native_executed": native_executed,
        "saved_reloaded": saved_reloaded,
        "saved_file_reloaded_and_verified": reloaded,
        "job_status": status,
        "model_id": model_id,
        "job_id": job.get("job_id") or init.get("job_id"),
        "is_error": is_err,
        "elapsed_s": round(time.monotonic() - t0, 3),
        "error": err_detail,
        "ir_file_receipt": job.get("ir_file") or init.get("ir_file"),
        "receipt_baseline_comparison": receipt_bl or None,
        "job_full": job,
    }


def _classify_creo_failure_as_gap(build_res: dict[str, Any]) -> tuple[bool, list[dict[str, Any]]]:
    txt = json.dumps(
        [build_res.get("error"), build_res.get("job_full") or {}], ensure_ascii=False, default=str
    )
    is_gap = (
        "CROSSCAD_GAP_REJECTED" in txt
        or '"gaps"' in txt
        and '"gap_blocked"' in txt
        or "GAP_" in txt
        and "CROSSCAD_PROFILE_INVALID" not in txt
    )
    reasons = [
        {
            "code": "CREO_IR_COMPILE_OR_BUILD_REJECTED" if is_gap else "CREO_BUILD_OR_EXEC_FAILED",
            "job_status": build_res.get("job_status"),
            "job_id": build_res.get("job_id"),
            "message": str(build_res.get("error"))[:1500] if build_res.get("error") else None,
        }
    ]
    return bool(is_gap), reasons


# ---------------------------------------------------------------------------
# Shared report header / case helpers
# ---------------------------------------------------------------------------


class _Cfg:
    def __init__(self, args: argparse.Namespace):
        self.sw_repo = Path(args.sw_repo).resolve()
        self.sw_python = Path(
            args.sw_python or (self.sw_repo / ".venv" / "Scripts" / "python.exe")
        ).resolve()
        self.sw_exe = Path(args.sw_exe).resolve() if args.sw_exe else None
        self.creo_python = Path(
            args.creo_python or (REPO_ROOT / ".venv" / "Scripts" / "python.exe")
        ).resolve()
        self.report_dir = Path(args.report_dir).resolve()
        self.work_root = Path(args.work_root or (self.report_dir / "p3_work")).resolve()
        self.sketch_mode = str(args.sketch_mode or "frozen")
        self.sw_base_url = str(getattr(args, "sw_base_url", None) or DEFAULT_SW_BASE_URL)
        self.phase = str(args.phase)

    def sw_batch(
        self,
        commands: list[dict[str, Any]],
        *,
        timeout_s: float = 3600.0,
        tag: str = "batch",
        subdir: str = "sw_batches",
    ) -> tuple[dict[str, Any], dict[str, Any] | None]:
        wr = (self.work_root / subdir).resolve()
        wr.mkdir(parents=True, exist_ok=True)
        return _ensure_sw_ready_in_batch(
            self.sw_python,
            self.sw_repo,
            self.sw_exe,
            commands,
            work_root=wr,
            report_dir=self.report_dir,
            base_url=self.sw_base_url,
            timeout_s=timeout_s,
            tag=tag,
        )


def _report_header(
    cfg: _Cfg,
    *,
    phase_name: str,
    t_start: float,
    started_at: str,
    sw_version: str | None,
    case_native_flags: list[bool],
    case_reload_flags: list[bool],
) -> dict[str, Any]:
    native_flag = bool(case_native_flags) and all(bool(x) for x in case_native_flags)
    reload_flag = bool(case_reload_flags) and all(bool(x) for x in case_reload_flags)
    return {
        "report_kind": phase_name,
        "generated_at": _utc_now(),
        "started_at": started_at,
        "elapsed_s": round(time.monotonic() - t_start, 3),
        "native_executed": native_flag,
        "saved_reloaded": reload_flag,
        "native_executed_case_count": sum(1 for x in case_native_flags if x),
        "saved_reloaded_case_count": sum(1 for x in case_reload_flags if x),
        "case_count_for_top_flags": len(case_native_flags),
        "sw_version": sw_version or "unknown_not_recorded",
        "creo_version": CREO_VERSION_STR,
        "git_commits": {
            "creo_repo": _git_info(REPO_ROOT),
            "sw_repo": _git_info(cfg.sw_repo),
        },
        "git_commit_creo": _git_info(REPO_ROOT)["commit"],
        "git_commit_sw": _git_info(cfg.sw_repo)["commit"],
        "calibration_metadata": _calibration_metadata(),
        "tolerances_used": _active_tolerances_dict(),
        "environment": {
            "sw_repo": str(cfg.sw_repo),
            "sw_python": str(cfg.sw_python),
            "sw_exe": str(cfg.sw_exe) if cfg.sw_exe else None,
            "sw_exe_exists": cfg.sw_exe.is_file() if cfg.sw_exe else False,
            "creo_python": str(cfg.creo_python),
            "creo_repo": str(REPO_ROOT),
            "sketch_mode": cfg.sketch_mode,
            "sw_base_url": cfg.sw_base_url,
            "sw_density_kg_m3": SW_DENSITY_KG_M3,
        },
    }


def _phase_integrity_summary(
    infra_errors: list[str], source_sha_checks: list[bool], exit_ok: bool | None = None
) -> dict[str, Any]:
    sha_ok = bool(source_sha_checks) and all(bool(x) for x in source_sha_checks)
    ok = (
        (not infra_errors) and sha_ok
        if exit_ok is None
        else bool(exit_ok and sha_ok and not infra_errors)
    )
    return {
        "infrastructure_errors": list(infra_errors),
        "source_sha256_checks_count": len(source_sha_checks),
        "source_sha256_all_unchanged": sha_ok,
        "source_integrity_ok": sha_ok,
        "exit_ok": ok,
        "exit_code_rule": (
            "0 iff phase completed without infrastructure failure and all watched source "
            "SHA-256 checks unchanged; DoD pass rates are separate fields."
        ),
    }


def _load_json_if_file(p: str | Path | None) -> Any:
    if p and Path(str(p)).is_file():
        try:
            return json.loads(Path(str(p)).read_text(encoding="utf-8-sig"))
        except Exception:
            return None
    return None


def _compare_sw_gb_to_creo_gb(
    sw_gb: GeometricBaseline | None,
    creo_gb: GeometricBaseline | None,
    *,
    native_executed: bool,
    saved_reloaded: bool,
    has_approximated: bool = False,
    omitted: list[str] | None = None,
    gap_blocked: bool = False,
    gap_reasons: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    res = compare_against_baseline(
        sw_gb,
        creo_gb,
        has_approximated=has_approximated,
        omitted_features=omitted or [],
        native_executed=native_executed,
        saved_reloaded=saved_reloaded,
        core_tolerances=_active_core_tolerances(),
        gap_blocked=gap_blocked,
        gap_reasons=gap_reasons,
    )
    if isinstance(res.get("metrics"), dict):
        res["metric_diffs_summary"] = (
            pairwise_metric_diffs(sw_gb, creo_gb, tolerances=_active_core_tolerances())
            if (sw_gb is not None and creo_gb is not None)
            else None
        )
    return res


# ---------------------------------------------------------------------------
# Phase SW -> Creo
# ---------------------------------------------------------------------------


def _positive_fixture_paths() -> list[Path]:
    return sorted(POS_FIXTURES_DIR.glob("*.json"))


async def _run_sw_to_creo_core(
    client: _CreoClientAdapter, cfg: _Cfg, infra_errors: list[str], source_checks: list[bool]
) -> tuple[dict[str, Any], str | None]:
    fixtures = _positive_fixture_paths()
    fixture_sha_before = {str(p): _sha256_file(p) for p in fixtures if p.is_file()}

    items = []
    for fp in fixtures:
        g = _load_json_if_file(fp)
        if not isinstance(g, dict):
            continue
        req_key = sw_worker.sanitize_package_part_key(fp.stem, fallback="part")
        items.append(
            {
                "key": fp.stem,
                "part_key": req_key,
                "source_name": f"{fp.stem}.SLDPRT",
                "graph_path": str(fp),
                "saved_sldprt_path": str(
                    cfg.work_root / "sw_to_creo" / "sw_sources" / f"{fp.stem}.SLDPRT"
                ),
                "sketch_mode": cfg.sketch_mode,
            }
        )

    out, ready = cfg.sw_batch(
        [
            {
                "action": "build_and_export_sources",
                "package_dir": str(cfg.work_root / "sw_to_creo" / "core_sw_package"),
                "sketch_mode": cfg.sketch_mode,
                "source_version": None,
                "items": items,
            }
        ],
        timeout_s=3600.0,
        tag="sw_to_creo_core_sources",
        subdir="sw_to_creo_sw",
    )
    ready = out.get("ready_result") or ready
    sw_version = (ready or {}).get("sw_version") or out.get("sw_version")
    if not ready or ready.get("status") != "ok":
        infra_errors.append(
            f"SW ensure_ready failed for SW->Creo core: {json.dumps(ready, ensure_ascii=False, default=str)[:500]}"
        )
    cmd_res = (out.get("command_results") or [{}])[0] or {}
    sw_items = {str(r.get("key")): r for r in (cmd_res.get("items") or []) if isinstance(r, dict)}

    cases: list[dict[str, Any]] = []
    for fp in fixtures:
        fixture_key = fp.stem
        source_sha_unchanged = fixture_sha_before.get(str(fp)) == _sha256_file(fp)
        source_checks.append(source_sha_unchanged)
        t_case0 = time.monotonic()
        sw_it = sw_items.get(fixture_key)
        case: dict[str, Any] = {
            "fixture": fp.name,
            "fixture_key": fixture_key,
            "fixture_path": str(fp),
            "fixture_sha256_unchanged": source_sha_unchanged,
            "verdict": "failed",
            "native_executed": False,
            "saved_reloaded": False,
            "sw_export_s": sw_it.get("elapsed_s") if sw_it else None,
            "creo_build_s": None,
            "sw_baseline_source": "sw_reloaded_native_measurement",
            "sw_ir_source_kind": sw_it.get("ir_source_kind") if sw_it else None,
            "sw_source_status": sw_it.get("status") if sw_it else "missing_worker_item",
        }
        if not sw_it or sw_it.get("status") != "ok" or not sw_it.get("part_ir_path"):
            case["error"] = (
                (
                    sw_it.get("error")
                    or sw_it.get("package_error")
                    or sw_it.get("save_analysis_error")
                )
                if sw_it
                else "SW worker did not return this fixture item"
            )
            case["verdict"] = "failed"
            cases.append(case)
            continue

        case["sw_part_ir_path"] = sw_it.get("part_ir_path")
        case["sw_part_baseline_path"] = sw_it.get("part_baseline_path")
        case["package_part_key"] = sw_it.get("package_part_key")
        case["save_analysis_error"] = sw_it.get("save_analysis_error")
        case["ir_source_kind"] = sw_it.get("ir_source_kind")
        case["sw_reloaded_summary"] = sw_it.get("sw_reloaded_summary")

        bl_doc = _load_json_if_file(sw_it.get("part_baseline_path"))
        try:
            sw_gb_pkg = (
                extract_sw_baseline(bl_doc)
                if isinstance(bl_doc, dict)
                else extract_sw_baseline(sw_it["analysis_doc"])
            )
            sw_gb_indep = (
                extract_sw_baseline(sw_it["analysis_doc"])
                if isinstance(sw_it.get("analysis_doc"), dict)
                else None
            )
        except Exception as ex:
            case["error"] = f"Failed extracting SW baseline: {type(ex).__name__}: {ex}"
            cases.append(case)
            continue

        bres = await _build_creo_from_ir(client, ir_file=sw_it["part_ir_path"])
        case["creo_build_s"] = bres["elapsed_s"]
        case["creo_job_id"] = bres["job_id"]
        case["creo_model_id"] = bres["model_id"]
        case["creo_job_status"] = bres["job_status"]
        case["creo_native_executed"] = bres["native_executed"]
        case["creo_saved_reloaded"] = bres["saved_reloaded"]
        case["receipt_ir_file_info"] = bres.get("ir_file_receipt")
        case["receipt_baseline_comparison"] = bres.get("receipt_baseline_comparison")

        creo_gb = None
        mp = None
        insp = None
        if bres["status_ok"] and bres.get("model_id"):
            try:
                mp, insp = await _measure_creo_part(client, bres["model_id"])
                creo_gb = extract_creo_measurement(mp, insp)
            except Exception as ex:
                case["creo_measurement_error"] = f"{type(ex).__name__}: {ex}"

        native_executed = bool(bres["native_executed"])
        saved_reloaded = bool(bres["saved_reloaded"])
        case["native_executed"] = native_executed
        case["saved_reloaded"] = saved_reloaded

        # Authoritative SW reference: precision-9 measurement on the reloaded .SLDPRT
        # (`analysis_doc`). The crosscad-package <key>.baseline.json from save_analysis
        # artifact omits center_of_mass_m and inertia_com_kg_m2 (null on SW v0.17.4);
        # keep its comparison recorded separately for transparency.
        sw_gb_ref = sw_gb_indep if sw_gb_indep is not None else sw_gb_pkg
        case["sw_baseline_used_for_verdict"] = (
            "sw_reloaded_analyze_precision9"
            if sw_gb_indep is not None
            else "crosscad_package_baseline"
        )
        case["sw_sketch_datum_normalization"] = sw_it.get("sketch_frame_datum_fixes") or []

        if not (native_executed and saved_reloaded and creo_gb is not None):
            gap, reasons = (
                _classify_creo_failure_as_gap(bres) if not bres["status_ok"] else (False, [])
            )
            comp = _compare_sw_gb_to_creo_gb(
                sw_gb_ref,
                creo_gb,
                native_executed=native_executed,
                saved_reloaded=saved_reloaded,
                has_approximated=False,
                gap_blocked=gap,
                gap_reasons=reasons or None,
            )
            case["verdict"] = comp.get("verdict") or "failed"
            case["reason_code"] = comp.get("reason_code")
            case["comparison"] = comp
            case["error"] = (
                bres.get("error")
                or case.get("creo_measurement_error")
                or "Creo build did not pass final_reload"
            )
        else:
            has_approx = bool(sw_gb_ref.has_approximated_nodes)
            omitted = list(sw_gb_ref.omitted_features or [])
            comp = _compare_sw_gb_to_creo_gb(
                sw_gb_ref,
                creo_gb,
                native_executed=True,
                saved_reloaded=True,
                has_approximated=has_approx,
                omitted=omitted,
            )
            case["verdict"] = comp.get("verdict")
            case["reason_code"] = comp.get("reason_code")
            case["comparison"] = comp
            if sw_gb_pkg is not None:
                comp_pkg = _compare_sw_gb_to_creo_gb(
                    sw_gb_pkg,
                    creo_gb,
                    native_executed=True,
                    saved_reloaded=True,
                    has_approximated=has_approx,
                    omitted=omitted,
                )
                case["package_baseline_comparison"] = {
                    "verdict": comp_pkg.get("verdict"),
                    "reason_code": comp_pkg.get("reason_code"),
                }
            case["metric_diffs"] = comp.get("metric_diffs_summary")

        case["creo_summary"] = (
            {
                "volume_m3": creo_gb.volume_m3,
                "surface_area_m2": creo_gb.surface_area_m2,
                "bbox_basis": creo_gb.bbox_basis,
                "topology": creo_gb.topology,
            }
            if creo_gb is not None
            else None
        )
        case["total_case_elapsed_s"] = round(time.monotonic() - t_case0, 3)
        cases.append(case)

    pass_rate = compute_core_pass_rate(cases)
    summary = {
        **pass_rate,
        "verdicts": [c.get("verdict") for c in cases],
        "native_executed_count": sum(1 for c in cases if c.get("native_executed")),
        "saved_reloaded_count": sum(1 for c in cases if c.get("saved_reloaded")),
        "ir_source_kind_counts": {
            kind: sum(1 for c in cases if c.get("ir_source_kind") == kind)
            for kind in sorted(
                {str(c.get("ir_source_kind")) for c in cases if c.get("ir_source_kind")}
            )
        },
        "sw_package_dir": str(cfg.work_root / "sw_to_creo" / "core_sw_package"),
        "sw_version": sw_version,
    }
    return {
        "summary": summary,
        "cases": cases,
        "sw_package_verify": cmd_res.get("package_exports"),
    }, sw_version


def _select_mechdog_real_parts() -> list[dict[str, Any]]:
    """Pick 2 clean, Core/known-compiled MechDog parts (prefer M2 verified, avoid sweep/loft/gear)."""
    preferred_names = [
        "HC-SR04 Kristal.SLDPRT.ir.json",
        "Donusturucu.SLDPRT.ir.json",
        "Cpu1 SMT.SLDPRT.ir.json",
    ]
    allowed = creo_compiler_supported_node_types() - {
        "linear_pattern",
        "circular_pattern",
        "sweep",
        "loft",
        "gear",
    }
    preferred_types_ok = {
        "sketch",
        "extrude",
        "revolve",
        "fillet",
        "chamfer",
        "hole",
        "mirror",
        "shell",
        "cut",
    }

    candidates: list[tuple[int, str, dict[str, Any]]] = []
    m2_verdicts: dict[str, str] = {}
    if M2_CONVERSION_REPORT.is_file():
        try:
            m2 = _load_json_if_file(M2_CONVERSION_REPORT) or {}
            for p in (m2.get("mechdog_real_parts") or {}).get("parts") or []:
                if isinstance(p, dict) and p.get("part"):
                    m2_verdicts[str(p["part"])] = str(p.get("verdict"))
        except Exception:
            pass

    for fp in sorted(MECHDOG_PARTS_DIR.glob("*.ir.json")) if MECHDOG_PARTS_DIR.is_dir() else []:
        try:
            raw = _load_json_if_file(fp)
            g = extract_mechdog_graph(raw)
            if not isinstance(g, dict):
                continue
            scr = prescreen_mechdog_graph(g, allowed)
            if not scr["ok"]:
                continue
            types_set = set(scr["node_types"])
            complex_penalty = len(types_set - preferred_types_ok) * 10
            n_m2 = (
                0
                if m2_verdicts.get(fp.name) in ("strict_topology_pass", "geometry_equivalent")
                else 1
            )
            pref_bonus = preferred_names.index(fp.name) if fp.name in preferred_names else 50
            # Prefer geometry-clean M2 parts, then simple node sets, then known names, then smaller graphs.
            rank = (n_m2, complex_penalty, pref_bonus, scr["node_count"])
            candidates.append(
                (
                    len(candidates),
                    fp.name,
                    {
                        "ir_json_path": str(fp),
                        "file_name": fp.name,
                        "prescreen": scr,
                        "m2_verdict": m2_verdicts.get(fp.name),
                        "_rank": rank,
                    },
                )
            )
        except Exception:
            continue

    candidates.sort(key=lambda t: (t[2]["_rank"], t[0]))
    picked = []
    for _, _, info in candidates:
        clean = {k: v for k, v in info.items() if k != "_rank"}
        picked.append(clean)
        if len(picked) >= 2:
            break
    return picked


async def _run_sw_to_creo_real_parts(
    client: _CreoClientAdapter, cfg: _Cfg, infra_errors: list[str], source_checks: list[bool]
) -> dict[str, Any]:
    picks = _select_mechdog_real_parts()
    items = []
    for idx, p in enumerate(picks):
        safe_key = f"real_part_{idx + 1}"
        p["_safe_key"] = safe_key
        p["part_key"] = safe_key
        items.append(
            {
                "key": safe_key,
                "part_key": safe_key,
                "ir_json_path": p["ir_json_path"],
                "saved_sldprt_path": str(
                    cfg.work_root / "sw_to_creo" / "real_parts" / f"{safe_key}.SLDPRT"
                ),
                "sketch_mode": cfg.sketch_mode,
            }
        )

    out, ready = cfg.sw_batch(
        [
            {
                "action": "analyze_real_ir_part",
                "package_dir": str(cfg.work_root / "sw_to_creo" / "real_parts_sw_package"),
                "sketch_mode": cfg.sketch_mode,
                "items": items,
            }
        ],
        timeout_s=3600.0,
        tag="sw_to_creo_real_parts_sources",
        subdir="sw_to_creo_sw",
    )
    ready = out.get("ready_result") or ready
    if not ready or ready.get("status") != "ok":
        infra_errors.append("SW ensure_ready failed for SW->Creo real parts.")

    cmd_res = (out.get("command_results") or [{}])[0] or {}
    by_key = {str(r.get("key")): r for r in (cmd_res.get("items") or []) if isinstance(r, dict)}

    cases: list[dict[str, Any]] = []
    for p in picks:
        skey = p["_safe_key"]
        sw_it = by_key.get(skey)
        sha_unchanged = bool(sw_it.get("source_sha256_unchanged")) if sw_it else False
        if sw_it and sw_it.get("source_ir_json_sha256_before"):
            local_sha = _sha256_file(p["ir_json_path"])
            sha_unchanged = bool(
                sha_unchanged and local_sha == sw_it.get("source_ir_json_sha256_before")
            )
        source_checks.append(sha_unchanged)

        case: dict[str, Any] = {
            "key": skey,
            "dataset_ir_json": p["ir_json_path"],
            "file_name": p["file_name"],
            "prescreen": p["prescreen"],
            "m2_verdict": p.get("m2_verdict"),
            "source_ir_json_sha256_unchanged": sha_unchanged,
            "suite": "real_parts_suite_non_core",
            "verdict": "failed",
            "native_executed": False,
            "saved_reloaded": False,
            "sw_ir_source_kind": sw_it.get("ir_source_kind") if sw_it else None,
        }
        if not sw_it or sw_it.get("status") != "ok" or not sw_it.get("part_ir_path"):
            case["error"] = (sw_it or {}).get(
                "error"
            ) or "SW real part build/package did not succeed"
            cases.append(case)
            continue

        case["sw_part_ir_path"] = sw_it.get("part_ir_path")
        case["sw_export_s"] = sw_it.get("elapsed_s")
        case["sw_reloaded_summary"] = sw_it.get("sw_reloaded_summary")
        case["sw_sketch_datum_normalization"] = sw_it.get("sketch_frame_datum_fixes") or []
        try:
            if isinstance(sw_it.get("analysis_doc"), dict):
                sw_gb = extract_sw_baseline(sw_it["analysis_doc"])
                case["sw_baseline_used_for_verdict"] = "sw_reloaded_analyze_precision9"
            else:
                bl_doc = _load_json_if_file(sw_it.get("part_baseline_path"))
                sw_gb = extract_sw_baseline(bl_doc) if isinstance(bl_doc, dict) else None
                case["sw_baseline_used_for_verdict"] = "crosscad_package_baseline"
        except Exception as ex:
            case["error"] = f"SW baseline extraction failed: {type(ex).__name__}: {ex}"
            cases.append(case)
            continue

        bres = await _build_creo_from_ir(client, ir_file=sw_it["part_ir_path"])
        case["creo_build_s"] = bres["elapsed_s"]
        case["creo_job_status"] = bres["job_status"]
        case["creo_model_id"] = bres["model_id"]
        case["native_executed"] = bres["native_executed"]
        case["saved_reloaded"] = bres["saved_reloaded"]

        creo_gb = None
        if bres["status_ok"] and bres.get("model_id"):
            try:
                mp, insp = await _measure_creo_part(client, bres["model_id"])
                creo_gb = extract_creo_measurement(mp, insp)
            except Exception as ex:
                case["creo_measurement_error"] = f"{type(ex).__name__}: {ex}"

        if bres["native_executed"] and bres["saved_reloaded"] and creo_gb is not None:
            comp = _compare_sw_gb_to_creo_gb(
                sw_gb,
                creo_gb,
                native_executed=True,
                saved_reloaded=True,
                has_approximated=bool(sw_gb.has_approximated_nodes),
                omitted=list(sw_gb.omitted_features or []),
            )
        else:
            gap, reasons = (
                _classify_creo_failure_as_gap(bres) if not bres["status_ok"] else (False, [])
            )
            comp = _compare_sw_gb_to_creo_gb(
                sw_gb,
                creo_gb,
                native_executed=bres["native_executed"],
                saved_reloaded=bres["saved_reloaded"],
                gap_blocked=gap,
                gap_reasons=reasons or None,
            )
            case["error"] = (
                bres.get("error") or "Creo real part build did not complete final_reload"
            )
        case["verdict"] = comp.get("verdict")
        case["comparison"] = comp
        case["metric_diffs"] = comp.get("metric_diffs_summary")
        cases.append(case)

    pr = compute_core_pass_rate(cases)
    pr["core_pass_rate"] = pr["core_geometry_equivalent_or_better_rate"]
    return {
        "description": (
            "Real MechDog engineering parts tabulated separately from Core exam suite "
            "(never mixed into core_geometry_equivalent_or_better_rate denominator)."
        ),
        "summary": pr,
        "cases": cases,
        "sw_package_dir": str(cfg.work_root / "sw_to_creo" / "real_parts_sw_package"),
    }


async def _run_sw_to_creo_assembly(
    client: _CreoClientAdapter,
    cfg: _Cfg,
    infra_errors: list[str],
    source_checks: list[bool],
    sw_version_hint: str | None,
) -> dict[str, Any]:
    if str(BRIDGE_ROOT) not in sys.path:
        sys.path.insert(0, str(BRIDGE_ROOT))
    from orchestrator.pipeline import AssemblyOrchestrator
    from packages.package import CrossCADPackage

    spec = build_sw_to_creo_assembly_graphs()
    part_graphs = spec["part_graphs"]
    part_keys = spec["part_keys"]
    stage_pkg = cfg.work_root / "sw_to_creo" / "assembly_stage_parts_pkg"
    final_pkg = cfg.work_root / "sw_to_creo" / "assembly_sw_package"

    leaf_items = [
        {
            "key": pk,
            "part_key": pk,
            "source_name": f"{pk}.SLDPRT",
            "ir_graph": part_graphs[pk],
            "saved_sldprt_path": str(
                cfg.work_root / "sw_to_creo" / "assembly_parts" / f"{pk}.SLDPRT"
            ),
            "sketch_mode": cfg.sketch_mode,
        }
        for pk in part_keys
    ]

    asm_pkg_cmd = {
        "action": "export_assembly_package",
        "package_dir": str(final_pkg),
        "source_version": sw_version_hint,
        "parts": [
            {
                "source_name": f"{pk}.SLDPRT",
                "part_key": pk,
                "ir_path": str(stage_pkg / "parts" / f"{pk}.ir.json"),
                "baseline_path": str(stage_pkg / "parts" / f"{pk}.baseline.json"),
            }
            for pk in part_keys
        ],
        "assemblies": [
            {
                "source_name": spec["sub_asm_key"],
                "part_key": spec["sub_asm_key"],
                "ir": spec["sub_ir"],
                "baseline": {},
            },
            {
                "source_name": spec["top_asm_key"],
                "part_key": spec["top_asm_key"],
                "ir": spec["top_ir"],
                "baseline": {},
            },
        ],
    }

    out, ready = cfg.sw_batch(
        [
            {
                "action": "build_and_export_sources",
                "package_dir": str(stage_pkg),
                "sketch_mode": cfg.sketch_mode,
                "items": leaf_items,
            },
            asm_pkg_cmd,
        ],
        timeout_s=3600.0,
        tag="sw_to_creo_assembly_package",
        subdir="sw_to_creo_sw",
    )
    ready = out.get("ready_result") or ready
    sw_version = (ready or {}).get("sw_version") or out.get("sw_version") or sw_version_hint
    if not ready or ready.get("status") != "ok":
        infra_errors.append("SW ensure_ready failed for SW->Creo assembly leaf build.")

    cmd_results = out.get("command_results") or []
    leaf_res = cmd_results[0] if len(cmd_results) > 0 else {}
    pkg_res = cmd_results[1] if len(cmd_results) > 1 else {}
    for it in leaf_res.get("items") or []:
        source_checks.append(bool(it.get("sldprt_unchanged_by_save_analysis", True)))

    result: dict[str, Any] = {
        "description": (
            "Assembly package exported by SW crosscad_package.py from SW-native measured part "
            "baselines, then built natively in Creo via AssemblyOrchestrator (creo_execute_ir -> "
            "final_reload for parts, compile_assembly_fixed -> creo_execute_plan verify_mode="
            "final_reload for subassembly and top assembly). Fixed-pose component placement."
        ),
        "native_executed": False,
        "saved_reloaded": False,
        "verdict": "failed",
        "sw_package_dir": str(final_pkg),
        "sw_version": sw_version,
        "sw_leaf_build_items": [
            {
                "key": it.get("key"),
                "status": it.get("status"),
                "native_executed": it.get("native_executed"),
                "saved_reloaded": it.get("saved_reloaded"),
                "sw_reloaded_summary": it.get("sw_reloaded_summary"),
                "error": it.get("error"),
            }
            for it in (leaf_res.get("items") or [])
            if isinstance(it, dict)
        ],
        "sw_export_assembly_package_status": pkg_res.get("status"),
        "sw_export_assembly_package_verify_errors": pkg_res.get("verify_errors"),
        "sw_export_assembly_package_error": pkg_res.get("error"),
    }

    manifest = _load_json_if_file(final_pkg / "manifest.json")
    if not isinstance(manifest, dict) or pkg_res.get("status") != "ok":
        result["error"] = "SW crosscad_package assembly export failed or manifest missing."
        return result

    asm_graphs: dict[str, dict[str, Any]] = {}
    for a in manifest.get("assemblies") or []:
        rel = a.get("ir_path") or a.get("file")
        g = _load_json_if_file(final_pkg / str(rel))
        if isinstance(g, dict):
            asm_graphs[str(a.get("asm_key"))] = g

    norm_manifest = build_orchestrator_manifest(manifest, asm_graphs)
    _json_write(
        cfg.work_root / "sw_to_creo" / "normalized_manifest_for_creo_orchestrator.json",
        norm_manifest,
    )
    hashes = _load_json_if_file(final_pkg / "hashes.json") or {}
    pkg_obj = CrossCADPackage(root=final_pkg.resolve(), manifest=norm_manifest, hashes=hashes)

    orch = AssemblyOrchestrator(
        pkg_obj,
        client,
        cfg.work_root / "sw_to_creo" / "creo_assembly_orchestrator_work",
        apply_mates=False,
        on_log=lambda msg: print(f"[ASM-ORCH] {msg}", flush=True),
    )
    try:
        orch_report = await orch.run()
    except Exception as ex:
        infra_errors.append(
            f"Creo AssemblyOrchestrator raised exception: {type(ex).__name__}: {ex}"
        )
        result["error"] = f"{type(ex).__name__}: {ex}"
        return result

    return _summarize_sw_to_creo_assembly_orch(spec, orch_report, result)


def _summarize_sw_to_creo_assembly_orch(
    spec: dict[str, Any], orch_report: dict[str, Any], result: dict[str, Any]
) -> dict[str, Any]:
    top_key = spec["top_asm_key"]
    sub_key = spec["sub_asm_key"]
    parts = orch_report.get("parts") or []
    asms = orch_report.get("assemblies") or []
    top_rec = next((a for a in asms if a.get("asm_key") == top_key), None)
    sub_rec = next((a for a in asms if a.get("asm_key") == sub_key), None)
    all_parts_ok = bool(parts) and all(p.get("status") in ("succeeded", "reused") for p in parts)
    all_asm_reloaded = bool(asms) and all(
        a.get("saved_file_reloaded_and_verified") is True
        and a.get("status") == "assembly_fixed_pass"
        for a in asms
    )
    native_executed = (
        bool(parts)
        and all(
            p.get("status") in ("succeeded", "reused") and bool(p.get("model_id")) for p in parts
        )
        and bool(top_rec)
        and top_rec.get("status") == "assembly_fixed_pass"
    )
    saved_reloaded = bool(
        all_parts_ok
        and all_asm_reloaded
        and top_rec
        and top_rec.get("saved_file_reloaded_and_verified") is True
    )

    expected_counts = count_assembly_instances(spec["top_ir"], {"asm_pin_sub": spec["sub_ir"]})
    pose_comp = (top_rec or {}).get("pose_comparison") or {}
    result.update(
        {
            "native_executed": native_executed,
            "saved_reloaded": saved_reloaded,
            "all_parts_creo_reloaded": all(
                p.get("saved_file_reloaded_and_verified") is True
                for p in parts
                if p.get("status") == "succeeded"
            ),
            "orchestrator_overall_status": orch_report.get("overall_status"),
            "orchestrator_aborted_reason": orch_report.get("aborted_reason"),
            "expected_instance_counts": {
                **expected_counts,
                "note": "3 top-level part instances + 1 subassembly instance = 4 top-level component occurrences; leaf expansion = 5 part instances inside 1 two-piece subassembly.",
            },
            "top_assembly": top_rec,
            "subassembly": sub_rec,
            "parts": parts,
            "instance_count_match": bool(
                pose_comp.get("instance_count_expected") is not None
                and pose_comp.get("instance_count_expected")
                == pose_comp.get("instance_count_actual")
            ),
            "pose_comparison_verdict": pose_comp.get("verdict"),
            "max_trans_err_mm": pose_comp.get("max_trans_err_mm"),
            "max_rot_err": pose_comp.get("max_rot_err") or pose_comp.get("max_rot_err_deg"),
            "bbox_comparison": pose_comp.get("bbox_check") or pose_comp.get("bbox_comparison"),
        }
    )
    result["verdict"] = (
        "assembly_fixed_pass"
        if (
            orch_report.get("overall_status") == "pass"
            and native_executed
            and saved_reloaded
            and pose_comp.get("verdict") == "assembly_fixed_pass"
        )
        else "failed"
    )
    return result


async def run_sw_to_creo_phase(
    client: _CreoClientAdapter, cfg: _Cfg
) -> tuple[dict[str, Any], bool]:
    t0 = time.monotonic()
    started_at = _utc_now()
    infra_errors: list[str] = []
    source_checks: list[bool] = []
    sw_version: str | None = None

    health = _probe_sw_health(f"{cfg.sw_base_url}/health")
    sw_core, sw_version = await _run_sw_to_creo_core(client, cfg, infra_errors, source_checks)
    sw_version = sw_version or sw_core.get("summary", {}).get("sw_version")
    real_suite = await _run_sw_to_creo_real_parts(client, cfg, infra_errors, source_checks)
    asm_suite = await _run_sw_to_creo_assembly(client, cfg, infra_errors, source_checks, sw_version)
    sw_version = asm_suite.get("sw_version") or sw_version

    all_cases = list(sw_core.get("cases") or []) + list(real_suite.get("cases") or []) + [asm_suite]
    native_flags = [bool(c.get("native_executed")) for c in all_cases]
    reload_flags = [bool(c.get("saved_reloaded")) for c in all_cases]
    integ = _phase_integrity_summary(infra_errors, source_checks)

    report = _report_header(
        cfg,
        phase_name="sw_to_creo_conversion_report",
        t_start=t0,
        started_at=started_at,
        sw_version=sw_version,
        case_native_flags=native_flags,
        case_reload_flags=reload_flags,
    )
    report.update(
        {
            "sw_health_initial": health,
            "core_exam_suite": {
                "summary": sw_core["summary"],
                "core_geometry_equivalent_or_better_rate": sw_core["summary"][
                    "core_geometry_equivalent_or_better_rate"
                ],
                "core_pass_rate": sw_core["summary"]["core_geometry_equivalent_or_better_rate"],
                "cases": sw_core["cases"],
            },
            "core_geometry_equivalent_or_better_rate": sw_core["summary"][
                "core_geometry_equivalent_or_better_rate"
            ],
            "core_pass_rate": sw_core["summary"]["core_geometry_equivalent_or_better_rate"],
            "real_parts_suite": real_suite,
            "real_engineering_parts": real_suite,
            "assembly_suite": asm_suite,
            **integ,
        }
    )
    report_path = cfg.report_dir / "conversion_report.json"
    _json_write(report_path, report)
    report["report_path"] = str(report_path)
    print(
        f"[SW->CREO] core eq_or_better={report['core_geometry_equivalent_or_better_rate']:.4f} "
        f"({sw_core['summary']['geometry_equivalent_or_better_count']}/{sw_core['summary']['total_core']}) "
        f"exit_ok={integ['exit_ok']} report={report_path}",
        flush=True,
    )
    return report, bool(integ["exit_ok"])


# ---------------------------------------------------------------------------
# Pure helpers for Creo -> SW assembly leaf mapping
# ---------------------------------------------------------------------------


def collect_leaf_source_stems(graph: dict[str, Any]) -> list[str]:
    """Collect distinct leaf component source stems recursively (skips subasm parents)."""
    stems: set[str] = set()

    def _walk(g: Any) -> None:
        if not isinstance(g, dict):
            return
        for n in g.get("nodes") or []:
            if not isinstance(n, dict) or n.get("type") != "component":
                continue
            sub = n.get("subassembly_graph")
            if isinstance(sub, dict):
                _walk(sub)
                continue
            src = n.get("source") if isinstance(n.get("source"), dict) else {}
            p = src.get("path")
            if isinstance(p, str) and p:
                stems.add(Path(p.replace("\\", "/")).stem)

    _walk(graph)
    return sorted(stems)


def map_stems_via_ir_source_labels(
    raw_ir_source: dict[str, Any],
    assembly_graph: dict[str, Any],
    label_to_part_key: dict[str, str],
    part_graphs_by_key: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    """Map assembly graph leaf `source.path` stems to exported part graphs via feat_name.

    Creo assembly component placement renames component models to instance-copy names
    (C_<hex>_<idx>), so `assembly_export` derives source.path stems from those internal
    names rather than the source .prt filename. Each raw ir_source component still
    carries `feat_name` (our assemble_component label, e.g. BASE_1 / PIN_LEFT), giving
    an exact, order-independent mapping even when one part has multiple instances.
    Pure function; never mutates inputs.
    """
    stem_to_part: dict[str, dict[str, Any]] = {}
    unmatched_labels: list[str] = []

    def _visit(comps: Any) -> None:
        if not isinstance(comps, list):
            return
        for c in comps:
            if not isinstance(c, dict) or c.get("suppressed") is True:
                continue
            sub = c.get("subassembly")
            if isinstance(sub, dict) and isinstance(sub.get("components"), list):
                _visit(sub["components"])
                continue
            mtype = str(c.get("model_type") or "part").lower()
            mname = c.get("model_name")
            if mtype != "part" or not isinstance(mname, str) or not mname:
                continue
            stem = Path(creo_relative_source_name(mname, "part")).stem
            feat_label = str(c.get("feat_name") or "").strip().lower()
            pkey = label_to_part_key.get(feat_label)
            info = part_graphs_by_key.get(pkey or "")
            if pkey and isinstance(info, dict) and info.get("graph") is not None:
                stem_to_part[stem] = {
                    "graph": info["graph"],
                    "model_id": info.get("model_id"),
                    "matched_stem": stem,
                    "matched_name": mname,
                    "matched_label": feat_label,
                    "part_key_logical": pkey,
                }
            else:
                unmatched_labels.append(feat_label)

    if isinstance(raw_ir_source, dict):
        _visit(raw_ir_source.get("components"))
    stems_needed = collect_leaf_source_stems(assembly_graph)
    unmatched_stems = sorted(set(stems_needed) - set(stem_to_part.keys()))
    return {
        "stem_to_part": stem_to_part,
        "mapped_stems": sorted(stem_to_part.keys()),
        "unmatched_stems": unmatched_stems,
        "unmatched_labels": unmatched_labels,
        "unmatched_candidates": [],
        "mapping_method": "ir_source_feat_name_label",
        "ok": not unmatched_stems and bool(stem_to_part),
    }


def map_leaf_exports_to_stems(
    assembly_graph: dict[str, Any], leaf_candidates: list[dict[str, Any]]
) -> dict[str, Any]:
    """Map assembly leaf source stems to Creo-exported part graphs (pure, no guessing)."""
    stems_needed = collect_leaf_source_stems(assembly_graph)
    stems_set = set(stems_needed)
    mapped: dict[str, dict[str, Any]] = {}
    unmatched_candidates: list[dict[str, Any]] = []

    for cand in leaf_candidates or []:
        names = list(cand.get("candidate_names") or [])
        if cand.get("model_name"):
            names.insert(0, cand["model_name"])
        hit = None
        for nm in names:
            if not nm:
                continue
            stem = Path(creo_relative_source_name(str(nm), "part")).stem
            if stem in stems_set and stem not in mapped:
                hit = stem
                break
        if hit is not None:
            mapped[hit] = {
                "graph": cand.get("graph"),
                "model_id": cand.get("model_id"),
                "matched_stem": hit,
                "matched_name": nm,
                "source_path": cand.get("source_path"),
            }
        else:
            unmatched_candidates.append({"candidate_names": names})

    unmatched_stems = sorted(stems_set - set(mapped.keys()))
    return {
        "stem_to_part": mapped,
        "mapped_stems": sorted(mapped.keys()),
        "unmatched_stems": unmatched_stems,
        "unmatched_candidates": unmatched_candidates,
        "ok": not unmatched_stems and bool(mapped),
    }


# ---------------------------------------------------------------------------
# Phase Creo -> SW
# ---------------------------------------------------------------------------


def _creo_small_assembly_part_graphs() -> dict[str, dict[str, Any]]:
    base = build_sw_to_creo_assembly_graphs()["part_graphs"]
    # Derive slightly larger native Creo leaf parts with clean model_names.
    out = {}
    specs = (
        ("p3asm_base", 0.06, 0.04, 0.012, None),
        ("p3asm_pin", 0.0, 0.0, 0.04, 0.016),
        ("p3asm_cap", 0.045, 0.03, 0.01, None),
    )
    for name, hx, hy, depth, diam in specs:
        if diam is not None:
            g = copy.deepcopy(base["asm_pin"])
            g["nodes"][0]["profile"] = [{"kind": "circle", "cx": 0.0, "cy": 0.0, "diameter": diam}]
            g["nodes"][1]["depth"] = depth
        else:
            g = copy.deepcopy(base["asm_base"])
            pts = [(-hx, -hy), (hx, -hy), (hx, hy), (-hx, hy)]
            g["nodes"][0]["profile"] = [
                {
                    "kind": "line",
                    "x1": pts[i][0],
                    "y1": pts[i][1],
                    "x2": pts[(i + 1) % 4][0],
                    "y2": pts[(i + 1) % 4][1],
                }
                for i in range(4)
            ]
            g["nodes"][1]["depth"] = depth
        g["model_name"] = name
        g["document_type"] = "part"
        out[name] = g
    return out


async def _assemble_creo_components(
    client: _CreoClientAdapter, model_id: str, plan_ops: list[dict[str, Any]]
) -> dict[str, Any]:
    _ie, insp = await client.call_tool(
        "creo_inspect_model", {"model_id": model_id, "detail": "compact"}
    )
    inner = insp.get("inspection") if isinstance(insp.get("inspection"), dict) else {}
    rev = insp.get("revision", inner.get("revision"))
    plan_params: dict[str, Any] = {
        "model_id": model_id,
        "operations": plan_ops,
        "verify_mode": "final_reload",
        "wait_seconds": 30,
    }
    if isinstance(rev, int):
        plan_params["expected_revision"] = rev
    is_err, init = await client.call_tool("creo_execute_plan", plan_params)
    job = (
        await _wait_job(client, init, timeout_s=360.0)
        if (not is_err or init.get("job_id"))
        else init
    )
    ok = (not is_err) and job.get("status") == "succeeded"
    err_val = (
        job.get("error")
        or job.get("message")
        or init.get("_raw_text")
        or init.get("error")
        or init.get("message")
        or is_err
    )
    return {
        "ok": ok,
        "native_executed": ok,
        "saved_reloaded": bool(ok and _reloaded_flag(job)),
        "job_status": job.get("status"),
        "job_id": job.get("job_id") or init.get("job_id"),
        "model_id": job.get("model_id") or model_id,
        "error": None if ok else str(err_val),
    }


async def _build_creo_native_small_assembly(
    client: _CreoClientAdapter, cfg: _Cfg
) -> dict[str, Any]:
    """Build native Creo small assembly (M6 proven fixed-placement pattern).

    3 unique leaf parts (base, pin, cap); subassembly with 2 pins; top assembly with
    base + subassembly + extra pin + cap -> 4 top-level component nodes, 5 leaf parts.
    """
    part_specs = _creo_small_assembly_part_graphs()
    ids: dict[str, str] = {}
    build_receipts: dict[str, Any] = {}
    for key in ("p3asm_base", "p3asm_pin", "p3asm_cap"):
        bres = await _build_creo_from_ir(client, ir_dict=part_specs[key])
        build_receipts[key] = {
            "ok": bres["ok"],
            "job_status": bres["job_status"],
            "native_executed": bres["native_executed"],
            "saved_reloaded": bres["saved_reloaded"],
            "model_id": bres["model_id"],
            "error": bres["error"],
        }
        if not bres["ok"] or not bres.get("model_id"):
            return {
                "ok": False,
                "error": f"Native Creo part {key} build failed: {bres['error']}",
                "builds": build_receipts,
            }
        ids[key] = str(bres["model_id"])

    def _fixed_comp(
        label: str, comp_id: str, x_mm: float, y_mm: float, z_mm: float
    ) -> dict[str, Any]:
        return {
            "op": "assemble_component",
            "label": label,
            "source_model_id": comp_id,
            "placement": "fixed",
            "translation": [x_mm, y_mm, z_mm],
        }

    is_err_sub, sub_init = await client.call_tool(
        "creo_new_assembly", {"model_name": "p3asm_sub", "replace_if_exists": True}
    )
    sub_id = sub_init.get("model_id")
    if is_err_sub or not sub_id:
        return {
            "ok": False,
            "error": f"creo_new_assembly p3asm_sub failed: {sub_init}",
            "builds": build_receipts,
        }
    sub_plan = await _assemble_creo_components(
        client,
        str(sub_id),
        [
            _fixed_comp("pin_left", ids["p3asm_pin"], -20.0, 0.0, 0.0),
            _fixed_comp("pin_right", ids["p3asm_pin"], 20.0, 0.0, 0.0),
        ],
    )
    build_receipts["p3asm_sub_plan"] = sub_plan
    if not sub_plan["ok"] or not sub_plan["saved_reloaded"]:
        return {
            "ok": False,
            "error": f"Subassembly build failed: {sub_plan.get('error')}",
            "builds": build_receipts,
        }

    is_err_top, top_init = await client.call_tool(
        "creo_new_assembly", {"model_name": "p3asm_top", "replace_if_exists": True}
    )
    top_id = top_init.get("model_id")
    if is_err_top or not top_id:
        return {
            "ok": False,
            "error": f"creo_new_assembly p3asm_top failed: {top_init}",
            "builds": build_receipts,
        }
    top_plan = await _assemble_creo_components(
        client,
        str(top_id),
        [
            _fixed_comp("base_1", ids["p3asm_base"], 0.0, 0.0, 0.0),
            _fixed_comp("sub_1", str(sub_id), 0.0, 0.0, 12.0),
            _fixed_comp("pin_extra", ids["p3asm_pin"], 45.0, 0.0, 12.0),
            _fixed_comp("cap_1", ids["p3asm_cap"], 0.0, 0.0, 52.0),
        ],
    )
    build_receipts["p3asm_top_plan"] = top_plan
    if not top_plan["ok"] or not top_plan["saved_reloaded"]:
        return {
            "ok": False,
            "error": f"Top assembly build failed: {top_plan.get('error')}",
            "builds": build_receipts,
        }

    watched_ids = {
        "top_asm": str(top_id),
        "sub_asm": str(sub_id),
        "base_prt": ids["p3asm_base"],
        "pin_prt": ids["p3asm_pin"],
        "cap_prt": ids["p3asm_cap"],
    }
    watched_paths: dict[str, str] = {}
    watched_sha_before: dict[str, str] = {}
    for label, mid in watched_ids.items():
        p = await _model_file_path(client, mid)
        if not p or not p.is_file():
            return {
                "ok": False,
                "error": f"Could not resolve model file for {label} ({mid})",
                "builds": build_receipts,
            }
        watched_paths[label] = str(p)
        watched_sha_before[label] = _sha256_file(p)

    _e, mp_top = await client.call_tool("creo_get_mass_properties", {"model_id": str(top_id)})
    if "volume_mm3" not in mp_top and isinstance(mp_top.get("mass_properties"), dict):
        mp_top = mp_top["mass_properties"]
    _e, insp_top_compact = await client.call_tool(
        "creo_inspect_model", {"model_id": str(top_id), "detail": "compact"}
    )

    return {
        "ok": True,
        "top_id": str(top_id),
        "sub_id": str(sub_id),
        "part_model_ids": {
            "base": ids["p3asm_base"],
            "pin": ids["p3asm_pin"],
            "cap": ids["p3asm_cap"],
        },
        "build_receipts": build_receipts,
        "watched_paths": watched_paths,
        "watched_sha_before": watched_sha_before,
        "creo_top_mass_kv": mp_top,
        "creo_top_inspect_compact": insp_top_compact,
    }


async def _run_creo_mode_b_cases(
    client: _CreoClientAdapter, cfg: _Cfg, infra_errors: list[str], source_checks: list[bool]
) -> tuple[dict[str, Any], str | None]:
    all_fixtures = _positive_fixture_paths()
    fixtures = all_fixtures[:8]
    export_dir = cfg.work_root / "exported_creo_ir"
    export_dir.mkdir(parents=True, exist_ok=True)

    prepared, sw_items, creo_prep_errors = await _prepare_mode_b_for_fixtures(
        client, cfg, fixtures, export_dir, source_checks
    )

    # Strictly serial: all Creo jobs above reached terminal before launching SW worker.
    out, ready = cfg.sw_batch(
        [
            {
                "action": "build_graph_and_mode_b",
                "sketch_mode": cfg.sketch_mode,
                "items": sw_items,
            }
        ],
        timeout_s=3600.0,
        tag="creo_to_sw_mode_b",
        subdir="creo_to_sw_sw",
    )
    ready = out.get("ready_result") or ready
    sw_version = (ready or {}).get("sw_version") or out.get("sw_version")
    if not ready or ready.get("status") != "ok":
        infra_errors.append("SW ensure_ready failed during Creo->SW Mode B validation.")

    cmd_res = (out.get("command_results") or [{}])[0] or {}
    sw_by_case = {
        str(it.get("case_name") or it.get("key")): it
        for it in (cmd_res.get("items") or [])
        if isinstance(it, dict)
    }

    cases = _merge_mode_b_case_results(prepared, creo_prep_errors, sw_by_case)
    mode_b_rate = compute_core_pass_rate(cases, verdict_key="verdict")
    indep_rate = compute_core_pass_rate(cases, verdict_key="independent_c3_verdict")
    mode_b_pass_count = sum(
        1 for c in cases if str(c.get("mode_b_verdict") or "").upper() == "PASS"
    )
    all_sha_ok = bool(source_checks) and all(bool(x) for x in source_checks)

    summary = {
        "available_core_fixtures": len(all_fixtures),
        "selected_core_fixtures": len(fixtures),
        "selected_fixture_names": [f.name for f in fixtures],
        "total_core": mode_b_rate["total_core"],
        "mode_b_strict_topology_pass_count": mode_b_rate["strict_topology_pass_count"],
        "mode_b_geometry_equivalent_count": mode_b_rate["geometry_equivalent_count"],
        "mode_b_geometry_equivalent_or_better_count": mode_b_rate[
            "geometry_equivalent_or_better_count"
        ],
        "geometry_equivalent_or_better_count": mode_b_rate["geometry_equivalent_or_better_count"],
        "geometry_equivalent_or_better_rate": mode_b_rate[
            "core_geometry_equivalent_or_better_rate"
        ],
        "mode_b_core_pass_rate": mode_b_rate["core_geometry_equivalent_or_better_rate"],
        "core_geometry_equivalent_or_better_rate": mode_b_rate[
            "core_geometry_equivalent_or_better_rate"
        ],
        "mode_b_pass_count": mode_b_pass_count,
        "mode_b_pass_rate": (mode_b_pass_count / len(cases)) if cases else 0.0,
        "independent_c3_geometry_equivalent_or_better_count": indep_rate[
            "geometry_equivalent_or_better_count"
        ],
        "independent_c3_geometry_equivalent_or_better_rate": indep_rate[
            "core_geometry_equivalent_or_better_rate"
        ],
        "native_executed_count": sum(1 for c in cases if c.get("native_executed")),
        "saved_reloaded_count": sum(1 for c in cases if c.get("saved_reloaded")),
        "all_watched_source_sha256_unchanged": all_sha_ok,
        "approximated_geometry_count": mode_b_rate["approximated_geometry_count"],
        "gap_blocked_count": mode_b_rate["gap_blocked_count"],
        "failed_count": mode_b_rate["failed_count"],
        "sw_version": sw_version,
    }
    return {
        "description": (
            "Creo native fixture build -> read-only export_ir_source (SHA-verified) -> "
            "normalize_creo_ir_source -> Mode B baseline via build_sw_mode_b_baseline -> SW "
            "submit_feature_graph(frozen, density=1000) -> save/close/reopen -> "
            "validate_part_reconstruction + independent C3-lite cross-kernel check."
        ),
        "summary": summary,
        "cases": cases,
    }, sw_version


async def _prepare_mode_b_for_fixtures(
    client: _CreoClientAdapter,
    cfg: _Cfg,
    fixtures: list[Path],
    export_dir: Path,
    source_checks: list[bool],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, str]]:
    prepared: list[dict[str, Any]] = []
    sw_items: list[dict[str, Any]] = []
    creo_prep_errors: dict[str, str] = {}

    for fp in fixtures:
        stem = fp.stem
        fixture_sha_before = _sha256_file(fp) if fp.is_file() else None
        rec: dict[str, Any] = {
            "fixture": fp.name,
            "case_name": stem,
            "fixture_sha256_unchanged": True,
        }
        bres = await _build_creo_from_ir(client, ir_file=fp)
        rec["creo_build_ok"] = bres["ok"]
        rec["creo_source_native_executed"] = bres["native_executed"]
        rec["creo_source_saved_reloaded"] = bres["saved_reloaded"]
        rec["creo_build_s"] = bres["elapsed_s"]
        rec["creo_job_status"] = bres["job_status"]
        rec["creo_model_id"] = bres["model_id"]

        if not bres["ok"] or not bres.get("model_id"):
            creo_prep_errors[stem] = f"Creo fixture build failed: {bres.get('error')}"
            rec["fixture_sha256_unchanged"] = (
                fixture_sha_before == _sha256_file(fp) if fixture_sha_before else False
            )
            source_checks.append(bool(rec["fixture_sha256_unchanged"]))
            prepared.append(rec)
            continue

        exp = await _export_creo_ir_source(
            client, bres["model_id"], f"{stem}_creo_ir_source", export_dir
        )
        source_checks.append(bool(exp.get("source_sha256_unchanged")))
        rec["source_path"] = exp.get("source_path")
        rec["source_sha256_before"] = exp.get("source_sha256_before")
        rec["source_sha256_after"] = exp.get("source_sha256_after")
        rec["source_sha256_unchanged"] = exp.get("source_sha256_unchanged")
        rec["export_ir_source_ok"] = exp.get("ok")
        rec["export_ir_source_s"] = exp.get("elapsed_s")
        rec["exported_ir_source_path"] = exp.get("ir_source_path")
        rec["exported_graph_path"] = exp.get("graph_path")
        rec["exported_baseline_path"] = exp.get("baseline_path")
        rec["fixture_sha256_unchanged"] = (
            fixture_sha_before == _sha256_file(fp) if fixture_sha_before else False
        )
        source_checks.append(bool(rec["fixture_sha256_unchanged"]))

        if not exp.get("ok") or "exported" not in exp:
            creo_prep_errors[stem] = f"Creo export_ir_source failed: {exp.get('error')}"
            prepared.append(rec)
            continue

        exported = exp["exported"]
        rec["_graph"] = exported.graph
        rec["_baseline_dict"] = exported.baseline
        rec["_approximated"] = bool(exported.approximated)
        rec["approximated"] = bool(exported.approximated)
        rec["exported_gap_count"] = len(exported.gaps or [])
        rec["exported_omitted_count"] = len(exported.omitted_features or [])

        try:
            mp0, insp0 = await _measure_creo_part(client, bres["model_id"])
            rec["_creo_native_gb"] = extract_creo_measurement(mp0, insp0)
        except Exception as ex:
            rec["_creo_native_gb"] = None
            rec["creo_native_measure_error"] = f"{type(ex).__name__}: {ex}"

        mb_path = export_dir / f"{stem}.mode_b_baseline.json"
        mb_dict = build_sw_mode_b_baseline(
            exported.baseline,
            sw_density_kg_m3=SW_DENSITY_KG_M3,
            tolerances=_active_core_tolerances(),
            approximated=bool(exported.approximated),
        )
        _json_write(mb_path, mb_dict)
        rec["mode_b_baseline_path"] = str(mb_path)
        report_path = export_dir / f"{stem}.mode_b_report.json"
        saved_sldprt = cfg.work_root / "creo_to_sw" / "sw_mode_b_parts" / f"{stem}.SLDPRT"

        sw_items.append(
            {
                "case_name": stem,
                "key": stem,
                "graph": exported.graph,
                "mode_b_baseline_path": str(mb_path),
                "report_path": str(report_path),
                "saved_sldprt_path": str(saved_sldprt),
                "sketch_mode": cfg.sketch_mode,
            }
        )
        prepared.append(rec)
    return prepared, sw_items, creo_prep_errors


def _merge_mode_b_case_results(
    prepared: list[dict[str, Any]],
    creo_prep_errors: dict[str, str],
    sw_by_case: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    cases: list[dict[str, Any]] = []
    for rec in prepared:
        stem = rec["case_name"]
        sw_it = sw_by_case.get(stem)
        creo_ok = bool(rec.get("creo_build_ok") and rec.get("export_ir_source_ok"))
        case: dict[str, Any] = {
            "fixture": rec["fixture"],
            "case_name": stem,
            "graph_schema_version": (rec.get("_graph") or {}).get("schema_version"),
            "creo_source_native_executed": rec.get("creo_source_native_executed", False),
            "creo_source_saved_reloaded": rec.get("creo_source_saved_reloaded", False),
            "source_sha256_unchanged": rec.get("source_sha256_unchanged"),
            "fixture_sha256_unchanged": rec.get("fixture_sha256_unchanged"),
            "exported_ir_source_path": rec.get("exported_ir_source_path"),
            "exported_graph_path": rec.get("exported_graph_path"),
            "exported_baseline_path": rec.get("exported_baseline_path"),
            "mode_b_baseline_path": rec.get("mode_b_baseline_path"),
            "native_executed": False,
            "saved_reloaded": False,
            "verdict": "failed",
        }

        if not creo_ok:
            case["error"] = creo_prep_errors.get(stem) or "Creo preparation failed"
            case["sw_submitted"] = False
            case["mode_b"] = parse_mode_b_result(None, None)
            case["independent_c3_verdict"] = "failed"
            cases.append(case)
            continue

        case["sw_submitted"] = sw_it is not None
        sw_native = bool(sw_it.get("native_executed")) if sw_it else False
        sw_reload = bool(sw_it.get("saved_reloaded")) if sw_it else False
        # Require BOTH Creo source build/export SHA integrity AND actual SW worker receipts.
        native_executed = bool(sw_native and creo_ok and rec.get("source_sha256_unchanged"))
        saved_reloaded = bool(sw_reload and rec.get("source_sha256_unchanged"))
        case["sw_native_executed"] = sw_native
        case["sw_saved_reloaded"] = sw_reload
        case["native_executed"] = native_executed
        case["saved_reloaded"] = saved_reloaded

        mb_parsed = parse_mode_b_result(
            (sw_it or {}).get("mode_b_report"), (sw_it or {}).get("mode_b_summary")
        )
        case["mode_b"] = mb_parsed
        case["mode_b_verdict"] = mb_parsed.get("verdict")
        case["mode_b_crosscad_verdict"] = mb_parsed.get("crosscad_verdict")
        case["mode_b_summary_str"] = (sw_it or {}).get("mode_b_summary")
        case["mode_b_report_path"] = (sw_it or {}).get("report_path")
        case["sw_saved_part_sha256"] = (sw_it or {}).get("saved_part_sha256")
        case["sw_active_document_path"] = (sw_it or {}).get("active_document_path")
        case["sw_is_dirty_after_reopen"] = (sw_it or {}).get("is_dirty_after_reopen")
        case["sw_elapsed_s"] = (sw_it or {}).get("elapsed_s")
        if sw_it and sw_it.get("status") != "ok":
            case["sw_error"] = sw_it.get("error")
            case["sw_failed_stage"] = sw_it.get("failed_stage")

        ref_gb = creo_baseline_to_geometric(rec["_baseline_dict"])
        sw_gb = None
        if sw_it and isinstance(sw_it.get("reloaded_analysis_doc"), dict):
            try:
                sw_gb = extract_sw_baseline(sw_it["reloaded_analysis_doc"])
            except Exception as ex:
                case["sw_baseline_extract_error"] = f"{type(ex).__name__}: {ex}"

        case["sw_reloaded_summary"] = (sw_it or {}).get("reloaded_summary")
        case["creo_vs_sw_independent_diffs"] = (
            pairwise_metric_diffs(ref_gb, sw_gb, _active_core_tolerances())
            if sw_gb is not None
            else None
        )
        indep_comp = (
            _compare_sw_gb_to_creo_gb(
                sw_gb,
                ref_gb,
                native_executed=sw_native,
                saved_reloaded=sw_reload,
                has_approximated=bool(rec.get("_approximated")),
            )
            if sw_gb is not None
            else None
        )
        case["independent_c3_comparison"] = (
            {
                "verdict": indep_comp.get("verdict"),
                "reason_code": indep_comp.get("reason_code"),
                "metrics_status": {
                    k: v.get("status") for k, v in (indep_comp.get("metrics") or {}).items()
                },
            }
            if indep_comp
            else None
        )
        case["independent_c3_verdict"] = (indep_comp or {}).get("verdict") or "failed"

        if sw_it and sw_it.get("status") == "ok" and native_executed and saved_reloaded:
            tier = mb_parsed.get("effective_tier_verdict")
            case["verdict"] = tier if tier in FOUR_TIER_VERDICTS else "failed"
            if case["verdict"] in GEOMETRY_EQUIVALENT_VERDICTS and (
                case["independent_c3_verdict"] not in GEOMETRY_EQUIVALENT_VERDICTS
                or not case["creo_source_saved_reloaded"]
                or not case["creo_source_native_executed"]
            ):
                case["verdict"] = "failed"
        else:
            case["verdict"] = "failed"
            if not case.get("error"):
                case["error"] = (sw_it or {}).get(
                    "error"
                ) or "SW build/reload/Mode B pipeline not ok"

        cases.append(case)
    return cases


def _fixed_poses_match(graph: dict[str, Any], measurement: dict[str, Any]) -> bool:
    """Compare the fixed fixture by source path and pose, including nested leaf instances."""
    from creo_mechdog.crosscad.assembly_map import parse_component_transform

    top = list(measurement.get("top_level_components") or [])
    leaves = list(measurement.get("leaf_components") or [])

    def consume(pool, path, rotation, translation):
        if not path:
            return False
        for i, observed in enumerate(pool):
            if os.path.normcase(observed.get("path") or "") != os.path.normcase(path):
                continue
            actual = parse_component_transform(observed.get("transform"))
            if (
                observed.get("fixed") is True
                and abs(actual.scale - 1) <= 1e-7
                and math.dist(translation, actual.translation_mm) <= 0.01
                and all(
                    math.dist(a, b) <= 1e-5
                    for a, b in zip(rotation, actual.rotation_matrix_col_vec)
                )
            ):
                pool.pop(i)
                return True
        return False

    def walk(g, parent=None):
        for node in g["nodes"]:
            if node["type"] != "component":
                continue
            pose = parse_component_transform(node["transform"])
            rot, pos = pose.rotation_matrix_col_vec, pose.translation_mm
            if parent:
                matrix, offset = parent
                pos = [math.sumprod(row, pos) + d for row, d in zip(matrix, offset)]
                rot = [[math.sumprod(row, col) for col in zip(*rot)] for row in matrix]
            path = node.get("save_as") or (node.get("source") or {}).get("path")
            if parent is None and not consume(top, path, rot, pos):
                return False
            if node.get("subassembly_graph"):
                if not walk(node["subassembly_graph"], (rot, pos)):
                    return False
            elif not consume(leaves, path, rot, pos):
                return False
        return True

    try:
        return bool(top and leaves) and walk(graph) and not top and not leaves
    except (ValueError, KeyError, TypeError, AttributeError):
        return False


async def _export_creo_small_assembly_for_sw(
    client: _CreoClientAdapter,
    cfg: _Cfg,
    native: dict[str, Any],
    source_checks: list[bool],
) -> tuple[str | None, dict[str, Any]]:
    watched_before = dict(native["watched_sha_before"])
    exp_dir = cfg.work_root / "creo_to_sw" / "small_assembly_export"
    exp_top = await _export_creo_ir_source(
        client, native["top_id"], "small_assembly_top_creo_ir_source", exp_dir
    )
    leaf_exports: list[dict[str, Any]] = []
    part_graphs_by_key: dict[str, dict[str, Any]] = {}
    err: str | None = None
    for label, mid in native["part_model_ids"].items():
        le = await _export_creo_ir_source(client, mid, f"{label}_part_creo_ir_source", exp_dir)
        source_checks.append(bool(le.get("source_sha256_unchanged")))
        if not le.get("ok"):
            err = f"Leaf part export_ir_source failed for {label}: {le.get('error')}"
            break
        src_stem = Path(str(le["source_path"])).stem
        part_graphs_by_key[label] = {"graph": le["exported"].graph, "model_id": mid}
        leaf_exports.append(
            {
                "model_name": src_stem,
                "candidate_names": [src_stem],
                "model_id": mid,
                "graph": le["exported"].graph,
                "source_path": le["source_path"],
            }
        )
    source_checks.append(bool(exp_top.get("source_sha256_unchanged")))

    watched_sha_after = {
        label: (_sha256_file(Path(p)) if Path(p).is_file() else None)
        for label, p in native["watched_paths"].items()
    }
    sha_all_ok = (
        watched_sha_after == watched_before and exp_top.get("source_sha256_unchanged") is True
    )
    source_checks.append(sha_all_ok)

    ctx: dict[str, Any] = {
        "source_asm_and_prt_sha256_before": watched_before,
        "source_asm_and_prt_sha256_after": watched_sha_after,
        "all_source_asm_and_prt_sha256_unchanged": sha_all_ok,
        "creo_top_native_executed": True,
        "creo_top_saved_reloaded": True,
        "creo_export_s": exp_top.get("elapsed_s"),
    }
    if err is not None:
        return err, ctx
    if not exp_top.get("ok") or "exported" not in exp_top:
        return f"Top assembly export_ir_source failed: {exp_top.get('error')}", ctx

    exported = exp_top["exported"]
    ex_graph = exported.graph
    label_to_part_key = {
        "base_1": "base",
        "pin_left": "pin",
        "pin_right": "pin",
        "pin_extra": "pin",
        "cap_1": "cap",
    }
    stems_map = map_stems_via_ir_source_labels(
        exp_top.get("ir_source") or {},
        ex_graph,
        label_to_part_key,
        part_graphs_by_key,
    )
    if not stems_map["ok"]:
        stems_map["fallback_filename_map"] = map_leaf_exports_to_stems(ex_graph, leaf_exports)
    prof_rep = validate_profile(ex_graph)
    expected_counts = count_assembly_instances(ex_graph)
    ctx.update(
        {
            "ex_graph": ex_graph,
            "stems_map": stems_map,
            "expected_counts": expected_counts,
            "sha_all_ok": sha_all_ok,
            "exchange_graph_info": {
                "schema_version": ex_graph.get("schema_version"),
                "exported_baseline_component_count": exported.baseline.get("component_count"),
                "graph_path": exp_top.get("graph_path"),
                "baseline_path": exp_top.get("baseline_path"),
                "mate_nodes": sum(
                    1 for n in ex_graph.get("nodes") or [] if n.get("type") == "mate"
                ),
                "component_nodes_top_level": sum(
                    1 for n in ex_graph.get("nodes") or [] if n.get("type") == "component"
                ),
                "relative_source_paths_note": (
                    "Exchange graph keeps relative source.path filenames from normalize_creo_ir_source; "
                    "only the transient SW execution graph below uses absolute .SLDPRT paths."
                ),
                "leaf_stem_mapping": {
                    k: v["matched_name"] for k, v in stems_map["stem_to_part"].items()
                },
                "unmatched_stems": stems_map["unmatched_stems"],
                "profile_validation_on_exchange_graph": {
                    "schema_version": getattr(prof_rep, "schema_version", None),
                    "errors": list(getattr(prof_rep, "errors", []) or []),
                    "gaps": list(getattr(prof_rep, "gaps", []) or []),
                    "warnings": list(getattr(prof_rep, "warnings", []) or []),
                },
            },
        }
    )
    if not stems_map["ok"]:
        return (
            f"Could not map all leaf stems to Creo exported parts: {stems_map['unmatched_stems']}",
            ctx,
        )
    return None, ctx


async def _build_creo_small_assembly_in_sw(
    cfg: _Cfg,
    ex_graph: dict[str, Any],
    stems_map: dict[str, Any],
    expected_counts: dict[str, Any],
    creo_mp: dict[str, Any],
    sha_all_ok: bool,
    sw_version_hint: str | None,
    infra_errors: list[str],
) -> tuple[dict[str, Any], str | None]:
    sw_res: dict[str, Any] = {}
    sw_parts_dir = cfg.work_root / "creo_to_sw" / "sw_assembly_parts"
    lib_items = []
    stem_to_target_sldprt: dict[str, str] = {}
    for stem, info in stems_map["stem_to_part"].items():
        target = sw_parts_dir / f"{stem}.SLDPRT"
        stem_to_target_sldprt[stem] = str(target)
        lib_items.append(
            {
                "key": stem,
                "part_key": stem,
                "ir_graph": info["graph"],
                "saved_sldprt_path": str(target),
                "sketch_mode": cfg.sketch_mode,
                "skip_package": True,
                "run_save_analysis": False,
            }
        )

    out_lib, ready_lib = cfg.sw_batch(
        [
            {
                "action": "build_and_export_sources",
                "sketch_mode": cfg.sketch_mode,
                "skip_package": True,
                "run_save_analysis": False,
                "items": lib_items,
            }
        ],
        timeout_s=3600.0,
        tag="creo_to_sw_small_assembly_part_library",
        subdir="creo_to_sw_sw",
    )
    sw_version_lib = (
        (ready_lib or {}).get("sw_version") if isinstance(ready_lib, dict) else None
    ) or out_lib.get("sw_version")
    if not ready_lib or ready_lib.get("status") != "ok":
        infra_errors.append(
            "SW ensure_ready failed during Creo small-assembly leaf part library build."
        )
    lib_res = (out_lib.get("command_results") or [{}])[0] or {}
    lib_items_out = lib_res.get("items") or []
    lib_ok = (
        len(lib_items_out) == len(lib_items)
        and all(
            isinstance(it, dict)
            and it.get("status") == "ok"
            and it.get("native_executed")
            and it.get("saved_reloaded")
            for it in lib_items_out
        )
        and all(Path(p).is_file() for p in stem_to_target_sldprt.values())
    )
    sw_res["sw_leaf_part_library"] = [
        {
            "key": it.get("key"),
            "status": it.get("status"),
            "native_executed": it.get("native_executed"),
            "saved_reloaded": it.get("saved_reloaded"),
            "sw_reloaded_summary": it.get("sw_reloaded_summary"),
            "error": it.get("error"),
        }
        for it in lib_items_out
        if isinstance(it, dict)
    ]
    if not lib_ok:
        sw_res["error"] = "SW leaf part library build/reload failed before assembly placement."
        return sw_res, sw_version_lib or sw_version_hint

    # Step 2 SW batch: submit transient assembly graph with SW-built .SLDPRT paths -> save/reopen .SLDASM.
    subasm_save_dir = cfg.work_root / "creo_to_sw" / "sw_assembly_subasms"
    transient_graph, rewrite_info = rewrite_assembly_component_paths(
        ex_graph,
        stem_to_target_sldprt,
        subasm_save_dir=str(subasm_save_dir),
        set_fixed=True,
    )
    transient_graph["document_type"] = "assembly"
    saved_asm_path = str(cfg.work_root / "creo_to_sw" / "sw_small_assembly.SLDASM")
    _json_write(
        cfg.work_root / "creo_to_sw" / "transient_sw_assembly_graph_with_abs_paths.json",
        transient_graph,
    )
    sw_res["transient_graph_rewrite"] = rewrite_info
    sw_res["transient_graph_path_audit_copy"] = str(
        cfg.work_root / "creo_to_sw" / "transient_sw_assembly_graph_with_abs_paths.json"
    )

    out_asm, ready_asm = cfg.sw_batch(
        [
            {
                "action": "build_graph_and_mode_b",
                "sketch_mode": cfg.sketch_mode,
                "items": [
                    {
                        "case_name": "small_assembly",
                        "key": "small_assembly",
                        "graph": transient_graph,
                        "document_type": "assembly",
                        "saved_sldprt_path": saved_asm_path,
                        "sketch_mode": cfg.sketch_mode,
                    }
                ],
            }
        ],
        timeout_s=3600.0,
        tag="creo_to_sw_small_assembly_build",
        subdir="creo_to_sw_sw",
    )
    sw_version_asm = (
        (ready_asm or {}).get("sw_version") if isinstance(ready_asm, dict) else None
    ) or out_asm.get("sw_version")
    if not ready_asm or ready_asm.get("status") != "ok":
        infra_errors.append("SW ensure_ready failed during Creo small-assembly SW execution.")
    asm_items_out = ((out_asm.get("command_results") or [{}])[0] or {}).get("items") or []
    sw_it = asm_items_out[0] if asm_items_out else {}

    sw_asm_meas = (sw_it or {}).get("assembly_measurement") or {}
    mp_kv = sw_asm_meas.get("mass_properties_kv") or {}
    creo_vol_m3 = (
        (float(creo_mp["volume_mm3"]) * 1e-9)
        if isinstance(creo_mp.get("volume_mm3"), (int, float))
        else None
    )
    sw_vol_m3 = mp_kv.get("volume") if isinstance(mp_kv.get("volume"), (int, float)) else None
    vol_rel = (
        abs(sw_vol_m3 - creo_vol_m3) / max(abs(creo_vol_m3), 1e-30)
        if (creo_vol_m3 is not None and sw_vol_m3 is not None)
        else None
    )

    expected_top = expected_counts["top_level_component_count"]
    expected_leaf = expected_counts["leaf_instance_count"]
    sw_top = sw_asm_meas.get("top_level_component_count")
    sw_leaf = sw_asm_meas.get("leaf_component_count")
    top_match = sw_top is not None and int(sw_top) == int(expected_top)
    leaf_match = sw_leaf is not None and int(sw_leaf) == int(expected_leaf)

    native_executed = bool(sw_it.get("native_executed"))
    saved_reloaded = bool(sw_it.get("saved_reloaded") and sw_it.get("status") == "ok")
    sw_res.update(
        {
            "native_executed": native_executed,
            "saved_reloaded": saved_reloaded,
            "status": "ok"
            if (sw_it.get("status") == "ok" and native_executed and saved_reloaded)
            else "error",
            "sw_version": sw_it.get("sw_version")
            or sw_version_asm
            or sw_version_lib
            or sw_version_hint,
            "sw_build_summary": sw_it.get("build_summary"),
            "sw_saved_assembly_path": sw_it.get("saved_path") or saved_asm_path,
            "sw_saved_assembly_sha256": sw_it.get("saved_part_sha256"),
            "sw_active_document_path": sw_it.get("active_document_path"),
            "sw_is_dirty_after_reopen": sw_it.get("is_dirty_after_reopen"),
            "sw_assembly_measurement": sw_asm_meas,
            "instance_count_comparison": {
                "creo_expected_top_level_component_count": expected_top,
                "sw_actual_top_level_component_count": sw_top,
                "creo_expected_leaf_instance_count": expected_leaf,
                "sw_actual_leaf_component_count": sw_leaf,
                "top_level_count_match": top_match,
                "leaf_count_match": leaf_match,
            },
            "mass_and_bbox_comparison": {
                "creo_top_volume_m3": creo_vol_m3,
                "sw_reloaded_assembly_volume_m3": sw_vol_m3,
                "volume_rel_diff": vol_rel,
                "sw_bbox_m": sw_asm_meas.get("bbox_m"),
                "note": "Assembly volume sums placed solids; fixed placement comparison is pose/instance based.",
            },
            "elapsed_s_sw": sw_it.get("elapsed_s"),
            "error": sw_it.get("error"),
        }
    )
    sw_res["poses_match"] = _fixed_poses_match(transient_graph, sw_asm_meas)
    sw_res["assembly_fixed_pass_in_sw"] = bool(
        sw_res["poses_match"]
        and vol_rel is not None
        and vol_rel <= _active_core_tolerances().volume_rel
        and sw_res["status"] == "ok"
        and top_match
        and leaf_match
        and sha_all_ok
    )
    return sw_res, sw_res["sw_version"]


async def _run_creo_small_assembly(
    client: _CreoClientAdapter,
    cfg: _Cfg,
    infra_errors: list[str],
    source_checks: list[bool],
    sw_version_hint: str | None,
) -> tuple[dict[str, Any], str | None]:
    native = await _build_creo_native_small_assembly(client, cfg)
    out_res: dict[str, Any] = {
        "description": (
            "Native Creo small assembly (4 top-level component nodes, 5 leaf parts including a "
            "2-pin subassembly) exported via read-only export_ir_source, normalized via "
            "normalize_creo_ir_source; Creo child parts rebuilt natively in SW to .SLDPRT, "
            "component source paths rewritten to those SW-built .SLDPRT absolute paths in a "
            "transient graph (exchange graph kept relative), built in SW via submit_feature_graph, "
            "saved/reopened and measured with analyze_assembly."
        ),
        "native_executed": False,
        "saved_reloaded": False,
        "status": "error",
        "sw_version": sw_version_hint,
    }
    if not native.get("ok"):
        out_res["error"] = native.get("error")
        out_res["creo_native_builds"] = native.get("builds")
        return out_res, sw_version_hint

    err, ctx = await _export_creo_small_assembly_for_sw(client, cfg, native, source_checks)
    ex_graph = ctx.pop("ex_graph", None)
    expected_counts = ctx.pop("expected_counts", None)
    stems_map = ctx.pop("stems_map", None)
    sha_all_ok = bool(ctx.pop("sha_all_ok", False))
    out_res.update(ctx)
    out_res["expected_instance_counts_from_creo_export"] = expected_counts
    if (
        err is not None
        or ex_graph is None
        or expected_counts is None
        or not isinstance(stems_map, dict)
    ):
        out_res["error"] = err or "Creo small assembly export failed."
        return out_res, sw_version_hint

    sw_res, sw_ver = await _build_creo_small_assembly_in_sw(
        cfg,
        ex_graph,
        stems_map,
        expected_counts,
        native.get("creo_top_mass_kv") or {},
        sha_all_ok,
        sw_version_hint,
        infra_errors,
    )
    out_res["creo_native_builds"] = native.get("build_receipts")
    out_res.update(sw_res)
    return out_res, sw_ver


async def run_creo_to_sw_phase(
    client: _CreoClientAdapter, cfg: _Cfg
) -> tuple[dict[str, Any], bool]:
    t0 = time.monotonic()
    started_at = _utc_now()
    infra_errors: list[str] = []
    source_checks: list[bool] = []
    sw_version: str | None = None

    health = _probe_sw_health(f"{cfg.sw_base_url}/health")
    mode_b_suite, sw_version = await _run_creo_mode_b_cases(
        client, cfg, infra_errors, source_checks
    )
    small_asm, sw_version2 = await _run_creo_small_assembly(
        client, cfg, infra_errors, source_checks, sw_version
    )
    sw_version = (
        sw_version2
        or sw_version
        or (small_asm.get("sw_version") if isinstance(small_asm.get("sw_version"), str) else None)
    )

    # Top-level flags reflect primary Core part suite (assembly reported separately and combined in flags detail).
    core_cases = mode_b_suite.get("cases") or []
    core_native = [bool(c.get("native_executed")) for c in core_cases]
    core_reload = [bool(c.get("saved_reloaded")) for c in core_cases]
    integ = _phase_integrity_summary(infra_errors, source_checks)

    report = _report_header(
        cfg,
        phase_name="creo_to_sw_report",
        t_start=t0,
        started_at=started_at,
        sw_version=sw_version,
        case_native_flags=core_native,
        case_reload_flags=core_reload,
    )
    report.update(
        {
            "sw_health_initial": health,
            "top_level_flags_scope": "core_mode_b_suite (small_assembly flags reported in small_assembly and all_suites_flags_all)",
            "all_suites_flags_all": {
                "native_executed_all": bool(all(core_native) and small_asm.get("native_executed")),
                "saved_reloaded_all": bool(all(core_reload) and small_asm.get("saved_reloaded")),
            },
            "small_assembly": small_asm,
            **mode_b_suite,
            **integ,
        }
    )
    report["geometry_equivalent_or_better_rate"] = mode_b_suite["summary"][
        "geometry_equivalent_or_better_rate"
    ]
    report["core_pass_rate"] = mode_b_suite["summary"]["geometry_equivalent_or_better_rate"]
    report_path = cfg.report_dir / "creo_to_sw_report.json"
    _json_write(report_path, report)
    report["report_path"] = str(report_path)
    print(
        f"[CREO->SW] Mode B eq_or_better={report['geometry_equivalent_or_better_rate']:.4f} "
        f"({mode_b_suite['summary']['geometry_equivalent_or_better_count']}/{mode_b_suite['summary']['total_core']}), "
        f"small_assembly={small_asm.get('status')} exit_ok={integ['exit_ok']} report={report_path}",
        flush=True,
    )
    return report, bool(integ["exit_ok"])


# ---------------------------------------------------------------------------
# Phase roundtrip: SW -> Creo -> SW (Chain A) and Creo -> SW -> Creo (Chain B)
# ---------------------------------------------------------------------------


ROUNDTRIP_FIXTURE_NUMBERS = (1, 2, 3, 4, 8)


def _roundtrip_fixture_paths() -> list[Path]:
    selected: list[Path] = []
    all_fix = _positive_fixture_paths()
    for num in ROUNDTRIP_FIXTURE_NUMBERS:
        match = next(
            (p for p in all_fix if re.match(rf"^{num:02d}_", p.name)),
            None,
        )
        if match is not None:
            selected.append(match)
    return selected


def _with_verdict(diffs: dict[str, Any], comp: dict[str, Any] | None) -> dict[str, Any]:
    out = dict(diffs or {})
    out["verdict"] = (comp or {}).get("verdict")
    out["reason_code"] = (comp or {}).get("reason_code")
    return out


def _graph_has_approx_nodes(graph: Any) -> bool:
    if not isinstance(graph, dict):
        return False
    return any(
        isinstance(n, dict) and bool(n.get("approximated")) for n in (graph.get("nodes") or [])
    )


async def _roundtrip_chain_a(
    client: _CreoClientAdapter,
    cfg: _Cfg,
    fp: Path,
    infra_errors: list[str],
    source_checks: list[bool],
) -> dict[str, Any]:
    """Chain A: SW Hop0 (native SW + package) -> Creo Hop1 (IR rebuild) -> SW Hop2 (Creo IR export)."""
    stem = fp.stem
    t_chain0 = time.monotonic()
    chain_dir = cfg.work_root / "roundtrip" / stem / "chain_a"
    chain_dir.mkdir(parents=True, exist_ok=True)
    rec: dict[str, Any] = {
        "chain": "SW->Creo->SW",
        "fixture": fp.name,
        "fixture_key": stem,
        "fixture_path": str(fp),
        "status": "error",
        "native_executed": False,
        "saved_reloaded": False,
        "full_two_hop_completed": False,
        "failed_at_hop": None,
    }
    fix_sha_before = _sha256_file(fp)

    # ---- Hop 0: native SW build/reload/measure + crosscad_package export ----
    sw_version, it0, hop0_gb = _chain_a_hop0_sw(cfg, stem, fp, chain_dir, infra_errors, rec)
    if rec["hop0"]["status"] != "ok" or hop0_gb is None:
        rec["failed_at_hop"] = "hop0_sw_build_or_package"
        rec["status"] = "blocked_hop0_sw_failed"
        rec["total_chain_time_s"] = round(time.monotonic() - t_chain0, 3)
        source_checks.append(fix_sha_before == _sha256_file(fp))
        return rec

    # ---- Hop 1: Creo builds from Hop 0 package IR -> final_reload -> measure ----
    bres1, creo1_gb = await _chain_a_hop1_creo(client, it0, hop0_gb, rec)

    if not bres1.get("model_id"):
        rec["failed_at_hop"] = "hop1_creo_build"
        rec["status"] = "blocked_hop1_creo_failed"
        rec["native_executed"] = False
        rec["saved_reloaded"] = False
        rec["total_chain_time_s"] = round(time.monotonic() - t_chain0, 3)
        source_checks.append(fix_sha_before == _sha256_file(fp))
        return rec

    # ---- Hop 2: read-only export_ir_source on Creo Hop1 -> SW rebuild from exported IR ----
    sw_version, hop2_gb, hop2_graph = await _chain_a_hop2_sw(
        client, cfg, stem, chain_dir, bres1, sw_version, infra_errors, source_checks, rec
    )
    hop2_native_all = bool(rec["hop2"]["native_executed"])
    hop2_reload_all = bool(rec["hop2"]["saved_reloaded"])
    hop2_c3 = (
        _compare_sw_gb_to_creo_gb(
            hop0_gb,
            hop2_gb,
            native_executed=hop2_native_all,
            saved_reloaded=hop2_reload_all,
            has_approximated=_graph_has_approx_nodes(hop2_graph),
        )
        if hop2_gb is not None
        else None
    )
    rec["hop2_vs_hop0"] = _with_verdict(
        pairwise_metric_diffs(hop0_gb, hop2_gb, _active_core_tolerances())
        if hop2_gb is not None
        else {},
        hop2_c3,
    )
    rec["hop2_vs_hop1"] = _with_verdict(
        pairwise_metric_diffs(creo1_gb, hop2_gb, _active_core_tolerances())
        if (hop2_gb is not None and creo1_gb is not None)
        else {},
        _compare_sw_gb_to_creo_gb(
            sw_gb=hop2_gb,
            creo_gb=creo1_gb,
            native_executed=hop2_native_all,
            saved_reloaded=hop2_reload_all,
        )
        if hop2_gb is not None
        else None,
    )
    rec["hop2_elapsed_s"] = rec["hop2"].get("elapsed_s")

    hop0_sldprt = chain_dir / f"{stem}_hop0_sw.SLDPRT"
    hop0_sha_final = _sha256_file(hop0_sldprt) if hop0_sldprt.is_file() else None
    hop0_sha_ok = (
        rec["hop0"]["sldprt_sha256"] is not None and hop0_sha_final == rec["hop0"]["sldprt_sha256"]
    )
    rec["hop0_sldprt_sha256_unchanged"] = hop0_sha_ok
    source_checks.append(hop0_sha_ok)
    fix_sha_ok = fix_sha_before == _sha256_file(fp)
    source_checks.append(fix_sha_ok)

    rec["native_executed"] = bool(
        rec["hop0"]["native_executed"] and rec["hop1"]["native_executed"] and hop2_native_all
    )
    rec["saved_reloaded"] = bool(
        rec["hop0"]["saved_reloaded"] and rec["hop1"]["saved_reloaded"] and hop2_reload_all
    )
    rec["full_two_hop_completed"] = bool(
        rec["native_executed"]
        and rec["saved_reloaded"]
        and rec["hop2"]["status"] == "ok"
        and rec["hop1"]["status"] == "ok"
        and rec["hop0"]["status"] == "ok"
    )
    rec["status"] = "ok" if rec["full_two_hop_completed"] else "partial_or_failed"
    if not rec["full_two_hop_completed"]:
        rec["failed_at_hop"] = rec["failed_at_hop"] or (
            "hop2_sw_build" if rec["hop2"]["status"] != "ok" else "hop1_flags_not_verified"
        )
    rec["sw_version"] = sw_version
    rec["total_chain_time_s"] = round(time.monotonic() - t_chain0, 3)
    return rec


def _chain_a_hop0_sw(
    cfg: _Cfg,
    stem: str,
    fp: Path,
    chain_dir: Path,
    infra_errors: list[str],
    rec: dict[str, Any],
) -> tuple[str | None, dict[str, Any], Any]:
    hop0_t0 = time.monotonic()
    hop0_sldprt = chain_dir / f"{stem}_hop0_sw.SLDPRT"
    hop0_pkg = chain_dir / "hop0_sw_package"
    pkey = sw_worker.sanitize_package_part_key(stem, fallback="part")
    out0, ready0 = cfg.sw_batch(
        [
            {
                "action": "build_and_export_sources",
                "package_dir": str(hop0_pkg),
                "sketch_mode": cfg.sketch_mode,
                "items": [
                    {
                        "key": stem,
                        "part_key": pkey,
                        "graph_path": str(fp),
                        "saved_sldprt_path": str(hop0_sldprt),
                        "sketch_mode": cfg.sketch_mode,
                    }
                ],
            }
        ],
        timeout_s=1800.0,
        tag=f"rt_{stem}_chainA_hop0",
        subdir=f"roundtrip/{stem}/chain_a",
    )
    ready0 = out0.get("ready_result") or ready0
    sw_version = (ready0 or {}).get("sw_version") or out0.get("sw_version")
    if not ready0 or ready0.get("status") != "ok":
        infra_errors.append(f"Chain A Hop 0 SW ensure_ready failed ({stem}).")

    it0_list = ((out0.get("command_results") or [{}])[0] or {}).get("items") or []
    it0 = it0_list[0] if it0_list else {}
    hop0_gb = None
    try:
        if isinstance(it0.get("analysis_doc"), dict):
            hop0_gb = extract_sw_baseline(it0["analysis_doc"])
    except Exception as ex:
        rec["hop0_gb_error"] = f"{type(ex).__name__}: {ex}"

    hop0_native = bool(it0.get("native_executed")) and it0.get("status") == "ok"
    hop0_reload = bool(it0.get("saved_reloaded")) and it0.get("status") == "ok"
    hop0_sha_after_batch = _sha256_file(hop0_sldprt) if hop0_sldprt.is_file() else None
    rec["hop0"] = {
        "hop": 0,
        "kernel": "SolidWorks",
        "status": "ok" if (hop0_native and hop0_reload and it0.get("part_ir_path")) else "error",
        "native_executed": hop0_native,
        "saved_reloaded": hop0_reload,
        "sw_version": it0.get("sw_version") or sw_version,
        "elapsed_s": it0.get("elapsed_s") or round(time.monotonic() - hop0_t0, 3),
        "sldprt_path": str(hop0_sldprt),
        "sldprt_sha256": hop0_sha_after_batch,
        "ir_source_kind": it0.get("ir_source_kind"),
        "package_part_ir_path": it0.get("part_ir_path"),
        "package_part_baseline_path": it0.get("part_baseline_path"),
        "package_dir": it0.get("package_dir"),
        "sw_reloaded_summary": it0.get("sw_reloaded_summary"),
        "error": it0.get("error") or it0.get("package_error"),
    }
    rec["hop0_elapsed_s"] = rec["hop0"]["elapsed_s"]
    return sw_version, it0, hop0_gb


async def _chain_a_hop1_creo(
    client: _CreoClientAdapter,
    it0: dict[str, Any],
    hop0_gb: Any,
    rec: dict[str, Any],
) -> tuple[dict[str, Any], Any]:
    hop1_t0 = time.monotonic()
    bres1 = await _build_creo_from_ir(client, ir_file=it0["part_ir_path"])
    creo1_gb = None
    if bres1["status_ok"] and bres1.get("model_id"):
        try:
            mp1, insp1 = await _measure_creo_part(client, bres1["model_id"])
            creo1_gb = extract_creo_measurement(mp1, insp1)
        except Exception as ex:
            rec["hop1_measure_error"] = f"{type(ex).__name__}: {ex}"

    hop1_native = bool(bres1["native_executed"])
    hop1_reload = bool(bres1["saved_reloaded"])
    hop1_c3 = _compare_sw_gb_to_creo_gb(
        hop0_gb,
        creo1_gb,
        native_executed=hop1_native,
        saved_reloaded=hop1_reload,
        has_approximated=_graph_has_approx_nodes(it0.get("export_ir")),
    )
    hop1_ok = bool(hop1_native and hop1_reload and creo1_gb is not None and bres1["ok"])
    rec["hop1"] = {
        "hop": 1,
        "kernel": "Creo",
        "status": "ok" if hop1_ok else "error",
        "native_executed": hop1_native,
        "saved_reloaded": hop1_reload,
        "creo_version": CREO_VERSION_STR,
        "elapsed_s": bres1["elapsed_s"],
        "job_status": bres1["job_status"],
        "job_id": bres1["job_id"],
        "model_id": bres1["model_id"],
        "input_ir_file": it0["part_ir_path"],
        "error": bres1.get("error") if not bres1["ok"] else None,
    }
    rec["hop1_vs_hop0"] = _with_verdict(
        pairwise_metric_diffs(hop0_gb, creo1_gb, _active_core_tolerances())
        if creo1_gb is not None
        else {},
        hop1_c3,
    )
    rec["hop1_vs_hop0_elapsed_s"] = round(bres1["elapsed_s"], 3)
    rec["hop1_vs_hop0_c3_comparison"] = hop1_c3
    rec["hop1_elapsed_s"] = round(time.monotonic() - hop1_t0, 3)
    hop0_sldprt = Path(rec["hop0"]["sldprt_path"])
    hop0_sha_after_hop1 = _sha256_file(hop0_sldprt) if hop0_sldprt.is_file() else None
    rec["hop0_sldprt_sha256_unchanged_after_hop1"] = (
        rec["hop0"]["sldprt_sha256"] is not None
        and hop0_sha_after_hop1 == rec["hop0"]["sldprt_sha256"]
    )
    return bres1, creo1_gb


async def _chain_a_hop2_sw(
    client: _CreoClientAdapter,
    cfg: _Cfg,
    stem: str,
    chain_dir: Path,
    bres1: dict[str, Any],
    sw_version: str | None,
    infra_errors: list[str],
    source_checks: list[bool],
    rec: dict[str, Any],
) -> tuple[str | None, Any, dict[str, Any] | None]:
    exp1 = await _export_creo_ir_source(
        client,
        bres1["model_id"],
        f"{stem}_chainA_hop1_creo_export",
        chain_dir / "hop2_creo_export",
    )
    source_checks.append(bool(exp1.get("source_sha256_unchanged")))
    rec["hop1_export_ir_source_sha256_unchanged"] = exp1.get("source_sha256_unchanged")

    hop2_gb = None
    if exp1.get("ok") and isinstance(exp1.get("exported"), object):
        hop2_graph = exp1["exported"].graph
        hop2_sldprt = chain_dir / f"{stem}_hop2_sw.SLDPRT"
        out2, ready2 = cfg.sw_batch(
            [
                {
                    "action": "build_graph_and_mode_b",
                    "sketch_mode": cfg.sketch_mode,
                    "items": [
                        {
                            "case_name": stem,
                            "key": stem,
                            "graph": hop2_graph,
                            "saved_sldprt_path": str(hop2_sldprt),
                            "sketch_mode": cfg.sketch_mode,
                        }
                    ],
                }
            ],
            timeout_s=1800.0,
            tag=f"rt_{stem}_chainA_hop2",
            subdir=f"roundtrip/{stem}/chain_a",
        )
        ready2 = out2.get("ready_result") or ready2
        sw_version = (
            ((ready2 or {}).get("sw_version") if isinstance(ready2, dict) else None)
            or out2.get("sw_version")
            or sw_version
        )
        if not ready2 or ready2.get("status") != "ok":
            infra_errors.append(f"Chain A Hop 2 SW ensure_ready failed ({stem}).")
        it2_list = ((out2.get("command_results") or [{}])[0] or {}).get("items") or []
        it2 = it2_list[0] if it2_list else {}
        try:
            if isinstance(it2.get("reloaded_analysis_doc"), dict):
                hop2_gb = extract_sw_baseline(it2["reloaded_analysis_doc"])
        except Exception as ex:
            rec["hop2_gb_error"] = f"{type(ex).__name__}: {ex}"
        hop2_native = bool(it2.get("native_executed")) and it2.get("status") == "ok"
        hop2_reload = bool(it2.get("saved_reloaded")) and it2.get("status") == "ok"
        hop2_status = "ok" if (hop2_native and hop2_reload and hop2_gb is not None) else "error"
        rec["hop2"] = {
            "hop": 2,
            "kernel": "SolidWorks",
            "status": hop2_status,
            "native_executed": bool(it2.get("native_executed")),
            "saved_reloaded": bool(it2.get("saved_reloaded")),
            "sw_version": it2.get("sw_version") or sw_version,
            "elapsed_s": it2.get("elapsed_s"),
            "sldprt_path": str(hop2_sldprt),
            "saved_part_sha256": it2.get("saved_part_sha256"),
            "input_ir_method": "creo_export_ir_source_of_hop1_normalized",
            "input_graph_path": exp1.get("graph_path"),
            "build_summary": it2.get("build_summary"),
            "sw_reloaded_summary": it2.get("reloaded_summary"),
            "error": it2.get("error"),
        }
    else:
        hop2_graph = None
        rec["hop2"] = {
            "hop": 2,
            "kernel": "SolidWorks",
            "status": "blocked_creo_export_ir_source_failed",
            "native_executed": False,
            "saved_reloaded": False,
            "sw_version": sw_version,
            "elapsed_s": exp1.get("elapsed_s"),
            "error": exp1.get("error"),
        }
    return sw_version, hop2_gb, hop2_graph


async def _roundtrip_chain_b(
    client: _CreoClientAdapter,
    cfg: _Cfg,
    fp: Path,
    infra_errors: list[str],
    source_checks: list[bool],
) -> dict[str, Any]:
    """Chain B: Creo Hop0 -> SW Hop1 (from Creo IR) -> Creo Hop2 (from SW Hop1 exported IR)."""
    stem = fp.stem
    t_chain0 = time.monotonic()
    chain_dir = cfg.work_root / "roundtrip" / stem / "chain_b"
    chain_dir.mkdir(parents=True, exist_ok=True)
    rec: dict[str, Any] = {
        "chain": "Creo->SW->Creo",
        "fixture": fp.name,
        "fixture_key": stem,
        "fixture_path": str(fp),
        "status": "error",
        "native_executed": False,
        "saved_reloaded": False,
        "full_two_hop_completed": False,
        "failed_at_hop": None,
    }
    fix_sha_before = _sha256_file(fp)
    sw_version = None

    # ---- Hop 0: native Creo build -> final_reload -> measure ----
    creo0_gb, _ = await _chain_b_hop0_creo(client, fp, rec)
    if rec["hop0"]["status"] != "ok":
        rec["failed_at_hop"] = "hop0_creo_build"
        rec["status"] = "blocked_hop0_creo_failed"
        rec["total_chain_time_s"] = round(time.monotonic() - t_chain0, 3)
        source_checks.append(fix_sha_before == _sha256_file(fp))
        return rec

    # ---- Hop 1: Creo export_ir_source -> normalize -> SW build/save/reopen/measure ----
    sw_version, sw1_gb, hop1_native_flag, hop1_reload_flag = await _chain_b_hop1_sw(
        client, cfg, stem, chain_dir, creo0_gb, sw_version, source_checks, infra_errors, rec
    )
    hop1_sldprt = chain_dir / f"{stem}_hop1_sw.SLDPRT"
    if rec["hop1"]["status"] != "ok" or not hop1_sldprt.is_file():
        rec["failed_at_hop"] = "hop1_sw_build"
        rec["status"] = "blocked_hop1_sw_failed"
        rec["native_executed"] = False
        rec["saved_reloaded"] = False
        rec["total_chain_time_s"] = round(time.monotonic() - t_chain0, 3)
        source_checks.append(fix_sha_before == _sha256_file(fp))
        return rec

    # ---- Hop 2: SW Hop1 -> save_analysis deterministic ir.graph (fallback decompose_25d) -> Creo ----
    sw_version = await _chain_b_hop2_creo(
        client, cfg, stem, chain_dir, sw1_gb, creo0_gb, sw_version, source_checks, infra_errors, rec
    )

    hop0_prt_str = rec["hop0"].get("prt_path")
    hop0_sha_end = (
        _sha256_file(Path(hop0_prt_str)) if hop0_prt_str and Path(hop0_prt_str).is_file() else None
    )
    hop0_prt_unchanged = (
        rec["hop0"].get("prt_sha256") is not None and hop0_sha_end == rec["hop0"]["prt_sha256"]
    )
    rec["hop0_prt_sha256_unchanged"] = hop0_prt_unchanged
    source_checks.append(hop0_prt_unchanged)
    source_checks.append(fix_sha_before == _sha256_file(fp))

    hop2_native = bool(rec["hop2"].get("native_executed"))
    hop2_reload = bool(rec["hop2"].get("saved_reloaded"))
    hop2_ir_method = rec["hop2_ir_method"]
    rec["native_executed"] = bool(
        rec["hop0"]["native_executed"] and hop1_native_flag and hop2_native
    )
    rec["saved_reloaded"] = bool(rec["hop0"]["saved_reloaded"] and hop1_reload_flag and hop2_reload)
    rec["full_two_hop_completed"] = bool(
        rec["native_executed"]
        and rec["saved_reloaded"]
        and rec["hop2"]["status"] == "ok"
        and rec["hop1"]["status"] == "ok"
    )
    rec["full_two_hop_completed_strict_save_analysis_ir"] = bool(
        rec["full_two_hop_completed"] and hop2_ir_method == "sw_save_analysis_ir_graph"
    )
    rec["status"] = (
        "ok"
        if rec["full_two_hop_completed"]
        else (
            "blocked_no_sw_ir_export"
            if hop2_ir_method == "blocked_no_sw_ir_export"
            else "partial_or_failed"
        )
    )
    if not rec["full_two_hop_completed"] and rec["status"] != "blocked_no_sw_ir_export":
        rec["failed_at_hop"] = "hop2_creo_build_or_reload"
    rec["sw_version"] = sw_version
    rec["total_chain_time_s"] = round(time.monotonic() - t_chain0, 3)
    return rec


async def _chain_b_hop0_creo(
    client: _CreoClientAdapter, fp: Path, rec: dict[str, Any]
) -> tuple[Any, Path | None]:
    bres0 = await _build_creo_from_ir(client, ir_file=fp)
    creo0_gb = None
    if bres0["status_ok"] and bres0.get("model_id"):
        try:
            mp0, insp0 = await _measure_creo_part(client, bres0["model_id"])
            creo0_gb = extract_creo_measurement(mp0, insp0)
        except Exception as ex:
            rec["hop0_measure_error"] = f"{type(ex).__name__}: {ex}"
    hop0_prt = await _model_file_path(client, bres0["model_id"]) if bres0.get("model_id") else None
    hop0_sha0 = _sha256_file(hop0_prt) if hop0_prt and hop0_prt.is_file() else None
    hop0_ok = bool(bres0["ok"] and creo0_gb is not None and hop0_sha0 is not None)
    rec["hop0"] = {
        "hop": 0,
        "kernel": "Creo",
        "status": "ok" if hop0_ok else "error",
        "native_executed": bres0["native_executed"],
        "saved_reloaded": bres0["saved_reloaded"],
        "creo_version": CREO_VERSION_STR,
        "elapsed_s": bres0["elapsed_s"],
        "model_id": bres0["model_id"],
        "job_id": bres0["job_id"],
        "prt_path": str(hop0_prt) if hop0_prt else None,
        "prt_sha256": hop0_sha0,
        "error": bres0.get("error") if not bres0["ok"] else None,
    }
    rec["hop0_elapsed_s"] = rec["hop0"]["elapsed_s"]
    return creo0_gb, hop0_prt


async def _chain_b_hop1_sw(
    client: _CreoClientAdapter,
    cfg: _Cfg,
    stem: str,
    chain_dir: Path,
    creo0_gb: Any,
    sw_version: str | None,
    source_checks: list[bool],
    infra_errors: list[str],
    rec: dict[str, Any],
) -> tuple[str | None, Any, bool, bool]:
    exp0 = await _export_creo_ir_source(
        client,
        rec["hop0"]["model_id"],
        f"{stem}_chainB_hop0_creo_export",
        chain_dir / "hop1_creo_export",
    )
    source_checks.append(bool(exp0.get("source_sha256_unchanged")))
    rec["hop0_prt_sha256_unchanged_across_export"] = exp0.get("source_sha256_unchanged")
    hop1_sldprt = chain_dir / f"{stem}_hop1_sw.SLDPRT"
    sw1_gb = None
    it1: dict[str, Any] = {}

    if exp0.get("ok"):
        hop1_graph = exp0["exported"].graph
        out1, ready1 = cfg.sw_batch(
            [
                {
                    "action": "build_graph_and_mode_b",
                    "sketch_mode": cfg.sketch_mode,
                    "items": [
                        {
                            "case_name": stem,
                            "key": stem,
                            "graph": hop1_graph,
                            "saved_sldprt_path": str(hop1_sldprt),
                            "sketch_mode": cfg.sketch_mode,
                        }
                    ],
                }
            ],
            timeout_s=1800.0,
            tag=f"rt_{stem}_chainB_hop1",
            subdir=f"roundtrip/{stem}/chain_b",
        )
        ready1 = out1.get("ready_result") or ready1
        sw_version = (ready1 or {}).get("sw_version") or out1.get("sw_version")
        if not ready1 or ready1.get("status") != "ok":
            infra_errors.append(f"Chain B Hop 1 SW ensure_ready failed ({stem}).")
        it1_list = ((out1.get("command_results") or [{}])[0] or {}).get("items") or []
        it1 = it1_list[0] if it1_list else {}
        try:
            if isinstance(it1.get("reloaded_analysis_doc"), dict):
                sw1_gb = extract_sw_baseline(it1["reloaded_analysis_doc"])
        except Exception as ex:
            rec["hop1_gb_error"] = f"{type(ex).__name__}: {ex}"
        hop1_native = bool(it1.get("native_executed")) and it1.get("status") == "ok"
        hop1_reload = bool(it1.get("saved_reloaded")) and it1.get("status") == "ok"
        hop1_status = "ok" if (hop1_native and hop1_reload and sw1_gb is not None) else "error"
    else:
        hop1_graph = None
        hop1_status = "blocked_creo_export_failed"

    hop1_native_flag = bool(it1.get("native_executed")) if it1 else False
    hop1_reload_flag = bool(it1.get("saved_reloaded")) if it1 else False
    hop1_c3 = (
        _compare_sw_gb_to_creo_gb(
            sw1_gb,
            creo0_gb,
            native_executed=hop1_native_flag,
            saved_reloaded=hop1_reload_flag,
            has_approximated=_graph_has_approx_nodes(hop1_graph),
        )
        if sw1_gb is not None
        else None
    )
    rec["hop1"] = {
        "hop": 1,
        "kernel": "SolidWorks",
        "status": hop1_status,
        "native_executed": hop1_native_flag,
        "saved_reloaded": hop1_reload_flag,
        "sw_version": it1.get("sw_version") or sw_version,
        "elapsed_s": it1.get("elapsed_s"),
        "sldprt_path": str(hop1_sldprt),
        "saved_part_sha256": it1.get("saved_part_sha256"),
        "input_ir_method": "creo_export_ir_source_of_hop0_normalized",
        "input_graph_path": exp0.get("graph_path"),
        "build_summary": it1.get("build_summary"),
        "sw_reloaded_summary": it1.get("reloaded_summary"),
        "error": it1.get("error") or (exp0.get("error") if not exp0.get("ok") else None),
    }
    rec["hop1_vs_hop0"] = _with_verdict(
        pairwise_metric_diffs(creo0_gb, sw1_gb, _active_core_tolerances())
        if sw1_gb is not None
        else {},
        hop1_c3,
    )
    rec["hop1_vs_hop0_c3_comparison"] = hop1_c3
    rec["hop1_elapsed_s"] = rec["hop1"].get("elapsed_s") or 0.0
    return sw_version, sw1_gb, hop1_native_flag, hop1_reload_flag


async def _chain_b_hop2_creo(
    client: _CreoClientAdapter,
    cfg: _Cfg,
    stem: str,
    chain_dir: Path,
    sw1_gb: Any,
    creo0_gb: Any,
    sw_version: str | None,
    source_checks: list[bool],
    infra_errors: list[str],
    rec: dict[str, Any],
) -> str | None:
    hop1_sldprt = Path(rec["hop1"]["sldprt_path"])
    hop2_export_pkg = chain_dir / "hop2_sw_export_pkg"
    out2, ready2 = cfg.sw_batch(
        [
            {
                "action": "export_analysis_ir_only",
                "source_version": rec["hop1"]["sw_version"] or sw_version or "",
                "items": [
                    {
                        "key": stem,
                        "part_key": sw_worker.sanitize_package_part_key(stem, fallback="part"),
                        "source_name": f"{stem}_hop1_sw.SLDPRT",
                        "sldprt_path": str(hop1_sldprt),
                        "pkg_out_dir": str(hop2_export_pkg),
                        "allow_decompose_fallback": True,
                    }
                ],
            }
        ],
        timeout_s=1800.0,
        tag=f"rt_{stem}_chainB_hop2_sw_export",
        subdir=f"roundtrip/{stem}/chain_b",
    )
    ready2 = out2.get("ready_result") or ready2
    sw_version = (ready2 or {}).get("sw_version") or out2.get("sw_version") or sw_version
    if not ready2 or ready2.get("status") != "ok":
        infra_errors.append(f"Chain B Hop 2 SW export ensure_ready failed ({stem}).")

    exp_it_list = ((out2.get("command_results") or [{}])[0] or {}).get("items") or []
    exp_it = exp_it_list[0] if exp_it_list else {}
    hop2_method_raw = exp_it.get("ir_source_kind")
    if exp_it.get("status") == "ok" and exp_it.get("part_ir_path"):
        if hop2_method_raw == "sw_save_analysis_ir_graph":
            hop2_ir_method = "sw_save_analysis_ir_graph"
        elif hop2_method_raw == "sw_decompose_25d_ir_draft":
            hop2_ir_method = "sw_decompose_25d_ir_draft"
        else:
            hop2_ir_method = str(hop2_method_raw or "sw_ir_graph")
        hop2_status_str = "ok"
    else:
        hop2_ir_method = "blocked_no_sw_ir_export"
        hop2_status_str = "blocked_no_sw_ir_export"

    rec["hop2_ir_method"] = hop2_ir_method
    source_checks.append(bool(exp_it.get("source_sha256_unchanged", True)))

    creo2_gb = None
    bres2: dict[str, Any] = {}
    if hop2_status_str == "ok" and exp_it.get("part_ir_path"):
        bres2 = await _build_creo_from_ir(client, ir_file=exp_it["part_ir_path"])
        if bres2.get("status_ok") and bres2.get("model_id"):
            try:
                mp2, insp2 = await _measure_creo_part(client, bres2["model_id"])
                creo2_gb = extract_creo_measurement(mp2, insp2)
            except Exception as ex:
                rec["hop2_measure_error"] = f"{type(ex).__name__}: {ex}"
        if not bres2.get("ok"):
            hop2_status_str = "failed_creo_hop2_build_or_reload"

    is_decompose_fallback = hop2_ir_method == "sw_decompose_25d_ir_draft"
    hop2_native = bool(bres2.get("native_executed")) if bres2 else False
    hop2_reload = bool(bres2.get("saved_reloaded")) if bres2 else False

    sw1_baseline_for_c3 = None
    if isinstance(exp_it.get("analysis_doc"), dict):
        try:
            sw1_baseline_for_c3 = extract_sw_baseline(exp_it["analysis_doc"])
        except Exception:
            sw1_baseline_for_c3 = None
    if sw1_baseline_for_c3 is None and isinstance(exp_it.get("baseline"), dict):
        try:
            sw1_baseline_for_c3 = extract_sw_baseline(exp_it["baseline"])
        except Exception:
            sw1_baseline_for_c3 = None
    if sw1_baseline_for_c3 is None:
        sw1_baseline_for_c3 = sw1_gb

    hop2_c3 = (
        _compare_sw_gb_to_creo_gb(
            sw1_baseline_for_c3,
            creo2_gb,
            native_executed=hop2_native,
            saved_reloaded=hop2_reload,
            has_approximated=is_decompose_fallback,
        )
        if creo2_gb is not None
        else None
    )

    rec["hop2"] = {
        "hop": 2,
        "kernel": "Creo",
        "status": hop2_status_str,
        "native_executed": hop2_native,
        "saved_reloaded": hop2_reload,
        "creo_version": CREO_VERSION_STR,
        "elapsed_s": (bres2 or {}).get("elapsed_s", exp_it.get("elapsed_s")),
        "sw_export_elapsed_s": exp_it.get("elapsed_s"),
        "hop2_ir_method": hop2_ir_method,
        "decompose_approximated_fallback": is_decompose_fallback,
        "ir_verification": exp_it.get("ir_verification"),
        "ir_block_summary_when_missing": exp_it.get("ir_block_summary"),
        "decompose_meta": exp_it.get("decompose_meta"),
        "decompose_error": exp_it.get("decompose_25d_error"),
        "save_analysis_error": exp_it.get("save_analysis_error"),
        "artifact_path": exp_it.get("artifact_path"),
        "sw_hop1_sldprt_sha256_unchanged": exp_it.get("source_sha256_unchanged"),
        "part_ir_file": exp_it.get("part_ir_path"),
        "part_baseline_file": exp_it.get("part_baseline_path"),
        "package_dir": exp_it.get("package_dir"),
        "package_export_status": exp_it.get("package_export_status"),
        "model_id": (bres2 or {}).get("model_id"),
        "job_id": (bres2 or {}).get("job_id"),
        "error": (bres2 or {}).get("error") or exp_it.get("error") or exp_it.get("package_error"),
    }
    rec["hop2_vs_hop0"] = (
        _with_verdict(
            pairwise_metric_diffs(creo0_gb, creo2_gb, _active_core_tolerances()),
            hop2_c3,
        )
        if creo2_gb is not None
        else None
    )
    rec["hop2_vs_hop1"] = (
        _with_verdict(
            pairwise_metric_diffs(sw1_gb, creo2_gb, _active_core_tolerances()),
            _compare_sw_gb_to_creo_gb(
                sw1_baseline_for_c3 if not is_decompose_fallback else sw1_gb,
                creo2_gb,
                native_executed=hop2_native,
                saved_reloaded=hop2_reload,
                has_approximated=is_decompose_fallback,
            ),
        )
        if (creo2_gb is not None and sw1_gb is not None)
        else None
    )
    rec["hop2_elapsed_s"] = rec["hop2"].get("elapsed_s") or 0.0
    return sw_version


def _roundtrip_chain_summary(chains: list[dict[str, Any]], chain_kind: str) -> dict[str, Any]:
    n = len(chains)
    full_ok = sum(1 for c in chains if c.get("full_two_hop_completed"))
    strict_ir_ok = sum(1 for c in chains if c.get("full_two_hop_completed_strict_save_analysis_ir"))
    nat_all = sum(1 for c in chains if c.get("native_executed"))
    rel_all = sum(1 for c in chains if c.get("saved_reloaded"))
    method_counts: dict[str, int] = {}
    hop2_verdicts: dict[str, int] = {}
    for c in chains:
        m = str(c.get("hop2_ir_method") or ("n/a_chain_a" if chain_kind == "A" else "not_reached"))
        method_counts[m] = method_counts.get(m, 0) + 1
        v = (
            (c.get("hop2_vs_hop0") or {}).get("verdict")
            if isinstance(c.get("hop2_vs_hop0"), dict)
            else "not_completed"
        )
        key_v = str(v)
        hop2_verdicts[key_v] = hop2_verdicts.get(key_v, 0) + 1
    return {
        "total_chains": n,
        "full_two_hop_completed_count": full_ok,
        "full_two_hop_completed_strict_save_analysis_ir_count": strict_ir_ok,
        "native_executed_all_hops_count": nat_all,
        "saved_reloaded_all_hops_count": rel_all,
        "native_executed": bool(chains) and all(bool(c.get("native_executed")) for c in chains),
        "saved_reloaded": bool(chains) and all(bool(c.get("saved_reloaded")) for c in chains),
        "hop2_ir_method_counts": method_counts,
        "hop2_vs_hop0_verdict_counts": hop2_verdicts,
        "definition_note": (
            "full_two_hop_completed_count counts chains completing Hop0->Hop1->Hop2 end-to-end "
            "with native_executed=True and saved_reloaded=True at every hop; "
            "full_two_hop_completed_strict_save_analysis_ir_count additionally excludes "
            "decompose_25d fallback chains."
        ),
    }


async def run_roundtrip_phase(client: _CreoClientAdapter, cfg: _Cfg) -> tuple[dict[str, Any], bool]:
    t0 = time.monotonic()
    started_at = _utc_now()
    infra_errors: list[str] = []
    source_checks: list[bool] = []
    sw_version: str | None = None

    health = _probe_sw_health(f"{cfg.sw_base_url}/health")
    fixtures = _roundtrip_fixture_paths()
    chain_a_cases: list[dict[str, Any]] = []
    chain_b_cases: list[dict[str, Any]] = []
    combined_rows: list[dict[str, Any]] = []

    # Strictly serial per fixture: Chain A (fully awaited/sw batches complete) then Chain B.
    for fp in fixtures:
        print(f"[ROUNDTRIP] Running fixture {fp.name} Chain A ...", flush=True)
        ca = await _roundtrip_chain_a(client, cfg, fp, infra_errors, source_checks)
        chain_a_cases.append(ca)
        sw_version = sw_version or ca.get("sw_version")

        print(f"[ROUNDTRIP] Running fixture {fp.name} Chain B ...", flush=True)
        cb = await _roundtrip_chain_b(client, cfg, fp, infra_errors, source_checks)
        chain_b_cases.append(cb)
        sw_version = cb.get("sw_version") or sw_version

        combined_rows.append(
            {
                "fixture": fp.name,
                "chain_a_status": ca.get("status"),
                "chain_a_full_two_hop_completed": ca.get("full_two_hop_completed"),
                "chain_a_native_executed": ca.get("native_executed"),
                "chain_a_saved_reloaded": ca.get("saved_reloaded"),
                "chain_a_hop2_vs_hop0_verdict": (ca.get("hop2_vs_hop0") or {}).get("verdict"),
                "chain_a_hop2_vs_hop0_volume_rel": (ca.get("hop2_vs_hop0") or {}).get("volume_rel"),
                "chain_a_total_chain_time_s": ca.get("total_chain_time_s"),
                "chain_b_status": cb.get("status"),
                "chain_b_hop2_ir_method": cb.get("hop2_ir_method"),
                "chain_b_full_two_hop_completed": cb.get("full_two_hop_completed"),
                "chain_b_full_two_hop_completed_strict_save_analysis_ir": cb.get(
                    "full_two_hop_completed_strict_save_analysis_ir"
                ),
                "chain_b_native_executed": cb.get("native_executed"),
                "chain_b_saved_reloaded": cb.get("saved_reloaded"),
                "chain_b_hop2_vs_hop0_verdict": (cb.get("hop2_vs_hop0") or {}).get("verdict"),
                "chain_b_hop2_vs_hop0_volume_rel": (cb.get("hop2_vs_hop0") or {}).get("volume_rel"),
                "chain_b_total_chain_time_s": cb.get("total_chain_time_s"),
            }
        )

    sum_a = _roundtrip_chain_summary(chain_a_cases, "A")
    sum_b = _roundtrip_chain_summary(chain_b_cases, "B")

    all_chain_flags_native = [bool(c.get("native_executed")) for c in chain_a_cases + chain_b_cases]
    all_chain_flags_reload = [bool(c.get("saved_reloaded")) for c in chain_a_cases + chain_b_cases]
    integ = _phase_integrity_summary(infra_errors, source_checks)

    report = _report_header(
        cfg,
        phase_name="roundtrip_report",
        t_start=t0,
        started_at=started_at,
        sw_version=sw_version,
        case_native_flags=all_chain_flags_native,
        case_reload_flags=all_chain_flags_reload,
    )
    report.update(
        {
            "description": (
                "Real cross-kernel double-hop roundtrip regression (5 Core parts). "
                "Chain A SW->Creo->SW: Hop0 native SW measured baseline -> package -> Creo Hop1 -> "
                "Creo Hop1 export_ir_source -> SW Hop2. "
                "Chain B Creo->SW->Creo: Hop0 native Creo -> export_ir_source -> SW Hop1 -> "
                "SW Hop1 save_analysis ir.graph -> crosscad_package -> Creo Hop2 (legitimate "
                "decompose_25d fallback from Hop1 SW model documented if ir.graph absent; never "
                "reuses Hop0 graph). Per-hop diffs are unit-density SI."
            ),
            "sw_health_initial": health,
            "chain_a_sw_creo_sw": {
                "description": "Chain A: SW -> Creo -> SW",
                "summary": sum_a,
                "chains": chain_a_cases,
            },
            "chain_b_creo_sw_creo": {
                "description": "Chain B: Creo -> SW -> Creo",
                "summary": sum_b,
                "chains": chain_b_cases,
            },
            "summary_table": combined_rows,
            "full_two_hop_completed_count": {
                "chain_a": sum_a["full_two_hop_completed_count"],
                "chain_b": sum_b["full_two_hop_completed_count"],
                "chain_b_strict_save_analysis_ir": sum_b[
                    "full_two_hop_completed_strict_save_analysis_ir_count"
                ],
            },
            **integ,
        }
    )
    report_path = cfg.report_dir / "roundtrip_report.json"
    _json_write(report_path, report)
    report["report_path"] = str(report_path)
    print(
        f"[ROUNDTRIP] full 2-hop chains A={sum_a['full_two_hop_completed_count']}/{sum_a['total_chains']} "
        f"B={sum_b['full_two_hop_completed_count']}/{sum_b['total_chains']} "
        f"(strict IR B={sum_b['full_two_hop_completed_strict_save_analysis_ir_count']}) "
        f"exit_ok={integ['exit_ok']} report={report_path}",
        flush=True,
    )
    return report, bool(integ["exit_ok"])


# ---------------------------------------------------------------------------
# CLI entry point (LIVE ONLY when invoked by user; unit tests never call main)
# ---------------------------------------------------------------------------


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="P3 cross-CAD live interop orchestrator (SW 2026 <-> Creo 10)"
    )
    parser.add_argument(
        "--phase",
        choices=["all", "sw_to_creo", "creo_to_sw", "roundtrip"],
        default="all",
    )
    parser.add_argument("--sw-repo", default=str(DEFAULT_SW_REPO))
    parser.add_argument("--sw-python", default=None)
    parser.add_argument("--sw-exe", default=str(DEFAULT_SW_EXE))
    parser.add_argument(
        "--creo-python", default=str(REPO_ROOT / ".venv" / "Scripts" / "python.exe")
    )
    parser.add_argument("--report-dir", default=str(DEFAULT_REPORT_DIR))
    parser.add_argument("--work-root", default=None)
    parser.add_argument(
        "--sketch-mode", default="frozen", choices=["frozen", "auto_dimension", "fully_defined"]
    )
    parser.add_argument("--sw-base-url", default=DEFAULT_SW_BASE_URL)
    return parser.parse_args(argv)


def _write_error_report(cfg: _Cfg, phase: str, filename: str, exc: Exception) -> Path:
    path = cfg.report_dir / filename
    report = {
        "report_kind": f"{phase}_infrastructure_failure",
        "generated_at": _utc_now(),
        "native_executed": False,
        "saved_reloaded": False,
        "sw_version": "unknown",
        "creo_version": CREO_VERSION_STR,
        "git_commit_creo": _git_info(REPO_ROOT)["commit"],
        "git_commit_sw": _git_info(cfg.sw_repo)["commit"],
        "calibration_metadata": _calibration_metadata(),
        "tolerances_used": _active_tolerances_dict(),
        "core_pass_rate": 0.0,
        "core_geometry_equivalent_or_better_rate": 0.0,
        "infrastructure_errors": [f"{type(exc).__name__}: {exc}"],
        "source_sha256_all_unchanged": False,
        "source_integrity_ok": False,
        "exit_ok": False,
    }
    _json_write(path, report)
    return path


async def _run_selected_phases(client: _CreoClientAdapter, cfg: _Cfg) -> dict[str, dict[str, Any]]:
    outcomes: dict[str, dict[str, Any]] = {}
    phase_plan: list[tuple[str, str, str, Any]] = []
    if cfg.phase in ("all", "sw_to_creo"):
        phase_plan.append(
            ("sw_to_creo", "conversion_report.json", "SW->Creo", run_sw_to_creo_phase)
        )
    if cfg.phase in ("all", "creo_to_sw"):
        phase_plan.append(
            ("creo_to_sw", "creo_to_sw_report.json", "Creo->SW", run_creo_to_sw_phase)
        )
    if cfg.phase in ("all", "roundtrip"):
        phase_plan.append(("roundtrip", "roundtrip_report.json", "roundtrip", run_roundtrip_phase))

    for key, fname, label, fn in phase_plan:
        print(f"=== Starting P3 phase: {label} ===", flush=True)
        try:
            report, ok = await fn(client, cfg)
            rpath = Path(report.get("report_path") or (cfg.report_dir / fname))
            # Refresh written file with report_path included (report header fields persisted).
            _json_write(
                rpath,
                {k: v for k, v in report.items() if k != "report_path"}
                | {"report_path": str(rpath)},
            )
            outcomes[key] = {
                "phase": key,
                "exit_ok": bool(ok),
                "report_path": str(rpath),
                "core_pass_rate": report.get("core_pass_rate"),
                "core_geometry_equivalent_or_better_rate": report.get(
                    "core_geometry_equivalent_or_better_rate"
                ),
                "sw_version": report.get("sw_version"),
                "native_executed": report.get("native_executed"),
                "saved_reloaded": report.get("saved_reloaded"),
                "infrastructure_error_count": len(report.get("infrastructure_errors") or []),
                "source_sha256_all_unchanged": report.get("source_sha256_all_unchanged"),
            }
        except Exception as exc:
            rp = _write_error_report(cfg, key, fname, exc)
            outcomes[key] = {
                "phase": key,
                "exit_ok": False,
                "report_path": str(rp),
                "error": f"{type(exc).__name__}: {exc}",
            }
    return outcomes


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    cfg = _Cfg(args)
    cfg.report_dir.mkdir(parents=True, exist_ok=True)
    cfg.work_root.mkdir(parents=True, exist_ok=True)

    # Offline path sanity checks before launching any MCP server.
    missing = []
    if not cfg.creo_python.is_file():
        missing.append(f"Creo python missing: {cfg.creo_python}")
    if not (REPO_ROOT / "server.py").is_file():
        missing.append(f"Creo server.py missing: {REPO_ROOT / 'server.py'}")
    if cfg.phase in ("all", "sw_to_creo", "creo_to_sw", "roundtrip"):
        if not cfg.sw_python.is_file():
            missing.append(f"SW python missing: {cfg.sw_python}")
        if not (cfg.sw_repo / "adapters" / "claude" / "server.py").is_file():
            missing.append(f"SW server.py missing in {cfg.sw_repo}")
    if missing:
        print(
            json.dumps(
                {"exit_ok": False, "preflight_missing": missing}, ensure_ascii=False, indent=2
            )
        )
        return 2

    params = StdioServerParameters(
        command=str(cfg.creo_python),
        args=["-u", "server.py"],
        cwd=str(REPO_ROOT),
        env=dict(os.environ),
    )

    async def _run() -> dict[str, dict[str, Any]]:
        # One Creo MCP stdio session reused serially; each phase awaits jobs to terminal
        # before launching any blocking SW subprocess.
        async with Client(params) as raw_client:
            client = _CreoClientAdapter(raw_client)
            await _wait_creo_ready(client, timeout_s=240.0)
            return await _run_selected_phases(client, cfg)

    outcomes = asyncio.run(_run())
    all_ok = bool(outcomes) and all(bool(v.get("exit_ok")) for v in outcomes.values())
    summary = {"phase_arg": cfg.phase, "exit_ok": all_ok, "phases": outcomes}
    print(json.dumps(summary, ensure_ascii=False, indent=2, default=str), flush=True)
    return 0 if all_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
