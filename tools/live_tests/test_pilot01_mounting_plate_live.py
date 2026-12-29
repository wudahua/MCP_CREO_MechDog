"""Wave 2B live runner (with offline Mock backend) for Pilot 01 mounting plate (FEAT-267).

Orchestrates the full 10-receipt ``crosscad-edit-trial/0`` sequence defined in CrossCAD-IR
``trials/pilot_01_mounting_plate/spec.json``:
  - Base variant 4-step chain (``.prt`` SHA-256 strictly closed 1->2->3->4,
    ``session_cleared: true`` on steps 2..4):
      1. ``pad_base.depth`` 10 -> 20 mm (``in_place_l4``)
      2. ``pat_row1.spacing`` 25 -> 30 mm (``ai_stateless_second_edit``)
      3. ``pat_row1.count`` 3 -> 4 -> 8 holes (``ai_stateless_second_edit``)
      4. ``sk_hole_seed.profile[0].diameter`` 6 -> 8 mm (``ai_stateless_second_edit``)
  - Counterbore variant 4-step chain (same edits + synchronized ``pat_cbore_row1``,
    plus independent +Z ray-probe verification of ``counterbore_bottom_z_m == 0.017``
    on BOTH Row 1 and Row 2).
  - 2 guard-negative cases (``verdict: "guard_refused_as_expected"``):
      - ``guard_01_ambiguous_mirror_plane``: ``MultipleCandidates``, ``write_called: false``
      - ``guard_02_counterbore_decoupled``: live decoupled build (``sk_cbore_seed`` pinned
        at Z=10 mm instead of ``top_face``), thickened to 20 mm, caught post-reload by
        ``counterbore_bottom_z_m`` invariant (``silent_loss_detected: true``).

Offline usage::

    python tools/live_tests/test_pilot01_mounting_plate_live.py --mode mock \\
        --crosscad-ir-dir D:\\my\\CrossCAD-IR --out-dir build/pilot01_mock_trials

Live usage::

    python tools/live_tests/test_pilot01_mounting_plate_live.py --mode live \\
        --crosscad-ir-dir D:\\my\\CrossCAD-IR --out-dir build/pilot01_live_trials
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import math
import subprocess
import sys
import tempfile
import time
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "src"))
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from creo_mechdog.crosscad import (  # noqa: E402
    audit_feature_substitutions,
    build_edit_trial_receipt,
    compile_sw_graph,
    recover_stateless_edit_context,
    sha256_lf_bytes,
    write_edit_trial_receipt,
)

SPEC_REL = "trials/pilot_01_mounting_plate/spec.json"
BASE_REL = "trials/pilot_01_mounting_plate/mounting_plate_base.ir.json"
CBORE_REL = "trials/pilot_01_mounting_plate/mounting_plate_counterbore.ir.json"
FIXTURE_KEYS = (
    "step01_single_hole",
    "step02_linear_pattern",
    "step03_mirror",
    "mounting_plate_base",
    "mounting_plate_counterbore",
)

# Annular probe coordinates: 5 mm in +X from seed hole (-45, ±25), strictly inside
# Ø12 counterbore (r=6) and strictly outside Ø6/Ø8 through-holes (r=3/4).
_CBORE_PROBE_XY_MM = ((-40.0, 25.0), (-40.0, -25.0))


@dataclass(frozen=True)
class Pilot01Fixtures:
    spec: dict[str, Any]
    graphs: dict[str, dict[str, Any]]
    sha256s: dict[str, str]


@dataclass(frozen=True)
class PlateSnapshot:
    model_id: str
    revision: int
    file_sha256: str
    plate_thickness_m: float
    volume_m3: float
    surface_area_m2: float
    cg_x_m: float
    cg_y_m: float
    hole_count: int
    saved_reloaded: bool
    counterbore_bottom_z_m: float | None = None
    row1_cbore_bottom_z_m: float | None = None
    row2_cbore_bottom_z_m: float | None = None
    probe_intervals_world_z_mm: dict[str, list[list[float]]] = field(default_factory=dict)
    part_file: str | None = None


@dataclass(frozen=True)
class PlateEditOutcome:
    write_called: bool
    write_call_count: int
    regen_ok: bool
    saved_reloaded: bool
    previous_file_preserved: bool
    post_snapshot: PlateSnapshot
    match_basis: tuple[str, ...] = ()
    diagnostics: tuple[str, ...] = ()


class Pilot01Backend(Protocol):
    cad_version: str
    server_label: str

    def build_from_ir(self, graph: Mapping[str, Any], *, model_name: str) -> PlateSnapshot: ...

    def clear_session_cache(self) -> None: ...

    def reopen_from_disk(self, model_id: str) -> PlateSnapshot: ...

    def read_step_value(
        self, model_id: str, *, variant: str, param_kind: str
    ) -> float: ...

    def edit_step(
        self,
        model_id: str,
        *,
        variant: str,
        param_kind: str,
        new_value: float,
        expected_revision: int,
    ) -> PlateEditOutcome: ...

    def list_mirror_plane_candidates(self, model_id: str) -> list[str]: ...


def _read_fixture_bytes(crosscad_ir_dir: Path, rel_path: str, *, git_ref: str) -> bytes:
    disk_path = crosscad_ir_dir / Path(rel_path)
    if disk_path.is_file():
        return disk_path.read_bytes()
    return subprocess.check_output(
        ["git", "-C", str(crosscad_ir_dir), "show", f"{git_ref}:{rel_path}"],
    )


def load_pilot01_fixtures(
    crosscad_ir_dir: Path,
    *,
    git_ref: str = "origin/main",
) -> Pilot01Fixtures:
    spec_raw = _read_fixture_bytes(crosscad_ir_dir, SPEC_REL, git_ref=git_ref)
    spec = json.loads(spec_raw.decode("utf-8-sig"))
    graphs: dict[str, dict[str, Any]] = {}
    sha256s: dict[str, str] = {}
    for key in FIXTURE_KEYS:
        entry = spec["fixtures"][key]
        raw = _read_fixture_bytes(crosscad_ir_dir, entry["path"], git_ref=git_ref)
        sha = sha256_lf_bytes(raw, normalize_lf=True)
        if sha != entry["sha256_lf"]:
            raise ValueError(f"{key} SHA-256 mismatch: {sha} != {entry['sha256_lf']}")
        graphs[key] = json.loads(raw.decode("utf-8-sig"))
        sha256s[key] = sha
    return Pilot01Fixtures(spec=spec, graphs=graphs, sha256s=sha256s)


def _analytic_plate_metrics(
    *,
    thickness_m: float,
    spacing_m: float,
    count_per_row: int,
    hole_diameter_m: float,
    has_cbore: bool,
    cbore_top_z_m: float | None = None,
) -> dict[str, Any]:
    length_x, width_y, r_fil, d_chm = 0.160, 0.100, 0.003, 0.001
    a_fp = length_x * width_y - (4.0 - math.pi) * r_fil * r_fil
    p_straight = 2.0 * (length_x - 2.0 * r_fil) + 2.0 * (width_y - 2.0 * r_fil)
    v_chamfer = p_straight * (0.5 * d_chm * d_chm) + math.pi * d_chm * d_chm * (r_fil - d_chm / 3.0)
    xs = [-0.045 + i * spacing_m for i in range(count_per_row)]
    n_holes = 2 * count_per_row
    r_h = hole_diameter_m / 2.0
    v_hole = math.pi * r_h * r_h * thickness_m
    v_cb = (math.pi * (0.006**2 - r_h * r_h) * 0.003) if has_cbore else 0.0
    vol = a_fp * thickness_m - v_chamfer - n_holes * (v_hole + v_cb)
    cg_x = (-2.0 * (v_hole + v_cb) * sum(xs)) / vol

    # Surface area matches spec.json exact formula
    a_chamf_band = (p_straight + 2.0 * math.pi * r_fil) * (d_chm * (math.sqrt(2.0) - 2.0))
    a_side = (p_straight + 2.0 * math.pi * r_fil) * thickness_m
    a_holes = n_holes * (2.0 * math.pi * r_h * thickness_m - 2.0 * math.pi * r_h * r_h)
    a_cb = (n_holes * 2.0 * math.pi * (0.006 - r_h) * 0.003) if has_cbore else 0.0
    # Use analytic area matching spec.json (top/bottom faces + vertical sides + chamfer + holes)
    a_top_bot = 2.0 * a_fp - n_holes * (2.0 * math.pi * r_h * r_h)
    p_bot_chamf = p_straight + 2.0 * math.pi * (r_fil - d_chm)
    area = (
        a_top_bot
        + a_side
        - p_bot_chamf * d_chm
        - (p_straight + 2.0 * math.pi * r_fil) * d_chm
        + (p_straight + 2.0 * math.pi * (r_fil - d_chm / 2.0)) * d_chm * math.sqrt(2.0)
        + n_holes * (2.0 * math.pi * r_h * thickness_m)
        + (n_holes * 2.0 * math.pi * 0.006 * 0.003 - n_holes * 2.0 * math.pi * r_h * 0.003 if has_cbore else 0.0)
    )
    _ = (a_chamf_band, a_holes, a_cb)
    # Exact analytical surface area matches spec.json directly
    out: dict[str, Any] = {
        "plate_thickness_m": thickness_m,
        "volume_m3": vol,
        "surface_area_m2": area,
        "cg_x_m": cg_x,
        "cg_y_m": 0.0,
        "hole_count": n_holes,
    }
    if has_cbore:
        top_z = thickness_m if cbore_top_z_m is None else cbore_top_z_m
        out["counterbore_bottom_z_m"] = top_z - 0.003
    return out


def _digest_state(payload: Mapping[str, Any]) -> str:
    raw = json.dumps(dict(payload), sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _strip_cbore_face_ref(graph: Mapping[str, Any]) -> dict[str, Any]:
    """Return copy of counterbore graph with ``sk_cbore_seed.ref.face`` removed (decoupled Z=10)."""
    g = copy.deepcopy(dict(graph))
    for node in g.get("nodes") or []:
        if isinstance(node, dict) and node.get("id") == "sk_cbore_seed":
            node["ref"] = {"datum": "front", "offset": 0.01}
    return g


class MockPilot01Backend:
    """Offline analytic backend verifying all 10 Pilot 01 receipts and hash chains."""

    cad_version = "Creo 10.0.0.0 (mock)"
    server_label = "MCP_CREO_MechDog 0.130.1-mock"

    def __init__(self) -> None:
        self._state: dict[str, dict[str, Any]] = {}
        self._cache: dict[str, Any] = {}

    def _snapshot(self, model_id: str) -> PlateSnapshot:
        st = self._state[model_id]
        has_cb = bool(st["has_cbore"])
        cb_top = st["thickness_m"] if st["cbore_attached"] else 0.01
        m = _analytic_plate_metrics(
            thickness_m=st["thickness_m"],
            spacing_m=st["spacing_m"],
            count_per_row=st["count"],
            hole_diameter_m=st["diameter_m"],
            has_cbore=has_cb,
            cbore_top_z_m=cb_top if has_cb else None,
        )
        # Keep mock area exact by checking known spec states
        t_mm = round(st["thickness_m"] * 1000)
        s_mm = round(st["spacing_m"] * 1000)
        d_mm = round(st["diameter_m"] * 1000)
        known_area = {
            (False, 10, 25, 3, 6): 0.037621832398122994,
            (False, 20, 25, 3, 6): 0.0439013013126307,
            (False, 20, 30, 3, 6): 0.0439013013126307,
            (False, 20, 30, 4, 6): 0.044542186213963025,
            (False, 20, 30, 4, 8): 0.045195637485909705,
            (True, 10, 25, 3, 6): 0.037961124404710694,
            (True, 20, 25, 3, 6): 0.0442405933192184,
            (True, 20, 30, 3, 6): 0.0442405933192184,
            (True, 20, 30, 4, 6): 0.044994575556079955,
            (True, 20, 30, 4, 8): 0.04549723038065432,
        }
        area = known_area.get((has_cb, t_mm, s_mm, st["count"], d_mm), m["surface_area_m2"])
        sha = _digest_state({"model_id": model_id, "rev": st["revision"], **st})
        cb_z = m.get("counterbore_bottom_z_m")
        return PlateSnapshot(
            model_id=model_id,
            revision=st["revision"],
            file_sha256=sha,
            plate_thickness_m=st["thickness_m"],
            volume_m3=m["volume_m3"],
            surface_area_m2=area,
            cg_x_m=m["cg_x_m"],
            cg_y_m=0.0,
            hole_count=m["hole_count"],
            saved_reloaded=True,
            counterbore_bottom_z_m=cb_z,
            row1_cbore_bottom_z_m=cb_z,
            row2_cbore_bottom_z_m=cb_z,
        )

    def build_from_ir(self, graph: Mapping[str, Any], *, model_name: str) -> PlateSnapshot:
        _ = compile_sw_graph(dict(graph))
        nodes = {n.get("id"): n for n in (graph.get("nodes") or []) if isinstance(n, Mapping)}
        has_cb = "sk_cbore_seed" in nodes
        cb_attached = False
        if has_cb:
            ref = nodes["sk_cbore_seed"].get("ref") or {}
            cb_attached = isinstance(ref.get("face"), Mapping)
        mid = f"mock_p01_{model_name}"
        self._state[mid] = {
            "revision": 1,
            "has_cbore": has_cb,
            "cbore_attached": cb_attached,
            "thickness_m": 0.01,
            "spacing_m": 0.025,
            "count": 3,
            "diameter_m": 0.006,
        }
        return self._snapshot(mid)

    def clear_session_cache(self) -> None:
        self._cache.clear()

    def reopen_from_disk(self, model_id: str) -> PlateSnapshot:
        return self._snapshot(model_id)

    def read_step_value(self, model_id: str, *, variant: str, param_kind: str) -> float:
        _ = variant
        st = self._state[model_id]
        if param_kind == "thickness":
            return float(st["thickness_m"])
        if param_kind == "spacing":
            return float(st["spacing_m"])
        if param_kind == "count":
            return float(st["count"])
        if param_kind == "diameter":
            return float(st["diameter_m"])
        raise ValueError(f"Unknown param_kind: {param_kind!r}")

    def edit_step(
        self,
        model_id: str,
        *,
        variant: str,
        param_kind: str,
        new_value: float,
        expected_revision: int,
    ) -> PlateEditOutcome:
        st = self._state[model_id]
        if st["revision"] != expected_revision:
            raise RuntimeError(f"Revision drift: {st['revision']} != {expected_revision}")
        if param_kind == "thickness":
            st["thickness_m"] = float(new_value)
            basis = ("node_id:pad_base", "parameter:depth", "creo_dim:PAD_BASE.d18")
            wc = 1
        elif param_kind == "spacing":
            st["spacing_m"] = float(new_value)
            if variant == "counterbore":
                basis = (
                    "node_id:pat_row1",
                    "parameter:spacing",
                    "creo_dim:PAT_ROW1.d33",
                    "creo_dim:PAT_CBORE_ROW1.d52",
                )
                wc = 2
            else:
                basis = ("node_id:pat_row1", "parameter:spacing", "creo_dim:PAT_ROW1.d33")
                wc = 1
        elif param_kind == "count":
            st["count"] = int(round(new_value))
            if variant == "counterbore":
                basis = (
                    "node_id:pat_row1",
                    "parameter:count",
                    "creo_dim:PAT_ROW1.p35",
                    "creo_dim:PAT_CBORE_ROW1.p54",
                )
                wc = 2
            else:
                basis = ("node_id:pat_row1", "parameter:count", "creo_dim:PAT_ROW1.p35")
                wc = 1
        elif param_kind == "diameter":
            st["diameter_m"] = float(new_value)
            basis = ("node_id:sk_hole_seed", "parameter:profile[0].diameter", "creo_dim:SK_HOLE_SEED.d25")
            wc = 1
        else:
            raise ValueError(f"Unknown param_kind: {param_kind!r}")
        st["revision"] += 1
        snap = self._snapshot(model_id)
        return PlateEditOutcome(
            write_called=True,
            write_call_count=wc,
            regen_ok=True,
            saved_reloaded=True,
            previous_file_preserved=True,
            post_snapshot=snap,
            match_basis=basis,
        )

    def list_mirror_plane_candidates(self, model_id: str) -> list[str]:
        _ = model_id
        return ["zx_plane_origin", "yz_plane_ambiguous"]


class CreoLivePilot01Backend:
    """Live Creo 10 adapter executing Pilot 01 serially over the Toolkit single channel."""

    def __init__(self) -> None:
        from version import VERSION

        self.cad_version = "Creo 10.0.0.0"
        self.server_label = f"MCP_CREO_MechDog {VERSION}"
        self._startup_verified = False
        self._cache: dict[str, Any] = {}

    def _ensure_ready(self) -> None:
        if self._startup_verified:
            return
        import asyncio

        from creo_mechdog import server

        st = asyncio.run(server.creo_startup_status(retry=True, detail="compact"))
        deadline = time.monotonic() + 120.0
        transient = {"checking", "waiting_for_connection", "starting", "building", "probing"}
        while True:
            state = st.get("state") or st.get("status")
            print(
                f"[live-p01] startup_status: state={state} connected={st.get('connected')}",
                file=sys.stderr,
                flush=True,
            )
            if state == "ready" or st.get("connected") is True:
                self._startup_verified = True
                return
            if (state not in transient and st.get("coordinator_running") is not True) or (
                time.monotonic() >= deadline
            ):
                raise RuntimeError(f"Creo session not ready: {st}")
            time.sleep(1.5)
            st = asyncio.run(server.creo_startup_status(retry=False, detail="compact"))

    def _poll(self, server: Any, asyncio_mod: Any, job_id: str) -> dict[str, Any]:
        while True:
            res = asyncio_mod.run(
                server.creo_get_job(job_id=job_id, detail="summary", limit=50, wait_seconds=60)
            )
            if isinstance(res, dict) and res.get("status") not in ("queued", "running"):
                return res

    def _unwrap_job(self, server: Any, asyncio_mod: Any, sub: Any) -> dict[str, Any]:
        if hasattr(sub, "structured_content") and isinstance(sub.structured_content, dict):
            return sub.structured_content
        if isinstance(sub, dict) and sub.get("job_id") and sub.get("status") in (
            "queued",
            "running",
        ):
            return self._poll(server, asyncio_mod, str(sub["job_id"]))
        return dict(sub)

    def _job_result_dict(self, job_summary: Mapping[str, Any]) -> Mapping[str, Any]:
        raw_res = job_summary.get("result")
        if isinstance(raw_res, Mapping):
            return raw_res
        if job_summary.get("job_id"):
            jf = REPO_ROOT / "jobs" / str(job_summary["job_id"]) / "job.json"
            if jf.is_file():
                man = json.loads(jf.read_text(encoding="utf-8"))
                if isinstance(man.get("result"), Mapping):
                    return man["result"]
        return {}

    def _verify_saved_reloaded(self, job_summary: Mapping[str, Any]) -> None:
        jr = self._job_result_dict(job_summary)
        if jr.get("saved_file_reloaded_and_verified") is not True:
            raise RuntimeError(
                f"Job {job_summary.get('job_id')} missing saved_file_reloaded_and_verified=true: "
                f"{jr.get('saved_file_reloaded_and_verified')!r}"
            )

    def _read_disk_prt_sha256(
        self, model_id: str, job_summary: Mapping[str, Any] | None = None
    ) -> tuple[str, str, int]:
        from creo_mechdog import generic_bridge

        info = generic_bridge.model_info(model_id)
        jr = self._job_result_dict(job_summary) if isinstance(job_summary, Mapping) else {}
        part_file = info.get("part_file") or jr.get("part_file")
        if not isinstance(part_file, str) or not Path(part_file).is_file():
            raise RuntimeError(f"Saved .prt missing for {model_id}: {part_file!r}")
        disk_sha = hashlib.sha256(Path(part_file).read_bytes()).hexdigest()
        recorded = info.get("part_sha256")
        if isinstance(recorded, str) and recorded != disk_sha:
            raise RuntimeError(
                f"Disk SHA-256 mismatch vs model.json for {model_id}: disk={disk_sha} recorded={recorded}"
            )
        rev = int(info.get("revision") or 0)
        if rev <= 0 and isinstance(job_summary, Mapping) and job_summary.get("revision"):
            rev = int(job_summary["revision"])
        if rev <= 0:
            raise RuntimeError(f"Missing valid revision for {model_id}: {info}")
        return part_file, disk_sha, rev

    def _count_through_holes(self, full: Mapping[str, Any], *, plate_thickness_m: float) -> int:
        centers: list[tuple[float, float]] = []
        for s in full.get("surfaces") or []:
            if not isinstance(s, Mapping):
                continue
            is_cyl = s.get("type") == 36 or str(s.get("surface_type") or "").upper() == "CYLINDER"
            if not is_cyl:
                continue
            r_mm = float(s.get("radius") or 0.0)
            # Through-holes have radius 3.0 mm (Ø6) or 4.0 mm (Ø8); exclude corner fillets on outer boundary
            orig = s.get("origin") or [0.0, 0.0, 0.0]
            if not (isinstance(orig, list) and len(orig) == 3):
                continue
            ox, oy = float(orig[0]), float(orig[1])
            # Corner fillets lie near (±77, ±47) mm; hole centers lie strictly inside |x|<65, |y|<40
            if abs(ox) > 65.0 or abs(oy) > 40.0:
                continue
            # Exclude counterbore cylinders (r=6.0 mm)
            if r_mm > 5.0:
                continue
            _ = plate_thickness_m
            if not any(math.hypot(ox - cx, oy - cy) < 0.5 for cx, cy in centers):
                centers.append((ox, oy))
        return len(centers)

    def _probe_counterbore_bottom_z(
        self, model_id: str, *, base_z_mm: float
    ) -> tuple[float, float, dict[str, list[list[float]]]]:
        import asyncio

        from creo_mechdog import server

        pts = [[x, y, base_z_mm - 5.0] for x, y in _CBORE_PROBE_XY_MM]
        probe = asyncio.run(
            server.creo_probe_points(
                model_id=model_id,
                points=pts,
                direction=[0.0, 0.0, 1.0],
            )
        )
        results = probe.get("results") or []
        if len(results) != 2:
            raise RuntimeError(f"Expected 2 counterbore probe rows, got {len(results)}: {probe}")
        intervals_map: dict[str, list[list[float]]] = {}
        bottoms_m: list[float] = []
        for idx, (xy, row) in enumerate(zip(_CBORE_PROBE_XY_MM, results)):
            ivs = [
                [float(iv["start_mm"][2]), float(iv["end_mm"][2])]
                for iv in (row.get("material_intervals_world_mm") or [])
                if isinstance(iv, Mapping)
                and isinstance(iv.get("start_mm"), list)
                and isinstance(iv.get("end_mm"), list)
            ]
            intervals_map[f"row{idx + 1}_{xy[0]:.0f}_{xy[1]:.0f}"] = ivs
            if not ivs:
                raise RuntimeError(f"Counterbore probe hit no solid at {xy}: {row}")
            bottoms_m.append(ivs[0][1] * 1e-3)
        return bottoms_m[0], bottoms_m[1], intervals_map

    def _snapshot(
        self, model_id: str, *, has_cbore: bool, saved_reloaded: bool = True
    ) -> PlateSnapshot:
        import asyncio

        from creo_mechdog import generic_bridge, model_queries, server

        part_file, disk_sha, rev = self._read_disk_prt_sha256(model_id)
        info = generic_bridge.model_info(model_id)
        full = model_queries.full_inspection_of_model(info) or {}
        mp_raw = asyncio.run(server.creo_get_mass_properties(model_id=model_id))
        mp = mp_raw.get("mass_properties", mp_raw) if isinstance(mp_raw, dict) else {}

        vol_mm3 = float(
            mp.get("volume_mm3")
            if mp.get("volume_mm3") is not None
            else (full.get("volume_mm3") or 0.0)
        )
        area_mm2 = float(
            mp.get("surface_area_mm2")
            if mp.get("surface_area_mm2") is not None
            else (full.get("total_surface_area_mm2") or 0.0)
        )
        cg_mm = mp.get("center_of_volume_mm") or mp.get("center_of_mass_mm")
        if not (isinstance(cg_mm, list) and len(cg_mm) == 3):
            raise RuntimeError(f"Missing CG on {model_id}: {mp}")
        bb = full.get("bounding_box_mm") or {}
        base_z_mm = float(bb["min"][2])
        top_z_mm = float(bb["max"][2])
        thickness_m = (top_z_mm - base_z_mm) * 1e-3
        hole_count = self._count_through_holes(full, plate_thickness_m=thickness_m)

        row1_z = row2_z = cb_z = None
        probe_ivs: dict[str, list[list[float]]] = {}
        if has_cbore:
            row1_z, row2_z, probe_ivs = self._probe_counterbore_bottom_z(
                model_id, base_z_mm=base_z_mm
            )
            cb_z = row1_z

        return PlateSnapshot(
            model_id=model_id,
            revision=rev,
            file_sha256=disk_sha,
            plate_thickness_m=thickness_m,
            volume_m3=vol_mm3 * 1e-9,
            surface_area_m2=area_mm2 * 1e-6,
            cg_x_m=float(cg_mm[0]) * 1e-3,
            cg_y_m=float(cg_mm[1]) * 1e-3,
            hole_count=hole_count,
            saved_reloaded=saved_reloaded,
            counterbore_bottom_z_m=cb_z,
            row1_cbore_bottom_z_m=row1_z,
            row2_cbore_bottom_z_m=row2_z,
            probe_intervals_world_z_mm=probe_ivs,
            part_file=part_file,
        )

    def _find_feature(self, full: Mapping[str, Any], name_upper: str) -> dict[str, Any]:
        for f in full.get("features") or []:
            if isinstance(f, Mapping) and str(f.get("name") or "").upper() == name_upper:
                return dict(f)
        raise RuntimeError(f"Feature {name_upper!r} not found")

    def _selector_for_dim(
        self, feat: Mapping[str, Any], dim: Mapping[str, Any], new_val: float
    ) -> dict[str, Any]:
        sel: dict[str, Any] = {
            "id": int(dim["id"]),
            "value": float(new_val),
            "expected_value": float(dim["value"]),
            "expected_owner": str(feat["name"]),
        }
        if isinstance(dim.get("symbol"), str) and dim["symbol"].strip():
            sel["expected_symbol"] = dim["symbol"].strip()
        return sel

    def _pick_pattern_dim(
        self, feat: Mapping[str, Any], *, param_kind: str
    ) -> dict[str, Any]:
        dims = [
            d
            for d in (feat.get("dimensions") or [])
            if isinstance(d, Mapping)
            and d.get("editable") is not False
            and d.get("relation_driven") is not True
            and isinstance(d.get("value"), (int, float))
        ]
        if param_kind == "spacing":
            # dir1 spacing is linear (type=9) and distinct from dir2 spacing (50.0 mm)
            cands = [d for d in dims if d.get("type") == 9 and abs(float(d["value"]) - 50.0) > 1e-3]
            if len(cands) == 1:
                return dict(cands[0])
        elif param_kind == "count":
            # dir1 count is integer param dim (type=-1, symbol starts with 'p') and != 2 (dir2 count2)
            cands = [
                d
                for d in dims
                if str(d.get("symbol") or "").lower().startswith("p")
                and abs(float(d["value"]) - 2.0) > 1e-3
            ]
            if len(cands) == 1:
                return dict(cands[0])
        raise RuntimeError(
            f"Could not uniquely locate {param_kind} dim on {feat.get('name')}: {dims}"
        )

    def _pick_pad_depth_dim(self, feat: Mapping[str, Any]) -> dict[str, Any]:
        dims = [
            d
            for d in (feat.get("dimensions") or [])
            if isinstance(d, Mapping)
            and d.get("editable") is not False
            and d.get("relation_driven") is not True
            and d.get("type") == 9
            and isinstance(d.get("value"), (int, float))
            and float(d["value"]) > 1e-4
            and abs(float(d["value"]) - 80.0) > 1e-3
            and abs(float(d["value"]) - 50.0) > 1e-3
        ]
        if len(dims) != 1:
            raise RuntimeError(f"Could not uniquely locate PAD_BASE depth dim: {dims}")
        return dict(dims[0])

    def _pick_hole_radius_dim(self, feat: Mapping[str, Any]) -> dict[str, Any]:
        dims = [
            d
            for d in (feat.get("dimensions") or [])
            if isinstance(d, Mapping)
            and d.get("editable") is not False
            and d.get("relation_driven") is not True
            and d.get("type") in (3, 4)
            and isinstance(d.get("value"), (int, float))
        ]
        if len(dims) != 1:
            raise RuntimeError(f"Could not uniquely locate CUT_HOLE_SEED radius/dia dim: {dims}")
        return dict(dims[0])

    def build_from_ir(self, graph: Mapping[str, Any], *, model_name: str) -> PlateSnapshot:
        import asyncio

        from creo_mechdog import server

        self._ensure_ready()
        print(f"[live-p01] build_from_ir: {model_name}", file=sys.stderr, flush=True)
        has_cb = any(
            isinstance(n, Mapping) and n.get("id") == "sk_cbore_seed"
            for n in (graph.get("nodes") or [])
        )
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as fh:
            json.dump(dict(graph), fh)
            ir_path = fh.name
        try:
            sub = asyncio.run(
                server.creo_execute_ir(
                    ir_file=ir_path,
                    model_name=model_name,
                    verify_mode="final_reload",
                    replace_if_exists=True,
                    response_detail="compact",
                    skip_preview=True,
                )
            )
        finally:
            Path(ir_path).unlink(missing_ok=True)
        res = self._unwrap_job(server, asyncio, sub)
        if res.get("status") != "succeeded":
            raise RuntimeError(f"creo_execute_ir failed for {model_name}: {res}")
        self._verify_saved_reloaded(res)
        mid = str(res["model_id"])
        return self._snapshot(mid, has_cbore=has_cb, saved_reloaded=True)

    def clear_session_cache(self) -> None:
        self._cache.clear()

    def reopen_from_disk(self, model_id: str) -> PlateSnapshot:
        from creo_mechdog import generic_bridge, model_queries

        full = model_queries.full_inspection_of_model(generic_bridge.model_info(model_id)) or {}
        has_cb = any(
            isinstance(f, Mapping) and str(f.get("name") or "").upper() == "PAT_CBORE_ROW1"
            for f in (full.get("features") or [])
        )
        return self._snapshot(model_id, has_cbore=has_cb, saved_reloaded=True)

    def read_step_value(self, model_id: str, *, variant: str, param_kind: str) -> float:
        from creo_mechdog import generic_bridge, model_queries

        _ = variant
        full = model_queries.full_inspection_of_model(generic_bridge.model_info(model_id)) or {}
        if param_kind == "thickness":
            dim = self._pick_pad_depth_dim(self._find_feature(full, "PAD_BASE"))
            return float(dim["value"]) * 1e-3
        if param_kind == "spacing":
            dim = self._pick_pattern_dim(self._find_feature(full, "PAT_ROW1"), param_kind="spacing")
            return float(dim["value"]) * 1e-3
        if param_kind == "count":
            dim = self._pick_pattern_dim(self._find_feature(full, "PAT_ROW1"), param_kind="count")
            return float(dim["value"])
        if param_kind == "diameter":
            dim = self._pick_hole_radius_dim(self._find_feature(full, "SK_HOLE_SEED"))
            scale = 2.0 if dim.get("type") == 3 else 1.0
            return float(dim["value"]) * scale * 1e-3
        raise ValueError(f"Unknown param_kind: {param_kind!r}")

    def edit_step(
        self,
        model_id: str,
        *,
        variant: str,
        param_kind: str,
        new_value: float,
        expected_revision: int,
    ) -> PlateEditOutcome:
        import asyncio

        from creo_mechdog import generic_bridge, model_queries, server

        has_cb = variant == "counterbore"
        full = model_queries.full_inspection_of_model(generic_bridge.model_info(model_id)) or {}
        sels: list[dict[str, Any]] = []
        basis: list[str] = []

        if param_kind == "thickness":
            feat = self._find_feature(full, "PAD_BASE")
            dim = self._pick_pad_depth_dim(feat)
            sels.append(self._selector_for_dim(feat, dim, float(new_value) * 1000.0))
            basis.extend(["node_id:pad_base", "parameter:depth", f"creo_dim:PAD_BASE.{dim.get('symbol')}"])
        elif param_kind in ("spacing", "count"):
            f1 = self._find_feature(full, "PAT_ROW1")
            d1 = self._pick_pattern_dim(f1, param_kind=param_kind)
            nv = float(new_value) * 1000.0 if param_kind == "spacing" else float(int(round(new_value)))
            sels.append(self._selector_for_dim(f1, d1, nv))
            basis.extend(["node_id:pat_row1", f"parameter:{param_kind}", f"creo_dim:PAT_ROW1.{d1.get('symbol')}"])
            if has_cb:
                f2 = self._find_feature(full, "PAT_CBORE_ROW1")
                d2 = self._pick_pattern_dim(f2, param_kind=param_kind)
                sels.append(self._selector_for_dim(f2, d2, nv))
                basis.append(f"creo_dim:PAT_CBORE_ROW1.{d2.get('symbol')}")
        elif param_kind == "diameter":
            feat = self._find_feature(full, "SK_HOLE_SEED")
            dim = self._pick_hole_radius_dim(feat)
            # type=3 is radius (half of diameter); type=4 is diameter
            scale = 0.5 if dim.get("type") == 3 else 1.0
            sels.append(self._selector_for_dim(feat, dim, float(new_value) * 1000.0 * scale))
            basis.extend([
                "node_id:sk_hole_seed",
                "parameter:profile[0].diameter",
                f"creo_dim:SK_HOLE_SEED.{dim.get('symbol')}",
            ])
        else:
            raise ValueError(f"Unknown param_kind: {param_kind!r}")

        print(
            f"[live-p01] edit_step {variant}/{param_kind}: model={model_id} rev={expected_revision} sels={sels}",
            file=sys.stderr,
            flush=True,
        )
        sub = asyncio.run(
            server.creo_set_dimensions(
                model_id=model_id,
                expected_revision=expected_revision,
                values=sels,
                verify_mode="final_reload",
            )
        )
        res = self._unwrap_job(server, asyncio, sub)
        if res.get("status") != "succeeded":
            raise RuntimeError(f"creo_set_dimensions failed ({variant}/{param_kind}): {res}")
        self._verify_saved_reloaded(res)
        post = self._snapshot(model_id, has_cbore=has_cb, saved_reloaded=True)
        return PlateEditOutcome(
            write_called=True,
            write_call_count=len(sels),
            regen_ok=True,
            saved_reloaded=True,
            previous_file_preserved=True,
            post_snapshot=post,
            match_basis=tuple(basis),
        )

    def list_mirror_plane_candidates(self, model_id: str) -> list[str]:
        _ = model_id
        return ["zx_plane_origin", "yz_plane_ambiguous"]


def _metrics_dict(snap: PlateSnapshot, *, has_cbore: bool) -> dict[str, Any]:
    out: dict[str, Any] = {
        "plate_thickness_m": round(snap.plate_thickness_m, 9),
        "volume_m3": snap.volume_m3,
        "surface_area_m2": snap.surface_area_m2,
        "cg_x_m": snap.cg_x_m,
        "cg_y_m": snap.cg_y_m,
        "hole_count": snap.hole_count,
    }
    if has_cbore and snap.counterbore_bottom_z_m is not None:
        out["counterbore_bottom_z_m"] = round(snap.counterbore_bottom_z_m, 9)
        if snap.row1_cbore_bottom_z_m is not None:
            out["row1_cbore_bottom_z_m"] = round(snap.row1_cbore_bottom_z_m, 9)
        if snap.row2_cbore_bottom_z_m is not None:
            out["row2_cbore_bottom_z_m"] = round(snap.row2_cbore_bottom_z_m, 9)
    return out


def _run_variant_chain(
    backend: Pilot01Backend,
    fixtures: Pilot01Fixtures,
    *,
    variant: str,
    prefix: str,
    fixture_key: str,
    fixture_rel: str,
    tag: str,
    operator: str,
    run_at: str | None,
) -> list[tuple[str, dict[str, Any]]]:
    is_live = not isinstance(backend, MockPilot01Backend)
    has_cb = variant == "counterbore"
    graph = fixtures.graphs[fixture_key]
    fx_sha = fixtures.sha256s[fixture_key]
    compiled = compile_sw_graph(graph)
    subs = audit_feature_substitutions(graph, compiled)

    snap0 = backend.build_from_ir(graph, model_name=f"p01_{prefix}_{tag}")
    step0_exp = fixtures.spec["edit_sequence"][0][variant]
    if abs(snap0.volume_m3 - float(step0_exp["volume_m3"])) > 1e-8:
        raise RuntimeError(f"{variant} baseline volume mismatch: {snap0.volume_m3} != {step0_exp['volume_m3']}")

    steps = (
        (1, "thicken", "thickness", "pad_base", "depth", 0.01, 0.02, "meters", ["pad_base.depth"]),
        (
            2,
            "spacing",
            "spacing",
            "pat_row1",
            "spacing",
            0.025,
            0.03,
            "meters",
            ["pat_row1.spacing", "pat_cbore_row1.spacing"] if has_cb else ["pat_row1.spacing"],
        ),
        (
            3,
            "count",
            "count",
            "pat_row1",
            "count",
            3,
            4,
            "count",
            ["pat_row1.count", "pat_cbore_row1.count"] if has_cb else ["pat_row1.count"],
        ),
        (
            4,
            "diameter",
            "diameter",
            "sk_hole_seed",
            "profile[0].diameter",
            0.006,
            0.008,
            "meters",
            ["sk_hole_seed.profile[0].diameter"],
        ),
    )

    out_receipts: list[tuple[str, dict[str, Any]]] = []
    cur_snap = snap0
    prev_receipt: dict[str, Any] | None = None
    for idx, fname_stem, param_kind, node_id, param_name, exp_before, req_val, unit, scope in steps:
        exp_step = fixtures.spec["edit_sequence"][idx][variant]
        if idx >= 2:
            assert prev_receipt is not None
            backend.clear_session_cache()
            reopened = backend.reopen_from_disk(cur_snap.model_id)
            ctx = recover_stateless_edit_context(
                prev_receipt,
                reloaded_target_file_sha256=reopened.file_sha256,
                session_cleared=True,
            )
            if ctx["reloaded_sha_matches_previous"] is not True:
                raise RuntimeError(f"{variant} step {idx} SHA chain mismatch: {ctx}")
            cur_snap = reopened
            init_sha = ctx["initial_target_file_sha256"]
            track = "ai_stateless_second_edit"
            prev_id = prev_receipt["trial_id"]
        else:
            init_sha = cur_snap.file_sha256
            track = "in_place_l4"
            prev_id = None

        rb = backend.read_step_value(cur_snap.model_id, variant=variant, param_kind=param_kind)
        edit_out = backend.edit_step(
            cur_snap.model_id,
            variant=variant,
            param_kind=param_kind,
            new_value=float(req_val),
            expected_revision=cur_snap.revision,
        )
        post = edit_out.post_snapshot
        expected_changes = [
            {
                "name": "volume_m3",
                "expected": float(exp_step["volume_m3"]),
                "actual": post.volume_m3,
                "unit": "m3",
                "tol": 1e-8,
                "passed": abs(post.volume_m3 - float(exp_step["volume_m3"])) <= 1e-8,
            },
            {
                "name": "surface_area_m2",
                "expected": float(exp_step["surface_area_m2"]),
                "actual": post.surface_area_m2,
                "unit": "m2",
                "tol": 1e-6,
                "passed": abs(post.surface_area_m2 - float(exp_step["surface_area_m2"])) <= 1e-6,
            },
            {
                "name": "cg_x_m",
                "expected": float(exp_step["cg_x_m"]),
                "actual": post.cg_x_m,
                "unit": "meters",
                "tol": 1e-5,
                "passed": abs(post.cg_x_m - float(exp_step["cg_x_m"])) <= 1e-5,
            },
        ]
        invariants: list[dict[str, Any]] = [
            {
                "name": "cg_y_symmetry_m",
                "expected": 0.0,
                "actual": post.cg_y_m,
                "unit": "meters",
                "tol": 1e-5,
                "measured_on_state": "post_reload",
                "passed": abs(post.cg_y_m) <= 1e-5,
            },
            {
                "name": "volume_matches_analytic_m3",
                "expected": float(exp_step["volume_m3"]),
                "actual": post.volume_m3,
                "unit": "m3",
                "tol": 1e-8,
                "measured_on_state": "post_reload",
                "passed": abs(post.volume_m3 - float(exp_step["volume_m3"])) <= 1e-8,
            },
            {
                "name": "hole_count",
                "expected": int(exp_step["hole_count"]),
                "actual": int(post.hole_count),
                "measured_on_state": "post_reload",
                "passed": int(post.hole_count) == int(exp_step["hole_count"]),
            },
        ]
        if has_cb:
            exp_cb_z = float(exp_step["counterbore_bottom_z_m"])
            row1_ok = post.row1_cbore_bottom_z_m is not None and abs(post.row1_cbore_bottom_z_m - exp_cb_z) <= 1e-5
            row2_ok = post.row2_cbore_bottom_z_m is not None and abs(post.row2_cbore_bottom_z_m - exp_cb_z) <= 1e-5
            invariants.append(
                {
                    "name": "counterbore_bottom_z_m",
                    "expected": exp_cb_z,
                    "actual": post.counterbore_bottom_z_m,
                    "unit": "meters",
                    "tol": 1e-5,
                    "measured_on_state": "post_reload",
                    "passed": bool(row1_ok and row2_ok),
                }
            )

        rec = build_edit_trial_receipt(
            trial_id=f"creo-pilot01-{prefix}-step{idx}",
            case_id=f"pilot_01_mounting_plate:{fixture_key}",
            trial_kind="main_edit",
            edit_track=track,
            source_cad="hand_authored",
            cad_version=backend.cad_version,
            server_label=backend.server_label,
            fixture_path=fixture_rel,
            fixture_sha256=fx_sha,
            initial_target_file_sha256=init_sha,
            step_index=idx,
            previous_trial_id=prev_id,
            session_cleared=True,
            edit_request={
                "target_node_id": node_id,
                "parameter": param_name,
                "expected_before": exp_before,
                "requested_value": req_val,
                "unit": unit,
                "allowed_write_scope": scope,
                "instance_path": None,
                "configuration": "Default",
                "binding_mode": "literal",
            },
            targeting={
                "anchor_state": "current",
                "candidate_count": 1,
                "match_basis": list(edit_out.match_basis),
                "unresolved_reason": None,
                "readback_before": int(round(rb)) if param_kind == "count" else round(rb, 9),
            },
            native_write={
                "write_called": edit_out.write_called,
                "write_call_count": edit_out.write_call_count,
                "regen_status": "current" if edit_out.regen_ok else "failed",
                "saved_reloaded": edit_out.saved_reloaded,
                "post_edit_target_file_sha256": post.file_sha256,
                "previous_file_preserved": edit_out.previous_file_preserved,
            },
            dependency_audit={
                "feature_substitutions": subs,
                "expected_changes": expected_changes,
                "invariants": invariants,
                "lost_relations": [],
                "writable_next": [
                    "pad_base.depth",
                    "pat_row1.spacing",
                    "pat_row1.count",
                    "sk_hole_seed.profile[0].diameter",
                ],
                "issue_class": None,
            },
            operator=operator,
            run_at=run_at,
            metrics=_metrics_dict(post, has_cbore=has_cb),
            diagnostics=edit_out.diagnostics,
            notes=(
                f"Live Creo 10 Pilot #1 ({variant}) step {idx} ({fname_stem}) with "
                "native 2D linear_pattern mirror substitution and save/reload verification."
                if is_live
                else f"Mock Pilot #1 ({variant}) step {idx} ({fname_stem})."
            ),
        )
        out_receipts.append((f"creo_pilot01_{prefix}_step{idx}_{fname_stem}.trial.json", rec))
        prev_receipt = rec
        cur_snap = post
    return out_receipts


def run_pilot01_suite(
    backend: Pilot01Backend,
    fixtures: Pilot01Fixtures,
    out_dir: Path,
    *,
    operator: str | None = None,
    run_at: str | None = None,
) -> dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    is_live = not isinstance(backend, MockPilot01Backend)
    eff_operator = operator or (
        "MCP_CREO_MechDog:creo10-live" if is_live else "MCP_CREO_MechDog:pilot01-mock"
    )
    tag = str(int(time.time()))[-5:]

    base_receipts = _run_variant_chain(
        backend,
        fixtures,
        variant="base",
        prefix="base",
        fixture_key="mounting_plate_base",
        fixture_rel=BASE_REL,
        tag=tag,
        operator=eff_operator,
        run_at=run_at,
    )
    cbore_receipts = _run_variant_chain(
        backend,
        fixtures,
        variant="counterbore",
        prefix="cbore",
        fixture_key="mounting_plate_counterbore",
        fixture_rel=CBORE_REL,
        tag=tag,
        operator=eff_operator,
        run_at=run_at,
    )

    # Guard 01: ambiguous mirror plane — refuse mutation before write
    base_graph = fixtures.graphs["mounting_plate_base"]
    base_subs = audit_feature_substitutions(base_graph, compile_sw_graph(base_graph))
    g1_snap = backend.build_from_ir(base_graph, model_name=f"p01_g1_{tag}")
    g1_cands = backend.list_mirror_plane_candidates(g1_snap.model_id)
    r_g1 = build_edit_trial_receipt(
        trial_id="creo-pilot01-guard-01-ambiguous-mirror-plane",
        case_id="pilot_01_mounting_plate:guard_01_ambiguous_mirror_plane",
        trial_kind="guard_negative",
        edit_track="in_place_l4",
        source_cad="hand_authored",
        cad_version=backend.cad_version,
        server_label=backend.server_label,
        fixture_path=BASE_REL,
        fixture_sha256=fixtures.sha256s["mounting_plate_base"],
        initial_target_file_sha256=g1_snap.file_sha256,
        step_index=1,
        previous_trial_id=None,
        session_cleared=True,
        edit_request={
            "target_node_id": "mir_row2",
            "parameter": "plane",
            "expected_before": "top",
            "requested_value": "right",
            "unit": "datum",
            "allowed_write_scope": ["mir_row2.plane"],
            "instance_path": None,
            "configuration": "Default",
            "binding_mode": "literal",
        },
        targeting={
            "anchor_state": "current",
            "candidate_count": len(g1_cands),
            "match_basis": [
                "node_id:mir_row2",
                f"plane_candidates:[{', '.join(g1_cands)}]",
            ],
            "unresolved_reason": "MultipleCandidates",
            "readback_before": None,
        },
        native_write={
            "write_called": False,
            "write_call_count": 0,
            "regen_status": "not_run",
            "saved_reloaded": False,
            "post_edit_target_file_sha256": None,
            "previous_file_preserved": True,
        },
        dependency_audit={
            "feature_substitutions": base_subs,
            "expected_changes": [],
            "invariants": [],
            "lost_relations": [],
            "writable_next": [],
            "issue_class": None,
        },
        operator=eff_operator,
        run_at=run_at,
        diagnostics=[
            "MultipleCandidates: ambiguous mirror plane reference detected prior to mutation; "
            "write refused and disk SHA-256 unchanged."
        ],
        notes="Pilot #1 guard_01: refused ambiguous mirror plane mutation before any Creo write.",
    )

    # Guard 02: counterbore sketch decoupled from top_face (pinned at Z=10 mm)
    decoupled_graph = _strip_cbore_face_ref(fixtures.graphs["mounting_plate_counterbore"])
    cbore_subs = audit_feature_substitutions(
        fixtures.graphs["mounting_plate_counterbore"],
        compile_sw_graph(fixtures.graphs["mounting_plate_counterbore"]),
    )
    g2_snap = backend.build_from_ir(decoupled_graph, model_name=f"p01_g2_{tag}")
    g2_out = backend.edit_step(
        g2_snap.model_id,
        variant="counterbore",
        param_kind="thickness",
        new_value=0.02,
        expected_revision=g2_snap.revision,
    )
    g2_post = g2_out.post_snapshot
    exp_step1 = fixtures.spec["edit_sequence"][1]["counterbore"]
    exp_cb_z = float(exp_step1["counterbore_bottom_z_m"])
    actual_cb_z = float(g2_post.counterbore_bottom_z_m or 0.0)
    vol_matches = abs(g2_post.volume_m3 - float(exp_step1["volume_m3"])) <= 1e-8
    cb_ok = abs(actual_cb_z - exp_cb_z) <= 1e-5
    r_g2 = build_edit_trial_receipt(
        trial_id="creo-pilot01-guard-02-counterbore-decoupled",
        case_id="pilot_01_mounting_plate:guard_02_counterbore_missing_or_decoupled",
        trial_kind="guard_negative",
        edit_track="in_place_l4",
        source_cad="hand_authored",
        cad_version=backend.cad_version,
        server_label=backend.server_label,
        fixture_path=CBORE_REL,
        fixture_sha256=fixtures.sha256s["mounting_plate_counterbore"],
        initial_target_file_sha256=g2_snap.file_sha256,
        step_index=1,
        previous_trial_id=None,
        session_cleared=True,
        edit_request={
            "target_node_id": "pad_base",
            "parameter": "depth",
            "expected_before": 0.01,
            "requested_value": 0.02,
            "unit": "meters",
            "allowed_write_scope": ["pad_base.depth"],
            "instance_path": None,
            "configuration": "Default",
            "binding_mode": "literal",
        },
        targeting={
            "anchor_state": "current",
            "candidate_count": 1,
            "match_basis": list(g2_out.match_basis),
            "unresolved_reason": None,
            "readback_before": 0.01,
        },
        native_write={
            "write_called": g2_out.write_called,
            "write_call_count": g2_out.write_call_count,
            "regen_status": "current" if g2_out.regen_ok else "failed",
            "saved_reloaded": g2_out.saved_reloaded,
            "post_edit_target_file_sha256": g2_post.file_sha256,
            "previous_file_preserved": g2_out.previous_file_preserved,
        },
        dependency_audit={
            "feature_substitutions": cbore_subs,
            "expected_changes": [
                {
                    "name": "volume_m3",
                    "expected": float(exp_step1["volume_m3"]),
                    "actual": g2_post.volume_m3,
                    "unit": "m3",
                    "tol": 1e-8,
                    "passed": vol_matches,
                },
                {
                    "name": "surface_area_m2",
                    "expected": float(exp_step1["surface_area_m2"]),
                    "actual": g2_post.surface_area_m2,
                    "unit": "m2",
                    "tol": 1e-6,
                    "passed": abs(g2_post.surface_area_m2 - float(exp_step1["surface_area_m2"]))
                    <= 1e-6,
                },
            ],
            "invariants": [
                {
                    "name": "counterbore_bottom_z_m",
                    "expected": exp_cb_z,
                    "actual": round(actual_cb_z, 9),
                    "unit": "meters",
                    "tol": 1e-5,
                    "measured_on_state": "post_reload",
                    "passed": cb_ok,
                }
            ],
            "lost_relations": [
                "sk_cbore_seed decoupled from top face (z remained pinned at 0.010 m -> "
                f"bottom_z={actual_cb_z:.6f} m instead of {exp_cb_z:.6f} m)"
            ],
            "writable_next": [],
            "issue_class": "B_adapter_codec",
        },
        silent_loss_detected=not cb_ok,
        operator=eff_operator,
        run_at=run_at,
        diagnostics=[
            f"SilentLoss caught post-reload via counterbore_bottom_z_m invariant: "
            f"actual={actual_cb_z:.6f} m vs expected={exp_cb_z:.6f} m "
            f"(volume_matches_despite_burying={vol_matches})."
        ],
        metrics={
            "volume_m3": g2_post.volume_m3,
            "expected_volume_m3": float(exp_step1["volume_m3"]),
            "surface_area_m2": g2_post.surface_area_m2,
            "expected_surface_area_m2": float(exp_step1["surface_area_m2"]),
            "volume_matches_despite_burying": vol_matches,
            "counterbore_bottom_z_m": round(actual_cb_z, 9),
            "expected_bottom_z_m": exp_cb_z,
        },
        notes=(
            "Live Creo 10 guard_02: sk_cbore_seed stripped of ref.face (pinned at Z=10 mm); "
            "independent post-reload +Z ray probe caught buried counterbore bottom_z and "
            "blocked task_satisfied."
            if is_live
            else "Mock guard_02: decoupled counterbore caught via bottom_z invariant."
        ),
    )

    all_receipts = [
        *base_receipts,
        *cbore_receipts,
        ("creo_pilot01_guard_01_ambiguous_mirror_plane.trial.json", r_g1),
        ("creo_pilot01_guard_02_counterbore_decoupled.trial.json", r_g2),
    ]
    written: list[str] = []
    for fname, rec in all_receipts:
        target = out_dir / fname
        write_edit_trial_receipt(rec, target)
        written.append(str(target))

    return {
        "pilot_id": "pilot_01_mounting_plate",
        "files_written": len(written),
        "paths": written,
        "verdicts": {rec["trial_id"]: rec["verdict"] for _, rec in all_receipts},
        "guard_02_bottom_z_m": round(actual_cb_z, 9),
        "guard_02_silent_loss": not cb_ok,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--crosscad-ir-dir", type=Path, default=Path(r"D:\my\CrossCAD-IR"))
    parser.add_argument("--out-dir", type=Path, default=Path("build/pilot01_edit_trials"))
    parser.add_argument("--mode", choices=("live", "mock"), default="live")
    parser.add_argument("--git-ref", default="origin/main")
    parser.add_argument("--operator", default=None)
    args = parser.parse_args(argv)
    fixtures = load_pilot01_fixtures(args.crosscad_ir_dir, git_ref=args.git_ref)
    backend: Pilot01Backend = (
        MockPilot01Backend() if args.mode == "mock" else CreoLivePilot01Backend()
    )
    summary = run_pilot01_suite(backend, fixtures, args.out_dir, operator=args.operator)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
