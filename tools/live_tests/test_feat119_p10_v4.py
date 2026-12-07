"""P10 full v4 — v3 base + trapezoid cuts (root 20mm → tip 12.544mm) + R6.35 round heads.

Plan:
  1. Wall 44.65 × 41.0 × 2 (XY plane, Z[-2,0])
  2. Upper notch — cut middle gap X[-2.325,+2.325], Y[14.15,20.5]
     → top boundary splits into 2 × 20 mm FREE plate-edge segments
  3. Lower notch — symmetric
  4. Top flanges: angle=0 × height=30 × flip=False → +Y (Y 20.5→50.5)
  5. Bot flanges: angle=0 × height=30 × flip=True → -Y (Y -20.5→-50.5)
  6. R1 rounds — notch-internal vertical edges
  7. **Trapezoid cuts** (NEW): polyline triangles × 4 arms × 2 sides each
     root W=20mm → tip W=12.544mm (shrink 3.728mm per side)
  8. **R6.35 round heads** (NEW): 4 circles at each arm tip center
  9. Holes (center Ø25 + 2×Ø5)
  10. Save + reload verify
"""

from __future__ import annotations

import hashlib
import json
import math
import sys
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import bridge  # noqa: E402
from creo_mechdog import generic_bridge as general  # noqa: E402
from tools.test_feedback0358_pattern_scope import wait_job  # noqa: E402

# ---------- Geometry constants (TXT v1.7 P10) ----------
HALF_X = 22.325  # plate half-width (total 44.65 mm)
HALF_Y = 20.5  # plate half-height (total 41.0 mm)
THICKNESS = 2.0
BEND_LINE_Y = 14.15  # notches cut to Y=14.15 on +Y side
ARM_ROOT_WIDTH = 20.0  # each arm root width per TXT
ARM_TIP_WIDTH = 12.544  # each arm tip width per TXT
NOTCH_GAP_HALF = (2 * HALF_X - 2 * ARM_ROOT_WIDTH) / 2  # = 2.325 mm
FLANGE_H = 30.0
FLANGE_END_Y_TOP = HALF_Y + FLANGE_H  # = 50.5
FLANGE_END_Y_BOT = -HALF_Y - FLANGE_H  # = -50.5
ROUND_R1 = 1.0
ROUND_R_TIP = 6.35  # R6.35 round head
SHRINK = (ARM_ROOT_WIDTH - ARM_TIP_WIDTH) / 2  # = 3.728 mm per side
Y_FACTOR = math.pi / 4


def sha256_file(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest() if p.exists() else "MISSING"


def git_commit_and_dirty() -> dict:
    import subprocess

    try:
        out = subprocess.check_output(
            ["git", "-C", str(ROOT), "rev-parse", "--short", "HEAD"],
            stderr=subprocess.DEVNULL,
            text=True,
        ).strip()
    except Exception:
        out = "unknown"
    dirty = bool(
        subprocess.call(["git", "-C", str(ROOT), "diff", "--quiet"], stderr=subprocess.DEVNULL)
    )
    return {"commit": out, "dirty": dirty}


def ensure_session() -> None:
    status = bridge.session_status(connect_timeout_seconds=15)
    if not status["connected"]:
        raise RuntimeError(f"Creo not connected: {status}")


def build_trapezoid_triangles() -> list[dict]:
    """Build 8 polyline triangles (4 arms × 2 cut triangles each) for trapezoid cuts.

    Each arm has 2 side-shrink triangles cut from the flange extension area:
    - Left outer triangle: cuts the left edge from root (X=outer) to tip (X=outer+SHRINK)
    - Right inner triangle: cuts the right edge from root (X=inner) to tip (X=inner-SHRINK)

    Arm root boundaries (Y = plate boundary):
      Left arm:  X ∈ [-22.325, -2.325], cx = -12.325
      Right arm: X ∈ [+2.325, +22.325], cx = +12.325

    After flange extension, each arm spans Y ∈ [±20.5, ±50.5].
    """
    triangles = []

    def add_tri(label: str, pts: list) -> None:
        triangles.append(
            {
                "type": "polyline",
                "name": label,
                "points": pts,
                "closed": True,
            }
        )

    # --- TOP LEFT ARM (cx = -12.325) ---
    # X outer = -22.325, X inner = -2.325
    # tip outer = -22.325 + 3.728 = -18.597
    # tip inner = -2.325 - 3.728 = -6.053
    x_outer_tl = -HALF_X  # -22.325
    x_inner_tl = -NOTCH_GAP_HALF  # -2.325
    x_outer_tl_tip = x_outer_tl + SHRINK  # -18.597
    x_inner_tl_tip = x_inner_tl - SHRINK  # -6.053

    # Left outer triangle: cuts from (-22.325, 20.5) down to (-22.325, 50.5), tip (-18.597, 50.5)
    add_tri(
        "tl_outer",
        [
            [x_outer_tl, HALF_Y],
            [x_outer_tl, FLANGE_END_Y_TOP],
            [x_outer_tl_tip, FLANGE_END_Y_TOP],
        ],
    )
    # Right inner triangle: cuts from (-2.325, 20.5) down to (-2.325, 50.5), tip (-6.053, 50.5)
    add_tri(
        "tl_inner",
        [
            [x_inner_tl, HALF_Y],
            [x_inner_tl, FLANGE_END_Y_TOP],
            [x_inner_tl_tip, FLANGE_END_Y_TOP],
        ],
    )

    # --- TOP RIGHT ARM (cx = +12.325, symmetric) ---
    x_inner_tr = NOTCH_GAP_HALF  # +2.325
    x_outer_tr = HALF_X  # +22.325
    x_inner_tr_tip = x_inner_tr + SHRINK  # +6.053
    x_outer_tr_tip = x_outer_tr - SHRINK  # +18.597

    add_tri(
        "tr_inner",
        [
            [x_inner_tr, HALF_Y],
            [x_inner_tr, FLANGE_END_Y_TOP],
            [x_inner_tr_tip, FLANGE_END_Y_TOP],
        ],
    )
    add_tri(
        "tr_outer",
        [
            [x_outer_tr, HALF_Y],
            [x_outer_tr, FLANGE_END_Y_TOP],
            [x_outer_tr_tip, FLANGE_END_Y_TOP],
        ],
    )

    # --- BOTTOM LEFT ARM (Y negative, symmetric) ---
    x_outer_bl = -HALF_X  # -22.325
    x_inner_bl = -NOTCH_GAP_HALF  # -2.325
    x_outer_bl_tip = x_outer_bl + SHRINK  # -18.597
    x_inner_bl_tip = x_inner_bl - SHRINK  # -6.053

    add_tri(
        "bl_outer",
        [
            [x_outer_bl, -HALF_Y],
            [x_outer_bl, FLANGE_END_Y_BOT],
            [x_outer_bl_tip, FLANGE_END_Y_BOT],
        ],
    )
    add_tri(
        "bl_inner",
        [
            [x_inner_bl, -HALF_Y],
            [x_inner_bl, FLANGE_END_Y_BOT],
            [x_inner_bl_tip, FLANGE_END_Y_BOT],
        ],
    )

    # --- BOTTOM RIGHT ARM (symmetric) ---
    x_inner_br = NOTCH_GAP_HALF  # +2.325
    x_outer_br = HALF_X  # +22.325
    x_inner_br_tip = x_inner_br + SHRINK  # +6.053
    x_outer_br_tip = x_outer_br - SHRINK  # +18.597

    add_tri(
        "br_inner",
        [
            [x_inner_br, -HALF_Y],
            [x_inner_br, FLANGE_END_Y_BOT],
            [x_inner_br_tip, FLANGE_END_Y_BOT],
        ],
    )
    add_tri(
        "br_outer",
        [
            [x_outer_br, -HALF_Y],
            [x_outer_br, FLANGE_END_Y_BOT],
            [x_outer_br_tip, FLANGE_END_Y_BOT],
        ],
    )

    print(
        f"\n  [trapezoid] {len(triangles)} polyline triangles "
        f"(8 total, shrink per side = {SHRINK:.3f} mm)"
    )
    for t in triangles[:2]:
        print(f"    {t['name']}: {t['points']}")
    return triangles


def build_round_head_circles() -> list[dict]:
    """4 circle cuts for R6.35 round heads at each arm tip center."""
    circles = []
    arm_cx = -12.325  # both top/bot left arms share same cx, right arms use +12.325

    # Top arms
    for cx in [arm_cx, -arm_cx]:
        side = "left" if cx < 0 else "right"
        circles.append(
            {
                "type": "circle",
                "name": f"round_top_{side}",
                "center": [cx, FLANGE_END_Y_TOP],
                "radius": ROUND_R_TIP,
            }
        )

    # Bottom arms
    for cx in [arm_cx, -arm_cx]:
        side = "left" if cx < 0 else "right"
        circles.append(
            {
                "type": "circle",
                "name": f"round_bot_{side}",
                "center": [cx, FLANGE_END_Y_BOT],
                "radius": ROUND_R_TIP,
            }
        )

    print(f"\n  [round_heads] {len(circles)} circles at R{ROUND_R_TIP}")
    return circles


def run(report_dir: Path) -> dict:
    ensure_session()

    report = {
        "passed": False,
        "started_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "git": git_commit_and_dirty(),
        "worker_sha256": sha256_file(ROOT / "build" / "creo_worker.exe"),
        "jobs": {},
        "checks": [],
    }
    failures: list[str] = []

    def check(name: str, ok: bool, detail: object = None) -> None:
        report["checks"].append({"name": name, "passed": bool(ok), "detail": detail})
        if not ok:
            failures.append(name)
        status = "OK" if ok else "FAIL"
        print(
            f"  [{name}] {status}"
            + (f" — {detail[:200]}" if isinstance(detail, str) and not ok else "")
        )

    def job(key: str, ops: list[dict], **kwargs) -> tuple[dict, dict, dict]:
        created = general.submit(ops, **kwargs)
        record = wait_job(created["job_id"])
        native_path = ROOT / "jobs" / created["job_id"] / "native_result.json"
        native = json.loads(native_path.read_text("utf-8"))
        report["jobs"][key] = {
            "job_id": created["job_id"],
            "model_id": created.get("model_id"),
            "status": record["status"],
            "message": record.get("message"),
        }
        return created, native, record

    model_name = f"p10v4_{uuid.uuid4().hex[:6]}"

    # ---------- 1. Wall ----------
    part, native_wall, result = job(
        "wall",
        [
            {
                "op": "sheetmetal_planar_wall",
                "label": "p10_base",
                "plane": "XY",
                "origin": [-HALF_X, -HALF_Y],
                "length": 2 * HALF_X,
                "width": 2 * HALF_Y,
                "thickness": THICKNESS,
                "direction": "negative",
            }
        ],
        model_name=model_name,
        model_type="sheetmetal",
        template_name="mmns_part_sheetmetal_abs.prt",
    )
    mid = part["model_id"]
    check("wall", result["status"] == "succeeded", result.get("message"))

    # ---------- 2. Upper notch ----------
    rev = int(general.model_info(mid)["revision"])
    _, native_up, result = job(
        "upper_notch",
        [
            {
                "op": "sketch",
                "label": "p10_up_sk",
                "plane": "XY",
                "dimensioning": "coordinates",
                "entities": [
                    {
                        "type": "rectangle",
                        "name": "up_gap",
                        "min": [-NOTCH_GAP_HALF, BEND_LINE_Y],
                        "max": [NOTCH_GAP_HALF, HALF_Y],
                    }
                ],
            },
            {
                "op": "extrude",
                "label": "p10_up_cut",
                "sketch": "p10_up_sk",
                "mode": "cut",
                "direction": "negative",
                "depth": 2.5,
            },
        ],
        model_type="sheetmetal",
        model_id=mid,
        expected_revision=rev,
    )
    rev = int(general.model_info(mid)["revision"])
    check("upper_notch", result["status"] == "succeeded", result.get("message"))

    # ---------- 3. Lower notch ----------
    _, native_lo, result = job(
        "lower_notch",
        [
            {
                "op": "sketch",
                "label": "p10_lo_sk",
                "plane": "XY",
                "dimensioning": "coordinates",
                "entities": [
                    {
                        "type": "rectangle",
                        "name": "lo_gap",
                        "min": [-NOTCH_GAP_HALF, -HALF_Y],
                        "max": [NOTCH_GAP_HALF, -BEND_LINE_Y],
                    }
                ],
            },
            {
                "op": "extrude",
                "label": "p10_lo_cut",
                "sketch": "p10_lo_sk",
                "mode": "cut",
                "direction": "negative",
                "depth": 2.5,
            },
        ],
        model_type="sheetmetal",
        model_id=mid,
        expected_revision=rev,
    )
    rev = int(general.model_info(mid)["revision"])
    check("lower_notch", result["status"] == "succeeded", result.get("message"))

    # ---------- 4. Top flanges ----------
    edges_notch = (native_lo.get("inspection") or {}).get("edges") or []
    top_segs = []
    for e in edges_notch:
        if not isinstance(e, dict):
            continue
        s, en = e.get("start"), e.get("end")
        if not (isinstance(s, list) and isinstance(en, list)):
            continue
        ym = (s[1] + en[1]) / 2
        dx = abs(s[0] - en[0])
        if abs(ym - HALF_Y) < 0.1 and abs(s[2]) < 0.1 and abs(en[2]) < 0.1 and dx > 10:
            top_segs.append(e)
    top_segs.sort(key=lambda ed: (ed["start"][0] + ed["end"][0]) / 2)
    print(f"\n  [arm_top] found {len(top_segs)} FREE top segments:")
    for seg in top_segs:
        xs = sorted([seg["start"][0], seg["end"][0]])
        print(f"    id={seg['id']} X=[{xs[0]:.3f},{xs[1]:.3f}] width={xs[1] - xs[0]:.3f}")

    native_cur = native_lo
    for i, seg in enumerate(top_segs):
        _, native_cur, result = job(
            f"arm_top_{i}",
            [
                {
                    "op": "sheetmetal_flange",
                    "label": f"arm_top_{i}",
                    "edge": {"kind": "edge", "id": seg["id"]},
                    "height": FLANGE_H,
                    "angle": 0.0,
                    "radius": ROUND_R1,
                    "flip": False,
                    "y_factor": Y_FACTOR,
                }
            ],
            model_type="sheetmetal",
            model_id=mid,
            expected_revision=rev,
        )
        rev = int(general.model_info(mid)["revision"])
        check(f"arm_top_{i}", result["status"] == "succeeded", result.get("message"))
        box = (native_cur.get("inspection") or {}).get("bounding_box_mm") or {}
        if box:
            print(f"    Y_max={box.get('max', [0, 0, 0])[1]:.3f}")

    # ---------- 5. Bot flanges ----------
    edges_after_top = (native_cur.get("inspection") or {}).get("edges") or []
    bot_segs = []
    for e in edges_after_top:
        if not isinstance(e, dict):
            continue
        s, en = e.get("start"), e.get("end")
        if not (isinstance(s, list) and isinstance(en, list)):
            continue
        ym = (s[1] + en[1]) / 2
        dx = abs(s[0] - en[0])
        if abs(ym - (-HALF_Y)) < 0.1 and abs(s[2]) < 0.1 and abs(en[2]) < 0.1 and dx > 10:
            bot_segs.append(e)
    bot_segs.sort(key=lambda ed: (ed["start"][0] + ed["end"][0]) / 2)
    print(f"\n  [arm_bot] found {len(bot_segs)} FREE bot segments:")
    for seg in bot_segs:
        xs = sorted([seg["start"][0], seg["end"][0]])
        print(f"    id={seg['id']} X=[{xs[0]:.3f},{xs[1]:.3f}] width={xs[1] - xs[0]:.3f}")

    for i, seg in enumerate(bot_segs):
        _, native_cur, result = job(
            f"arm_bot_{i}",
            [
                {
                    "op": "sheetmetal_flange",
                    "label": f"arm_bot_{i}",
                    "edge": {"kind": "edge", "id": seg["id"]},
                    "height": FLANGE_H,
                    "angle": 0.0,
                    "radius": ROUND_R1,
                    "flip": True,
                    "y_factor": Y_FACTOR,
                }
            ],
            model_type="sheetmetal",
            model_id=mid,
            expected_revision=rev,
        )
        rev = int(general.model_info(mid)["revision"])
        check(f"arm_bot_{i}", result["status"] == "succeeded", result.get("message"))
        box = (native_cur.get("inspection") or {}).get("bounding_box_mm") or {}
        if box:
            print(f"    Y_min={box.get('min', [0, 0, 0])[1]:.3f}")

    # ---------- 6. R1 rounds — notch-internal vertical edges only ----------
    current_edges = (native_cur.get("inspection") or {}).get("edges") or []
    round_edges = []
    for e in current_edges:
        if not isinstance(e, dict):
            continue
        s, en = e.get("start"), e.get("end")
        if not (isinstance(s, list) and isinstance(en, list)):
            continue
        if (
            abs(s[0] - en[0]) < 0.1
            and abs(s[1] - en[1]) > 0.5
            and abs(s[2]) < 0.1
            and abs(en[2]) < 0.1
        ):
            x = s[0]
            ymin, ymax = sorted([s[1], en[1]])
            if abs(x) <= HALF_X + 0.5 and ymin >= -HALF_Y - 0.5 and ymax <= HALF_Y + 0.5:
                round_edges.append(e)
    print(f"\n  [rounds] {len(round_edges)} notch-internal vertical edges")
    if len(round_edges) >= 2:
        _, native_cur, result = job(
            "rounds",
            [
                {
                    "op": "round",
                    "label": "p10_r1",
                    "size": ROUND_R1,
                    "references": [{"edge": {"kind": "edge", "id": e["id"]}} for e in round_edges],
                }
            ],
            model_type="sheetmetal",
            model_id=mid,
            expected_revision=rev,
        )
        rev = int(general.model_info(mid)["revision"])
        check("rounds", result["status"] == "succeeded", result.get("message"))
    else:
        check("rounds", False, f"only {len(round_edges)} edges")

    # ---------- 7. Trapezoid cuts (NEW: 8 polyline triangles) ----------
    try:
        trapezoid_ents = build_trapezoid_triangles()
        _, native_cur, result = job(
            "trapezoid_cuts",
            [
                {
                    "op": "sketch",
                    "label": "p10_trap_sk",
                    "plane": "XY",
                    "dimensioning": "coordinates",
                    "entities": trapezoid_ents,
                },
                {
                    "op": "extrude",
                    "label": "p10_trap_cut",
                    "sketch": "p10_trap_sk",
                    "mode": "cut",
                    "direction": "negative",
                    "depth": 2.5,
                },
            ],
            model_type="sheetmetal",
            model_id=mid,
            expected_revision=rev,
        )
        rev = int(general.model_info(mid)["revision"])
        check("trapezoid_cuts", result["status"] == "succeeded", result.get("message"))
    except Exception as exc:
        check("trapezoid_cuts", False, str(exc))

    # ---------- 8. R6.35 round heads (NEW: 4 circles) ----------
    try:
        round_head_ents = build_round_head_circles()
        _, native_cur, result = job(
            "round_heads",
            [
                {
                    "op": "sketch",
                    "label": "p10_round_sk",
                    "plane": "XY",
                    "dimensioning": "coordinates",
                    "entities": round_head_ents,
                },
                {
                    "op": "extrude",
                    "label": "p10_round_cut",
                    "sketch": "p10_round_sk",
                    "mode": "cut",
                    "direction": "negative",
                    "depth": 2.5,
                },
            ],
            model_type="sheetmetal",
            model_id=mid,
            expected_revision=rev,
        )
        rev = int(general.model_info(mid)["revision"])
        check("round_heads", result["status"] == "succeeded", result.get("message"))
    except Exception as exc:
        check("round_heads", False, str(exc))

    # ---------- 9. Holes (center + 2 pin holes) ----------
    try:
        _, native_cur, result = job(
            "holes",
            [
                {
                    "op": "sketch",
                    "label": "p10_holes_sk",
                    "plane": "XY",
                    "dimensioning": "coordinates",
                    "entities": [
                        {
                            "type": "circle",
                            "name": "c_center",
                            "center": [0, 0],
                            "radius": 12.5,
                        },  # Ø25
                        {
                            "type": "circle",
                            "name": "c_left",
                            "center": [-30, 25],
                            "radius": 2.5,
                        },  # Ø5
                        {
                            "type": "circle",
                            "name": "c_right",
                            "center": [+30, 25],
                            "radius": 2.5,
                        },  # Ø5
                    ],
                },
                {
                    "op": "extrude",
                    "label": "p10_holes_cut",
                    "sketch": "p10_holes_sk",
                    "mode": "cut",
                    "direction": "negative",
                    "depth": 2.5,
                },
            ],
            model_type="sheetmetal",
            model_id=mid,
            expected_revision=rev,
        )
        check("holes", result["status"] == "succeeded", result.get("message"))
    except Exception as exc:
        check("holes", False, str(exc))

    # ---------- Final summary ----------
    insp = native_cur.get("inspection") or {}
    box = insp.get("bounding_box_mm") or {}
    print(f"\n[FINAL] box={box}")
    print(f"  vol={insp.get('volume_mm3')}")
    print(f"  area={insp.get('total_surface_area_mm2')}")
    print(f"  saved={native_cur.get('saved_file_reloaded_and_verified')}")

    report["failures"] = failures
    report["passed"] = not failures
    report["finished_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    report_dir.mkdir(parents=True, exist_ok=True)
    rp = report_dir / "report.json"
    rp.write_text(json.dumps(report, indent=2, ensure_ascii=False))
    print(f"Report: {rp}")
    return report


def main() -> int:
    report_dir = Path(__file__).resolve().parents[2] / "build" / "feat119_p10_v4"
    r = run(report_dir)
    return 0 if r["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
