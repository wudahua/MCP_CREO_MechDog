"""FEAT-271 Task 1.1A / 1.1B live acceptance driver (Creo live session).

Default mode is offline: it validates plan schemas and the analytic oracle values
without touching Creo. ``--live --confirm-session-usable`` starts or reuses a
Toolkit-connected Creo session via public server tools and verifies:

Task 1.1A (online seam G2 via creo_inspect_surface_quality):
  1. equal-curvature coaxial R=20 arcs -> G1 and G2 passed, abs diff < tolerance,
     repeated after an independent rebuild + save + reload, revision unchanged;
  2. tangent plane vs R=20 cylinder (exact seam normal curvature 0.05 /mm) ->
     G1 passed, G2 failed with ``curvature_jump_exceeds_tolerance``, measured
     ``max_abs_curvature_diff_per_mm`` near 0.05 and relative diff near 1.0;
  3. coplanar plane pair -> passed and finite protected relative difference
     (near-plane denominator never divides by zero);
  4. perpendicular crease planes -> G1 failed, G2 failed with ``g1_failed``
     and curvature diff kept null rather than fabricated.

Task 1.1B (trimmed-UV K/H, local concave radius, thicken risk and Draft):
  5. vertical plane: K/H ~ 0, near_planar ratio 1, risk pass, draft with pull Z
     ~ 0 deg; with pull [+1,+1,0] vs [-1,-1,0] draft is exactly +-45 deg and one
     direction is undercut (negative_samples == measured_samples);
  6. R=20 cylinder: K ~ 0, |mean_h| ~ 0.025 /mm, draft along axis Z ~ 0 deg;
  7. R=8 sphere: K ~ 1/64 mm^-2, |mean_h| ~ 0.125 /mm, all convex or all concave;
  8. hyperbolic paraboloid z = -0.05*x*y (ruled loft of two skew lines): K < 0,
     saddle shape dominant, concave radius finite, draft varies with [0,0,1];
  9. block with R=2.3 and R=1.5 through holes: trimmed top face excludes UV
     outside samples (measured + outside + failures == density^2, failures=0)
     and reports concave hole radius / local thicken risk level.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import math
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "src"
for entry in (str(ROOT), str(SRC)):
    if entry not in sys.path:
        sys.path.insert(0, entry)

from creo_mechdog import server  # noqa: E402


def _line_sketch(label: str, start: list[float], end: list[float], plane: Any = "XY") -> dict:
    return {
        "op": "sketch",
        "label": label,
        "plane": plane,
        "entities": [{"type": "line", "name": "l1", "start": start, "end": end}],
    }


def _arc_sketch(
    label: str, start_angle: float, end_angle: float, center=(0.0, 20.0), r=20.0
) -> dict:
    return {
        "op": "sketch",
        "label": label,
        "plane": "XY",
        "entities": [
            {
                "type": "arc",
                "name": "a1",
                "center": list(center),
                "radius": r,
                "start_angle": start_angle,
                "end_angle": end_angle,
                "dir": 1,
            }
        ],
    }


def _surface_extrude(label: str, sketch_label: str, depth: float = 30.0) -> dict:
    return {
        "op": "extrude",
        "label": label,
        "sketch": sketch_label,
        "mode": "surface",
        "depth_type": "blind",
        "depth": depth,
    }


def g2_equal_plan() -> list[dict]:
    return [
        _arc_sketch("sk_l", 240.0, 270.0),
        _arc_sketch("sk_r", 270.0, 300.0),
        _surface_extrude("strip_l", "sk_l"),
        _surface_extrude("strip_r", "sk_r"),
    ]


def g2_plane_cyl_plan() -> list[dict]:
    return [
        _line_sketch("sk_p", [-10.0, 0.0], [0.0, 0.0]),
        _arc_sketch("sk_c", 270.0, 300.0),
        _surface_extrude("strip_plane", "sk_p"),
        _surface_extrude("strip_cyl", "sk_c"),
    ]


def g2_coplanar_plan() -> list[dict]:
    return [
        _line_sketch("sk_a", [-10.0, 0.0], [0.0, 0.0]),
        _line_sketch("sk_b", [0.0, 0.0], [10.0, 0.0]),
        _surface_extrude("strip_a", "sk_a"),
        _surface_extrude("strip_b", "sk_b"),
    ]


def g2_crease_plan() -> list[dict]:
    return [
        _line_sketch("sk_x", [-10.0, 0.0], [0.0, 0.0]),
        _line_sketch("sk_y", [0.0, 0.0], [0.0, 10.0]),
        _surface_extrude("strip_x", "sk_x"),
        _surface_extrude("strip_y", "sk_y"),
    ]


def single_line_surface_plan() -> list[dict]:
    return [
        _line_sketch("sk_p", [-10.0, 0.0], [0.0, 0.0]),
        _surface_extrude("strip_plane", "sk_p"),
    ]


def inclined_plane_30_plan() -> list[dict]:
    # Plane spanned by global X and [0, sin30, cos30]: unit normal has |n_z| = cos60 = 0.5,
    # so draft with pull [0,0,1] is +-30 deg (sign depends on kernel normal).
    return [
        _line_sketch(
            "sk_inc",
            [-10.0, 0.0],
            [10.0, 0.0],
            plane={
                "origin": [0.0, 0.0, 0.0],
                "u_axis": [1.0, 0.0, 0.0],
                "v_axis": [0.0, 0.8660254037844386, -0.5],
            },
        ),
        _surface_extrude("strip_inc", "sk_inc", 20.0),
    ]


def single_cyl_surface_plan() -> list[dict]:
    return [
        _arc_sketch("sk_c", 270.0, 300.0),
        _surface_extrude("strip_cyl", "sk_c"),
    ]


def sphere_surface_plan(radius: float = 8.0) -> list[dict]:
    return [
        {
            "op": "sketch",
            "label": "meridian_profile",
            "plane": "XY",
            "entities": [
                {
                    "type": "centerline",
                    "name": "revolve_axis",
                    "start": [-12.0, 0.0],
                    "end": [12.0, 0.0],
                },
                {
                    "type": "arc",
                    "name": "meridian_half",
                    "center": [0.0, 0.0],
                    "radius": radius,
                    "start_angle": 0.0,
                    "end_angle": 180.0,
                    "dir": 1,
                },
            ],
        },
        {
            "op": "revolve",
            "label": "sphere_quilt",
            "sketch": "meridian_profile",
            "angle": 360,
            "mode": "surface",
        },
    ]


def saddle_loft_plan() -> list[dict]:
    sec1_plane = {"origin": [0.0, -10.0, 0.0], "u_axis": [1.0, 0.0, 0.0], "v_axis": [0.0, 0.0, 1.0]}
    sec2_plane = {"origin": [0.0, 10.0, 0.0], "u_axis": [1.0, 0.0, 0.0], "v_axis": [0.0, 0.0, 1.0]}
    return [
        _line_sketch("sec1", [-10.0, -5.0], [10.0, 5.0], plane=sec1_plane),
        _line_sketch("sec2", [-10.0, 5.0], [10.0, -5.0], plane=sec2_plane),
        {
            "op": "surface_loft",
            "label": "saddle",
            "sections": ["sec1", "sec2"],
            "interpolation": "straight",
        },
    ]


def hole_block_plan(radius: float) -> list[dict]:
    return [
        {
            "op": "sketch",
            "label": "sk_block",
            "plane": "XY",
            "entities": [
                {"type": "rectangle", "name": "rect", "min": [-20.0, -20.0], "max": [20.0, 20.0]},
                {"type": "circle", "name": "hole", "center": [0.0, 0.0], "radius": radius},
            ],
        },
        {
            "op": "extrude",
            "label": "block",
            "sketch": "sk_block",
            "mode": "add",
            "depth_type": "blind",
            "depth": 20.0,
        },
    ]


def _near0(value: Any, tol: float) -> bool:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(value)
        and abs(value) < tol
    )


def _offline_check() -> dict:
    from creo_mechdog.schema import validate_operations
    from creo_mechdog.surface_ops import SurfaceQualityInspectOp

    for plan in (
        g2_equal_plan(),
        g2_plane_cyl_plan(),
        g2_coplanar_plan(),
        g2_crease_plan(),
        single_line_surface_plan(),
        inclined_plane_30_plan(),
        single_cyl_surface_plan(),
        sphere_surface_plan(8.0),
        saddle_loft_plan(),
        hole_block_plan(2.3),
        hole_block_plan(1.5),
    ):
        validate_operations(plan)

    SurfaceQualityInspectOp(
        op="surface_quality_inspect",
        edges=[{"kind": "edge", "id": 1}, {"kind": "edge", "id": 2}],
        curvature_tolerance_per_mm=0.005,
        relative_epsilon_per_mm=1e-9,
    )
    SurfaceQualityInspectOp(
        op="surface_quality_inspect",
        faces=[{"kind": "surface", "id": 3}],
        pull_direction=[2.0, 0.0, 0.0],
        wall_thickness_mm=2.5,
    )
    # Analytic hyperbolic paraboloid z = -c*x*y with c = 0.05 /mm:
    # principal curvatures at the origin are +c and -c -> K = -0.0025, H = 0, radius = 20.
    c = 0.05
    return {
        "passed": True,
        "oracle": {
            "plane_cyl_diff_per_mm": c,
            "saddle_k_origin_per_mm2": -c * c,
            "sphere_k_per_mm2": 1.0 / 64.0,
            "sphere_mean_h_per_mm": 1.0 / 8.0,
            "cyl_r20_abs_mean_h_per_mm": 1.0 / 40.0,
            "draft_exact_deg": 45.0,
        },
    }


def _git(*args: str) -> str:
    p = subprocess.run(
        ["git", *args], cwd=ROOT, capture_output=True, text=True, timeout=15, check=False
    )
    return p.stdout.strip()


def _matches_endpoints(record: dict, p0: list[float], p1: list[float], tol: float = 0.05) -> bool:
    pts = record.get("endpoints_mm")
    if not isinstance(pts, list) or len(pts) != 2:
        return False

    def close(a: Any, b: list[float]) -> bool:
        return (
            isinstance(a, list)
            and len(a) == 3
            and all(isinstance(x, (int, float)) and abs(x - y) <= tol for x, y in zip(a, b))
        )

    return (close(pts[0], p0) and close(pts[1], p1)) or (close(pts[0], p1) and close(pts[1], p0))


def _unwrap_group(res: dict) -> dict:
    if isinstance(res.get("group"), dict):
        return res["group"]
    return res


class LiveRunner:
    def __init__(self, out_dir: Path) -> None:
        self.out_dir = out_dir
        self.out_dir.mkdir(parents=True, exist_ok=True)
        self.checks: list[dict[str, Any]] = []
        self.context: dict[str, Any] = {}

    def check(self, name: str, ok: bool, detail: Any) -> bool:
        self.checks.append({"check": name, "ok": bool(ok), "detail": detail})
        print(
            f"[{'PASS' if ok else 'FAIL'}] {name}: {json.dumps(detail, ensure_ascii=False)[:400]}",
            flush=True,
        )
        return bool(ok)

    async def startup(self, budget: float = 420.0) -> None:
        deadline = time.time() + budget
        res = await server.creo_startup_status(retry=True)
        while time.time() < deadline:
            state = res.get("state")
            if state == "ready" and res.get("connected") is not False:
                break
            if state in ("failed", "error") and not res.get("coordinator_running"):
                raise RuntimeError(
                    f"Creo startup failed: {json.dumps(res, ensure_ascii=False)[:1200]}"
                )
            await asyncio.sleep(3.0)
            res = await server.creo_startup_status(retry=not res.get("coordinator_running"))
        else:
            raise TimeoutError(f"Timed out waiting for Creo startup: {res}")
        sess = await server.creo_session_status()
        if sess.get("connected") is not True:
            raise RuntimeError(f"Creo session status not connected: {sess}")
        self.context["startup_state"] = res.get("state")
        self.context["session_status"] = {
            k: sess.get(k)
            for k in ("connected", "release_numeric", "current_model", "toolkit_code")
        }
        self.context["session_selection"] = res.get("session_selection")
        print(f"SESSION READY: {json.dumps(self.context['session_status'])[:500]}", flush=True)

    async def _wait_job(self, sub: dict, name: str, timeout: int = 240) -> dict:
        job_id = sub.get("job_id")
        if sub.get("status") == "running" and job_id:
            final = await server.creo_get_job(job_id=job_id, detail="summary", wait_seconds=timeout)
        else:
            final = sub
        if final.get("status") != "succeeded":
            raise AssertionError(f"{name} failed: {json.dumps(final, ensure_ascii=False)[:1200]}")
        return final

    async def build(self, name: str, ops: list[dict]) -> str:
        pf = self.out_dir / f"{name}.plan.json"
        pf.write_text(json.dumps(ops, ensure_ascii=False, indent=2), encoding="utf-8")
        sub = await server.creo_execute_plan(
            plan_file=str(pf),
            model_name=name,
            replace_if_exists=True,
            verify_mode="final_reload",
            response_detail="summary",
            wait_seconds=25,
        )
        final = await self._wait_job(sub, name)
        res = final.get("result") or {}
        from creo_mechdog import bridge

        nr_path = bridge.job_path(final["job_id"]) / "native_result.json"
        nr = json.loads(nr_path.read_text(encoding="utf-8")) if nr_path.is_file() else {}
        reloaded = res.get("saved_file_reloaded_and_verified")
        if reloaded is None:
            reloaded = nr.get("saved_file_reloaded_and_verified")
        model_id = final.get("model_id") or res.get("model_id")
        ok = reloaded is True and isinstance(model_id, str) and bool(model_id)
        self.check(
            f"{name}_saved_reloaded_verified",
            ok,
            {
                "job_id": final.get("job_id"),
                "model_id": model_id,
                "saved_file_reloaded_and_verified": reloaded,
            },
        )
        if not ok:
            raise AssertionError(
                f"{name} did not save/reload/verify: model_id={model_id}, flag={reloaded}"
            )
        return model_id

    async def revision(self, model_id: str) -> Any:
        insp = await server.creo_inspect_model(model_id=model_id, detail="compact")
        return insp.get("revision")

    async def open_seam_edge(
        self, model_id: str, label: str, p0: list[float], p1: list[float]
    ) -> tuple[int, int]:
        raw = await server.creo_measure_surface_group(
            model_id=model_id, references=[{"kind": "quilt_feature", "label": label}]
        )
        group = _unwrap_group(raw)
        matches = [r for r in group.get("open_edge_records") or [] if _matches_endpoints(r, p0, p1)]
        if len(matches) != 1:
            raise AssertionError(
                f"{model_id}/{label} expected 1 seam open edge, got {len(matches)}: "
                f"{json.dumps(matches, ensure_ascii=False)[:600]}"
            )
        rec = matches[0]
        return rec["edge_id"], rec.get("quilt_id")

    async def inspect_seam(
        self, model_id: str, labels: tuple[str, str], ends: tuple[list[float], list[float]]
    ) -> dict:
        e0, q0 = await self.open_seam_edge(model_id, labels[0], ends[0][0], ends[0][1])
        e1, q1 = await self.open_seam_edge(model_id, labels[1], ends[1][0], ends[1][1])
        if q0 is not None and q0 == q1:
            raise AssertionError(f"edges resolved to the same quilt {q0}")
        rev0 = await self.revision(model_id)
        rec = await server.creo_inspect_surface_quality(
            model_id=model_id,
            edges=[{"kind": "edge", "id": e0}, {"kind": "edge", "id": e1}],
            edge_samples=33,
            tolerance_mm=0.01,
            gap_search_mm=1.0,
            angle_tolerance_deg=0.5,
            curvature_tolerance_per_mm=0.005,
            relative_epsilon_per_mm=1e-9,
        )
        rev1 = await self.revision(model_id)
        self.check(
            f"{model_id}_seam_readonly_revision_unchanged",
            rev0 is not None and rev0 == rev1 == rec.get("revision"),
            {"before": rev0, "after": rev1, "receipt_revision": rec.get("revision")},
        )
        return rec["seam"]

    async def _surfaces_page(self, model_id: str, surface_filter: dict | None = None) -> list[dict]:
        kw: dict[str, Any] = {
            "model_id": model_id,
            "detail": "full",
            "section": "surfaces",
            "limit": 50,
        }
        if surface_filter is not None:
            kw["surface_filter"] = surface_filter
        page = await server.creo_inspect_model(**kw)
        data = page.get("data") if isinstance(page.get("data"), dict) else page
        return list(data.get("surfaces") or [])

    async def face_id(self, model_id: str, surface_filter: dict | None = None) -> int:
        surfaces = await self._surfaces_page(model_id, surface_filter)
        if not surfaces and surface_filter is not None:
            # Backfill solid face records into the read-only snapshot without
            # changing revision or model file bytes.
            sub = await server.creo_refresh_model(model_id=model_id, write_back_snapshot=True)
            try:
                await self._wait_job(sub, f"{model_id}_refresh_snapshot")
            except Exception:
                pass
            surfaces = await self._surfaces_page(model_id, surface_filter)
        if surfaces:
            if surface_filter is None and len(surfaces) != 1:
                surfaces = sorted(surfaces, key=lambda r: r.get("area_mm2") or 0.0, reverse=True)
            return int(surfaces[0]["id"])
        # Pure quilt models keep face IDs in quilts[].surface_ids rather than the
        # solid-surface list.
        page = await server.creo_inspect_model(
            model_id=model_id, detail="full", section="quilts", limit=50
        )
        data = page.get("data") if isinstance(page.get("data"), dict) else page
        quilts = sorted(
            (q for q in (data.get("quilts") or []) if q.get("surface_ids")),
            key=lambda q: q.get("area_mm2") or 0.0,
            reverse=True,
        )
        if quilts:
            return int(quilts[0]["surface_ids"][0])
        raise AssertionError(f"{model_id}: no surfaces matched filter={surface_filter}")

    async def inspect_face(
        self,
        tag: str,
        model_id: str,
        sid: int,
        *,
        pull: list[float] | None = None,
        wall: float = 2.5,
        draft_tol: float = 0.0,
        density: int = 15,
    ) -> dict:
        rev0 = await self.revision(model_id)
        kw: dict[str, Any] = {
            "model_id": model_id,
            "faces": [{"kind": "surface", "id": sid}],
            "smoothness_density": density,
            "wall_thickness_mm": wall,
            "draft_tolerance_deg": draft_tol,
        }
        if pull is not None:
            kw["pull_direction"] = pull
        rec = await server.creo_inspect_surface_quality(**kw)
        rev1 = await self.revision(model_id)
        self.check(
            f"{tag}_readonly_revision_unchanged",
            rev0 is not None and rev0 == rev1 == rec.get("revision"),
            {"before": rev0, "after": rev1, "receipt_revision": rec.get("revision")},
        )
        faces = (rec.get("smoothness") or {}).get("faces") or []
        if len(faces) != 1:
            raise AssertionError(f"{tag}: expected 1 face result, got {len(faces)}")
        return faces[0]


async def _case_seam_g2(r: LiveRunner) -> None:
    seam_line = ([0.0, 0.0, 0.0], [0.0, 0.0, 30.0])

    # 1. Equal curvature positive + repeat after independent save/reload rebuild.
    m_eq = await r.build("feat271_g2_eq", g2_equal_plan())
    s1 = await r.inspect_seam(m_eq, ("strip_l", "strip_r"), (seam_line, seam_line))
    g1 = s1.get("sampled_g2") or {}
    worst_pt = ((g1.get("worst_station") or {}).get("point_mm")) or []
    pt_on_seam = len(worst_pt) == 3 and abs(worst_pt[0]) < 0.05 and abs(worst_pt[1]) < 0.05
    r.check(
        "g2_equal_curvature_passed",
        g1.get("status") == "passed"
        and g1.get("g1_status") == "passed"
        and isinstance(g1.get("max_abs_curvature_diff_per_mm"), (int, float))
        and g1["max_abs_curvature_diff_per_mm"] < 0.005
        and g1.get("measured_stations") == g1.get("expected_stations")
        and pt_on_seam,
        {
            "status": g1.get("status"),
            "g1_status": g1.get("g1_status"),
            "max_abs_diff": g1.get("max_abs_curvature_diff_per_mm"),
            "measured": g1.get("measured_stations"),
            "expected": g1.get("expected_stations"),
            "worst_point_mm": worst_pt,
        },
    )
    m_eq2 = await r.build("feat271_g2_eq", g2_equal_plan())
    s2 = await r.inspect_seam(m_eq2, ("strip_l", "strip_r"), (seam_line, seam_line))
    g2b = s2.get("sampled_g2") or {}
    d1 = g1.get("max_abs_curvature_diff_per_mm")
    d2 = g2b.get("max_abs_curvature_diff_per_mm")
    r.check(
        "g2_equal_curvature_repeat_after_reload",
        g2b.get("status") == "passed"
        and isinstance(d1, (int, float))
        and isinstance(d2, (int, float))
        and abs(d1 - d2) < 1e-4,
        {"first_max_abs_diff": d1, "second_max_abs_diff": d2},
    )

    # 2. Plane vs R=20 cylinder (seam curvature 0.05 /mm exact) negative.
    m_neg = await r.build("feat271_g2_neg", g2_plane_cyl_plan())
    s_neg = await r.inspect_seam(m_neg, ("strip_plane", "strip_cyl"), (seam_line, seam_line))
    gn = s_neg.get("sampled_g2") or {}
    jump = gn.get("max_abs_curvature_diff_per_mm")
    rel = gn.get("relative_curvature_diff_at_worst")
    r.check(
        "g2_plane_vs_cyl_005_failed_and_located",
        gn.get("status") == "failed"
        and gn.get("g1_status") == "passed"
        and "curvature_jump_exceeds_tolerance" in (gn.get("reasons") or [])
        and isinstance(jump, (int, float))
        and abs(jump - 0.05) < 0.002
        and isinstance(rel, (int, float))
        and abs(rel - 1.0) < 0.05,
        {
            "status": gn.get("status"),
            "g1_status": gn.get("g1_status"),
            "reasons": gn.get("reasons"),
            "max_abs_diff_per_mm": jump,
            "relative_diff": rel,
            "worst_point_mm": ((gn.get("worst_station") or {}).get("point_mm")),
        },
    )

    # 3. Coplanar plane pair: relative epsilon protection, finite zero diff.
    m_cp = await r.build("feat271_g2_coplanar", g2_coplanar_plan())
    s_cp = await r.inspect_seam(m_cp, ("strip_a", "strip_b"), (seam_line, seam_line))
    gc = s_cp.get("sampled_g2") or {}
    rel_c = gc.get("relative_curvature_diff_at_worst")
    r.check(
        "g2_coplanar_near_plane_no_div_zero",
        gc.get("status") == "passed"
        and isinstance(gc.get("max_abs_curvature_diff_per_mm"), (int, float))
        and gc["max_abs_curvature_diff_per_mm"] < 1e-6
        and isinstance(rel_c, (int, float))
        and math.isfinite(rel_c)
        and rel_c < 1e-6,
        {
            "status": gc.get("status"),
            "max_abs_diff": gc.get("max_abs_curvature_diff_per_mm"),
            "relative_diff": rel_c,
        },
    )

    # 4. Crease: G1 failure preserved, no fabricated curvature number.
    m_cr = await r.build("feat271_g2_crease", g2_crease_plan())
    s_cr = await r.inspect_seam(m_cr, ("strip_x", "strip_y"), (seam_line, seam_line))
    gcr = s_cr.get("sampled_g2") or {}
    r.check(
        "g2_crease_g1_failed_preserved",
        gcr.get("g1_status") == "failed"
        and gcr.get("status") == "failed"
        and "g1_failed" in (gcr.get("reasons") or [])
        and gcr.get("max_abs_curvature_diff_per_mm") is None,
        {
            "status": gcr.get("status"),
            "g1_status": gcr.get("g1_status"),
            "reasons": gcr.get("reasons"),
            "max_abs_diff": gcr.get("max_abs_curvature_diff_per_mm"),
        },
    )


async def _case_curvature_draft(r: LiveRunner) -> None:
    # 5. Vertical plane y=0 (normal +/-Y, perpendicular to Z and along Y).
    mp = await r.build("feat271_plane", single_line_surface_plan())
    sp = await r.face_id(mp)
    fp = await r.inspect_face("plane_pull_z", mp, sp, pull=[0.0, 0.0, 1.0])
    cur = fp.get("curvature") or {}
    dr = fp.get("draft") or {}
    r.check(
        "plane_kh_near_zero_and_risk_pass",
        fp.get("curvature") is not None
        and cur.get("complete") is True
        and _near0(cur.get("min_gaussian_k_per_mm2"), 1e-6)
        and _near0(cur.get("max_gaussian_k_per_mm2"), 1e-6)
        and _near0(cur.get("min_mean_h_per_mm"), 1e-6)
        and _near0(cur.get("max_mean_h_per_mm"), 1e-6)
        and ((cur.get("shape_distribution") or {}).get("near_planar") or {}).get("ratio") == 1.0
        and fp.get("local_min_concave_radius_mm") is None
        and fp.get("local_thicken_risk_level") == "pass",
        {
            "curvature_complete": cur.get("complete"),
            "K_range": [cur.get("min_gaussian_k_per_mm2"), cur.get("max_gaussian_k_per_mm2")],
            "H_range": [cur.get("min_mean_h_per_mm"), cur.get("max_mean_h_per_mm")],
            "shape_distribution": cur.get("shape_distribution"),
            "risk": fp.get("local_thicken_risk_level"),
        },
    )
    r.check(
        "plane_draft_with_pull_z_near_zero",
        dr.get("available") is True
        and dr.get("complete") is True
        and _near0(dr.get("min_angle_deg"), 1e-3)
        and _near0(dr.get("max_angle_deg"), 1e-3)
        and dr.get("negative_samples") == 0,
        {
            "min": dr.get("min_angle_deg"),
            "max": dr.get("max_angle_deg"),
            "neg": dr.get("negative_samples"),
        },
    )
    f_pos = await r.inspect_face("plane_pull_pos", mp, sp, pull=[1.0, 1.0, 0.0])
    f_neg = await r.inspect_face("plane_pull_neg", mp, sp, pull=[-1.0, -1.0, 0.0])
    dp, dn = f_pos.get("draft") or {}, f_neg.get("draft") or {}
    # Plane normal is +/-Y; pull [+1,+1,0]/sqrt2 gives +45 deg and [-1,-1,0]/sqrt2 gives -45 deg
    # OR vice versa. Identify which direction produced undercut from the measured sign.
    d_min_p, d_min_n = dp.get("min_angle_deg"), dn.get("min_angle_deg")
    both_num = isinstance(d_min_p, (int, float)) and isinstance(d_min_n, (int, float))
    under, rel = (dn, dp) if (both_num and d_min_n < 0) else (dp, dn)
    r.check(
        "plane_draft_signed_45deg_and_undercut_counts",
        both_num
        and abs(abs(d_min_p) - 45.0) < 1e-3
        and abs(abs(d_min_n) - 45.0) < 1e-3
        and abs(d_min_p + d_min_n) < 1e-3
        and isinstance(under.get("measured_samples"), int)
        and under["measured_samples"] > 0
        and under.get("min_angle_deg") < 0.0
        and under.get("negative_samples") == under["measured_samples"]
        and under.get("below_tolerance_samples") == under["measured_samples"]
        and rel.get("negative_samples") == 0
        and (under.get("worst") or {}).get("point_mm") is not None,
        {
            "plus_pull_min": d_min_p,
            "minus_pull_min": d_min_n,
            "undercut_neg_samples": under.get("negative_samples"),
            "undercut_below_samples": under.get("below_tolerance_samples"),
            "measured_samples": under.get("measured_samples"),
            "undercut_worst_point": (under.get("worst") or {}).get("point_mm"),
        },
    )

    # 5b. Inclined plane: normal at 60 deg to pull Z -> draft abs value 30 deg, K/H ~ 0.
    mi = await r.build("feat271_inc30", inclined_plane_30_plan())
    si = await r.face_id(mi)
    fi = await r.inspect_face("inc30", mi, si, pull=[0.0, 0.0, 1.0])
    ci, di = fi.get("curvature") or {}, fi.get("draft") or {}
    r.check(
        "inclined_plane_draft_30deg_kh_zero",
        ci.get("complete") is True
        and _near0(ci.get("max_gaussian_k_per_mm2"), 1e-6)
        and _near0(ci.get("min_gaussian_k_per_mm2"), 1e-6)
        and _near0(ci.get("max_mean_h_per_mm"), 1e-6)
        and _near0(ci.get("min_mean_h_per_mm"), 1e-6)
        and isinstance(di.get("min_angle_deg"), (int, float))
        and isinstance(di.get("max_angle_deg"), (int, float))
        and abs(di["max_angle_deg"] - di["min_angle_deg"]) < 1e-6
        and abs(abs(di["min_angle_deg"]) - 30.0) < 1e-3
        and di.get("negative_samples")
        == (di.get("measured_samples") if di["min_angle_deg"] < 0 else 0),
        {
            "draft_min_max": [di.get("min_angle_deg"), di.get("max_angle_deg")],
            "negative_samples": di.get("negative_samples"),
            "measured_samples": di.get("measured_samples"),
        },
    )

    # 6. Cylinder R=20: K=0, |H|=0.025, axis Z -> draft 0 with pull Z.
    mc = await r.build("feat271_cyl20", single_cyl_surface_plan())
    sc = await r.face_id(mc, {"type": "cylinder", "radius_mm": 20.0, "radius_tolerance_mm": 0.1})
    fc = await r.inspect_face("cyl20", mc, sc, pull=[0.0, 0.0, 1.0])
    cc = fc.get("curvature") or {}
    dc = fc.get("draft") or {}
    hmin, hmax = cc.get("min_mean_h_per_mm"), cc.get("max_mean_h_per_mm")
    r.check(
        "cylinder_r20_kh_and_axis_draft",
        cc.get("complete") is True
        and isinstance(hmin, (int, float))
        and isinstance(hmax, (int, float))
        and abs(abs(hmin) - 0.025) < 1e-3
        and abs(abs(hmax) - 0.025) < 1e-3
        and abs(hmin - hmax) < 1e-4
        and _near0(cc.get("max_gaussian_k_per_mm2"), 1e-5)
        and _near0(cc.get("min_gaussian_k_per_mm2"), 1e-5)
        and _near0(dc.get("min_angle_deg"), 1e-3)
        and _near0(dc.get("max_angle_deg"), 1e-3),
        {
            "H_min_max": [hmin, hmax],
            "K_min_max": [cc.get("min_gaussian_k_per_mm2"), cc.get("max_gaussian_k_per_mm2")],
            "draft_min_max": [dc.get("min_angle_deg"), dc.get("max_angle_deg")],
        },
    )

    # 7. Sphere R=8: K = 1/64, |H| = 1/8.
    ms = await r.build("feat271_sphere", sphere_surface_plan(8.0))
    ss = await r.face_id(ms)
    fs = await r.inspect_face("sphere_r8", ms, ss, pull=[0.0, 0.0, 1.0])
    cs = fs.get("curvature") or {}
    kmin_s, kmax_s = cs.get("min_gaussian_k_per_mm2"), cs.get("max_gaussian_k_per_mm2")
    hs_min, hs_max = cs.get("min_mean_h_per_mm"), cs.get("max_mean_h_per_mm")
    dist_s = cs.get("shape_distribution") or {}
    r.check(
        "sphere_r8_gaussian_mean_and_sign_distribution",
        cs.get("complete") is True
        and isinstance(kmin_s, (int, float))
        and isinstance(kmax_s, (int, float))
        and abs(kmin_s - 1.0 / 64.0) < 1e-3
        and abs(kmax_s - 1.0 / 64.0) < 1e-3
        and isinstance(hs_min, (int, float))
        and isinstance(hs_max, (int, float))
        and abs(abs(hs_min) - 0.125) < 1e-3
        and abs(abs(hs_max) - 0.125) < 1e-3
        and (
            dist_s.get("convex", {}).get("ratio", 0.0) + dist_s.get("concave", {}).get("ratio", 0.0)
        )
        == 1.0
        and fs.get("local_thicken_risk_level") == "pass",
        {
            "K_min_max": [kmin_s, kmax_s],
            "H_min_max": [hs_min, hs_max],
            "shape_distribution": dist_s,
            "concave_radius": fs.get("local_min_concave_radius_mm"),
            "risk": fs.get("local_thicken_risk_level"),
        },
    )

    # 8. Saddle hyperbolic paraboloid z = -0.05*x*y: K < 0, saddle dominant, varying draft.
    mw = await r.build("feat271_saddle", saddle_loft_plan())
    sw = await r.face_id(mw)
    fw = await r.inspect_face("saddle", mw, sw, pull=[0.0, 0.0, 1.0])
    cw = fw.get("curvature") or {}
    dw = fw.get("draft") or {}
    r.check(
        "saddle_negative_gaussian_and_varying_draft",
        cw.get("complete") is True
        and isinstance(cw.get("max_gaussian_k_per_mm2"), (int, float))
        and cw["max_gaussian_k_per_mm2"] < 0.0
        and (cw.get("shape_distribution", {}).get("saddle", {}).get("ratio", 0.0)) > 0.95
        and isinstance(cw.get("sign_changes"), list)
        and isinstance(fw.get("local_min_concave_radius_mm"), (int, float))
        and 5.0 < fw["local_min_concave_radius_mm"] < 60.0
        and dw.get("available") is True
        and dw.get("complete") is True
        and isinstance(dw.get("min_angle_deg"), (int, float))
        and isinstance(dw.get("max_angle_deg"), (int, float))
        and dw["min_angle_deg"] < dw["max_angle_deg"]
        and dw["max_angle_deg"] - dw["min_angle_deg"] > 2.0,
        {
            "K_min_max": [cw.get("min_gaussian_k_per_mm2"), cw.get("max_gaussian_k_per_mm2")],
            "saddle_ratio": (cw.get("shape_distribution") or {}).get("saddle", {}).get("ratio"),
            "sign_changes_count": len(cw.get("sign_changes") or []),
            "concave_radius": fw.get("local_min_concave_radius_mm"),
            "draft_min_max": [dw.get("min_angle_deg"), dw.get("max_angle_deg")],
            "draft_worst_point": (dw.get("worst") or {}).get("point_mm"),
        },
    )

    # 9. Block with through holes: trimmed top UV exclusion + concave hole wall radius / risk.
    for tag, radius, expected_risk in (
        ("hole_r23_warn", 2.3, "warning"),
        ("hole_r15_hard", 1.5, "hard_fail"),
    ):
        mb = await r.build(tag, hole_block_plan(radius))
        top_sid = await r.face_id(
            mb, {"type": "plane", "normal": [0.0, 0.0, 1.0], "normal_directed": False}
        )
        f_top = await r.inspect_face(
            f"{tag}_top_trim", mb, top_sid, pull=[0.0, 0.0, 1.0], density=15
        )
        total = (
            f_top.get("measured_samples", -1)
            + f_top.get("outside_contour_count", -1)
            + f_top.get("failure_count", -1)
        )
        r.check(
            f"{tag}_trimmed_uv_outside_excluded",
            f_top.get("failure_count") == 0
            and (f_top.get("outside_contour_count") or 0) > 0
            and total == 225
            and (f_top.get("curvature") or {}).get("complete") is True,
            {
                "measured": f_top.get("measured_samples"),
                "outside": f_top.get("outside_contour_count"),
                "failures": f_top.get("failure_count"),
            },
        )
        hole_sid = await r.face_id(
            mb, {"type": "cylinder", "radius_mm": radius, "radius_tolerance_mm": 0.05}
        )
        f_hole = await r.inspect_face(f"{tag}_wall", mb, hole_sid, wall=2.5)
        hr = f_hole.get("local_min_concave_radius_mm")
        r.check(
            f"{tag}_hole_wall_radius_and_thicken_risk",
            isinstance(hr, (int, float))
            and abs(hr - radius) < 0.05
            and f_hole.get("local_thicken_risk_level") == expected_risk,
            {
                "concave_radius": hr,
                "expected_radius": radius,
                "risk": f_hole.get("local_thicken_risk_level"),
                "expected_risk": expected_risk,
            },
        )


async def _run_live(out_dir: Path) -> dict:
    t0 = time.time()
    r = LiveRunner(out_dir)
    worker = ROOT / "build" / "creo_worker.exe"
    r.context["worker_sha256"] = hashlib.sha256(worker.read_bytes()).hexdigest()
    r.context["git_commit"] = _git("rev-parse", "HEAD")
    r.context["git_dirty"] = bool(_git("status", "--porcelain"))
    r.context["creo_version_tested"] = "Creo 12.4.0.0 (release_numeric=44); NOT Creo 10"
    r.context["requested_creo_version_note"] = (
        "User-approved Creo 12.4.0.0 substitution: Creo 10 is not installed on this workstation; "
        "evidence must not be recorded as Creo 10."
    )
    await r.startup()
    errors: list[str] = []
    for stage in (_case_seam_g2, _case_curvature_draft):
        try:
            await stage(r)
        except Exception as exc:  # keep running independent stages
            import traceback

            errors.append(f"{stage.__name__}: {exc}\n{traceback.format_exc(limit=5)}")
            r.check(f"{stage.__name__}_completed_without_exception", False, str(exc))
    passed = not errors and all(c["ok"] for c in r.checks)
    report = {
        "work_item": "FEAT-271 Task 1.1A/1.1B",
        "passed": passed,
        "elapsed_seconds": round(time.time() - t0, 2),
        "context": r.context,
        "checks": r.checks,
        "stage_errors": errors,
    }
    out = out_dir / "report.json"
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"REPORT: {out}")
    print(
        f"passed={report['passed']} checks={len(r.checks)} ok={sum(1 for c in r.checks if c['ok'])}"
    )
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--confirm-session-usable", action="store_true")
    parser.add_argument("--output-dir", type=Path, default=None)
    args = parser.parse_args(argv)
    if args.live != args.confirm_session_usable:
        parser.error("--live and --confirm-session-usable must be given together")

    stamp = time.strftime("%Y%m%d-%H%M%S")
    out_dir = args.output_dir or (ROOT / "build" / f"feat271_surface_quality_live_{stamp}")
    offline = _offline_check()
    if not args.live:
        print(json.dumps(offline, ensure_ascii=False, indent=2))
        return 0 if offline["passed"] else 1
    report = asyncio.run(_run_live(out_dir))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
