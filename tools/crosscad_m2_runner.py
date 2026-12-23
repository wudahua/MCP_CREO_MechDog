"""C7 Live M2 Regression Runner for CrossCAD (SW -> Creo 10, MIT).

Runs two strictly separated suites against a live Creo 10 MCP server (stdio):
  - Suite A (core_exam_suite): 10 M0 Core positive fixtures + 4 negative fixtures.
    When ``--sw-baselines-dir`` is omitted (e.g. host without SW 2026), uses
    independent closed-form analytical baselines labeled
    ``analytical_interim_pending_sw2026``.
  - Suite B (mechdog_real_parts): 21 real MechDog part IR packages from
    ``C:\\Users\\Administrator\\Downloads\\out_IR_小小机器狗\\parts\\*.ir.json``
    (strictly read-only; SHA-256 verified before and after). Compares compiled
    Creo outputs against the SW 34.0.0 expected topology/volume/area table in
    ``README.md`` (honestly reporting CG/bbox/inertia as UNKNOWN in C3-lite).

Usage:
    .venv\\Scripts\\python.exe tools\\crosscad_m2_runner.py --suite all
    .venv\\Scripts\\python.exe tools\\crosscad_m2_runner.py --suite core
    .venv\\Scripts\\python.exe tools\\crosscad_m2_runner.py --suite mechdog
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import math
import re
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
    GeometricBaseline,
    compare_against_baseline,
    extract_creo_measurement,
    extract_sw_baseline,
    symmetric_eigen_3x3,
)

FIXTURES_ROOT = Path(r"D:\机械三维软件互通项目研究\crosscad_bridge\tests\fixtures")
POS_FIXTURES_DIR = FIXTURES_ROOT / "positive"
NEG_FIXTURES_DIR = FIXTURES_ROOT / "negative"
MECHDOG_ROOT = Path(r"C:\Users\Administrator\Downloads\out_IR_小小机器狗")
MECHDOG_PARTS_DIR = MECHDOG_ROOT / "parts"
MECHDOG_README = MECHDOG_ROOT / "README.md"
REPORT_DIR = Path(r"D:\机械三维软件互通项目研究\crosscad_bridge\reports\m2")
REPORT_PATH = REPORT_DIR / "conversion_report.json"

TERMINAL_STATUSES = frozenset({"succeeded", "failed", "unknown_outcome", "cancelled", "aborted"})


# ---------------------------------------------------------------------------
# Pure-Python composite inertia helpers (unit density, m^5)
# ---------------------------------------------------------------------------


def _box_inertia_about_cg(
    dx: float, dy: float, dz: float
) -> tuple[float, list[float], list[list[float]]]:
    vol = dx * dy * dz
    ixx = vol * (dy * dy + dz * dz) / 12.0
    iyy = vol * (dx * dx + dz * dz) / 12.0
    izz = vol * (dx * dx + dy * dy) / 12.0
    return vol, [0.0, 0.0, 0.0], [[ixx, 0.0, 0.0], [0.0, iyy, 0.0], [0.0, 0.0, izz]]


def _cyl_z_inertia_about_cg(r: float, h: float) -> tuple[float, list[float], list[list[float]]]:
    vol = math.pi * r * r * h
    ir = vol * (3.0 * r * r + h * h) / 12.0
    iz = 0.5 * vol * r * r
    return vol, [0.0, 0.0, 0.0], [[ir, 0.0, 0.0], [0.0, ir, 0.0], [0.0, 0.0, iz]]


def _shift_inertia(tensor_cg: list[list[float]], vol: float, d: list[float]) -> list[list[float]]:
    """Parallel-axis shift from body CG to target point (d = body_cg - target)."""
    d2 = d[0] * d[0] + d[1] * d[1] + d[2] * d[2]
    out = [[0.0] * 3 for _ in range(3)]
    for i in range(3):
        for j in range(3):
            out[i][j] = tensor_cg[i][j] + vol * ((d2 if i == j else 0.0) - d[i] * d[j])
    return out


def _combine_bodies(
    bodies: list[tuple[float, list[float], list[list[float]]]],
) -> tuple[float, list[float], list[list[float]], list[float], list[list[float]]]:
    """Combine signed bodies (vol, cg, I_about_cg) into total (V, cg, I_cg, evals, evecs)."""
    total_v = sum(v for v, _, _ in bodies)
    cg = [sum(v * c[i] for v, c, _ in bodies) / total_v for i in range(3)]
    total_i = [[0.0] * 3 for _ in range(3)]
    for v, c, i_cg in bodies:
        d = [c[k] - cg[k] for k in range(3)]
        sign = -1.0 if v < 0.0 else 1.0
        signed_i = [[sign * i_cg[r][col] for col in range(3)] for r in range(3)]
        shifted = _shift_inertia(signed_i, v, d)
        for r in range(3):
            for col in range(3):
                total_i[r][col] += shifted[r][col]
    evals, evecs = symmetric_eigen_3x3(total_i)
    return total_v, cg, total_i, evals, evecs


def _analytical_baseline(
    name: str,
    *,
    area: float,
    bbox_min: list[float],
    bbox_max: list[float],
    bodies: list[tuple[float, list[float], list[list[float]]]],
    topo: dict[str, int | None],
) -> GeometricBaseline:
    vol, cg, tensor, evals, evecs = _combine_bodies(bodies)
    return GeometricBaseline(
        source="analytical_interim_pending_sw2026",
        source_filename=name,
        volume_m3=vol,
        surface_area_m2=area,
        cg_m=cg,
        density_kg_m3=1.0,
        mass_kg=vol,
        bbox_min_m=bbox_min,
        bbox_max_m=bbox_max,
        bbox_size_m=[bbox_max[i] - bbox_min[i] for i in range(3)],
        bbox_basis="extreme_point",
        inertia_tensor_m5=tensor,
        principal_moments_m5=evals,
        principal_axes=evecs,
        inertia_product_sign="physics_iso",
        topology=topo,
    )


def _spandrel_xz_inertia(r: float, ly: float) -> tuple[float, list[float], list[list[float]]]:
    """Corner fillet spandrel in quadrant (x in [0, r], z in [0, r]), extruded along Y [-ly/2, ly/2].

    Boundary curve: quarter circle centered at (0, 0) of radius r inside square [0, r]^2.
    """
    area = r * r * (1.0 - math.pi / 4.0)
    # First moments of square [0,r]^2 minus quarter circle in Q1
    mx = r**3 / 2.0 - r**3 / 3.0
    mz = mx
    cx = mx / area
    cz = mz / area
    # Second moments about corner (0, 0)
    ixx_0 = r**4 / 3.0 - math.pi * r**4 / 16.0
    izz_0 = ixx_0
    ixz_0 = r**4 / 4.0 - r**4 / 8.0
    # Shift to spandrel 2D centroid (cx, cz)
    ixx_c = ixx_0 - area * cz * cz
    izz_c = izz_0 - area * cx * cx
    ixz_c = ixz_0 - area * cx * cz
    vol = area * ly
    i_xx = (ixx_c + area * (ly * ly / 12.0)) * ly
    i_zz = (izz_c + area * (ly * ly / 12.0)) * ly
    i_yy = (ixx_c + izz_c) * ly
    # Physics tensor off-diagonal: I_xz = -integral(x*z dV)
    i_xz = -ixz_c * ly
    return (
        vol,
        [cx, 0.0, cz],
        [[i_xx, 0.0, i_xz], [0.0, i_yy, 0.0], [i_xz, 0.0, i_zz]],
    )


def _right_triangle_yz_inertia(d: float, lx: float) -> tuple[float, list[float], list[list[float]]]:
    """Right-triangle chamfer prism in (y in [0,d], z in [0,d], y+z>=d) extruded along X [-lx/2, lx/2]."""
    area = 0.5 * d * d
    # Corner at (d, d) with legs of length d along -Y and -Z
    cy = d - d / 3.0
    cz = d - d / 3.0
    # Second moments of right triangle about its centroid
    iy_c = d**4 / 36.0
    iz_c = d**4 / 36.0
    # Product integral(y'*z' dA) about centroid for legs pointing in (-y, -z): +d^4 / 72
    pyz_c = d**4 / 72.0
    vol = area * lx
    i_xx = (iy_c + iz_c) * lx
    i_yy = (iz_c + area * lx * lx / 12.0) * lx
    i_zz = (iy_c + area * lx * lx / 12.0) * lx
    i_yz = -pyz_c * lx
    return (
        vol,
        [0.0, cy, cz],
        [[i_xx, 0.0, 0.0], [0.0, i_yy, i_yz], [0.0, i_yz, i_zz]],
    )


def build_core_analytical_baselines() -> dict[str, GeometricBaseline]:
    """Independent closed-form baselines for all 10 M0 positive fixtures."""
    out: dict[str, GeometricBaseline] = {}

    # 01: 80x50x20 mid-plane block (z in [-10,10]) minus blind pocket r=10, h=8 at z=10
    v_b, _, i_b = _box_inertia_about_cg(0.08, 0.05, 0.02)
    v_c, _, i_c = _cyl_z_inertia_about_cg(0.01, 0.008)
    out["01_extrude_boss_cut_midplane.json"] = _analytical_baseline(
        "01_extrude_boss_cut_midplane.json",
        area=2 * (0.08 * 0.05 + 0.08 * 0.02 + 0.05 * 0.02) + 2 * math.pi * 0.01 * 0.008,
        bbox_min=[-0.04, -0.025, -0.01],
        bbox_max=[0.04, 0.025, 0.01],
        bodies=[(v_b, [0.0, 0.0, 0.0], i_b), (-v_c, [0.0, 0.0, 0.006], i_c)],
        topo={"bodies": 1, "faces": 8, "edges": 14, "vertices": 8},
    )

    # 02: Solid shaft r=15, h=60 along Z [0, 0.06]
    v_s, _, i_s = _cyl_z_inertia_about_cg(0.015, 0.06)
    out["02_revolve_shaft.json"] = _analytical_baseline(
        "02_revolve_shaft.json",
        area=2 * math.pi * 0.015 * 0.015 + 2 * math.pi * 0.015 * 0.06,
        bbox_min=[-0.015, -0.015, 0.0],
        bbox_max=[0.015, 0.015, 0.06],
        bodies=[(v_s, [0.0, 0.0, 0.03], i_s)],
        topo={"bodies": 1, "faces": 3, "edges": 2, "vertices": 0},
    )

    # 03: 60x40x25 block [z 0..25] with R3 fillet on edge (x=0.03, y, z=0.025)
    r, lx, ly, lz = 0.003, 0.06, 0.04, 0.025
    v_b, _, i_b = _box_inertia_about_cg(lx, ly, lz)
    v_sp, c_sp, i_sp = _spandrel_xz_inertia(r, ly)
    # Place spandrel corner at (0.03, 0, 0.025), oriented inward (-x, -z)
    # Distance from fillet center (0.03-r, 0, 0.025-r) to spandrel CG is (+c_sp[0], 0, +c_sp[2])
    c_sp_w = [0.03 - r + c_sp[0], 0.0, 0.025 - r + c_sp[2]]
    out["03_fillet_block.json"] = _analytical_baseline(
        "03_fillet_block.json",
        area=(
            2 * (lx * ly + lx * lz + ly * lz)
            + ly * (0.5 * math.pi * r - 2.0 * r)
            - 2.0 * r * r * (1.0 - math.pi / 4.0)
        ),
        bbox_min=[-0.03, -0.02, 0.0],
        bbox_max=[0.03, 0.02, 0.025],
        bodies=[(v_b, [0.0, 0.0, 0.0125], i_b), (-v_sp, c_sp_w, i_sp)],
        topo={"bodies": 1, "faces": 7, "edges": 15, "vertices": 10},
    )

    # 04: 60x40x20 block [z 0..20] with 2x45deg chamfer on edge (x, y=0.02, z=0.02)
    d, lx, ly, lz = 0.002, 0.06, 0.04, 0.02
    v_b, _, i_b = _box_inertia_about_cg(lx, ly, lz)
    v_tr, c_tr, i_tr = _right_triangle_yz_inertia(d, lx)
    c_tr_w = [0.0, 0.02 - d + c_tr[1], 0.02 - d + c_tr[2]]
    out["04_chamfer_block.json"] = _analytical_baseline(
        "04_chamfer_block.json",
        area=(2 * (lx * ly + lx * lz + ly * lz) + lx * (d * math.sqrt(2.0) - 2.0 * d) - d * d),
        bbox_min=[-0.03, -0.02, 0.0],
        bbox_max=[0.03, 0.02, 0.02],
        bodies=[(v_b, [0.0, 0.0, 0.01], i_b), (-v_tr, c_tr_w, i_tr)],
        topo={"bodies": 1, "faces": 7, "edges": 15, "vertices": 10},
    )

    # 05: 120x40x10 plate [z 0..10] + 5 pins r=4, h=12 [z 10..22] at x=-40,-20,0,20,40
    v_p, _, i_p = _box_inertia_about_cg(0.12, 0.04, 0.01)
    v_pin, _, i_pin = _cyl_z_inertia_about_cg(0.004, 0.012)
    bodies_05 = [(v_p, [0.0, 0.0, 0.005], i_p)]
    for k in range(5):
        bodies_05.append((v_pin, [-0.04 + 0.02 * k, 0.0, 0.016], i_pin))
    out["05_linear_pattern_bosses.json"] = _analytical_baseline(
        "05_linear_pattern_bosses.json",
        area=2 * (0.12 * 0.04 + 0.12 * 0.01 + 0.04 * 0.01) + 5 * (2 * math.pi * 0.004 * 0.012),
        bbox_min=[-0.06, -0.02, 0.0],
        bbox_max=[0.06, 0.02, 0.022],
        bodies=bodies_05,
        topo={"bodies": 1, "faces": 16, "edges": 22, "vertices": 8},
    )

    # 06: flange r=50, h=12 [z 0..12] minus 6 holes r=4 at R=36
    v_f, _, i_f = _cyl_z_inertia_about_cg(0.05, 0.012)
    v_h, _, i_h = _cyl_z_inertia_about_cg(0.004, 0.012)
    bodies_06 = [(v_f, [0.0, 0.0, 0.006], i_f)]
    for k in range(6):
        ang = math.radians(60.0 * k)
        bodies_06.append((-v_h, [0.036 * math.cos(ang), 0.036 * math.sin(ang), 0.006], i_h))
    out["06_circular_pattern_holes.json"] = _analytical_baseline(
        "06_circular_pattern_holes.json",
        area=(
            2 * math.pi * 0.05 * 0.05
            + 2 * math.pi * 0.05 * 0.012
            - 12 * math.pi * 0.004 * 0.004
            + 6 * 2 * math.pi * 0.004 * 0.012
        ),
        bbox_min=[-0.05, -0.05, 0.0],
        bbox_max=[0.05, 0.05, 0.012],
        bodies=bodies_06,
        topo={"bodies": 1, "faces": 9, "edges": 14, "vertices": 0},
    )

    # 07: 80x40x10 base [z 0..10] + 2 ears 16x20x15 [z 10..25] at x=+-25, y=0
    v_b, _, i_b = _box_inertia_about_cg(0.08, 0.04, 0.01)
    v_e, _, i_e = _box_inertia_about_cg(0.016, 0.02, 0.015)
    out["07_mirror_bracket.json"] = _analytical_baseline(
        "07_mirror_bracket.json",
        area=(
            2 * (0.08 * 0.04 + 0.08 * 0.01 + 0.04 * 0.01) + 2 * (2 * (0.016 * 0.015 + 0.02 * 0.015))
        ),
        bbox_min=[-0.04, -0.02, 0.0],
        bbox_max=[0.04, 0.02, 0.025],
        bodies=[
            (v_b, [0.0, 0.0, 0.005], i_b),
            (v_e, [0.025, 0.0, 0.0175], i_e),
            (v_e, [-0.025, 0.0, 0.0175], i_e),
        ],
        topo={"bodies": 1, "faces": 16, "edges": 36, "vertices": 24},
    )

    # 08: 80x60x40 outer [z 0..40] minus 74x54x37 cavity [z 3..40]
    v_o, _, i_o = _box_inertia_about_cg(0.08, 0.06, 0.04)
    v_i, _, i_i = _box_inertia_about_cg(0.074, 0.054, 0.037)
    out["08_shell_enclosure.json"] = _analytical_baseline(
        "08_shell_enclosure.json",
        area=(2 * (0.08 * 0.06 + 0.08 * 0.04 + 0.06 * 0.04) + 2 * (0.074 * 0.037 + 0.054 * 0.037)),
        bbox_min=[-0.04, -0.03, 0.0],
        bbox_max=[0.04, 0.03, 0.04],
        bodies=[(v_o, [0.0, 0.0, 0.02], i_o), (-v_i, [0.0, 0.0, 0.0215], i_i)],
        topo={"bodies": 1, "faces": 11, "edges": 24, "vertices": 16},
    )

    # 09: 80x50x15 plate [z 0..15] minus through hole (r=5 at x=-20) and blind hole (r=4, d=8 at x=+20)
    v_p, _, i_p = _box_inertia_about_cg(0.08, 0.05, 0.015)
    v_ht, _, i_ht = _cyl_z_inertia_about_cg(0.005, 0.015)
    v_hb, _, i_hb = _cyl_z_inertia_about_cg(0.004, 0.008)
    out["09_hole_plate.json"] = _analytical_baseline(
        "09_hole_plate.json",
        area=(
            2 * (0.08 * 0.05 + 0.08 * 0.015 + 0.05 * 0.015)
            - 2 * math.pi * 0.005 * 0.005
            + 2 * math.pi * 0.005 * 0.015
            + 2 * math.pi * 0.004 * 0.008
        ),
        bbox_min=[-0.04, -0.025, 0.0],
        bbox_max=[0.04, 0.025, 0.015],
        bodies=[
            (v_p, [0.0, 0.0, 0.0075], i_p),
            (-v_ht, [-0.02, 0.0, 0.0075], i_ht),
            (-v_hb, [0.02, 0.0, 0.011], i_hb),
        ],
        topo={"bodies": 1, "faces": 9, "edges": 16, "vertices": 8},
    )

    # 10: 100x60x20 box [z 0..20] minus through slot (center-center 40, width 12)
    # Each end cap is a SEMICIRCLE of radius r=6 extruded by h=20 (NOT a full circle!).
    v_b, _, i_b = _box_inertia_about_cg(0.10, 0.06, 0.02)
    v_sr, _, i_sr = _box_inertia_about_cg(0.04, 0.012, 0.02)
    r_s, h_s = 0.006, 0.02
    v_semi = 0.5 * math.pi * r_s * r_s * h_s
    # Semicircle centroid distance from diameter along outward axis: 4r / (3*pi)
    c_off = 4.0 * r_s / (3.0 * math.pi)
    # About diameter center: I_xx = I_yy = (pi*r^4/8 + ...), I_zz = pi*r^4/4 (half of full cyl)
    _, _, i_cyl_full = _cyl_z_inertia_about_cg(r_s, h_s)
    i_semi_about_ctr = [[0.5 * x for x in row] for row in i_cyl_full]
    # Shift from semicircle center (x=c_off) back to semicircle CG: I_cg = I_ctr - v_semi * (d^2 I - dd^T)
    i_semi_cg = [
        [i_semi_about_ctr[0][0], 0.0, 0.0],
        [0.0, i_semi_about_ctr[1][1] - v_semi * c_off * c_off, 0.0],
        [0.0, 0.0, i_semi_about_ctr[2][2] - v_semi * c_off * c_off],
    ]
    slot_area = 0.04 * 0.012 + math.pi * 0.006 * 0.006
    slot_perim = 2 * 0.04 + 2 * math.pi * 0.006
    out["10_box_and_slot.json"] = _analytical_baseline(
        "10_box_and_slot.json",
        area=2 * (0.10 * 0.06 + 0.10 * 0.02 + 0.06 * 0.02) - 2 * slot_area + slot_perim * 0.02,
        bbox_min=[-0.05, -0.03, 0.0],
        bbox_max=[0.05, 0.03, 0.02],
        bodies=[
            (v_b, [0.0, 0.0, 0.01], i_b),
            (-v_sr, [0.0, 0.0, 0.01], i_sr),
            (-v_semi, [-0.02 - c_off, 0.0, 0.01], i_semi_cg),
            (-v_semi, [0.02 + c_off, 0.0, 0.01], i_semi_cg),
        ],
        topo={"bodies": 1, "faces": 10, "edges": 24, "vertices": 16},
    )

    return out


# ---------------------------------------------------------------------------
# Helpers for MechDog read-only hash check and README.md SW baseline table
# ---------------------------------------------------------------------------


def _snapshot_tree_hashes(root: Path) -> dict[str, str]:
    hashes: dict[str, str] = {}
    for p in sorted(root.rglob("*")):
        if p.is_file():
            rel = str(p.relative_to(root))
            hashes[rel] = hashlib.sha256(p.read_bytes()).hexdigest()
    return hashes


def _parse_mechdog_readme_baselines(readme_path: Path) -> dict[str, dict[str, Any]]:
    text = readme_path.read_text(encoding="utf-8")
    # Row format: | `name.SLDPRT` | `parts/name.SLDPRT.ir.json` | 6 | - | 1-190-522-348 | 5.18498e-08 | 0.000128141 |
    pat = re.compile(
        r"^\|\s*`([^`]+\.SLDPRT)`\s*\|\s*`parts/([^`]+)`\s*\|\s*(\d+)\s*\|\s*([^|]+?)\s*\|\s*(\d+)-(\d+)-(\d+)-(\d+)\s*\|\s*([0-9eE.+-]+)\s*\|\s*([0-9eE.+-]+)\s*\|$",
        re.MULTILINE,
    )
    out: dict[str, dict[str, Any]] = {}
    for m in pat.finditer(text):
        ir_name = m.group(2).strip()
        out[ir_name] = {
            "source_name": m.group(1).strip(),
            "nodes": int(m.group(3)),
            "rebuild_req": m.group(4).strip(),
            "bodies": int(m.group(5)),
            "faces": int(m.group(6)),
            "edges": int(m.group(7)),
            "vertices": int(m.group(8)),
            "volume_m3": float(m.group(9)),
            "surface_area_m2": float(m.group(10)),
        }
    return out


# ---------------------------------------------------------------------------
# MCP client helpers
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


async def _wait_creo_ready(client: Client, timeout_s: float = 180.0) -> None:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        rep = await client.call_tool("creo_startup_status", {})
        payload = _extract_payload(rep)
        state = payload.get("state")
        if payload.get("connected") is True or state == "ready":
            print(f"[CREO] Ready (state={state}).", flush=True)
            return
        if state in ("failed", "blocked", "error"):
            raise RuntimeError(f"Creo startup failed: {payload}")
        print(f"  [CREO] Waiting for startup (state={state})...", flush=True)
        await asyncio.sleep(2.0)
    raise TimeoutError(f"Creo startup did not become ready within {timeout_s}s")


async def _wait_job(
    client: Client, init: dict[str, Any], timeout_s: float = 240.0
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


async def _run_execute_ir(
    client: Client, ir_path: Path, *, timeout_s: float = 240.0
) -> dict[str, Any]:
    t0 = time.monotonic()
    rep = await client.call_tool(
        "creo_execute_ir",
        {
            "ir_file": str(ir_path.resolve()),
            "verify_mode": "final_reload",
            "replace_if_exists": True,
            "wait_seconds": 25,
        },
    )
    is_error = bool(getattr(rep, "is_error", False))
    payload = _extract_payload(rep)
    if is_error:
        return {
            "is_error": True,
            "native_called": payload.get("native_called", False),
            "status": payload.get("status") or "rejected",
            "error_code": payload.get("error_code"),
            "errors": payload.get("errors") or [],
            "gaps": payload.get("gaps") or [],
            "message": payload.get("message") or payload.get("_raw_text"),
            "elapsed_s": round(time.monotonic() - t0, 2),
        }
    term = await _wait_job(client, payload, timeout_s=timeout_s)
    elapsed = round(time.monotonic() - t0, 2)
    status = term.get("status")
    model_id = term.get("model_id") or payload.get("model_id")
    reloaded = bool(
        term.get("saved_file_reloaded_and_verified")
        or (term.get("result") or {}).get("saved_file_reloaded_and_verified")
    )
    out: dict[str, Any] = {
        "is_error": False,
        "native_called": True,
        "status": status,
        "job_id": term.get("job_id") or payload.get("job_id"),
        "model_id": model_id,
        "saved_file_reloaded_and_verified": reloaded,
        "elapsed_s": elapsed,
        "ir_compilation": payload.get("ir_compilation"),
    }
    if status != "succeeded":
        out["error"] = (
            term.get("error")
            or term.get("message")
            or (term.get("result") or {}).get("error")
            or str(term)[:500]
        )
        out["rolled_back"] = bool(
            term.get("rolled_back") or (term.get("result") or {}).get("rolled_back")
        )
        return out
    if model_id:
        mp = _extract_payload(
            await client.call_tool("creo_get_mass_properties", {"model_id": model_id})
        )
        insp = _extract_payload(
            await client.call_tool(
                "creo_inspect_model", {"model_id": model_id, "detail": "compact"}
            )
        )
        out["mass_properties_raw"] = mp
        out["inspect_raw"] = insp
        out["creo_measured"] = extract_creo_measurement(mp, insp)
    return out


async def _run_suite_a(client: Client, sw_baselines_dir: Path | None) -> dict[str, Any]:
    print("\n=== SUITE A: CORE EXAM FIXTURES (10 pos + 4 neg) ===", flush=True)
    analytical = build_core_analytical_baselines()

    neg_results: list[dict[str, Any]] = []
    for neg_file in sorted(NEG_FIXTURES_DIR.glob("*.json")):
        rec = await _run_execute_ir(client, neg_file)
        ok_reject = bool(rec["is_error"] and rec.get("native_called") is False)
        neg_results.append(
            {
                "fixture": neg_file.name,
                "rejected_offline": ok_reject,
                "native_called": rec.get("native_called"),
                "error_code": rec.get("error_code"),
                "gap_count": len(rec.get("gaps") or []),
                "error_count": len(rec.get("errors") or []),
            }
        )
        print(
            f"  [NEG] {neg_file.name:36s} rejected_offline={ok_reject} code={rec.get('error_code')}",
            flush=True,
        )

    pos_results: list[dict[str, Any]] = []
    for pos_file in sorted(POS_FIXTURES_DIR.glob("*.json")):
        name = pos_file.name
        sw_base: GeometricBaseline | None = None
        baseline_source = "analytical_interim_pending_sw2026"
        if sw_baselines_dir is not None:
            cand = sw_baselines_dir / (pos_file.stem + ".analysis.json")
            if cand.is_file():
                sw_base = extract_sw_baseline(json.loads(cand.read_text(encoding="utf-8")))
                baseline_source = "sw2026_analysis_json"
        if sw_base is None:
            sw_base = analytical.get(name)

        rec = await _run_execute_ir(client, pos_file)
        if rec["is_error"]:
            print(
                f"  [POS] {name:36s} ERR_REJECT code={rec.get('error_code')} msg={str(rec.get('message'))[:140]}",
                flush=True,
            )
            cmp = compare_against_baseline(
                sw_base,
                None,
                gap_blocked=True,
                gap_reasons=rec.get("gaps") or rec.get("errors"),
            )
            entry = {
                "fixture": name,
                "baseline_source": baseline_source,
                "native_called": False,
                "saved_file_reloaded_and_verified": False,
                "verdict": cmp["verdict"],
                "reason_code": rec.get("error_code"),
                "message": rec.get("message"),
                "errors": rec.get("errors"),
                "gaps": rec.get("gaps"),
                "elapsed_s": rec["elapsed_s"],
            }
        elif rec["status"] != "succeeded":
            entry = {
                "fixture": name,
                "baseline_source": baseline_source,
                "native_called": True,
                "saved_file_reloaded_and_verified": rec.get(
                    "saved_file_reloaded_and_verified", False
                ),
                "status": rec["status"],
                "verdict": "failed",
                "reason_code": "CREO_EXECUTION_FAILED",
                "error": rec.get("error"),
                "elapsed_s": rec["elapsed_s"],
            }
        else:
            creo_m = rec.get("creo_measured")
            cmp = compare_against_baseline(
                sw_base,
                creo_m,
                native_executed=True,
                saved_reloaded=bool(rec.get("saved_file_reloaded_and_verified")),
            )
            entry = {
                "fixture": name,
                "baseline_source": baseline_source,
                "model_id": rec.get("model_id"),
                "job_id": rec.get("job_id"),
                "native_called": True,
                "saved_file_reloaded_and_verified": rec.get("saved_file_reloaded_and_verified"),
                "verdict": cmp["verdict"],
                "reason_code": cmp.get("reason_code"),
                "failed_metrics": cmp.get("failed_metrics"),
                "unknown_metrics": cmp.get("unknown_metrics"),
                "metrics": cmp.get("metrics"),
                "topology": cmp.get("topology"),
                "elapsed_s": rec["elapsed_s"],
            }
        pos_results.append(entry)
        m = entry.get("metrics") or {}
        print(
            f"  [POS] {name:36s} verdict={entry['verdict']:22s} "
            f"reloaded={entry['saved_file_reloaded_and_verified']} "
            f"dV={((m.get('volume') or {}).get('rel_error'))} "
            f"dBox={((m.get('bbox') or {}).get('max_abs_m'))} "
            f"reason={entry.get('reason_code')}",
            flush=True,
        )

    equiv_plus = sum(
        1 for r in pos_results if r["verdict"] in ("strict_topology_pass", "geometry_equivalent")
    )
    return {
        "positive_total": len(pos_results),
        "geometry_equivalent_or_better": equiv_plus,
        "geometry_equivalent_rate": round(equiv_plus / len(pos_results), 4) if pos_results else 0.0,
        "negative_total": len(neg_results),
        "negative_rejected_offline": sum(1 for r in neg_results if r["rejected_offline"]),
        "positive_results": pos_results,
        "negative_results": neg_results,
    }


async def _run_suite_b(client: Client) -> dict[str, Any]:
    print("\n=== SUITE B: MECHDOG REAL PARTS (21 IR packages, read-only) ===", flush=True)
    hashes_before = _snapshot_tree_hashes(MECHDOG_ROOT)
    readme_table = _parse_mechdog_readme_baselines(MECHDOG_README)
    print(f"Parsed {len(readme_table)} SW 34.0.0 expected rows from README.md.", flush=True)

    results: list[dict[str, Any]] = []
    for ir_file in sorted(MECHDOG_PARTS_DIR.glob("*.ir.json")):
        fname = ir_file.name
        sw_row = readme_table.get(fname)
        rec = await _run_execute_ir(client, ir_file)
        if rec["is_error"]:
            entry = {
                "part": fname,
                "nodes": sw_row["nodes"] if sw_row else None,
                "native_called": False,
                "saved_file_reloaded_and_verified": False,
                "verdict": "gap_blocked",
                "error_code": rec.get("error_code"),
                "message": rec.get("message"),
                "gap_codes": sorted(
                    {g.get("code") for g in (rec.get("gaps") or []) if g.get("code")}
                ),
                "error_codes": sorted(
                    {e.get("code") for e in (rec.get("errors") or []) if e.get("code")}
                ),
                "gap_count": len(rec.get("gaps") or []),
                "elapsed_s": rec["elapsed_s"],
            }
            extra = f" msg={str(rec.get('message'))[:120]}" if not entry["error_code"] else ""
            print(
                f"  [MD ] {fname:48s} GAP_BLOCKED code={entry['error_code']} gaps={entry['gap_codes']} errs={entry['error_codes']}{extra}",
                flush=True,
            )
        elif rec["status"] != "succeeded":
            entry = {
                "part": fname,
                "nodes": sw_row["nodes"] if sw_row else None,
                "native_called": True,
                "saved_file_reloaded_and_verified": rec.get(
                    "saved_file_reloaded_and_verified", False
                ),
                "status": rec["status"],
                "verdict": "failed",
                "reason_code": "CREO_EXECUTION_FAILED",
                "error": rec.get("error"),
                "elapsed_s": rec["elapsed_s"],
            }
            print(
                f"  [MD ] {fname:48s} CREO_FAIL {str(rec.get('error'))[:120]}",
                flush=True,
            )
        else:
            creo_m: GeometricBaseline = rec["creo_measured"]
            # Honest C3-lite comparison against SW README table (CG/bbox/inertia missing -> UNKNOWN)
            sw_partial = (
                GeometricBaseline(
                    source="sw34_readme_partial_table",
                    source_filename=sw_row["source_name"],
                    volume_m3=sw_row["volume_m3"],
                    surface_area_m2=sw_row["surface_area_m2"],
                    topology={
                        "bodies": sw_row["bodies"],
                        "faces": sw_row["faces"],
                        "edges": sw_row["edges"],
                        "vertices": sw_row["vertices"],
                    },
                )
                if sw_row
                else None
            )
            cmp = compare_against_baseline(
                sw_partial,
                creo_m,
                native_executed=True,
                saved_reloaded=bool(rec.get("saved_file_reloaded_and_verified")),
            )
            va_cmp: dict[str, Any] = {}
            if sw_row and creo_m.volume_m3 is not None and creo_m.surface_area_m2 is not None:
                dv = abs(creo_m.volume_m3 - sw_row["volume_m3"]) / max(
                    abs(sw_row["volume_m3"]), 1e-30
                )
                da = abs(creo_m.surface_area_m2 - sw_row["surface_area_m2"]) / max(
                    abs(sw_row["surface_area_m2"]), 1e-30
                )
                va_cmp = {
                    "sw_volume_m3": sw_row["volume_m3"],
                    "creo_volume_m3": creo_m.volume_m3,
                    "volume_rel_error": dv,
                    "sw_surface_area_m2": sw_row["surface_area_m2"],
                    "creo_surface_area_m2": creo_m.surface_area_m2,
                    "surface_area_rel_error": da,
                    "va_within_strict_1e4": dv <= 1e-4 and da <= 1e-4,
                    "va_within_1pct": dv <= 1e-2 and da <= 1e-2,
                    "topology_sw": {
                        "bodies": sw_row["bodies"],
                        "faces": sw_row["faces"],
                        "edges": sw_row["edges"],
                        "vertices": sw_row["vertices"],
                    },
                    "topology_creo": creo_m.topology,
                }
            entry = {
                "part": fname,
                "nodes": sw_row["nodes"] if sw_row else None,
                "model_id": rec.get("model_id"),
                "job_id": rec.get("job_id"),
                "native_called": True,
                "saved_file_reloaded_and_verified": rec.get("saved_file_reloaded_and_verified"),
                "c3_lite_verdict": cmp["verdict"],
                "c3_lite_reason_code": cmp.get("reason_code"),
                "c3_lite_unknown_metrics": cmp.get("unknown_metrics"),
                "sw_readme_va_comparison": va_cmp,
                "elapsed_s": rec["elapsed_s"],
            }
            print(
                f"  [MD ] {fname:48s} OK reloaded={entry['saved_file_reloaded_and_verified']} "
                f"dV={va_cmp.get('volume_rel_error', -1):.2e} dA={va_cmp.get('surface_area_rel_error', -1):.2e} "
                f"va1e4={va_cmp.get('va_within_strict_1e4')} va1pct={va_cmp.get('va_within_1pct')}",
                flush=True,
            )
        results.append(entry)

    hashes_after = _snapshot_tree_hashes(MECHDOG_ROOT)
    changed = [
        k
        for k in set(hashes_before) | set(hashes_after)
        if hashes_before.get(k) != hashes_after.get(k)
    ]
    total = len(results)
    gap_blocked = sum(1 for r in results if r.get("verdict") == "gap_blocked")
    creo_exec = sum(1 for r in results if r.get("native_called"))
    creo_reloaded = sum(1 for r in results if r.get("saved_file_reloaded_and_verified"))
    va_strict = sum(
        1 for r in results if (r.get("sw_readme_va_comparison") or {}).get("va_within_strict_1e4")
    )
    va_1pct = sum(
        1 for r in results if (r.get("sw_readme_va_comparison") or {}).get("va_within_1pct")
    )
    return {
        "total_parts": total,
        "gap_blocked_offline": gap_blocked,
        "creo_executed": creo_exec,
        "creo_saved_reloaded_ok": creo_reloaded,
        "va_within_strict_1e4": va_strict,
        "va_within_1pct": va_1pct,
        "auto_passthrough_va_strict_rate": round(va_strict / total, 4) if total else 0.0,
        "auto_passthrough_va_1pct_rate": round(va_1pct / total, 4) if total else 0.0,
        "compilable_va_strict_rate": round(va_strict / creo_exec, 4) if creo_exec else 0.0,
        "read_only_hash_verified": len(changed) == 0,
        "changed_source_files": changed,
        "parts": results,
    }


async def _async_main(suite: str, sw_baselines_dir: Path | None) -> int:
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    params = StdioServerParameters(
        command=str(REPO_ROOT / ".venv" / "Scripts" / "python.exe"),
        args=["server.py"],
        cwd=str(REPO_ROOT),
    )
    report: dict[str, Any] = {}
    if suite != "all" and REPORT_PATH.is_file():
        report = json.loads(REPORT_PATH.read_text(encoding="utf-8"))
    report.update(
        {
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "creo_version": "Creo Parametric 10.0.0.0 (release_numeric=42)",
            "sw2026_live_status": "blocked_not_installed",
            "tolerance_calibration_status": "creo_only_pending_sw2026",
        }
    )
    async with Client(params) as client:
        await _wait_creo_ready(client)
        if suite in ("core", "all"):
            report["core_exam_suite"] = await _run_suite_a(client, sw_baselines_dir)
        if suite in ("mechdog", "all"):
            report["mechdog_real_parts"] = await _run_suite_b(client)

    REPORT_PATH.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\nSaved conversion report: {REPORT_PATH}", flush=True)
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--suite", choices=("core", "mechdog", "all"), default="all")
    parser.add_argument("--sw-baselines-dir", type=Path, default=None)
    args = parser.parse_args()
    return asyncio.run(_async_main(args.suite, args.sw_baselines_dir))


if __name__ == "__main__":
    raise SystemExit(main())
