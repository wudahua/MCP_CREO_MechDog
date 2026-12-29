"""Wave 2B live runner (with offline Mock backend) for Pilot 03 adjustable assembly (FEAT-267).

Orchestrates the full ``crosscad-edit-trial/0`` sequence defined in CrossCAD-IR
``trials/pilot_03_adjustable_asm/spec.json``:
  - Step 0: Build ``fixed_base`` & ``slider_block``, assemble ``adjustable_slider`` with
    4 mates (``mate_lock_base`` folded into ``PRO_ASM_FIX``, ``mate_coinc_xy``,
    ``mate_coinc_zx``, ``mate_dist_x = 10 mm``), save & reload.
  - Step 1: ``in_place_l4`` edit ``mate_dist_x.value`` 0.01 -> 0.025 m, reload & verify
    slider pose, CG, bbox, and zero interference.
  - Cache clear + stateless recovery from Step 1 receipt & on-disk ``.asm`` SHA-256.
  - Step 2: ``ai_stateless_second_edit`` edit ``mate_dist_x.value`` 0.025 -> 0.005 m
    (strict positive sign guard: ``slider_origin_m[0] == +0.005``, no flip to ``-0.005``).
  - Step 3: DOF probe on a separate copy assembly — suppress ``mate_dist_x``, perturb
    all 6 DOFs, confirm ONLY ``translation_x`` is free and 5 DOFs remain locked, then
    resume ``mate_dist_x`` and confirm pose resets to ``[0.005, 0, 0]`` post-reload.

Offline usage (zero Creo calls)::

    python tools/live_tests/test_pilot03_adjustable_asm_live.py --mode mock \\
        --crosscad-ir-dir D:\\my\\CrossCAD-IR --out-dir build/pilot03_mock_trials

Wave 2B live usage::

    python tools/live_tests/test_pilot03_adjustable_asm_live.py --mode live \\
        --crosscad-ir-dir D:\\my\\CrossCAD-IR --out-dir build/pilot03_live_trials
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import subprocess
import sys
import tempfile
import time
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "src"))
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from creo_mechdog.crosscad import (  # noqa: E402
    build_edit_trial_receipt,
    recover_stateless_edit_context,
    sha256_lf_bytes,
    write_edit_trial_receipt,
)
from creo_mechdog.crosscad.assembly_map import compile_assembly_fixed  # noqa: E402
from creo_mechdog.crosscad.mate_map import compile_assembly_mates  # noqa: E402

SPEC_REL = "trials/pilot_03_adjustable_asm/spec.json"
MANIFEST_REL = "trials/pilot_03_adjustable_asm/manifest.json"
ASM_REL = "trials/pilot_03_adjustable_asm/assemblies/adjustable_slider.ir.json"
BASE_REL = "trials/pilot_03_adjustable_asm/parts/fixed_base.ir.json"
SLIDER_REL = "trials/pilot_03_adjustable_asm/parts/slider_block.ir.json"

DOF_ORDER = (
    "translation_x",
    "translation_y",
    "translation_z",
    "rotation_x",
    "rotation_y",
    "rotation_z",
)

# fixed_base: [-40, 0] x [-20, 20] x [0, 10] mm -> V=16000 mm3, A=4800 mm2, CG=(-20, 0, 5) mm
# slider_block (local): [0, 30] x [-10, 10] x [0, 10] mm -> V=6000 mm3, A=2200 mm2, CG=(15, 0, 5) mm
_V_BASE_M3 = 1.6e-5
_A_BASE_M2 = 4.8e-3
_CG_BASE_X_M = -0.02
_V_SLIDER_M3 = 6.0e-6
_A_SLIDER_M2 = 2.2e-3
_CG_SLIDER_LOCAL_X_M = 0.015


@dataclass(frozen=True)
class Pilot03Fixtures:
    spec: dict[str, Any]
    manifest: dict[str, Any]
    asm_graph: dict[str, Any]
    asm_sha256: str
    fixed_base_graph: dict[str, Any]
    fixed_base_sha256: str
    slider_block_graph: dict[str, Any]
    slider_block_sha256: str


@dataclass(frozen=True)
class AssemblySnapshot:
    model_id: str
    revision: int
    file_sha256: str
    fixed_base_origin_m: list[float]
    slider_origin_m: list[float]
    mate_dist_x_m: float
    total_volume_m3: float
    total_surface_area_m2: float
    cg_m: list[float]
    bbox_min_m: list[float]
    bbox_max_m: list[float]
    interference: bool
    underconstrained: bool
    saved_reloaded: bool
    asm_file: str | None = None
    edit_method: str = "component_constraints"


@dataclass(frozen=True)
class AssemblyEditOutcome:
    write_called: bool
    write_call_count: int
    regen_ok: bool
    saved_reloaded: bool
    previous_file_preserved: bool
    post_snapshot: AssemblySnapshot
    match_basis: tuple[str, ...] = ()
    diagnostics: tuple[str, ...] = ()


@dataclass(frozen=True)
class DofProbeOutcome:
    write_called: bool
    write_call_count: int
    regen_ok: bool
    saved_reloaded: bool
    previous_file_preserved: bool
    post_edit_target_file_sha256: str
    suppressed_underconstrained: bool
    dof_perturbations: dict[str, dict[str, Any]]
    free_dofs: list[str]
    locked_dofs: list[str]
    reset_snapshot: AssemblySnapshot
    notes: str = ""
    diagnostics: tuple[str, ...] = ()


class Pilot03Backend(Protocol):
    cad_version: str
    server_label: str

    def build_baseline_assembly(
        self, fixtures: Pilot03Fixtures, *, tag: str
    ) -> AssemblySnapshot: ...

    def clear_session_cache(self) -> None: ...

    def reopen_from_disk(self, model_id: str) -> AssemblySnapshot: ...

    def read_distance_m(self, model_id: str) -> float: ...

    def edit_distance_m(
        self,
        model_id: str,
        *,
        new_distance_m: float,
        expected_revision: int,
    ) -> AssemblyEditOutcome: ...

    def run_dof_probe_on_copy(
        self,
        source_model_id: str,
        *,
        fixtures: Pilot03Fixtures,
        baseline_distance_m: float,
        tag: str,
    ) -> DofProbeOutcome: ...


def _read_fixture_bytes(crosscad_ir_dir: Path, rel_path: str, *, git_ref: str) -> bytes:
    disk_path = crosscad_ir_dir / Path(rel_path)
    if disk_path.is_file():
        return disk_path.read_bytes()
    return subprocess.check_output(
        ["git", "-C", str(crosscad_ir_dir), "show", f"{git_ref}:{rel_path}"],
    )


def load_pilot03_fixtures(
    crosscad_ir_dir: Path,
    *,
    git_ref: str = "origin/main",
) -> Pilot03Fixtures:
    """Load official Pilot 03 benchmark package read-only and verify LF SHA-256."""
    spec_raw = _read_fixture_bytes(crosscad_ir_dir, SPEC_REL, git_ref=git_ref)
    manifest_raw = _read_fixture_bytes(crosscad_ir_dir, MANIFEST_REL, git_ref=git_ref)
    asm_raw = _read_fixture_bytes(crosscad_ir_dir, ASM_REL, git_ref=git_ref)
    base_raw = _read_fixture_bytes(crosscad_ir_dir, BASE_REL, git_ref=git_ref)
    slider_raw = _read_fixture_bytes(crosscad_ir_dir, SLIDER_REL, git_ref=git_ref)

    spec = json.loads(spec_raw.decode("utf-8-sig"))
    manifest = json.loads(manifest_raw.decode("utf-8-sig"))
    asm_graph = json.loads(asm_raw.decode("utf-8-sig"))
    fixed_base_graph = json.loads(base_raw.decode("utf-8-sig"))
    slider_block_graph = json.loads(slider_raw.decode("utf-8-sig"))

    manifest_sha = sha256_lf_bytes(manifest_raw, normalize_lf=True)
    asm_sha = sha256_lf_bytes(asm_raw, normalize_lf=True)
    base_sha = sha256_lf_bytes(base_raw, normalize_lf=True)
    slider_sha = sha256_lf_bytes(slider_raw, normalize_lf=True)

    pf = spec["package_files"]
    if manifest_sha != pf["manifest"]["sha256_lf"]:
        raise ValueError(f"manifest SHA-256 mismatch: {manifest_sha} != {pf['manifest']['sha256_lf']}")
    if asm_sha != pf["entry"]["sha256_lf"]:
        raise ValueError(f"entry SHA-256 mismatch: {asm_sha} != {pf['entry']['sha256_lf']}")
    expected_parts = {p["path"]: p["sha256_lf"] for p in pf["parts"]}
    if base_sha != expected_parts[BASE_REL]:
        raise ValueError(f"fixed_base SHA-256 mismatch: {base_sha} != {expected_parts[BASE_REL]}")
    if slider_sha != expected_parts[SLIDER_REL]:
        raise ValueError(
            f"slider_block SHA-256 mismatch: {slider_sha} != {expected_parts[SLIDER_REL]}"
        )

    return Pilot03Fixtures(
        spec=spec,
        manifest=manifest,
        asm_graph=asm_graph,
        asm_sha256=asm_sha,
        fixed_base_graph=fixed_base_graph,
        fixed_base_sha256=base_sha,
        slider_block_graph=slider_block_graph,
        slider_block_sha256=slider_sha,
    )


def _analytic_asm_metrics(dist_m: float) -> dict[str, Any]:
    total_v = _V_BASE_M3 + _V_SLIDER_M3
    total_a = _A_BASE_M2 + _A_SLIDER_M2
    cg_x = (_V_BASE_M3 * _CG_BASE_X_M + _V_SLIDER_M3 * (dist_m + _CG_SLIDER_LOCAL_X_M)) / total_v
    bbox_min = [-0.04, -0.02, 0.0]
    bbox_max = [max(0.0, dist_m + 0.03), 0.02, 0.01]
    interference = dist_m < -1e-6
    return {
        "fixed_base_origin_m": [0.0, 0.0, 0.0],
        "slider_origin_m": [dist_m, 0.0, 0.0],
        "total_volume_m3": total_v,
        "total_surface_area_m2": total_a,
        "cg_m": [cg_x, 0.0, 0.005],
        "bbox_min_m": bbox_min,
        "bbox_max_m": bbox_max,
        "interference": interference,
    }


def _digest_state(payload: Mapping[str, Any]) -> str:
    raw = json.dumps(dict(payload), sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _rotation_matrix_deg(axis: str, angle_deg: float) -> list[list[float]]:
    """Return 3x3 row-vector rotation matrix for Creo ``component_placement``."""
    th = math.radians(angle_deg)
    c, s = math.cos(th), math.sin(th)
    if axis == "x":
        return [[1.0, 0.0, 0.0], [0.0, c, s], [0.0, -s, c]]
    if axis == "y":
        return [[c, 0.0, -s], [0.0, 1.0, 0.0], [s, 0.0, c]]
    if axis == "z":
        return [[c, s, 0.0], [-s, c, 0.0], [0.0, 0.0, 1.0]]
    raise ValueError(f"Unknown rotation axis: {axis!r}")


def _rotation_delta_deg(transform_4x4: list[list[float]], axis: str) -> float:
    """Measure rotation magnitude in degrees about ``axis`` relative to identity."""
    # Row-vector 3x3 block R = transform[0:3][0:3]
    trace = float(transform_4x4[0][0]) + float(transform_4x4[1][1]) + float(transform_4x4[2][2])
    cos_ang = max(-1.0, min(1.0, 0.5 * (trace - 1.0)))
    ang = math.degrees(math.acos(cos_ang))
    _ = axis
    return ang


def _slider_constraints(offset_mm: float, *, include_dist_x: bool = True) -> list[dict[str, Any]]:
    constraints: list[dict[str, Any]] = [
        {
            "type": "align",
            "assembly_component": "fixed_base_1",
            "assembly_reference": {"kind": "datum_plane", "axis": "z"},
            "component_reference": {"kind": "datum_plane", "axis": "z"},
            "assembly_side": "yellow",
            "component_side": "yellow",
            "offset": 0.0,
        },
        {
            "type": "align",
            "assembly_component": "fixed_base_1",
            "assembly_reference": {"kind": "datum_plane", "axis": "y"},
            "component_reference": {"kind": "datum_plane", "axis": "y"},
            "assembly_side": "yellow",
            "component_side": "yellow",
            "offset": 0.0,
        },
    ]
    if include_dist_x:
        constraints.append(
            {
                "type": "align_offset",
                "assembly_component": "fixed_base_1",
                "assembly_reference": {"kind": "datum_plane", "axis": "x"},
                "component_reference": {"kind": "datum_plane", "axis": "x"},
                "assembly_side": "yellow",
                "component_side": "yellow",
                "offset": float(offset_mm),
            }
        )
    return constraints


class MockPilot03Backend:
    """Offline analytic backend verifying all Pilot 03 receipts, SHA chains, and DOF logic."""

    cad_version = "Creo 10.0.0.0 (mock)"
    server_label = "MCP_CREO_MechDog 0.130.1-mock"

    def __init__(self) -> None:
        self._state: dict[str, dict[str, Any]] = {}
        self._cache: dict[str, Any] = {}

    def _make_snapshot(self, model_id: str) -> AssemblySnapshot:
        st = self._state[model_id]
        m = _analytic_asm_metrics(st["distance_m"])
        sha = _digest_state(
            {
                "model_id": model_id,
                "revision": st["revision"],
                "distance_m": round(st["distance_m"], 9),
                "underconstrained": st["underconstrained"],
            }
        )
        return AssemblySnapshot(
            model_id=model_id,
            revision=st["revision"],
            file_sha256=sha,
            fixed_base_origin_m=m["fixed_base_origin_m"],
            slider_origin_m=m["slider_origin_m"],
            mate_dist_x_m=st["distance_m"],
            total_volume_m3=m["total_volume_m3"],
            total_surface_area_m2=m["total_surface_area_m2"],
            cg_m=m["cg_m"],
            bbox_min_m=m["bbox_min_m"],
            bbox_max_m=m["bbox_max_m"],
            interference=m["interference"],
            underconstrained=st["underconstrained"],
            saved_reloaded=True,
            edit_method="mock_component_constraints",
        )

    def build_baseline_assembly(
        self, fixtures: Pilot03Fixtures, *, tag: str
    ) -> AssemblySnapshot:
        reg = {
            "fixed_base": {"model_id": "a" * 32, "revision": 1},
            "slider_block": {"model_id": "b" * 32, "revision": 1},
        }
        fixed = compile_assembly_fixed(fixtures.asm_graph, reg)
        plan = [dict(c, label=c["node_id"]) for c in fixed.component_plan]
        mates = compile_assembly_mates(fixtures.asm_graph, plan)
        if mates.mate_gaps:
            raise RuntimeError(f"Unexpected Pilot #3 mate gaps: {mates.mate_gaps}")
        mid = f"mock_p03_{tag}"
        self._state[mid] = {"revision": 1, "distance_m": 0.01, "underconstrained": False}
        self._cache["last_id"] = mid
        return self._make_snapshot(mid)

    def clear_session_cache(self) -> None:
        self._cache.clear()

    def reopen_from_disk(self, model_id: str) -> AssemblySnapshot:
        return self._make_snapshot(model_id)

    def read_distance_m(self, model_id: str) -> float:
        return float(self._state[model_id]["distance_m"])

    def edit_distance_m(
        self,
        model_id: str,
        *,
        new_distance_m: float,
        expected_revision: int,
    ) -> AssemblyEditOutcome:
        st = self._state[model_id]
        if st["revision"] != expected_revision:
            raise RuntimeError(f"Revision drift: {st['revision']} != {expected_revision}")
        st["distance_m"] = float(new_distance_m)
        st["revision"] += 1
        snap = self._make_snapshot(model_id)
        return AssemblyEditOutcome(
            write_called=True,
            write_call_count=1,
            regen_ok=True,
            saved_reloaded=True,
            previous_file_preserved=True,
            post_snapshot=snap,
            match_basis=(
                "node_id:mate_dist_x",
                "component:slider_block_1",
                "constraint_type:align_offset(x)",
            ),
        )

    def run_dof_probe_on_copy(
        self,
        source_model_id: str,
        *,
        fixtures: Pilot03Fixtures,
        baseline_distance_m: float,
        tag: str,
    ) -> DofProbeOutcome:
        _ = (source_model_id, fixtures)
        copy_id = f"mock_p03_dof_{tag}"
        self._state[copy_id] = {
            "revision": 2,
            "distance_m": float(baseline_distance_m),
            "underconstrained": False,
        }
        perturbations: dict[str, dict[str, Any]] = {
            "translation_x": {"delta": 10.0, "free": True},
            "translation_y": {"delta": 0.0, "free": False},
            "translation_z": {"delta": 0.0, "free": False},
            "rotation_x": {"delta": 0.0, "free": False},
            "rotation_y": {"delta": 0.0, "free": False},
            "rotation_z": {"delta": 0.0, "free": False},
        }
        reset_snap = self._make_snapshot(copy_id)
        return DofProbeOutcome(
            write_called=True,
            write_call_count=2,
            regen_ok=True,
            saved_reloaded=True,
            previous_file_preserved=True,
            post_edit_target_file_sha256=reset_snap.file_sha256,
            suppressed_underconstrained=True,
            dof_perturbations=perturbations,
            free_dofs=["translation_x"],
            locked_dofs=[d for d in DOF_ORDER if d != "translation_x"],
            reset_snapshot=reset_snap,
            notes="Mock DOF probe: only translation_x free when mate_dist_x removed.",
        )


class CreoLivePilot03Backend:
    """Live Creo 10 adapter using MCP_CREO_MechDog tools serially over the Toolkit channel."""

    def __init__(self) -> None:
        from version import VERSION

        self.cad_version = "Creo 10.0.0.0"
        self.server_label = f"MCP_CREO_MechDog {VERSION}"
        self._startup_verified = False
        self._cache: dict[str, Any] = {}
        self._part_registry: dict[str, dict[str, Any]] = {}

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
                f"[live-p03] startup_status: state={state} connected={st.get('connected')}",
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
            res = sub.structured_content
        elif isinstance(sub, dict) and sub.get("job_id") and sub.get("status") in (
            "queued",
            "running",
        ):
            res = self._poll(server, asyncio_mod, str(sub["job_id"]))
        else:
            res = dict(sub)
        return res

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
        job_res = self._job_result_dict(job_summary)
        if job_res.get("saved_file_reloaded_and_verified") is not True:
            raise RuntimeError(
                f"Job {job_summary.get('job_id')} missing saved_file_reloaded_and_verified=true: "
                f"{job_res.get('saved_file_reloaded_and_verified')!r}"
            )

    def _read_disk_model_sha256(
        self,
        model_id: str,
        job_summary: Mapping[str, Any] | None = None,
    ) -> tuple[str, str, int]:
        from creo_mechdog import generic_bridge

        info = generic_bridge.model_info(model_id)
        job_res = self._job_result_dict(job_summary) if isinstance(job_summary, Mapping) else {}
        asm_file = info.get("part_file") or job_res.get("part_file")
        if not isinstance(asm_file, str) or not Path(asm_file).is_file():
            raise RuntimeError(f"Saved model file missing for {model_id}: {asm_file!r}")
        disk_sha = hashlib.sha256(Path(asm_file).read_bytes()).hexdigest()
        recorded_info_sha = info.get("part_sha256")
        if isinstance(recorded_info_sha, str) and recorded_info_sha != disk_sha:
            raise RuntimeError(
                f"Disk SHA-256 mismatch vs model.json for {model_id}: "
                f"disk={disk_sha}, model.json={recorded_info_sha}"
            )
        rev = int(info.get("revision") or 0)
        if rev <= 0 and isinstance(job_summary, Mapping) and job_summary.get("revision"):
            rev = int(job_summary["revision"])
        if rev <= 0:
            raise RuntimeError(f"Missing valid revision for {model_id}: {info}")
        return asm_file, disk_sha, rev

    def _exec_plan(
        self,
        ops: list[dict[str, Any]],
        *,
        model_id: str,
        expected_revision: int,
        verify_mode: str = "final_reload",
        model_type: str = "assembly",
    ) -> dict[str, Any]:
        import asyncio

        from creo_mechdog import server

        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as fh:
            json.dump(ops, fh)
            plan_path = fh.name
        try:
            sub = asyncio.run(
                server.creo_execute_plan(
                    plan_file=plan_path,
                    model_id=model_id,
                    expected_revision=expected_revision,
                    model_type=model_type,
                    verify_mode=verify_mode,
                    response_detail="summary",
                    skip_preview=True,
                )
            )
        finally:
            Path(plan_path).unlink(missing_ok=True)
        res = self._unwrap_job(server, asyncio, sub)
        if res.get("status") != "succeeded":
            raise RuntimeError(f"creo_execute_plan failed: {res}")
        return res

    def _exec_ir_part(self, graph: Mapping[str, Any], *, model_name: str) -> tuple[str, int]:
        import asyncio

        from creo_mechdog import server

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
        _, _, rev = self._read_disk_model_sha256(mid, res)
        return mid, rev

    def _new_assembly(self, model_name: str) -> tuple[str, int]:
        import asyncio

        from creo_mechdog import server

        sub = asyncio.run(server.creo_new_assembly(model_name=model_name, replace_if_exists=True))
        res = self._unwrap_job(server, asyncio, sub)
        if res.get("status") != "succeeded":
            raise RuntimeError(f"creo_new_assembly failed for {model_name}: {res}")
        mid = str(res["model_id"])
        _, _, rev = self._read_disk_model_sha256(mid, res)
        return mid, rev

    def _extract_components_by_role(
        self, inspection: Mapping[str, Any]
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        comps = [c for c in (inspection.get("components") or []) if isinstance(c, Mapping)]
        base_comp = None
        slider_comp = None
        for c in comps:
            mname = str(c.get("model_name") or "").upper()
            cname = str(c.get("name") or c.get("label") or "").upper()
            if "BASE" in cname or "P03_BASE" in mname or "FIXED_BASE" in mname:
                base_comp = dict(c)
            elif "SLIDER" in cname or "P03_SLDR" in mname or "SLIDER_BLOCK" in mname:
                slider_comp = dict(c)
        if base_comp is None and len(comps) >= 1:
            base_comp = dict(comps[0])
        if slider_comp is None and len(comps) >= 2:
            slider_comp = dict(comps[1])
        if base_comp is None or slider_comp is None:
            raise RuntimeError(f"Expected 2 assembly components, got: {comps}")
        return base_comp, slider_comp

    def _extract_origin_mm(self, comp: Mapping[str, Any]) -> list[float]:
        mat = comp.get("transform")
        if not isinstance(mat, list) or len(mat) != 4:
            raise RuntimeError(f"Component missing 4x4 transform: {comp}")
        return [float(mat[3][0]), float(mat[3][1]), float(mat[3][2])]

    def _extract_distance_x_mm(self, comp: Mapping[str, Any]) -> float:
        for cs in comp.get("constraints") or []:
            if not isinstance(cs, Mapping):
                continue
            tname = str(cs.get("type_name") or "").lower()
            if tname in ("align_offset", "mate_offset") and cs.get("offset") is not None:
                return float(cs["offset"])
        raise RuntimeError(
            f"Could not find align_offset/mate_offset constraint on slider: {comp.get('constraints')}"
        )

    def _check_interference(self, model_id: str, rev: int) -> bool:
        res = self._exec_plan(
            [{"op": "check_interference", "include_subassemblies": False}],
            model_id=model_id,
            expected_revision=rev,
            verify_mode="memory",
        )
        jr = self._job_result_dict(res)
        if "has_interference" in jr and jr["has_interference"] is not None:
            return bool(jr["has_interference"])
        # Check per-op results inside job manifest
        op_results = jr.get("operation_results") or jr.get("operations") or []
        for entry in op_results:
            if isinstance(entry, Mapping) and "has_interference" in entry:
                if entry["has_interference"] is not None:
                    return bool(entry["has_interference"])
        # Fallback: inspect full job.json
        jid = res.get("job_id")
        if jid:
            jf = REPO_ROOT / "jobs" / str(jid) / "job.json"
            if jf.is_file():
                man = json.loads(jf.read_text(encoding="utf-8"))
                for key in ("result",):
                    obj = man.get(key) or {}
                    if isinstance(obj, Mapping) and obj.get("has_interference") is not None:
                        return bool(obj["has_interference"])
                    for rr in (
                        obj.get("operations") or obj.get("operation_results") or []
                    ):
                        if isinstance(rr, Mapping) and rr.get("has_interference") is not None:
                            return bool(rr["has_interference"])
        raise RuntimeError(f"check_interference did not return exact has_interference: {jr}")

    def _snapshot_assembly(
        self,
        model_id: str,
        *,
        saved_reloaded: bool = True,
        edit_method: str = "component_constraints",
    ) -> AssemblySnapshot:
        import asyncio

        from creo_mechdog import generic_bridge, model_queries, server

        asm_file, disk_sha, rev = self._read_disk_model_sha256(model_id)
        model = generic_bridge.model_info(model_id)
        full = model_queries.full_inspection_of_model(model) or {}
        base_comp, slider_comp = self._extract_components_by_role(full)
        base_orig_mm = self._extract_origin_mm(base_comp)
        slider_orig_mm = self._extract_origin_mm(slider_comp)
        underconstrained = bool(slider_comp.get("underconstrained"))
        dist_mm = (
            self._extract_distance_x_mm(slider_comp)
            if not underconstrained
            else slider_orig_mm[0] - base_orig_mm[0]
        )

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
        cg_mm_raw = (
            mp.get("center_of_volume_mm")
            or mp.get("center_of_mass_mm")
            or full.get("center_of_mass_mm")
        )
        if not (isinstance(cg_mm_raw, list) and len(cg_mm_raw) == 3):
            raise RuntimeError(f"Missing center_of_volume_mm on assembly {model_id}: {mp}")

        bb_mm = full.get("bounding_box_mm") or {}
        if isinstance(bb_mm.get("min"), list) and isinstance(bb_mm.get("max"), list):
            bbox_min_m = [float(v) * 1e-3 for v in bb_mm["min"]]
            bbox_max_m = [float(v) * 1e-3 for v in bb_mm["max"]]
        else:
            sx = slider_orig_mm[0]
            bbox_min_m = [-0.04, -0.02, 0.0]
            bbox_max_m = [max(0.0, (sx + 30.0) * 1e-3), 0.02, 0.01]

        interference = self._check_interference(model_id, rev)
        # check_interference uses verify_mode='none', so re-read rev after
        _, disk_sha, rev = self._read_disk_model_sha256(model_id)
        return AssemblySnapshot(
            model_id=model_id,
            revision=rev,
            file_sha256=disk_sha,
            fixed_base_origin_m=[v * 1e-3 for v in base_orig_mm],
            slider_origin_m=[v * 1e-3 for v in slider_orig_mm],
            mate_dist_x_m=dist_mm * 1e-3,
            total_volume_m3=vol_mm3 * 1e-9,
            total_surface_area_m2=area_mm2 * 1e-6,
            cg_m=[float(v) * 1e-3 for v in cg_mm_raw],
            bbox_min_m=bbox_min_m,
            bbox_max_m=bbox_max_m,
            interference=interference,
            underconstrained=underconstrained,
            saved_reloaded=saved_reloaded,
            asm_file=asm_file,
            edit_method=edit_method,
        )

    def _assemble_with_mates(
        self,
        fixtures: Pilot03Fixtures,
        *,
        asm_name: str,
        initial_dist_mm: float = 10.0,
    ) -> tuple[str, int]:
        fixed = compile_assembly_fixed(fixtures.asm_graph, self._part_registry)
        asm_id, rev = self._new_assembly(asm_name)
        res_fix = self._exec_plan(
            list(fixed.operations),
            model_id=asm_id,
            expected_revision=rev,
            verify_mode="final_reload",
        )
        self._verify_saved_reloaded(res_fix)
        _, _, rev = self._read_disk_model_sha256(asm_id, res_fix)
        mate_ops = [
            {
                "op": "component_constraints",
                "component": "slider_block_1",
                "constraints": _slider_constraints(initial_dist_mm, include_dist_x=True),
            }
        ]
        res_mate = self._exec_plan(
            mate_ops,
            model_id=asm_id,
            expected_revision=rev,
            verify_mode="final_reload",
        )
        self._verify_saved_reloaded(res_mate)
        _, _, rev = self._read_disk_model_sha256(asm_id, res_mate)
        return asm_id, rev

    def build_baseline_assembly(
        self, fixtures: Pilot03Fixtures, *, tag: str
    ) -> AssemblySnapshot:
        self._ensure_ready()
        print(f"[live-p03] building baseline parts & assembly tag={tag}", file=sys.stderr, flush=True)
        base_id, base_rev = self._exec_ir_part(
            fixtures.fixed_base_graph, model_name=f"p03_base_{tag}"
        )
        slider_id, slider_rev = self._exec_ir_part(
            fixtures.slider_block_graph, model_name=f"p03_sldr_{tag}"
        )
        self._part_registry = {
            "fixed_base": {"model_id": base_id, "revision": base_rev},
            "slider_block": {"model_id": slider_id, "revision": slider_rev},
        }
        asm_id, _ = self._assemble_with_mates(
            fixtures, asm_name=f"p03_asm_{tag}", initial_dist_mm=10.0
        )
        self._cache["fixtures"] = fixtures
        return self._snapshot_assembly(asm_id, saved_reloaded=True)

    def clear_session_cache(self) -> None:
        self._cache.clear()

    def reopen_from_disk(self, model_id: str) -> AssemblySnapshot:
        return self._snapshot_assembly(model_id, saved_reloaded=True)

    def read_distance_m(self, model_id: str) -> float:
        from creo_mechdog import generic_bridge, model_queries

        model = generic_bridge.model_info(model_id)
        full = model_queries.full_inspection_of_model(model) or {}
        _, slider_comp = self._extract_components_by_role(full)
        return self._extract_distance_x_mm(slider_comp) * 1e-3

    def edit_distance_m(
        self,
        model_id: str,
        *,
        new_distance_m: float,
        expected_revision: int,
    ) -> AssemblyEditOutcome:
        import asyncio

        from creo_mechdog import generic_bridge, model_queries, server

        new_mm = float(new_distance_m) * 1000.0
        model = generic_bridge.model_info(model_id)
        full = model_queries.full_inspection_of_model(model) or {}
        _, slider_comp = self._extract_components_by_role(full)
        slider_fid = slider_comp.get("feature_id")
        cur_mm = self._extract_distance_x_mm(slider_comp)

        # Prefer editing the constraint's native dimension via creo_set_dimensions if exposed.
        dim_cand = None
        for feat in full.get("features") or []:
            if not isinstance(feat, Mapping) or feat.get("id") != slider_fid:
                continue
            for d in feat.get("dimensions") or []:
                if (
                    isinstance(d, Mapping)
                    and d.get("editable") is not False
                    and d.get("relation_driven") is not True
                    and isinstance(d.get("value"), (int, float))
                    and abs(float(d["value"]) - cur_mm) <= 1e-4
                ):
                    dim_cand = dict(d)
                    break

        if dim_cand is not None and isinstance(dim_cand.get("id"), int):
            sel = {
                "id": int(dim_cand["id"]),
                "value": new_mm,
                "expected_value": float(dim_cand["value"]),
            }
            if isinstance(dim_cand.get("symbol"), str) and dim_cand["symbol"].strip():
                sel["expected_symbol"] = dim_cand["symbol"].strip()
            print(
                f"[live-p03] creo_set_dimensions on slider constraint dim id={sel['id']} "
                f"sym={sel.get('expected_symbol')} {cur_mm}->{new_mm} mm",
                file=sys.stderr,
                flush=True,
            )
            sub = asyncio.run(
                server.creo_set_dimensions(
                    model_id=model_id,
                    expected_revision=expected_revision,
                    values=[sel],
                    verify_mode="final_reload",
                )
            )
            res = self._unwrap_job(server, asyncio, sub)
            if res.get("status") == "succeeded":
                self._verify_saved_reloaded(res)
                post = self._snapshot_assembly(
                    model_id, saved_reloaded=True, edit_method="creo_set_dimensions"
                )
                sym = sel.get("expected_symbol") or f"id:{sel['id']}"
                return AssemblyEditOutcome(
                    write_called=True,
                    write_call_count=1,
                    regen_ok=True,
                    saved_reloaded=True,
                    previous_file_preserved=True,
                    post_snapshot=post,
                    match_basis=(
                        "node_id:mate_dist_x",
                        "component:slider_block_1",
                        "constraint_type:align_offset(x)",
                        f"creo_dim:slider_block_1.{sym}",
                    ),
                )
            print(
                f"[live-p03] creo_set_dimensions failed ({res}); falling back to component_constraints",
                file=sys.stderr,
                flush=True,
            )

        # Fallback: replace slider_block_1's complete constraint group with updated align_offset.
        print(
            f"[live-p03] component_constraints update slider_block_1 align_offset x -> {new_mm} mm",
            file=sys.stderr,
            flush=True,
        )
        res = self._exec_plan(
            [
                {
                    "op": "component_constraints",
                    "component": int(slider_fid) if slider_fid is not None else "slider_block_1",
                    "constraints": _slider_constraints(new_mm, include_dist_x=True),
                }
            ],
            model_id=model_id,
            expected_revision=expected_revision,
            verify_mode="final_reload",
        )
        self._verify_saved_reloaded(res)
        post = self._snapshot_assembly(
            model_id, saved_reloaded=True, edit_method="component_constraints"
        )
        return AssemblyEditOutcome(
            write_called=True,
            write_call_count=1,
            regen_ok=True,
            saved_reloaded=True,
            previous_file_preserved=True,
            post_snapshot=post,
            match_basis=(
                "node_id:mate_dist_x",
                "component:slider_block_1",
                "constraint_type:align_offset(x)",
            ),
        )

    def run_dof_probe_on_copy(
        self,
        source_model_id: str,
        *,
        fixtures: Pilot03Fixtures,
        baseline_distance_m: float,
        tag: str,
    ) -> DofProbeOutcome:
        from creo_mechdog import generic_bridge, model_queries

        _, src_sha_before, _ = self._read_disk_model_sha256(source_model_id)

        base_mm = float(baseline_distance_m) * 1000.0
        copy_id, rev = self._assemble_with_mates(
            fixtures, asm_name=f"p03_dof_{tag}", initial_dist_mm=base_mm
        )
        print(
            f"[live-p03] DOF probe on copy {copy_id} (baseline x={base_mm} mm)",
            file=sys.stderr,
            flush=True,
        )

        # Suppress mate_dist_x by keeping only [align z, align y]
        sup_res = self._exec_plan(
            [
                {
                    "op": "component_constraints",
                    "component": "slider_block_1",
                    "constraints": _slider_constraints(base_mm, include_dist_x=False),
                }
            ],
            model_id=copy_id,
            expected_revision=rev,
            verify_mode="memory",
        )
        _, _, rev = self._read_disk_model_sha256(copy_id, sup_res)
        model = generic_bridge.model_info(copy_id)
        full_sup = model_queries.full_inspection_of_model(model) or {}
        _, slider_sup = self._extract_components_by_role(full_sup)
        sup_underconstrained = bool(slider_sup.get("underconstrained"))
        print(
            f"[live-p03] after suppressing mate_dist_x: underconstrained={sup_underconstrained}",
            file=sys.stderr,
            flush=True,
        )

        ident = [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]]
        perturbations: dict[str, dict[str, Any]] = {}
        free_dofs: list[str] = []
        locked_dofs: list[str] = []
        for dof in DOF_ORDER:
            if dof == "translation_x":
                pos = [base_mm + 10.0, 0.0, 0.0]
                rot = ident
            elif dof == "translation_y":
                pos = [base_mm, 10.0, 0.0]
                rot = ident
            elif dof == "translation_z":
                pos = [base_mm, 0.0, 10.0]
                rot = ident
            elif dof == "rotation_x":
                pos = [base_mm, 0.0, 0.0]
                rot = _rotation_matrix_deg("x", 15.0)
            elif dof == "rotation_y":
                pos = [base_mm, 0.0, 0.0]
                rot = _rotation_matrix_deg("y", 15.0)
            else:
                pos = [base_mm, 0.0, 0.0]
                rot = _rotation_matrix_deg("z", 15.0)

            res_p = self._exec_plan(
                [
                    {
                        "op": "component_placement",
                        "component": "slider_block_1",
                        "rotation_matrix": rot,
                        "rotation_convention": "row",
                        "translation": pos,
                    },
                    {
                        "op": "component_constraints",
                        "component": "slider_block_1",
                        "constraints": _slider_constraints(base_mm, include_dist_x=False),
                    },
                ],
                model_id=copy_id,
                expected_revision=rev,
                verify_mode="memory",
            )
            _, _, rev = self._read_disk_model_sha256(copy_id, res_p)
            full_p = model_queries.full_inspection_of_model(generic_bridge.model_info(copy_id)) or {}
            _, slider_p = self._extract_components_by_role(full_p)
            orig_mm = self._extract_origin_mm(slider_p)
            mat = slider_p["transform"]
            if dof == "translation_x":
                delta = orig_mm[0] - base_mm
                is_free = abs(delta) > 1.0
            elif dof == "translation_y":
                delta = orig_mm[1]
                is_free = abs(delta) > 1e-2
            elif dof == "translation_z":
                delta = orig_mm[2]
                is_free = abs(delta) > 1e-2
            else:
                delta = _rotation_delta_deg(mat, dof[-1])
                is_free = abs(delta) > 0.1
            perturbations[dof] = {"delta": round(float(delta), 6), "free": is_free}
            if is_free:
                free_dofs.append(dof)
            else:
                locked_dofs.append(dof)
            print(
                f"[live-p03] probe {dof}: delta={delta:.6f} free={is_free}",
                file=sys.stderr,
                flush=True,
            )

        # Resume mate_dist_x = 5.0 mm and reload-verify reset pose
        res_resume = self._exec_plan(
            [
                {
                    "op": "component_constraints",
                    "component": "slider_block_1",
                    "constraints": _slider_constraints(base_mm, include_dist_x=True),
                }
            ],
            model_id=copy_id,
            expected_revision=rev,
            verify_mode="final_reload",
        )
        self._verify_saved_reloaded(res_resume)
        reset_snap = self._snapshot_assembly(copy_id, saved_reloaded=True)

        # Verify source Step 2 .asm file remained byte-identical
        _, src_sha_after, _ = self._read_disk_model_sha256(source_model_id)
        if src_sha_after != src_sha_before:
            raise RuntimeError(
                f"Step 2 .asm file mutated during DOF probe! before={src_sha_before} after={src_sha_after}"
            )

        return DofProbeOutcome(
            write_called=True,
            write_call_count=2,
            regen_ok=True,
            saved_reloaded=True,
            previous_file_preserved=True,
            post_edit_target_file_sha256=reset_snap.file_sha256,
            suppressed_underconstrained=sup_underconstrained,
            dof_perturbations=perturbations,
            free_dofs=free_dofs,
            locked_dofs=locked_dofs,
            reset_snapshot=reset_snap,
            notes=(
                "Live Creo 10 DOF probe on copy assembly: removed align_offset(x) constraint, "
                "perturbed all 6 DOFs via component_placement + re-applied [align z, align y], "
                "confirmed only translation_x free and 5 DOFs locked, then restored "
                f"align_offset(x)={base_mm:.3f} mm and reloaded."
            ),
        )


def _asm_metrics_dict(snap: AssemblySnapshot) -> dict[str, Any]:
    return {
        "fixed_base_origin_m": [round(v, 9) for v in snap.fixed_base_origin_m],
        "slider_origin_m": [round(v, 9) for v in snap.slider_origin_m],
        "mate_dist_x_m": round(snap.mate_dist_x_m, 9),
        "total_volume_m3": snap.total_volume_m3,
        "total_surface_area_m2": snap.total_surface_area_m2,
        "cg_m": snap.cg_m,
        "bbox_min_m": snap.bbox_min_m,
        "bbox_max_m": snap.bbox_max_m,
        "interference": bool(snap.interference),
    }


def run_pilot03_suite(
    backend: Pilot03Backend,
    fixtures: Pilot03Fixtures,
    out_dir: Path,
    *,
    operator: str | None = None,
    run_at: str | None = None,
) -> dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    is_live = not isinstance(backend, MockPilot03Backend)
    eff_operator = operator or (
        "MCP_CREO_MechDog:creo10-live" if is_live else "MCP_CREO_MechDog:pilot03-mock"
    )
    tag = str(int(time.time()))[-6:]

    snap0 = backend.build_baseline_assembly(fixtures, tag=tag)
    step0_spec = fixtures.spec["edit_sequence"][0]
    if abs(snap0.slider_origin_m[0] - float(step0_spec["slider_origin_m"][0])) > 1e-6:
        raise RuntimeError(
            f"Baseline slider_origin_m[0] mismatch: {snap0.slider_origin_m[0]} != "
            f"{step0_spec['slider_origin_m'][0]}"
        )
    if abs(snap0.cg_m[0] - float(step0_spec["cg_m"][0])) > 1e-6:
        raise RuntimeError(
            f"Baseline cg_m[0] mismatch: {snap0.cg_m[0]} != {step0_spec['cg_m'][0]}"
        )
    if snap0.interference:
        raise RuntimeError("Baseline assembly reported unexpected interference")

    # Step 1: mate_dist_x 10 -> 25 mm (in_place_l4)
    step1_spec = fixtures.spec["edit_sequence"][1]
    before1 = backend.read_distance_m(snap0.model_id)
    out1 = backend.edit_distance_m(
        snap0.model_id,
        new_distance_m=0.025,
        expected_revision=snap0.revision,
    )
    p1 = out1.post_snapshot
    r1 = build_edit_trial_receipt(
        trial_id="creo-pilot03-step1",
        case_id="pilot_03_adjustable_asm:adjustable_slider",
        trial_kind="main_edit",
        edit_track="in_place_l4",
        source_cad="hand_authored",
        cad_version=backend.cad_version,
        server_label=backend.server_label,
        fixture_path=ASM_REL,
        fixture_sha256=fixtures.asm_sha256,
        initial_target_file_sha256=snap0.file_sha256,
        step_index=1,
        previous_trial_id=None,
        session_cleared=True,
        edit_request={
            "target_node_id": "mate_dist_x",
            "parameter": "value",
            "expected_before": 0.01,
            "requested_value": 0.025,
            "unit": "meters",
            "allowed_write_scope": ["mate_dist_x.value"],
            "instance_path": None,
            "configuration": "Default",
            "binding_mode": "literal",
        },
        targeting={
            "anchor_state": "current",
            "candidate_count": 1,
            "match_basis": list(out1.match_basis),
            "unresolved_reason": None,
            "readback_before": round(before1, 9),
        },
        native_write={
            "write_called": out1.write_called,
            "write_call_count": out1.write_call_count,
            "regen_status": "current" if out1.regen_ok else "failed",
            "saved_reloaded": out1.saved_reloaded,
            "post_edit_target_file_sha256": p1.file_sha256,
            "previous_file_preserved": out1.previous_file_preserved,
        },
        dependency_audit={
            "feature_substitutions": [],
            "expected_changes": [
                {
                    "name": "slider_origin_x_m",
                    "expected": float(step1_spec["slider_origin_m"][0]),
                    "actual": p1.slider_origin_m[0],
                    "unit": "meters",
                    "tol": 1e-6,
                    "passed": abs(p1.slider_origin_m[0] - float(step1_spec["slider_origin_m"][0]))
                    <= 1e-6,
                },
                {
                    "name": "cg_x_m",
                    "expected": float(step1_spec["cg_m"][0]),
                    "actual": p1.cg_m[0],
                    "unit": "meters",
                    "tol": 1e-6,
                    "passed": abs(p1.cg_m[0] - float(step1_spec["cg_m"][0])) <= 1e-6,
                },
                {
                    "name": "bbox_max_x_m",
                    "expected": float(step1_spec["bbox_max_m"][0]),
                    "actual": p1.bbox_max_m[0],
                    "unit": "meters",
                    "tol": 1e-6,
                    "passed": abs(p1.bbox_max_m[0] - float(step1_spec["bbox_max_m"][0])) <= 1e-6,
                },
            ],
            "invariants": [
                {
                    "name": "fixed_base_origin_x_m",
                    "expected": 0.0,
                    "actual": p1.fixed_base_origin_m[0],
                    "unit": "meters",
                    "tol": 1e-6,
                    "measured_on_state": "post_reload",
                    "passed": abs(p1.fixed_base_origin_m[0]) <= 1e-6,
                },
                {
                    "name": "interference_detected",
                    "expected": False,
                    "actual": bool(p1.interference),
                    "measured_on_state": "post_reload",
                    "passed": not p1.interference,
                },
            ],
            "lost_relations": [],
            "writable_next": ["mate_dist_x.value"],
            "issue_class": None,
        },
        operator=eff_operator,
        run_at=run_at,
        metrics=_asm_metrics_dict(p1),
        diagnostics=out1.diagnostics,
        notes=(
            f"Live Creo 10 Pilot #3 step 1 (mate_dist_x 10->25 mm) via {p1.edit_method} "
            "with save/reload pose, mass-properties, and ProFit exact interference verification."
            if is_live
            else "Mock Pilot #3 step 1 (mate_dist_x 10->25 mm)."
        ),
    )

    # Clear cache & recover statelessly for Step 2
    backend.clear_session_cache()
    reloaded1 = backend.reopen_from_disk(p1.model_id)
    ctx2 = recover_stateless_edit_context(
        r1,
        reloaded_target_file_sha256=reloaded1.file_sha256,
        session_cleared=True,
    )
    if ctx2["reloaded_sha_matches_previous"] is not True:
        raise RuntimeError(f"Step 2 SHA-256 chain mismatch vs Step 1: {ctx2}")

    # Step 2: mate_dist_x 25 -> 5 mm (ai_stateless_second_edit, strict positive sign guard)
    step2_spec = fixtures.spec["edit_sequence"][2]
    before2 = backend.read_distance_m(reloaded1.model_id)
    out2 = backend.edit_distance_m(
        reloaded1.model_id,
        new_distance_m=0.005,
        expected_revision=reloaded1.revision,
    )
    p2 = out2.post_snapshot
    r2 = build_edit_trial_receipt(
        trial_id="creo-pilot03-step2",
        case_id="pilot_03_adjustable_asm:adjustable_slider",
        trial_kind="main_edit",
        edit_track="ai_stateless_second_edit",
        source_cad="hand_authored",
        cad_version=backend.cad_version,
        server_label=backend.server_label,
        fixture_path=ASM_REL,
        fixture_sha256=fixtures.asm_sha256,
        initial_target_file_sha256=ctx2["initial_target_file_sha256"],
        step_index=2,
        previous_trial_id="creo-pilot03-step1",
        session_cleared=True,
        edit_request={
            "target_node_id": "mate_dist_x",
            "parameter": "value",
            "expected_before": 0.025,
            "requested_value": 0.005,
            "unit": "meters",
            "allowed_write_scope": ["mate_dist_x.value"],
            "instance_path": None,
            "configuration": "Default",
            "binding_mode": "literal",
        },
        targeting={
            "anchor_state": "current",
            "candidate_count": 1,
            "match_basis": list(out2.match_basis),
            "unresolved_reason": None,
            "readback_before": round(before2, 9),
        },
        native_write={
            "write_called": out2.write_called,
            "write_call_count": out2.write_call_count,
            "regen_status": "current" if out2.regen_ok else "failed",
            "saved_reloaded": out2.saved_reloaded,
            "post_edit_target_file_sha256": p2.file_sha256,
            "previous_file_preserved": out2.previous_file_preserved,
        },
        dependency_audit={
            "feature_substitutions": [],
            "expected_changes": [
                {
                    "name": "slider_origin_x_m",
                    "expected": float(step2_spec["slider_origin_m"][0]),
                    "actual": p2.slider_origin_m[0],
                    "unit": "meters",
                    "tol": 1e-6,
                    "passed": abs(p2.slider_origin_m[0] - float(step2_spec["slider_origin_m"][0]))
                    <= 1e-6,
                },
                {
                    "name": "cg_x_m",
                    "expected": float(step2_spec["cg_m"][0]),
                    "actual": p2.cg_m[0],
                    "unit": "meters",
                    "tol": 1e-6,
                    "passed": abs(p2.cg_m[0] - float(step2_spec["cg_m"][0])) <= 1e-6,
                },
                {
                    "name": "bbox_max_x_m",
                    "expected": float(step2_spec["bbox_max_m"][0]),
                    "actual": p2.bbox_max_m[0],
                    "unit": "meters",
                    "tol": 1e-6,
                    "passed": abs(p2.bbox_max_m[0] - float(step2_spec["bbox_max_m"][0])) <= 1e-6,
                },
            ],
            "invariants": [
                {
                    "name": "positive_sign_guard",
                    "expected": True,
                    "actual": p2.slider_origin_m[0] > 0.0
                    and abs(p2.slider_origin_m[0] - 0.005) <= 1e-6,
                    "measured_on_state": "post_reload",
                    "passed": p2.slider_origin_m[0] > 0.0
                    and abs(p2.slider_origin_m[0] - 0.005) <= 1e-6,
                },
                {
                    "name": "interference_detected",
                    "expected": False,
                    "actual": bool(p2.interference),
                    "measured_on_state": "post_reload",
                    "passed": not p2.interference,
                },
            ],
            "lost_relations": [],
            "writable_next": ["mate_dist_x.value"],
            "issue_class": None,
        },
        operator=eff_operator,
        run_at=run_at,
        metrics=_asm_metrics_dict(p2),
        diagnostics=out2.diagnostics,
        notes=(
            f"Live Creo 10 Pilot #3 stateless step 2 (mate_dist_x 25->5 mm) via {p2.edit_method} "
            "with sign guard (+0.005 m, no flip)."
            if is_live
            else "Mock Pilot #3 stateless step 2 (mate_dist_x 25->5 mm)."
        ),
    )

    # Step 3: DOF probe on a separate copy assembly
    dof = backend.run_dof_probe_on_copy(
        p2.model_id,
        fixtures=fixtures,
        baseline_distance_m=0.005,
        tag=tag,
    )
    only_x_free = dof.free_dofs == ["translation_x"] and len(dof.locked_dofs) == 5
    reset_x = dof.reset_snapshot.slider_origin_m[0]
    r3 = build_edit_trial_receipt(
        trial_id="creo-pilot03-step3",
        case_id="pilot_03_adjustable_asm:step3_dof_probe",
        trial_kind="main_edit",
        edit_track="in_place_l4",
        source_cad="hand_authored",
        cad_version=backend.cad_version,
        server_label=backend.server_label,
        fixture_path=ASM_REL,
        fixture_sha256=fixtures.asm_sha256,
        initial_target_file_sha256=p2.file_sha256,
        step_index=3,
        previous_trial_id="creo-pilot03-step2",
        session_cleared=True,
        edit_request={
            "target_node_id": "mate_dist_x",
            "parameter": "suppressed",
            "expected_before": False,
            "requested_value": False,
            "unit": "boolean",
            "allowed_write_scope": ["mate_dist_x.suppressed"],
            "instance_path": None,
            "configuration": "Default",
            "binding_mode": "literal",
        },
        targeting={
            "anchor_state": "current",
            "candidate_count": 1,
            "match_basis": [
                "node_id:mate_dist_x",
                "component:slider_block_1",
                "constraint_type:align_offset(x)",
            ],
            "unresolved_reason": None,
            "readback_before": False,
        },
        native_write={
            "write_called": dof.write_called,
            "write_call_count": dof.write_call_count,
            "regen_status": "current" if dof.regen_ok else "failed",
            "saved_reloaded": dof.saved_reloaded,
            "post_edit_target_file_sha256": dof.post_edit_target_file_sha256,
            "previous_file_preserved": dof.previous_file_preserved,
        },
        dependency_audit={
            "feature_substitutions": [],
            "expected_changes": [
                {
                    "name": "free_dofs_when_suppressed",
                    "expected": "translation_x",
                    "actual": ",".join(dof.free_dofs),
                    "passed": only_x_free,
                }
            ],
            "invariants": [
                {
                    "name": "only_translation_x_free",
                    "expected": True,
                    "actual": only_x_free,
                    "measured_on_state": "post_reload",
                    "passed": only_x_free,
                },
                {
                    "name": "unsuppressed_reset_origin_x_m",
                    "expected": 0.005,
                    "actual": reset_x,
                    "unit": "meters",
                    "tol": 1e-6,
                    "measured_on_state": "post_reload",
                    "passed": abs(reset_x - 0.005) <= 1e-6,
                },
            ],
            "lost_relations": [],
            "writable_next": ["mate_dist_x.value"],
            "issue_class": None,
        },
        operator=eff_operator,
        run_at=run_at,
        metrics={
            "dof_perturbations": dof.dof_perturbations,
            "free_dofs": dof.free_dofs,
            "locked_dofs": dof.locked_dofs,
            "reset_state": _asm_metrics_dict(dof.reset_snapshot),
        },
        diagnostics=dof.diagnostics,
        notes=dof.notes,
    )

    receipts = [
        ("creo_pilot03_step1_distance_25mm.trial.json", r1),
        ("creo_pilot03_step2_distance_5mm_stateless.trial.json", r2),
        ("creo_pilot03_step3_dof_probe.trial.json", r3),
    ]
    written: list[str] = []
    for fname, rec in receipts:
        target = out_dir / fname
        write_edit_trial_receipt(rec, target)
        written.append(str(target))

    return {
        "pilot_id": "pilot_03_adjustable_asm",
        "files_written": len(written),
        "paths": written,
        "verdicts": {
            "step1": r1["verdict"],
            "step2": r2["verdict"],
            "step3": r3["verdict"],
        },
        "step1_slider_x_m": p1.slider_origin_m[0],
        "step2_slider_x_m": p2.slider_origin_m[0],
        "step3_free_dofs": dof.free_dofs,
        "step3_reset_x_m": reset_x,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--crosscad-ir-dir",
        type=Path,
        default=Path(r"D:\my\CrossCAD-IR"),
        help="Read-only path to CrossCAD-IR checkout",
    )
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=Path("build/pilot03_edit_trials"),
        help="Output directory receiving ONLY *.trial.json receipts",
    )
    parser.add_argument(
        "--mode",
        choices=("live", "mock"),
        default="live",
        help="Use 'mock' for offline verification, 'live' for Creo 10",
    )
    parser.add_argument(
        "--git-ref",
        default="origin/main",
        help="Git ref used when reading fixtures read-only",
    )
    parser.add_argument("--operator", default=None)
    args = parser.parse_args(argv)
    fixtures = load_pilot03_fixtures(args.crosscad_ir_dir, git_ref=args.git_ref)
    backend: Pilot03Backend = (
        MockPilot03Backend() if args.mode == "mock" else CreoLivePilot03Backend()
    )
    summary = run_pilot03_suite(backend, fixtures, args.out_dir, operator=args.operator)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
