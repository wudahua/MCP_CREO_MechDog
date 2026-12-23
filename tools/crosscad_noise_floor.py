"""§8.4 Cross-CAD measurement noise-floor calibration (Creo 10 vs SW 2026).

Builds 12 representative parts in Creo 10, exports each as STEP, imports the
EXACT SAME STEP into both Creo 10 (via ``import_geometry``) and SolidWorks 2026
(via isolated SW venv subprocess), measures volume, surface area, tight bbox,
centroid, and principal moments of inertia on both sides, and computes frozen
strict tolerances = max(§8.2 defaults, 3 * max_noise_floor).

Usage:
    .venv\\Scripts\\python.exe tools\\crosscad_noise_floor.py --mode creo-only
    .venv\\Scripts\\python.exe tools\\crosscad_noise_floor.py --mode sw-only
    .venv\\Scripts\\python.exe tools\\crosscad_noise_floor.py --mode full
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import math
import os
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from mcp import Client
from mcp.client.stdio import StdioServerParameters

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "src"))

from creo_mechdog.crosscad.baseline import (  # noqa: E402
    SECTION_8_2_CORE_TOLERANCES,
    compute_frozen_core_tolerances,
    extract_creo_measurement,
    extract_sw_baseline,
    symmetric_eigen_3x3,
)
from creo_mechdog.schema import validate_operations  # noqa: E402

DEFAULT_SW_REPO = Path(os.environ.get("SW_REPO_ROOT", r"D:\my\MCP_Solidworks_Mechdog"))
DEFAULT_SW_BASE_URL = os.environ.get("EXECUTION_BASE_URL", "http://localhost:5001")
DEFAULT_REPORT_DIR = Path(r"D:\机械三维软件互通项目研究\crosscad_bridge\reports\p3")
DEFAULT_REPORT_NAME = "noise_floor_calibration_sw2026_creo10.json"
REPORT_DIR = DEFAULT_REPORT_DIR
STEP_DIR = REPORT_DIR / "calibration_steps"
REPORT_PATH = DEFAULT_REPORT_DIR / DEFAULT_REPORT_NAME
SW_ANALYZE_PRECISION = 9
SW_FIXED_DENSITY_KG_M3 = 1000.0

PRECISION_SETTINGS: dict[str, Any] = {
    "sw_analyze_precision_param": SW_ANALYZE_PRECISION,
    "sw_mass_area_cg_inertia_format": "G9 (9 significant digits, SI readback from GetMassProperties2)",
    "sw_bbox_format": "R6(value) formatted with :G6 (6 significant digits), tight extreme_point unless >300 faces",
    "sw_fixed_density_kg_m3": SW_FIXED_DENSITY_KG_M3,
    "sw_inertia_product_sign": "solidworks_engineering (+∫xy dm; normalized to m^5 via /density)",
    "creo_inertia_unit": "mm^5 (unit_density_geometric) converted ×1e-15 to m^5; principal_moments direct",
    "creo_bbox_basis": "tessellated_solid_union AABB (mm → m)",
    "sw_saved_reload_baseline": "authoritative SW measurement taken after save .SLDPRT → close → reopen",
}


def _saved_reloaded_flag(term: dict[str, Any]) -> bool:
    return bool(
        term.get("saved_file_reloaded_and_verified") is True
        or (term.get("result") or {}).get("saved_file_reloaded_and_verified") is True
    )


def probe_sw_health(base_url: str = DEFAULT_SW_BASE_URL, timeout_s: float = 3.0) -> dict[str, Any]:
    """GET /health with an explicit empty ProxyHandler (trust_env=False equivalent)."""
    import urllib.request

    url = base_url.rstrip("/") + "/health"
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(url, timeout=timeout_s) as resp:
            body = json.loads(resp.read().decode("utf-8"))
            return {"ok": resp.status == 200, "http_status": resp.status, "body": body, "url": url}
    except Exception as exc:
        return {"ok": False, "url": url, "error": f"{type(exc).__name__}: {exc}"}


def _resolve_sw_python(sw_repo: Path, explicit: Path | None = None) -> Path:
    """Resolve an isolated Python interpreter for SW subprocess calls (§9.1).

    Order:
      1. Explicit ``--sw-python`` argument (must exist).
      2. ``SW_PYTHON`` or ``SW_VENV_PYTHON`` environment variable (if set & exists).
      3. ``<sw_repo>/.venv/Scripts/python.exe`` (if exists).
      4. ``<sw_repo>/venv/Scripts/python.exe`` (if exists).
      5. ``shutil.which("python")`` excluding this Creo repo's ``.venv``.
    """
    if explicit is not None:
        if not explicit.is_file():
            raise FileNotFoundError(f"Explicit --sw-python does not exist: {explicit}")
        return explicit

    creo_venv_dir = (REPO_ROOT / ".venv").resolve()
    candidates: list[Path] = []
    for env_key in ("SW_PYTHON", "SW_VENV_PYTHON"):
        raw = os.environ.get(env_key, "").strip()
        if raw:
            candidates.append(Path(raw))
    candidates.extend(
        [
            sw_repo / ".venv" / "Scripts" / "python.exe",
            sw_repo / "venv" / "Scripts" / "python.exe",
        ]
    )
    which_py = shutil.which("python")
    if which_py:
        which_path = Path(which_py)
        try:
            which_path.resolve().relative_to(creo_venv_dir)
        except ValueError:
            candidates.append(which_path)

    for cand in candidates:
        if cand.is_file():
            return cand
    raise FileNotFoundError(
        "Could not locate a SolidWorks Python interpreter outside Creo's .venv. "
        "Pass --sw-python <path> or set SW_PYTHON."
    )


TERMINAL_STATUSES = frozenset({"succeeded", "failed", "unknown_outcome", "cancelled", "aborted"})


def _build_calibration_plans() -> list[tuple[str, list[dict[str, Any]]]]:
    """Return 12 representative Creo part plans spanning all Core geometry kinds."""
    return [
        (
            "nf01_box_prismatic",
            [
                {
                    "op": "sketch",
                    "label": "sk_base",
                    "plane": "XY",
                    "entities": [
                        {"type": "rectangle", "name": "r1", "min": [-50, -30], "max": [50, 30]}
                    ],
                },
                {"op": "extrude", "label": "b1", "sketch": "sk_base", "depth": 40, "mode": "add"},
            ],
        ),
        (
            "nf02_boss_cut_pocket",
            [
                {
                    "op": "sketch",
                    "label": "sk_base",
                    "plane": "XY",
                    "entities": [
                        {"type": "rectangle", "name": "r1", "min": [-40, -30], "max": [40, 30]}
                    ],
                },
                {"op": "extrude", "label": "b1", "sketch": "sk_base", "depth": 20, "mode": "add"},
                {
                    "op": "sketch",
                    "label": "sk_pocket",
                    "plane": "XY",
                    "offset": 20,
                    "entities": [
                        {"type": "rectangle", "name": "r2", "min": [-20, -15], "max": [20, 15]}
                    ],
                },
                {
                    "op": "extrude",
                    "label": "c1",
                    "sketch": "sk_pocket",
                    "depth": 8,
                    "mode": "cut",
                    "direction": "negative",
                },
                {
                    "op": "sketch",
                    "label": "sk_slot",
                    "plane": "XY",
                    "offset": 12,
                    "entities": [
                        {"type": "circle", "name": "c_hole", "center": [0, 0], "radius": 6}
                    ],
                },
                {
                    "op": "extrude",
                    "label": "c2",
                    "sketch": "sk_slot",
                    "depth_type": "through_all",
                    "mode": "cut",
                    "direction": "negative",
                },
            ],
        ),
        (
            "nf03_revolve_shaft",
            [
                {
                    "op": "datum_axis",
                    "label": "rev_ax",
                    "references": [
                        {"kind": "datum_plane", "axis": "y"},
                        {"kind": "datum_plane", "axis": "z"},
                    ],
                },
                {
                    "op": "sketch",
                    "label": "sk_prof",
                    "plane": "XZ",
                    "entities": [
                        {"type": "line", "name": "l1", "start": [0, 0], "end": [15, 0]},
                        {"type": "line", "name": "l2", "start": [15, 0], "end": [15, 20]},
                        {"type": "line", "name": "l3", "start": [15, 20], "end": [10, 20]},
                        {"type": "line", "name": "l4", "start": [10, 20], "end": [10, 60]},
                        {"type": "line", "name": "l5", "start": [10, 60], "end": [0, 60]},
                        {"type": "line", "name": "l6", "start": [0, 60], "end": [0, 0]},
                    ],
                },
                {
                    "op": "revolve",
                    "label": "rev1",
                    "sketch": "sk_prof",
                    "axis": {"kind": "datum_axis_feature", "label": "rev_ax"},
                    "angle": 360,
                    "mode": "add",
                },
            ],
        ),
        (
            "nf04_revolve_partial",
            [
                {
                    "op": "datum_axis",
                    "label": "rev_ax",
                    "references": [
                        {"kind": "datum_plane", "axis": "y"},
                        {"kind": "datum_plane", "axis": "z"},
                    ],
                },
                {
                    "op": "sketch",
                    "label": "sk_prof",
                    "plane": "XZ",
                    "entities": [
                        {"type": "rectangle", "name": "r1", "min": [8, 0], "max": [22, 30]}
                    ],
                },
                {
                    "op": "revolve",
                    "label": "rev1",
                    "sketch": "sk_prof",
                    "axis": {"kind": "datum_axis_feature", "label": "rev_ax"},
                    "angle": 180,
                    "mode": "add",
                },
            ],
        ),
        (
            "nf05_fillet_edges",
            [
                {
                    "op": "sketch",
                    "label": "sk_base",
                    "plane": "XY",
                    "entities": [
                        {"type": "rectangle", "name": "r1", "min": [-30, -20], "max": [30, 20]}
                    ],
                },
                {"op": "extrude", "label": "b1", "sketch": "sk_base", "depth": 25, "mode": "add"},
                {
                    "op": "round",
                    "label": "rnd1",
                    "size": 5.0,
                    "references": [
                        {
                            "edge": {
                                "kind": "geometry_selector",
                                "target": "edge",
                                "point_mm": [30, 0, 25],
                                "tolerance_mm": 1.0,
                            }
                        },
                        {
                            "edge": {
                                "kind": "geometry_selector",
                                "target": "edge",
                                "point_mm": [-30, 0, 25],
                                "tolerance_mm": 1.0,
                            }
                        },
                    ],
                },
            ],
        ),
        (
            "nf06_chamfer_edges",
            [
                {
                    "op": "sketch",
                    "label": "sk_base",
                    "plane": "XY",
                    "entities": [
                        {"type": "rectangle", "name": "r1", "min": [-30, -20], "max": [30, 20]}
                    ],
                },
                {"op": "extrude", "label": "b1", "sketch": "sk_base", "depth": 25, "mode": "add"},
                {
                    "op": "chamfer",
                    "label": "chm1",
                    "size": 3.0,
                    "references": [
                        {
                            "edge": {
                                "kind": "geometry_selector",
                                "target": "edge",
                                "point_mm": [0, 20, 25],
                                "tolerance_mm": 1.0,
                            }
                        },
                        {
                            "edge": {
                                "kind": "geometry_selector",
                                "target": "edge",
                                "point_mm": [0, -20, 25],
                                "tolerance_mm": 1.0,
                            }
                        },
                    ],
                },
            ],
        ),
        (
            "nf07_shell_enclosure",
            [
                {
                    "op": "sketch",
                    "label": "sk_base",
                    "plane": "XY",
                    "entities": [
                        {"type": "rectangle", "name": "r1", "min": [-30, -25], "max": [30, 25]}
                    ],
                },
                {"op": "extrude", "label": "b1", "sketch": "sk_base", "depth": 30, "mode": "add"},
                {
                    "op": "shell",
                    "label": "shl1",
                    "thickness": 3.0,
                    "remove_surfaces": [{"kind": "plane", "axis": "z", "offset": 30}],
                },
            ],
        ),
        (
            "nf08_linear_pattern_holes",
            [
                {
                    "op": "sketch",
                    "label": "sk_base",
                    "plane": "XY",
                    "entities": [
                        {"type": "rectangle", "name": "r1", "min": [-40, -25], "max": [40, 25]}
                    ],
                },
                {"op": "extrude", "label": "b1", "sketch": "sk_base", "depth": 10, "mode": "add"},
                {
                    "op": "hole",
                    "label": "h1",
                    "placement": {"kind": "feature_face", "feature": "b1", "face": "top"},
                    "reference1": {"kind": "datum_plane", "axis": "x"},
                    "reference2": {"kind": "datum_plane", "axis": "y"},
                    "offset1": -20.0,
                    "offset2": 0.0,
                    "diameter": 6.0,
                    "depth": 10.0,
                },
                {
                    "op": "linear_pattern",
                    "label": "lp1",
                    "leader": "h1",
                    "direction": [1, 0, 0],
                    "spacing": 20.0,
                    "count": 3,
                },
            ],
        ),
        (
            "nf09_circular_pattern_flange",
            [
                {
                    "op": "sketch",
                    "label": "sk_disc",
                    "plane": "XY",
                    "entities": [
                        {"type": "circle", "name": "c_out", "center": [0, 0], "radius": 40},
                        {"type": "circle", "name": "c_in", "center": [0, 0], "radius": 14},
                    ],
                },
                {"op": "extrude", "label": "b1", "sketch": "sk_disc", "depth": 12, "mode": "add"},
                {
                    "op": "datum_axis",
                    "label": "z_ax",
                    "references": [
                        {"kind": "datum_plane", "axis": "x"},
                        {"kind": "datum_plane", "axis": "y"},
                    ],
                },
                {
                    "op": "hole",
                    "label": "h1",
                    "placement": {"kind": "feature_face", "feature": "b1", "face": "top"},
                    "reference1": {"kind": "datum_plane", "axis": "x"},
                    "reference2": {"kind": "datum_plane", "axis": "y"},
                    "offset1": 28.0,
                    "offset2": 0.0,
                    "diameter": 6.5,
                    "depth": 12.0,
                },
                {
                    "op": "axis_pattern",
                    "label": "ap1",
                    "leader": "h1",
                    "axis": {"kind": "datum_axis_feature", "label": "z_ax"},
                    "count": 6,
                    "full_circle": True,
                },
            ],
        ),
        (
            "nf10_asymmetric_l_bracket",
            [
                {
                    "op": "sketch",
                    "label": "sk_base",
                    "plane": "XY",
                    "entities": [
                        {"type": "line", "name": "l1", "start": [0, 0], "end": [60, 0]},
                        {"type": "line", "name": "l2", "start": [60, 0], "end": [60, 12]},
                        {"type": "line", "name": "l3", "start": [60, 12], "end": [15, 12]},
                        {"type": "line", "name": "l4", "start": [15, 12], "end": [15, 45]},
                        {"type": "line", "name": "l5", "start": [15, 45], "end": [0, 45]},
                        {"type": "line", "name": "l6", "start": [0, 45], "end": [0, 0]},
                    ],
                },
                {"op": "extrude", "label": "b1", "sketch": "sk_base", "depth": 28, "mode": "add"},
                {
                    "op": "sketch",
                    "label": "sk_cut",
                    "plane": "XY",
                    "offset": 28,
                    "entities": [
                        {"type": "circle", "name": "c1", "center": [42, 6], "radius": 3.5}
                    ],
                },
                {
                    "op": "extrude",
                    "label": "c1",
                    "sketch": "sk_cut",
                    "depth": 14,
                    "mode": "cut",
                    "direction": "negative",
                },
            ],
        ),
        (
            "nf11_mirror_yoke",
            [
                {
                    "op": "sketch",
                    "label": "sk_base",
                    "plane": "XY",
                    "entities": [
                        {"type": "rectangle", "name": "r1", "min": [0, -15], "max": [40, 15]}
                    ],
                },
                {"op": "extrude", "label": "b1", "sketch": "sk_base", "depth": 10, "mode": "add"},
                {
                    "op": "sketch",
                    "label": "sk_arm",
                    "plane": "XY",
                    "offset": 10,
                    "entities": [
                        {"type": "rectangle", "name": "r2", "min": [20, -10], "max": [35, 10]}
                    ],
                },
                {
                    "op": "extrude",
                    "label": "arm1",
                    "sketch": "sk_arm",
                    "depth": 25,
                    "mode": "add",
                },
                {
                    "op": "mirror",
                    "label": "mir1",
                    "plane": {"kind": "datum_plane", "axis": "x"},
                },
            ],
        ),
        (
            "nf12_tilted_plane_boss",
            [
                {
                    "op": "sketch",
                    "label": "sk_base",
                    "plane": "XY",
                    "entities": [
                        {"type": "rectangle", "name": "r1", "min": [-20, -15], "max": [20, 15]}
                    ],
                },
                {"op": "extrude", "label": "b1", "sketch": "sk_base", "depth": 40, "mode": "add"},
                {
                    "op": "sketch",
                    "label": "sk_oblique",
                    "plane": {
                        "origin": [0, 0, 20],
                        "normal": [0, 0.5, 0.8660254037844386],
                        "u_axis": [1, 0, 0],
                    },
                    "entities": [
                        {"type": "rectangle", "name": "r2", "min": [-10, -8], "max": [10, 8]}
                    ],
                },
                {
                    "op": "extrude",
                    "label": "oblique_cut",
                    "sketch": "sk_oblique",
                    "depth_type": "through_all",
                    "direction": "symmetric",
                    "mode": "cut",
                },
            ],
        ),
    ]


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


async def _wait_job(
    client: Client, init: dict[str, Any], timeout_s: float = 180.0
) -> dict[str, Any]:
    job_id = init.get("job_id")
    if not job_id or init.get("status") in TERMINAL_STATUSES:
        return init
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        rep = await client.call_tool(
            "creo_get_job", {"job_id": job_id, "detail": "full", "wait_seconds": 30}
        )
        payload = _extract_payload(rep)
        if payload.get("status") in TERMINAL_STATUSES:
            return payload
        await asyncio.sleep(1.0)
    raise TimeoutError(f"Job {job_id} did not reach terminal state within {timeout_s}s")


def _find_exported_step(payload: dict[str, Any]) -> Path | None:
    def _walk(obj: Any) -> Path | None:
        if isinstance(obj, dict):
            for k in ("path", "file", "export_path", "output_path", "artifact_path"):
                val = obj.get(k)
                if (
                    isinstance(val, str)
                    and val.lower().endswith((".step", ".stp"))
                    and Path(val).is_file()
                ):
                    return Path(val)
            for v in obj.values():
                found = _walk(v)
                if found is not None:
                    return found
        elif isinstance(obj, list):
            for item in obj:
                found = _walk(item)
                if found is not None:
                    return found
        return None

    return _walk(payload)


def _check_creo_tensor_sign(mp: dict[str, Any]) -> dict[str, Any]:
    inertia = mp.get("inertia") or {}
    about_cg = inertia.get("about_cg") or {}
    raw_t = about_cg.get("tensor")
    pm = inertia.get("principal_moments")
    if not (isinstance(raw_t, list) and isinstance(pm, list) and len(pm) == 3):
        return {"checked": False}
    evals_raw, _ = symmetric_eigen_3x3(raw_t)
    pm_sorted = sorted(float(x) for x in pm)
    max_rel = max(
        abs(evals_raw[i] - pm_sorted[i]) / max(abs(pm_sorted[i]), 1e-30) for i in range(3)
    )
    neg_t = [
        [raw_t[0][0], -raw_t[0][1], -raw_t[0][2]],
        [-raw_t[1][0], raw_t[1][1], -raw_t[1][2]],
        [-raw_t[2][0], -raw_t[2][1], raw_t[2][2]],
    ]
    evals_neg, _ = symmetric_eigen_3x3(neg_t)
    max_rel_neg = max(
        abs(evals_neg[i] - pm_sorted[i]) / max(abs(pm_sorted[i]), 1e-30) for i in range(3)
    )
    return {
        "checked": True,
        "tensor_matches_principal_rel": max_rel,
        "neg_offdiag_matches_principal_rel": max_rel_neg,
        "likely_creo_sign": "physics_iso" if max_rel <= max_rel_neg else "solidworks_engineering",
    }


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _axis_angle_deg(u: list[float], v: list[float]) -> float:
    dot = abs(u[0] * v[0] + u[1] * v[1] + u[2] * v[2])
    return math.degrees(math.acos(min(1.0, max(0.0, dot))))


def _p95(vals: list[float]) -> float:
    if not vals:
        return 0.0
    s = sorted(vals)
    idx = min(len(s) - 1, math.ceil(0.95 * len(s)) - 1)
    return s[idx]


def _pairwise_diffs(a: Any, b: Any) -> dict[str, float]:
    out: dict[str, float] = {}
    if a.volume_m3 and b.volume_m3:
        out["volume_rel"] = abs(a.volume_m3 - b.volume_m3) / max(abs(b.volume_m3), 1e-30)
    if a.surface_area_m2 and b.surface_area_m2:
        out["surface_area_rel"] = abs(a.surface_area_m2 - b.surface_area_m2) / max(
            abs(b.surface_area_m2), 1e-30
        )
    if a.bbox_min_m and a.bbox_max_m and b.bbox_min_m and b.bbox_max_m:
        out["bbox_abs_m"] = max(
            max(
                abs(a.bbox_min_m[i] - b.bbox_min_m[i]),
                abs(a.bbox_max_m[i] - b.bbox_max_m[i]),
            )
            for i in range(3)
        )
    if a.cg_m and b.cg_m:
        out["cg_dist_m"] = math.sqrt(sum((a.cg_m[i] - b.cg_m[i]) ** 2 for i in range(3)))
    if a.principal_moments_m5 and b.principal_moments_m5:
        out["principal_inertia_rel"] = max(
            abs(a.principal_moments_m5[i] - b.principal_moments_m5[i])
            / max(abs(b.principal_moments_m5[i]), 1e-30)
            for i in range(3)
        )
        if a.principal_axes and b.principal_axes:
            angles = []
            ref = b.principal_moments_m5
            for i in range(3):
                near = any(
                    i != j and abs(ref[i] - ref[j]) / max(abs(ref[i]), abs(ref[j]), 1e-30) < 1e-3
                    for j in range(3)
                )
                if not near:
                    angles.append(_axis_angle_deg(a.principal_axes[i], b.principal_axes[i]))
            if angles:
                out["principal_axis_deg"] = max(angles)
    return out


async def _wait_creo_ready(client: Client, timeout_s: float = 180.0) -> None:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        rep = await client.call_tool("creo_startup_status", {})
        payload = _extract_payload(rep)
        state = payload.get("state")
        if (
            payload.get("connected") is True
            or payload.get("admission_open") is True
            or state == "ready"
        ):
            print(f"[CREO] Ready (state={state}).", flush=True)
            return
        if state in ("failed", "blocked", "error"):
            raise RuntimeError(f"Creo startup failed: {payload}")
        print(f"  [CREO] Waiting for startup (state={state})...", flush=True)
        await asyncio.sleep(2.0)
    raise TimeoutError(f"Creo startup did not become ready within {timeout_s}s")


async def _run_creo_phase(
    plans: list[tuple[str, list[dict[str, Any]]]], step_dir: Path | None = None
) -> dict[str, Any]:
    step_dir = step_dir or STEP_DIR
    step_dir.mkdir(parents=True, exist_ok=True)
    params = StdioServerParameters(
        command=str(REPO_ROOT / ".venv" / "Scripts" / "python.exe"),
        args=["server.py"],
        cwd=str(REPO_ROOT),
    )
    results: dict[str, Any] = {}
    async with Client(params) as client:
        await _wait_creo_ready(client)
        for name, ops in plans:
            print(f"[CREO] {name} ...", flush=True)
            t0 = time.monotonic()
            rep = await client.call_tool(
                "creo_execute_plan",
                {
                    "operations": ops,
                    "model_name": f"m2_{name[:22]}",
                    "replace_if_exists": True,
                    "verify_mode": "final_reload",
                    "wait_seconds": 25,
                },
            )
            init = _extract_payload(rep)
            term = await _wait_job(client, init)
            if term.get("status") != "succeeded":
                msg = term.get("error") or term.get("message") or str(term)[:300]
                print(f"  [CREO] BUILD FAILED: {msg}", flush=True)
                results[name] = {"status": "build_failed", "error": term}
                continue
            model_id = term.get("model_id") or init.get("model_id")

            # Measure native Creo part before STEP export
            nat_mp = _extract_payload(
                await client.call_tool("creo_get_mass_properties", {"model_id": model_id})
            )
            nat_insp = _extract_payload(
                await client.call_tool(
                    "creo_inspect_model", {"model_id": model_id, "detail": "compact"}
                )
            )
            native_meas = extract_creo_measurement(nat_mp, nat_insp)

            # Export STEP
            exp_rep = await client.call_tool(
                "creo_export_model",
                {"model_id": model_id, "format": "step"},
            )
            exp_term = await _wait_job(client, _extract_payload(exp_rep))
            step_src = _find_exported_step(exp_term)
            if step_src is None:
                print(f"  [CREO] EXPORT FAILED: {str(exp_term)[:300]}", flush=True)
                results[name] = {"status": "export_failed", "error": exp_term}
                continue
            step_dst = step_dir / f"{name}.step"
            shutil.copy2(step_src, step_dst)
            step_sha = _sha256_file(step_dst)

            # Re-import the exact same STEP into a fresh Creo part
            imp_rep = await client.call_tool(
                "creo_execute_plan",
                {
                    "operations": [
                        {"op": "import_geometry", "file": str(step_dst.resolve()), "format": "step"}
                    ],
                    "model_name": f"m2i_{name[:20]}",
                    "replace_if_exists": True,
                    "verify_mode": "final_reload",
                    "wait_seconds": 25,
                },
            )
            imp_init = _extract_payload(imp_rep)
            imp_term = await _wait_job(client, imp_init)
            imp_reloaded = _saved_reloaded_flag(imp_term)
            native_reloaded = _saved_reloaded_flag(term)
            if imp_term.get("status") != "succeeded" or not imp_reloaded:
                msg = imp_term.get("error") or imp_term.get("message") or "reimport_reload_unverified"
                print(f"  [CREO] REIMPORT FAILED: {msg}", flush=True)
                results[name] = {
                    "status": "reimport_failed" if imp_term.get("status") != "succeeded" else "reload_unverified",
                    "native_executed": imp_term.get("status") == "succeeded",
                    "saved_reloaded": imp_reloaded,
                    "native_source_saved_reloaded": native_reloaded,
                    "step_path": str(step_dst),
                    "step_sha256": step_sha,
                    "error": imp_term,
                }
                continue
            imp_model_id = imp_term.get("model_id") or imp_init.get("model_id")

            # Measure imported STEP in Creo 10
            mp = _extract_payload(
                await client.call_tool("creo_get_mass_properties", {"model_id": imp_model_id})
            )
            insp = _extract_payload(
                await client.call_tool(
                    "creo_inspect_model", {"model_id": imp_model_id, "detail": "compact"}
                )
            )
            sign_check = _check_creo_tensor_sign(mp)
            creo_meas = extract_creo_measurement(mp, insp)
            self_rt = _pairwise_diffs(creo_meas, native_meas)
            elapsed = time.monotonic() - t0
            print(
                f"  [CREO] OK {elapsed:.1f}s V={creo_meas.volume_m3:.6e} "
                f"self_dV={self_rt.get('volume_rel', -1):.2e} "
                f"self_dBox={self_rt.get('bbox_abs_m', -1):.2e}m "
                f"sign={sign_check.get('likely_creo_sign')}",
                flush=True,
            )
            results[name] = {
                "status": "ok",
                "native_executed": True,
                "saved_reloaded": bool(imp_reloaded and native_reloaded),
                "step_path": str(step_dst.resolve()),
                "step_sha256": step_sha,
                "native_model_id": model_id,
                "imported_model_id": imp_model_id,
                "native_measured": native_meas.to_dict(),
                "creo_measured": creo_meas.to_dict(),
                "mass_properties_raw": mp,
                "inspect_raw": insp,
                "creo_tensor_sign_check": sign_check,
                "creo_self_roundtrip_diffs": self_rt,
                "elapsed_s": round(elapsed, 2),
            }
    return results


def _run_sw_phase(
    step_files: list[tuple[str, str]],
    *,
    sw_python: Path,
    sw_adapter_dir: Path,
    sw_base_url: str,
    sw_saved_dir: Path | None = None,
    sw_exe: Path | None = None,
) -> dict[str, Any]:
    """Import each STEP into SW 2026, save .SLDPRT, close, reopen and measure post-reload."""
    sw_saved_dir = sw_saved_dir or (REPORT_DIR / "sw_reloaded_parts")
    sw_saved_dir.mkdir(parents=True, exist_ok=True)
    sw_script = r"""
import hashlib, json, os, subprocess, sys
adapter_dir, base_url, exe_path, saved_dir = sys.argv[1:5]
precision = int(sys.argv[5])
fixed_density = float(sys.argv[6])
if exe_path:
    os.environ["EXECUTION_EXE_PATH"] = exe_path
os.environ["EXECUTION_BASE_URL"] = base_url
sys.path.insert(0, adapter_dir)
import server, execution_client

ready = execution_client.ensure_ready()
if not ready.get("comAttached"):
    print("___JSON_START___")
    print(json.dumps({"sw_version": None, "error": ready.get("launchError") or "com_not_attached", "items": {}}))
    raise SystemExit(0)
# Fresh SW 2026 install on this host wrote nonexistent localized default templates
# ('零件.prtdot'); point preferences 8/9/10 to real templates so STEP import can create docs.
set_t = r"D:\crosscad_p3_runtime\SetT.exe"
if os.path.isfile(set_t):
    subprocess.run([set_t], capture_output=True, timeout=20, check=False)

def safe_close():
    try:
        server._call_raw("close_document", {"save": False, "close_all": True})
    except Exception:
        pass

def must_call(tool, params):
    r = server._call_raw(tool, params)
    if not isinstance(r, dict) or r.get("status") != "COMPLETED":
        err = r.get("error") if isinstance(r, dict) else None
        raise RuntimeError(f"{tool} failed: {json.dumps(err or r, ensure_ascii=False)[:500]}")
    return r

def sha256_of(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()

def measure(doc_label):
    vs = must_call("verify_state", {})
    vs_state = vs.get("cadState") or {}
    geo_r = must_call("analyze_model", {"analysis_type": "geometry", "name": "", "precision": precision})
    geo = server._kv_dict(server._analysis_items(geo_r))
    mp_r = must_call("analyze_model", {"analysis_type": "mass_properties", "name": "", "precision": precision})
    mp_kv = server._kv_dict(server._analysis_items(mp_r))
    bbox_keys = ("min_x", "min_y", "min_z", "max_x", "max_y", "max_z", "dx", "dy", "dz")
    bbox_dict = None
    if all(isinstance(geo.get(f"bbox_{k}"), (int, float)) for k in bbox_keys):
        raw_basis = server._resolve_bbox_basis(geo) if hasattr(server, "_resolve_bbox_basis") else None
        if not raw_basis:
            method = str(geo.get("bbox_method") or "").strip().lower()
            cons = geo.get("bbox_is_conservative")
            is_cons = cons is True or str(cons).lower() == "true" or method in ("body_box", "body_box_conservative")
            raw_basis = "body_box_conservative" if is_cons else ("extreme_point" if method == "extreme_point_tight" else (method or "unknown"))
        bbox_basis = "extreme_point" if raw_basis == "extreme_point_tight" else raw_basis
        bbox_dict = {k: geo[f"bbox_{k}"] for k in bbox_keys}
        bbox_dict["basis"] = bbox_basis
        geo["bbox_basis"] = bbox_basis
    mass = {
        "volume_m3": mp_kv.get("volume"),
        "surface_area_m2": mp_kv.get("surface_area"),
        "center_of_mass_m": [mp_kv.get("cx"), mp_kv.get("cy"), mp_kv.get("cz")],
        "mass_kg": mp_kv.get("mass"),
        "density_kg_m3": mp_kv.get("density"),
    }
    if all(mp_kv.get(k) is not None for k in ("Ixx", "Iyy", "Izz", "Ixy", "Ixz", "Iyz")):
        mass["inertia_com_kg_m2"] = {k: mp_kv.get(k) for k in ("Ixx", "Iyy", "Izz", "Ixy", "Ixz", "Iyz")}
        mass["inertia_product_sign"] = mp_kv.get("inertia_product_sign") or "solidworks_engineering"
    return vs_state.get("solidworks_version"), {
        "identity": {"source_filename": doc_label, "source_hash": None},
        "recipe": {"mass_properties": mass, "geometry": geo, "bbox": bbox_dict},
        "ir": None,
    }

payload = json.loads(sys.stdin.read())
out = {}
sw_version = None
for item in payload:
    name = item["name"]
    step_path = item["step_path"]
    saved_prt = os.path.join(saved_dir, name + ".SLDPRT")
    density_note = None
    try:
        safe_close()
        must_call("open_document", {"file_path": step_path})
        try:
            must_call("set_part_material", {
                "material_name": "", "library": "SolidWorks Materials",
                "density_override": fixed_density,
            })
        except Exception as d_exc:
            density_note = f"set_part_material fallback to native density: {d_exc}"
        sw_v1, initial_doc = measure(os.path.basename(step_path))
        if os.path.isfile(saved_prt):
            os.remove(saved_prt)
        must_call("save_document", {"file_path": saved_prt})
        if not os.path.isfile(saved_prt):
            raise RuntimeError(f"save_document COMPLETED but file missing: {saved_prt}")
        safe_close()
        must_call("open_document", {"file_path": saved_prt})
        vs_re = must_call("verify_state", {})
        active_path = str(((vs_re.get("cadState") or {}).get("activeDocumentPath")) or "")
        if os.path.basename(active_path).lower() != os.path.basename(saved_prt).lower():
            raise RuntimeError(f"reopen activeDocumentPath mismatch: {active_path!r} != {saved_prt!r}")
        sw_v2, reloaded_doc = measure(os.path.basename(saved_prt))
        reloaded_doc["identity"]["source_path"] = saved_prt
        reloaded_doc["identity"]["source_hash"] = sha256_of(saved_prt)
        sw_version = sw_v2 or sw_v1 or sw_version
        out[name] = {
            "status": "ok",
            "native_executed": True,
            "saved_reloaded": True,
            "sw_version": sw_v2 or sw_v1,
            "saved_part_path": saved_prt,
            "saved_part_sha256": sha256_of(saved_prt),
            "density_note": density_note,
            "initial_analysis_doc": initial_doc,
            "analysis_doc": reloaded_doc,
        }
    except Exception as exc:
        out[name] = {
            "status": "error",
            "native_executed": False,
            "saved_reloaded": False,
            "error": f"{type(exc).__name__}: {exc}",
        }
        safe_close()

print("___JSON_START___")
print(json.dumps({"sw_version": sw_version, "items": out}))
"""
    exe_arg = str(sw_exe) if sw_exe is not None else os.environ.get("EXECUTION_EXE_PATH", "")
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
    proc = subprocess.run(
        [
            str(sw_python),
            "-B",
            "-c",
            sw_script,
            str(sw_adapter_dir),
            sw_base_url,
            exe_arg,
            str(sw_saved_dir.resolve()),
            str(SW_ANALYZE_PRECISION),
            str(SW_FIXED_DENSITY_KG_M3),
        ],
        input=json.dumps([{"name": n, "step_path": p} for n, p in step_files]),
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=1200,
        cwd=str(sw_saved_dir.resolve()),
        env=env,
    )
    if proc.returncode != 0:
        raise RuntimeError(
            f"SW subprocess failed (rc={proc.returncode}):\n"
            f"STDOUT:{proc.stdout[-800:]}\nSTDERR:{proc.stderr[-800:]}"
        )
    marker = "___JSON_START___"
    idx = proc.stdout.rfind(marker)
    if idx < 0:
        raise RuntimeError(
            f"SW subprocess missing JSON marker:\n{proc.stdout[-800:]}\nSTDERR:{proc.stderr[-800:]}"
        )
    data = json.loads(proc.stdout[idx + len(marker) :].strip())
    for info in (data.get("items") or {}).values():
        init_doc = info.get("initial_analysis_doc")
        rel_doc = info.get("analysis_doc")
        if info.get("status") == "ok" and init_doc and rel_doc:
            info["sw_self_reload_diffs"] = _pairwise_diffs(
                extract_sw_baseline(rel_doc), extract_sw_baseline(init_doc)
            )
    return data


def _summarize_noise_floor(rows: list[dict[str, float]]) -> dict[str, dict[str, Any]]:
    keys = (
        "volume_rel",
        "surface_area_rel",
        "bbox_abs_m",
        "cg_dist_m",
        "principal_inertia_rel",
        "principal_axis_deg",
    )
    summary: dict[str, dict[str, Any]] = {}
    for k in keys:
        vals = [r[k] for r in rows if k in r]
        summary[k] = {
            "count": len(vals),
            "max": max(vals) if vals else None,
            "p95": _p95(vals) if vals else None,
        }
    return summary


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--mode",
        choices=("creo-only", "sw-only", "full"),
        default="full",
        help="Run Creo export/reimport only, SW import only (reusing saved calibration JSON), or full.",
    )
    parser.add_argument(
        "--only",
        default="",
        help="Optional comma-separated part names to run and merge into existing report.",
    )
    parser.add_argument(
        "--sw-repo",
        type=Path,
        default=DEFAULT_SW_REPO,
        help="SolidWorks MCP repo root (default: SW_REPO_ROOT env or D:\\my\\MCP_Solidworks_Mechdog).",
    )
    parser.add_argument(
        "--sw-python",
        type=Path,
        default=None,
        help="Explicit Python interpreter for isolated SW subprocess calls.",
    )
    parser.add_argument(
        "--sw-base-url",
        default=DEFAULT_SW_BASE_URL,
        help="SolidWorks execution server base URL (default: EXECUTION_BASE_URL env or http://localhost:5001).",
    )
    parser.add_argument(
        "--sw-exe",
        type=Path,
        default=None,
        help="Optional explicit SolidWorks execution server binary; omit to use SW config.py default.",
    )
    parser.add_argument(
        "--report-dir",
        type=Path,
        default=DEFAULT_REPORT_DIR,
        help="P3 report output directory (contains calibration_steps/ and sw_reloaded_parts/).",
    )
    parser.add_argument(
        "--report-name",
        default=DEFAULT_REPORT_NAME,
        help="Calibration JSON filename inside --report-dir.",
    )
    args = parser.parse_args()

    report_dir = args.report_dir
    report_path = report_dir / args.report_name
    step_dir = report_dir / "calibration_steps"
    sw_saved_dir = report_dir / "sw_reloaded_parts"
    report_dir.mkdir(parents=True, exist_ok=True)
    defaults = SECTION_8_2_CORE_TOLERANCES.to_dict()
    only_set = {x.strip() for x in args.only.split(",") if x.strip()}

    if args.mode in ("creo-only", "full"):
        plans = _build_calibration_plans()
        if only_set:
            plans = [p for p in plans if p[0] in only_set]
        for _name, ops in plans:
            validate_operations(ops)
        print(f"Validated {len(plans)} calibration plans offline.", flush=True)
        new_creo = asyncio.run(_run_creo_phase(plans, step_dir=step_dir))
        if only_set and report_path.is_file():
            prev = json.loads(report_path.read_text(encoding="utf-8"))
            creo_results = dict(prev.get("creo_results") or {})
            creo_results.update(new_creo)
        else:
            creo_results = new_creo
    else:
        if not report_path.is_file():
            raise SystemExit(f"Cannot run --mode sw-only without existing {report_path}")
        prev = json.loads(report_path.read_text(encoding="utf-8"))
        creo_results = prev.get("creo_results") or {}

    self_rows = [
        info["creo_self_roundtrip_diffs"]
        for info in creo_results.values()
        if info.get("status") == "ok" and isinstance(info.get("creo_self_roundtrip_diffs"), dict)
    ]
    creo_self_noise = _summarize_noise_floor(self_rows)
    ok_creo = sum(
        1
        for v in creo_results.values()
        if v.get("status") == "ok" and v.get("native_executed") and v.get("saved_reloaded")
    )
    print(f"\n[CREO SUMMARY] {ok_creo}/{len(creo_results)} STEP round-trips saved+reloaded OK.", flush=True)

    sw_version = None
    sw_items: dict[str, Any] = {}
    sw_error = None
    sw_health = probe_sw_health(args.sw_base_url)
    print(f"[SW] /health trust_env=False probe: {sw_health}", flush=True)
    if args.mode in ("sw-only", "full"):
        step_files = [
            (name, info["step_path"])
            for name, info in creo_results.items()
            if info.get("status") == "ok"
        ]
        sw_python = _resolve_sw_python(args.sw_repo, args.sw_python)
        sw_adapter_dir = args.sw_repo / "adapters" / "claude"
        print(
            f"\n[SW] Importing {len(step_files)} STEP files into SolidWorks "
            f"(python={sw_python}, url={args.sw_base_url}) ...",
            flush=True,
        )
        try:
            sw_resp = _run_sw_phase(
                step_files,
                sw_python=sw_python,
                sw_adapter_dir=sw_adapter_dir,
                sw_base_url=args.sw_base_url,
                sw_saved_dir=sw_saved_dir,
                sw_exe=args.sw_exe,
            )
            sw_version = sw_resp.get("sw_version")
            sw_items = sw_resp.get("items") or {}
            sw_error = sw_resp.get("error")
        except Exception as exc:
            sw_error = f"{type(exc).__name__}: {exc}"
            print(f"[SW] PHASE ERROR: {sw_error}", flush=True)

    comparisons: list[dict[str, Any]] = []
    cross_rows: list[dict[str, float]] = []
    full_ok_count = 0
    if sw_items:
        for name, c_info in creo_results.items():
            c_flags = bool(c_info.get("native_executed") and c_info.get("saved_reloaded"))
            if c_info.get("status") != "ok":
                comparisons.append(
                    {
                        "name": name,
                        "status": c_info.get("status"),
                        "native_executed": bool(c_info.get("native_executed")),
                        "saved_reloaded": bool(c_info.get("saved_reloaded")),
                    }
                )
                continue
            s_info = sw_items.get(name, {})
            s_flags = bool(s_info.get("native_executed") and s_info.get("saved_reloaded"))
            step_now_sha = _sha256_file(Path(c_info["step_path"]))
            step_unchanged = step_now_sha == c_info.get("step_sha256")
            if s_info.get("status") != "ok":
                comparisons.append(
                    {
                        "name": name,
                        "status": f"sw_{s_info.get('status')}",
                        "native_executed": False,
                        "saved_reloaded": False,
                        "error": s_info.get("error"),
                    }
                )
                continue
            creo_b = extract_creo_measurement(c_info["mass_properties_raw"], c_info["inspect_raw"])
            sw_b = extract_sw_baseline(s_info["analysis_doc"])
            row_diff = _pairwise_diffs(creo_b, sw_b)
            has_all_core = all(
                k in row_diff
                for k in (
                    "volume_rel",
                    "surface_area_rel",
                    "bbox_abs_m",
                    "cg_dist_m",
                    "principal_inertia_rel",
                )
            )
            row_ok = c_flags and s_flags and step_unchanged and has_all_core
            if row_ok:
                full_ok_count += 1
                cross_rows.append(row_diff)
            comparisons.append(
                {
                    "name": name,
                    "status": "ok" if row_ok else "incomplete_evidence",
                    "native_executed": c_flags and s_flags,
                    "saved_reloaded": c_flags and s_flags,
                    "creo_native_executed": bool(c_info.get("native_executed")),
                    "creo_saved_reloaded": bool(c_info.get("saved_reloaded")),
                    "sw_native_executed": bool(s_info.get("native_executed")),
                    "sw_saved_reloaded": bool(s_info.get("saved_reloaded")),
                    "step_sha256_unchanged": step_unchanged,
                    "sw_bbox_basis": sw_b.bbox_basis,
                    "creo_bbox_basis": creo_b.bbox_basis,
                    "sw_self_reload_diffs": s_info.get("sw_self_reload_diffs"),
                    "creo_tensor_sign_check": c_info["creo_tensor_sign_check"],
                    **row_diff,
                }
            )

    all_12_ok = (
        len(creo_results) == 12
        and len(sw_items) == 12
        and full_ok_count == 12
        and sw_version is not None
    )
    if cross_rows:
        noise_floor = _summarize_noise_floor(cross_rows)
    else:
        noise_floor = None

    frozen = None
    if all_12_ok and noise_floor is not None:
        try:
            frozen = compute_frozen_core_tolerances(
                {k: v["max"] for k, v in noise_floor.items() if v["max"] is not None},
                multiplier=3.0,
            ).to_dict()
        except ValueError as exc:
            sw_error = f"freeze_guard_rejected: {exc}"

    if frozen is not None:
        status = "calibrated_sw2026_creo10"
    elif sw_items or sw_error:
        status = "partial_calibration_incomplete"
    else:
        status = "creo_only_pending_sw2026"

    report = {
        "status": status,
        "mode": args.mode,
        "calibrated_at": datetime.now(timezone.utc).isoformat(),
        "native_executed": bool(full_ok_count == 12),
        "saved_reloaded": bool(full_ok_count == 12),
        "creo_version": "Creo Parametric 10.0.0.0 (release_numeric=42)",
        "sw_version": sw_version,
        "sw_error": sw_error,
        "sw_health_trust_env_false": sw_health,
        "multiplier": 3.0,
        "precision_settings": PRECISION_SETTINGS,
        "section_8_2_defaults": defaults,
        "creo_self_roundtrip_noise_floor": creo_self_noise,
        "cross_cad_noise_floor": noise_floor,
        "frozen_strict_tolerances": frozen,
        "creo_ok_count": ok_creo,
        "cross_full_ok_count": full_ok_count,
        "total_parts": len(creo_results),
        "creo_results": creo_results,
        "sw_items_summary": {
            k: {
                "status": v.get("status"),
                "native_executed": v.get("native_executed"),
                "saved_reloaded": v.get("saved_reloaded"),
                "saved_part_path": v.get("saved_part_path"),
                "error": v.get("error"),
            }
            for k, v in sw_items.items()
        },
        "comparisons": comparisons,
    }
    report_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\nSaved calibration report: {report_path}", flush=True)
    print("STATUS:", status, flush=True)
    print("CROSS_NOISE_FLOOR:", json.dumps(noise_floor, indent=2), flush=True)
    if frozen is not None:
        print("FROZEN_STRICT_TOLERANCES:", json.dumps(frozen, indent=2), flush=True)
    if status == "calibrated_sw2026_creo10" or args.mode == "creo-only":
        return 0
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
