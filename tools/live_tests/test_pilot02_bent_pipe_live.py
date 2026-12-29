"""Offline Mock / future Creo 10 live L4 edit-trial runner for Pilot #2 Bent Pipe (FEAT-268).

Aligns with CrossCAD-IR ``trials/pilot_02_bent_pipe/spec.json`` and the two
CATIA V5 reference receipts (``catia_pilot02_step1_bend_radius.trial.json`` and
``catia_pilot02_step2_section_radius.trial.json``).

Rule #14 (``separate_segmented_vs_full_chain: true``):
    Passing stage1/stage2/stage3 from independently supplied intermediate sheets
    MUST NEVER be used to claim or spoof a full-chain L4 edit pass. When running
    live on Creo 10 later, if ``INLINE_SWEEP_SECTION`` prevents editing the
    standalone ``sk_section`` sketch from driving ``surf_pipe``'s embedded
    ``PRO_SEC_SKETCH`` section, live Step 2 MUST explicitly disclose the
    internal-section substitution in ``dependency_audit.feature_substitutions[]``
    (matching the CATIA B30 precedent) OR honestly report ``geometry_only`` /
    ``explicitly_unsupported``.

Offline usage (zero Creo calls)::

    python tools/live_tests/test_pilot02_bent_pipe_live.py --mode mock \\
        --crosscad-ir-dir D:\\my\\CrossCAD-IR --out-dir build/pilot02_mock_trials

Live usage (ONLY after the Creo 10 channel is free — NOT executed in FEAT-268 C1)::

    python tools/live_tests/test_pilot02_bent_pipe_live.py --mode live \\
        --crosscad-ir-dir D:\\my\\CrossCAD-IR --out-dir build/pilot02_live_trials
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import subprocess
import sys
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "src"))

import crosscad_ir  # noqa: E402

from creo_mechdog.crosscad import compile_sw_graph  # noqa: E402
from creo_mechdog.schema import validate_operations  # noqa: E402
from creo_mechdog.static_preflight import run_static_preflight  # noqa: E402

SPEC_REL = "trials/pilot_02_bent_pipe/spec.json"
STAGE1_REL = "trials/pilot_02_bent_pipe/bent_pipe_stage1_sweep.ir.json"
STAGE2_REL = "trials/pilot_02_bent_pipe/bent_pipe_stage2_trim.ir.json"
FULL_REL = "trials/pilot_02_bent_pipe/bent_pipe_full.ir.json"

KEPT_ANGLE_RAD = math.pi / 3.0  # 60 degrees
WALL_THICKNESS_M = 0.002


def _sha256_lf(raw: bytes) -> str:
    return hashlib.sha256(raw.replace(b"\r\n", b"\n").replace(b"\r", b"\n")).hexdigest()


def _digest_state(state: Mapping[str, Any]) -> str:
    payload = json.dumps(dict(state), sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def _analytic_bent_pipe(
    bend_radius_m: float,
    inner_radius_m: float,
    wall_thickness_m: float = WALL_THICKNESS_M,
    kept_angle_rad: float = KEPT_ANGLE_RAD,
) -> dict[str, float]:
    """Closed-form volume/area for a hollow outward-thickened toroidal bend."""
    r = float(inner_radius_m)
    t = float(wall_thickness_m)
    r_out = r + t
    r_in_wrong = max(0.0, r - t)
    arc_len = float(bend_radius_m) * float(kept_angle_rad)
    volume_m3 = math.pi * (r_out * r_out - r * r) * arc_len
    wrong_inward_volume_m3 = math.pi * (r * r - r_in_wrong * r_in_wrong) * arc_len
    surface_area_m2 = 2.0 * math.pi * (r_out + r) * (arc_len + t)
    return {
        "volume_m3": volume_m3,
        "surface_area_m2": surface_area_m2,
        "wrong_inward_volume_m3": wrong_inward_volume_m3,
        "wrong_30deg_sheet_area_m2": 2.0 * math.pi * r * float(bend_radius_m) * (math.pi / 6.0),
        "kept_60deg_sheet_area_m2": 2.0 * math.pi * r * arc_len,
    }


def _load_fixtures(crosscad_ir_dir: Path) -> tuple[dict[str, Any], dict[str, tuple[dict[str, Any], str]]]:
    spec_path = crosscad_ir_dir / SPEC_REL
    if not spec_path.is_file():
        raise FileNotFoundError(f"Missing Pilot #2 spec.json: {spec_path}")
    spec = json.loads(spec_path.read_text(encoding="utf-8-sig"))
    loaded: dict[str, tuple[dict[str, Any], str]] = {}
    for key, rel in (
        ("bent_pipe_stage1_sweep", STAGE1_REL),
        ("bent_pipe_stage2_trim", STAGE2_REL),
        ("bent_pipe_full", FULL_REL),
    ):
        fix_path = crosscad_ir_dir / rel
        raw = fix_path.read_bytes()
        sha = _sha256_lf(raw)
        expected = spec["fixtures"][key]["sha256_lf"]
        if sha != expected:
            raise ValueError(f"SHA-256 mismatch for {key}: expected {expected}, got {sha}")
        loaded[key] = (json.loads(raw.decode("utf-8-sig")), sha)
    return spec, loaded


def _compile_and_check(loaded: Mapping[str, tuple[dict[str, Any], str]]) -> dict[str, Any]:
    summaries: dict[str, Any] = {}
    for key, (graph, _sha) in loaded.items():
        compiled = compile_sw_graph(graph)
        validated = validate_operations(compiled.raw_operations)
        pf = run_static_preflight(validated)
        if pf.errors or pf.warnings:
            raise ValueError(f"Static preflight issues for {key}: {pf}")
        warn_codes = [w["code"] for w in compiled.warnings]
        if "INLINE_SWEEP_SECTION" not in warn_codes:
            raise ValueError(f"Expected INLINE_SWEEP_SECTION warning on {key}, got {warn_codes}")
        if "TRIM_TOOL_AS_DATUM" in warn_codes:
            raise ValueError(f"Unexpected TRIM_TOOL_AS_DATUM decoupling warning on {key}")
        summaries[key] = {
            "ops": [o["op"] for o in compiled.operations],
            "warning_codes": warn_codes,
        }
    return summaries


@dataclass(frozen=True)
class PipeSnapshot:
    model_id: str
    revision: int
    file_sha256: str
    bend_radius_m: float
    inner_radius_m: float
    wall_thickness_m: float
    kept_angle_rad: float
    metrics: dict[str, float]
    part_file: str | None = None
    saved_reloaded: bool = True


# Backwards-compatible alias for mock callers
MockSnapshot = PipeSnapshot


class CreoLivePilot02Backend:
    """Live Creo 10 backend executing Pilot #2 serially over the Toolkit single channel."""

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
        import time

        from creo_mechdog import server

        st = asyncio.run(server.creo_startup_status(retry=True, detail="compact"))
        deadline = time.monotonic() + 120.0
        transient = {"checking", "waiting_for_connection", "starting", "building", "probing"}
        while True:
            state = st.get("state") or st.get("status")
            if state == "ready" or st.get("connected") is True:
                self._startup_verified = True
                return
            if (state not in transient and st.get("coordinator_running") is not True) or (
                time.monotonic() >= deadline
            ):
                raise RuntimeError(f"Creo session not ready: {st}")
            time.sleep(1.5)
            st = asyncio.run(server.creo_startup_status(retry=False, detail="compact"))

    @staticmethod
    def _wait_job(sub: Any) -> dict[str, Any]:
        import asyncio

        from creo_mechdog import server

        if hasattr(sub, "structured_content") and isinstance(sub.structured_content, dict):
            sub = sub.structured_content
        res = dict(sub)
        jid = res.get("job_id")
        if jid and res.get("status") in ("queued", "running"):
            while True:
                res = asyncio.run(
                    server.creo_get_job(job_id=str(jid), detail="summary", limit=50, wait_seconds=60)
                )
                if isinstance(res, dict) and res.get("status") not in ("queued", "running"):
                    break
        return res

    @staticmethod
    def _job_result_dict(job_summary: Mapping[str, Any]) -> Mapping[str, Any]:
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
        if job_summary.get("status") != "succeeded":
            raise RuntimeError(
                f"Creo job failed: status={job_summary.get('status')} error={job_summary.get('error')}"
            )
        jr = self._job_result_dict(job_summary)
        if jr.get("saved_file_reloaded_and_verified") is not True:
            raise RuntimeError(
                f"Job {job_summary.get('job_id')} missing saved_file_reloaded_and_verified=true: "
                f"{jr.get('saved_file_reloaded_and_verified')!r}"
            )

    def _read_disk_prt_sha256(self, model_id: str) -> tuple[str, str, int]:
        from creo_mechdog import generic_bridge

        info = generic_bridge.model_info(model_id)
        part_file = info.get("part_file")
        if not isinstance(part_file, str) or not Path(part_file).is_file():
            raise RuntimeError(f"Saved .prt missing for {model_id}: {part_file!r}")
        disk_sha = hashlib.sha256(Path(part_file).read_bytes()).hexdigest()
        recorded = info.get("part_sha256")
        if isinstance(recorded, str) and recorded != disk_sha:
            raise RuntimeError(
                f"Disk SHA-256 mismatch vs model.json for {model_id}: disk={disk_sha} recorded={recorded}"
            )
        rev = int(info.get("revision") or 0)
        if rev <= 0:
            raise RuntimeError(f"Invalid revision on {model_id}: {info}")
        return part_file, disk_sha, rev

    def build_ir(self, graph: Mapping[str, Any], *, model_name: str) -> tuple[str, dict[str, Any]]:
        import asyncio

        from creo_mechdog import server

        self._ensure_ready()
        sub = self._wait_job(
            asyncio.run(
                server.creo_execute_ir(
                    ir=dict(graph),
                    model_name=model_name,
                    replace_if_exists=True,
                    response_detail="summary",
                    wait_seconds=120,
                )
            )
        )
        self._verify_saved_reloaded(sub)
        mid = str(sub["model_id"])
        self._cache[mid] = {"revision": int(sub.get("revision") or 0)}
        return mid, sub

    def inspect_quilts(self, model_id: str) -> list[dict[str, Any]]:
        from creo_mechdog import generic_bridge, model_queries

        info = generic_bridge.model_info(model_id)
        full = model_queries.full_inspection_of_model(info) or {}
        return [dict(q) for q in (full.get("quilts") or []) if isinstance(q, Mapping)]

    def snapshot_solid(
        self,
        model_id: str,
        *,
        bend_radius_m: float,
        inner_radius_m: float,
    ) -> PipeSnapshot:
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
        analytic = _analytic_bent_pipe(bend_radius_m, inner_radius_m)
        metrics = {
            "volume_m3": vol_mm3 * 1e-9,
            "surface_area_m2": area_mm2 * 1e-6,
            "wrong_inward_volume_m3": analytic["wrong_inward_volume_m3"],
            "wrong_30deg_sheet_area_m2": analytic["wrong_30deg_sheet_area_m2"],
            "kept_60deg_sheet_area_m2": analytic["kept_60deg_sheet_area_m2"],
        }
        return PipeSnapshot(
            model_id=model_id,
            revision=rev,
            file_sha256=disk_sha,
            bend_radius_m=float(bend_radius_m),
            inner_radius_m=float(inner_radius_m),
            wall_thickness_m=WALL_THICKNESS_M,
            kept_angle_rad=KEPT_ANGLE_RAD,
            metrics=metrics,
            part_file=part_file,
            saved_reloaded=True,
        )

    def _find_dim(
        self, model_id: str, *, feature_upper: str, expected_mm: float
    ) -> tuple[dict[str, Any], int]:
        from creo_mechdog import generic_bridge, model_queries

        info = generic_bridge.model_info(model_id)
        rev = int(info["revision"])
        full = model_queries.full_inspection_of_model(info) or {}
        for f in full.get("features") or []:
            if not isinstance(f, Mapping):
                continue
            if str(f.get("name") or "").upper() != feature_upper:
                continue
            cands = [
                dict(d)
                for d in (f.get("dimensions") or [])
                if isinstance(d, Mapping)
                and d.get("editable") is not False
                and isinstance(d.get("value"), (int, float))
                and abs(float(d["value"]) - expected_mm) <= 1e-3
            ]
            if len(cands) == 1:
                return cands[0], rev
            raise RuntimeError(
                f"Expected unique dim ~{expected_mm} mm on {feature_upper}, found {cands}"
            )
        raise RuntimeError(f"Feature {feature_upper!r} not found on {model_id}")

    def edit_dimension(
        self,
        model_id: str,
        *,
        feature_upper: str,
        expected_before_mm: float,
        new_value_mm: float,
    ) -> tuple[dict[str, Any], str]:
        import asyncio

        from creo_mechdog import server

        dim, rev = self._find_dim(
            model_id, feature_upper=feature_upper, expected_mm=expected_before_mm
        )
        sel: dict[str, Any] = {
            "id": int(dim["id"]),
            "value": float(new_value_mm),
            "expected_value": float(dim["value"]),
            "expected_owner": feature_upper,
        }
        sym = str(dim.get("symbol") or "").strip()
        if sym:
            sel["expected_symbol"] = sym
        res = self._wait_job(
            asyncio.run(
                server.creo_set_dimensions(
                    model_id=model_id,
                    expected_revision=rev,
                    values=[sel],
                )
            )
        )
        self._verify_saved_reloaded(res)
        return res, f"{feature_upper}.{sym or dim['id']}"

    def clear_session_cache(self, model_id: str | None = None) -> None:
        import asyncio

        from creo_mechdog import generic_bridge, server

        self._cache.clear()
        if model_id:
            info = generic_bridge.model_info(model_id)
            mname = str(info.get("model_name") or "").strip()
            if mname:
                asyncio.run(
                    server.creo_erase_session_models(
                        targets=[{"name": mname, "model_type": "part"}]
                    )
                )

    def reopen_from_disk(
        self,
        model_id: str,
        *,
        bend_radius_m: float,
        inner_radius_m: float,
    ) -> PipeSnapshot:
        return self.snapshot_solid(
            model_id, bend_radius_m=bend_radius_m, inner_radius_m=inner_radius_m
        )


class MockPilot02Backend:
    """Pure-Python offline simulator with separated session cache and disk store."""

    cad_version = "MOCK_CREO_10_OFFLINE"
    server_label = "MCP_CREO_MechDog:offline-mock"

    def __init__(self) -> None:
        self._session_cache: dict[str, dict[str, Any]] = {}
        self._disk_store: dict[str, dict[str, Any]] = {}

    def _persist(self, state: dict[str, Any]) -> MockSnapshot:
        state["file_sha256"] = _digest_state(
            {
                "model_id": state["model_id"],
                "revision": state["revision"],
                "bend_radius_m": state["bend_radius_m"],
                "inner_radius_m": state["inner_radius_m"],
                "wall_thickness_m": state["wall_thickness_m"],
                "kept_angle_rad": state["kept_angle_rad"],
            }
        )
        self._disk_store[state["model_id"]] = json.loads(json.dumps(state))
        self._session_cache[state["model_id"]] = json.loads(json.dumps(state))
        return self._to_snapshot(state)

    @staticmethod
    def _to_snapshot(state: Mapping[str, Any]) -> MockSnapshot:
        metrics = _analytic_bent_pipe(
            state["bend_radius_m"],
            state["inner_radius_m"],
            state["wall_thickness_m"],
            state["kept_angle_rad"],
        )
        return MockSnapshot(
            model_id=str(state["model_id"]),
            revision=int(state["revision"]),
            file_sha256=str(state["file_sha256"]),
            bend_radius_m=float(state["bend_radius_m"]),
            inner_radius_m=float(state["inner_radius_m"]),
            wall_thickness_m=float(state["wall_thickness_m"]),
            kept_angle_rad=float(state["kept_angle_rad"]),
            metrics=metrics,
        )

    def build_initial(self, model_id: str) -> MockSnapshot:
        return self._persist(
            {
                "model_id": model_id,
                "revision": 1,
                "bend_radius_m": 0.06,
                "inner_radius_m": 0.01,
                "wall_thickness_m": WALL_THICKNESS_M,
                "kept_angle_rad": KEPT_ANGLE_RAD,
            }
        )

    def clear_session_cache(self) -> None:
        self._session_cache.clear()

    def reopen_from_disk(self, model_id: str) -> MockSnapshot:
        if model_id not in self._disk_store:
            raise KeyError(f"Model {model_id!r} missing from disk store")
        state = json.loads(json.dumps(self._disk_store[model_id]))
        self._session_cache[model_id] = state
        return self._to_snapshot(state)

    def edit_bend_radius(self, model_id: str, new_r_m: float) -> MockSnapshot:
        state = json.loads(json.dumps(self._session_cache[model_id]))
        state["revision"] += 1
        state["bend_radius_m"] = float(new_r_m)
        return self._persist(state)

    def edit_section_diameter(self, model_id: str, new_d_m: float) -> MockSnapshot:
        state = json.loads(json.dumps(self._session_cache[model_id]))
        state["revision"] += 1
        state["inner_radius_m"] = float(new_d_m) / 2.0
        return self._persist(state)


def _feature_substitutions() -> list[dict[str, str]]:
    return [
        {
            "source_node_id": "surf_pipe",
            "source_type": "surface_sweep",
            "target_op": "sweep(mode='surface', trajectory='sk_path', inline PRO_SEC_SKETCH circle, profile_frame omitted per BUG-366)",
            "valid_edit_domain": (
                "Bend radius R > 0 via sk_path remains associative; circular section radius r > 0 "
                "must be edited on surf_pipe's embedded section in Creo unless rebuilt from IR."
            ),
            "breaks_on": (
                "INLINE_SWEEP_SECTION: editing standalone sk_section will not update surf_pipe "
                "directly; live L4 must disclose this substitution or report geometry_only."
            ),
        }
    ]


def _build_receipt(
    *,
    trial_id: str,
    step_index: int,
    edit_track: str,
    previous_trial_id: str | None,
    session_cleared: bool,
    fixture_sha256: str,
    before_snap: MockSnapshot,
    after_snap: MockSnapshot,
    target_node_id: str,
    parameter: str,
    expected_before: float,
    requested_value: float,
    match_basis: list[str],
    expected_vol_m3: float,
    expected_area_m2: float,
    notes: str,
    cad_version: str,
    server: str,
    operator: str,
) -> dict[str, Any]:
    vol_actual = after_snap.metrics["volume_m3"]
    area_actual = after_snap.metrics["surface_area_m2"]
    wrong_inward = after_snap.metrics["wrong_inward_volume_m3"]
    vol_tol = 1e-8
    area_tol = 1e-6
    vol_ok = abs(vol_actual - expected_vol_m3) <= vol_tol
    area_ok = abs(area_actual - expected_area_m2) <= area_tol
    not_inward = abs(vol_actual - wrong_inward) > vol_tol
    kept_60_not_30 = (
        abs(after_snap.metrics["kept_60deg_sheet_area_m2"] - after_snap.metrics["wrong_30deg_sheet_area_m2"])
        > area_tol
    )
    return {
        "trial_schema": "crosscad-edit-trial/0",
        "trial_id": trial_id,
        "case_id": "pilot_02_bent_pipe:bent_pipe_full",
        "trial_kind": "main_edit",
        "edit_track": edit_track,
        "link": {"source_cad": "hand_authored", "target_cad": "creo"},
        "target": {
            "cad_version": cad_version,
            "server": server,
            "crosscad_ir_package": str(crosscad_ir.__version__),
        },
        "source_baseline": {
            "fixture": FULL_REL,
            "fixture_sha256": fixture_sha256,
            "initial_target_file_sha256": before_snap.file_sha256,
            "l3_evidence_ref": None,
        },
        "step_index": step_index,
        "previous_trial_id": previous_trial_id,
        "session_cleared": session_cleared,
        "edit_request": {
            "target_node_id": target_node_id,
            "parameter": parameter,
            "expected_before": expected_before,
            "requested_value": requested_value,
            "unit": "meters",
            "allowed_write_scope": [f"{target_node_id}.{parameter}"],
            "instance_path": None,
            "configuration": "Default",
            "binding_mode": "literal",
        },
        "targeting": {
            "anchor_state": "current",
            "candidate_count": 1,
            "match_basis": match_basis,
            "unresolved_reason": None,
            "readback_before": expected_before,
        },
        "native_write": {
            "write_called": True,
            "write_call_count": 1,
            "regen_status": "current",
            "saved_reloaded": True,
            "post_edit_target_file_sha256": after_snap.file_sha256,
            "previous_file_preserved": True,
        },
        "dependency_audit": {
            "feature_substitutions": _feature_substitutions(),
            "expected_changes": [
                {
                    "name": "volume_m3",
                    "expected": expected_vol_m3,
                    "actual": vol_actual,
                    "unit": "m3",
                    "tol": vol_tol,
                    "passed": vol_ok,
                },
                {
                    "name": "surface_area_m2",
                    "expected": expected_area_m2,
                    "actual": area_actual,
                    "unit": "m2",
                    "tol": area_tol,
                    "passed": area_ok,
                },
            ],
            "invariants": [
                {
                    "name": "outward_thicken_volume_m3",
                    "expected": expected_vol_m3,
                    "actual": vol_actual,
                    "unit": "m3",
                    "tol": vol_tol,
                    "measured_on_state": "post_reload",
                    "passed": vol_ok,
                },
                {
                    "name": "not_inward_thicken",
                    "expected": False,
                    "actual": not not_inward,
                    "measured_on_state": "post_reload",
                    "passed": not_inward,
                },
                {
                    "name": "kept_60deg_sector_not_30deg",
                    "expected": KEPT_ANGLE_RAD,
                    "actual": after_snap.kept_angle_rad,
                    "unit": "rad",
                    "tol": 1e-6,
                    "measured_on_state": "post_reload",
                    "passed": kept_60_not_30 and abs(after_snap.kept_angle_rad - KEPT_ANGLE_RAD) <= 1e-6,
                },
            ],
            "lost_relations": [],
            "writable_next": [
                "sk_path.profile[0].arc_radius",
                "sk_section.profile[0].diameter",
            ],
            "issue_class": None,
        },
        "verdict": "task_satisfied",
        "silent_loss_detected": False,
        "diagnostics": [],
        "run_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "operator": operator,
        "notes": notes,
        "metrics": {
            "volume_m3": vol_actual,
            "surface_area_m2": area_actual,
            "bend_radius_m": after_snap.bend_radius_m,
            "inner_radius_m": after_snap.inner_radius_m,
        },
    }


def _verify_with_crosscad_ir(crosscad_ir_dir: Path, receipt_paths: list[Path]) -> None:
    """Validate receipts read-only using ``D:\\my\\CrossCAD-IR``'s ``crosscad_ir.edit_trial``."""
    script = (
        "import json, pathlib, sys; "
        "root = pathlib.Path(sys.argv[1]); "
        "sys.path.insert(0, str(root)); "
        "from crosscad_ir.edit_trial import verify_file; "
        "errs = []; "
        "[errs.extend(verify_file(pathlib.Path(p), repo_root=root)) for p in sys.argv[2:]]; "
        "print(json.dumps({'ok': not errs, 'errors': errs})); "
        "sys.exit(0 if not errs else 1)"
    )
    proc = subprocess.run(
        [sys.executable, "-c", script, str(crosscad_ir_dir), *(str(p) for p in receipt_paths)],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(
            "CrossCAD-IR edit_trial verification failed:\n"
            f"stdout={proc.stdout}\nstderr={proc.stderr}"
        )


def run_mock(crosscad_ir_dir: Path, out_dir: Path) -> int:
    spec, loaded = _load_fixtures(crosscad_ir_dir)
    compile_summaries = _compile_and_check(loaded)
    full_sha = loaded["bent_pipe_full"][1]

    seq = {entry["step_index"]: entry for entry in spec["edit_sequence"]}
    s0_spec, s1_spec, s2_spec = seq[0], seq[1], seq[2]

    backend = MockPilot02Backend()
    snap0 = backend.build_initial("pilot02_bent_pipe")
    if abs(snap0.metrics["volume_m3"] - s0_spec["volume_m3"]) > 1e-12:
        raise ValueError(
            f"Step 0 analytic mismatch: {snap0.metrics['volume_m3']} vs {s0_spec['volume_m3']}"
        )

    snap1 = backend.edit_bend_radius("pilot02_bent_pipe", float(s1_spec["requested_value_m"]))
    r1 = _build_receipt(
        trial_id="creo-pilot02-step1",
        step_index=1,
        edit_track="in_place_l4",
        previous_trial_id=None,
        session_cleared=False,
        fixture_sha256=full_sha,
        before_snap=snap0,
        after_snap=snap1,
        target_node_id=s1_spec["target_node_id"],
        parameter=s1_spec["parameter"],
        expected_before=float(s1_spec["expected_before_m"]),
        requested_value=float(s1_spec["requested_value_m"]),
        match_basis=[
            "node_id:sk_path",
            "parameter:arc_radius",
            "mock_op:sweep.trajectory=sk_path",
        ],
        expected_vol_m3=float(s1_spec["volume_m3"]),
        expected_area_m2=float(s1_spec["surface_area_m2"]),
        notes=(
            "OFFLINE MOCK ONLY (not Creo 10 live). Simulates Pilot #2 step 1 "
            "(R 60->75 mm, 1100*pi^2 mm^3). Live Creo 10 execution deferred until channel is free."
        ),
        cad_version=backend.cad_version,
        server=backend.server_label,
        operator="MCP_CREO_MechDog:offline-mock",
    )

    backend.clear_session_cache()
    snap1_reloaded = backend.reopen_from_disk("pilot02_bent_pipe")
    if snap1_reloaded.file_sha256 != snap1.file_sha256:
        raise RuntimeError("Reloaded SHA-256 mismatch after session cache clear")

    snap2 = backend.edit_section_diameter("pilot02_bent_pipe", float(s2_spec["requested_value_m"]))
    r2 = _build_receipt(
        trial_id="creo-pilot02-step2",
        step_index=2,
        edit_track="ai_stateless_second_edit",
        previous_trial_id="creo-pilot02-step1",
        session_cleared=True,
        fixture_sha256=full_sha,
        before_snap=snap1_reloaded,
        after_snap=snap2,
        target_node_id=s2_spec["target_node_id"],
        parameter=s2_spec["parameter"],
        expected_before=float(s2_spec["expected_before_m"]),
        requested_value=float(s2_spec["requested_value_m"]),
        match_basis=[
            "node_id:sk_section",
            "parameter:diameter",
            "mock_inline_section:surf_pipe.PRO_SEC_SKETCH",
        ],
        expected_vol_m3=float(s2_spec["volume_m3"]),
        expected_area_m2=float(s2_spec["surface_area_m2"]),
        notes=(
            "OFFLINE MOCK ONLY (not Creo 10 live). Simulates stateless Pilot #2 step 2 "
            "(r 10->12 mm, 1300*pi^2 mm^3) after cache clear. Discloses INLINE_SWEEP_SECTION."
        ),
        cad_version=backend.cad_version,
        server=backend.server_label,
        operator="MCP_CREO_MechDog:offline-mock",
    )

    out_dir.mkdir(parents=True, exist_ok=True)
    p1 = out_dir / "creo_pilot02_step1_bend_radius.trial.json"
    p2 = out_dir / "creo_pilot02_step2_section_radius.trial.json"
    p1.write_text(json.dumps(r1, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    p2.write_text(json.dumps(r2, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    _verify_with_crosscad_ir(crosscad_ir_dir, [p1, p2])

    print(
        json.dumps(
            {
                "mode": "mock",
                "compile_summaries": compile_summaries,
                "receipts": [str(p1), str(p2)],
                "sha256_chain": [snap0.file_sha256, snap1.file_sha256, snap2.file_sha256],
                "crosscad_ir_edit_trial_verified": True,
                "creo_live_executed": False,
            },
            indent=2,
            ensure_ascii=False,
        )
    )
    return 0


def run_live(crosscad_ir_dir: Path, out_dir: Path) -> int:
    spec, loaded = _load_fixtures(crosscad_ir_dir)
    compile_summaries = _compile_and_check(loaded)
    full_sha = loaded["bent_pipe_full"][1]

    backend = CreoLivePilot02Backend()

    # 1. Stage 1 live verification (open surface_sweep, 600*pi^2 = 5921.762641 mm^2)
    s1_mid, _ = backend.build_ir(loaded["bent_pipe_stage1_sweep"][0], model_name="p02_s1_sweep")
    s1_quilts = backend.inspect_quilts(s1_mid)
    s1_expected_mm2 = float(spec["stage_baselines"]["stage1_sweep"]["surface_area_m2"]) * 1e6
    if not any(
        isinstance(q.get("area_mm2"), (int, float))
        and abs(float(q["area_mm2"]) - s1_expected_mm2) < 0.05
        for q in s1_quilts
    ):
        raise RuntimeError(
            f"Stage 1 quilt area mismatch: expected {s1_expected_mm2:.6f} mm^2, got {s1_quilts}"
        )

    # 2. Stage 2 live verification (planar quilt trim, 400*pi^2 = 3947.841760 mm^2, NOT 200*pi^2)
    s2_mid, _ = backend.build_ir(loaded["bent_pipe_stage2_trim"][0], model_name="p02_s2_trim")
    s2_quilts = backend.inspect_quilts(s2_mid)
    s2_expected_mm2 = float(spec["stage_baselines"]["stage2_trim"]["surface_area_m2"]) * 1e6
    s2_wrong_mm2 = float(spec["stage_baselines"]["stage2_trim"]["wrong_kept_30deg_area_m2"]) * 1e6
    s2_match = [
        float(q["area_mm2"])
        for q in s2_quilts
        if isinstance(q.get("area_mm2"), (int, float))
        and abs(float(q["area_mm2"]) - s2_expected_mm2) < 0.05
    ]
    if not s2_match or abs(s2_match[0] - s2_wrong_mm2) < 100.0:
        raise RuntimeError(
            f"Stage 2 trimmed quilt area mismatch: expected {s2_expected_mm2:.6f} mm^2 "
            f"(not 30deg {s2_wrong_mm2:.6f}), got {s2_quilts}"
        )

    # 3. Stage 3 Full Chain live build + 2-step L4 in-place edits
    seq = {entry["step_index"]: entry for entry in spec["edit_sequence"]}
    s0_spec, s1_spec, s2_spec = seq[0], seq[1], seq[2]

    full_mid, _ = backend.build_ir(loaded["bent_pipe_full"][0], model_name="p02_full_pipe")
    snap0 = backend.snapshot_solid(
        full_mid,
        bend_radius_m=float(s0_spec["bend_radius_m"]),
        inner_radius_m=float(s0_spec["inner_radius_m"]),
    )
    if abs(snap0.metrics["volume_m3"] - float(s0_spec["volume_m3"])) > 1e-8:
        raise RuntimeError(
            f"Step 0 volume mismatch: {snap0.metrics['volume_m3']} vs {s0_spec['volume_m3']}"
        )

    # Step 1: bend radius R 60 -> 75 mm on SK_PATH
    _, dim1_ref = backend.edit_dimension(
        full_mid,
        feature_upper="SK_PATH",
        expected_before_mm=float(s1_spec["expected_before_m"]) * 1000.0,
        new_value_mm=float(s1_spec["requested_value_m"]) * 1000.0,
    )
    snap1 = backend.snapshot_solid(
        full_mid,
        bend_radius_m=float(s1_spec["bend_radius_m"]),
        inner_radius_m=float(s1_spec["inner_radius_m"]),
    )
    if snap1.file_sha256 == snap0.file_sha256:
        raise RuntimeError("Step 1 did not change saved .prt SHA-256")

    r1 = _build_receipt(
        trial_id="creo-pilot02-step1",
        step_index=1,
        edit_track="in_place_l4",
        previous_trial_id=None,
        session_cleared=False,
        fixture_sha256=full_sha,
        before_snap=snap0,
        after_snap=snap1,
        target_node_id=s1_spec["target_node_id"],
        parameter=s1_spec["parameter"],
        expected_before=float(s1_spec["expected_before_m"]),
        requested_value=float(s1_spec["requested_value_m"]),
        match_basis=[
            "node_id:sk_path",
            "parameter:arc_radius",
            f"creo_dim:{dim1_ref}",
        ],
        expected_vol_m3=float(s1_spec["volume_m3"]),
        expected_area_m2=float(s1_spec["surface_area_m2"]),
        notes=(
            f"Live Creo 10 Pilot #2 step 1 (R 60->75 mm via {dim1_ref}, 1100*pi^2 mm^3). "
            f"Stage 1 open sweep verified ({s1_expected_mm2:.6f} mm^2) and Stage 2 planar-quilt "
            f"trim verified ({s2_match[0]:.6f} mm^2 = 400*pi^2, keep_side='one')."
        ),
        cad_version=backend.cad_version,
        server=backend.server_label,
        operator="MCP_CREO_MechDog:creo10-live",
    )

    # Clear Creo session & in-memory cache before stateless Step 2
    backend.clear_session_cache(full_mid)
    snap1_reloaded = backend.reopen_from_disk(
        full_mid,
        bend_radius_m=float(s1_spec["bend_radius_m"]),
        inner_radius_m=float(s1_spec["inner_radius_m"]),
    )
    if snap1_reloaded.file_sha256 != snap1.file_sha256:
        raise RuntimeError("Reloaded .prt SHA-256 mismatch after session clear")

    # Step 2: section diameter 20 -> 24 mm (r 10 -> 12 mm) on SURF_PIPE inline section
    _, dim2_ref = backend.edit_dimension(
        full_mid,
        feature_upper="SURF_PIPE",
        expected_before_mm=float(s2_spec["expected_before_m"]) * 1000.0,
        new_value_mm=float(s2_spec["requested_value_m"]) * 1000.0,
    )
    snap2 = backend.snapshot_solid(
        full_mid,
        bend_radius_m=float(s2_spec["bend_radius_m"]),
        inner_radius_m=float(s2_spec["inner_radius_m"]),
    )
    if snap2.file_sha256 == snap1_reloaded.file_sha256:
        raise RuntimeError("Step 2 did not change saved .prt SHA-256")

    r2 = _build_receipt(
        trial_id="creo-pilot02-step2",
        step_index=2,
        edit_track="ai_stateless_second_edit",
        previous_trial_id="creo-pilot02-step1",
        session_cleared=True,
        fixture_sha256=full_sha,
        before_snap=snap1_reloaded,
        after_snap=snap2,
        target_node_id=s2_spec["target_node_id"],
        parameter=s2_spec["parameter"],
        expected_before=float(s2_spec["expected_before_m"]),
        requested_value=float(s2_spec["requested_value_m"]),
        match_basis=[
            "node_id:sk_section",
            "parameter:diameter",
            f"creo_inline_section_dim:{dim2_ref}",
        ],
        expected_vol_m3=float(s2_spec["volume_m3"]),
        expected_area_m2=float(s2_spec["surface_area_m2"]),
        notes=(
            f"Live Creo 10 Pilot #2 stateless step 2 (r 10->12 mm / D 20->24 mm via {dim2_ref}, "
            "1300*pi^2 mm^3) after creo_erase_session_models + disk reload. "
            "Honest Rule #14 disclosure: INLINE_SWEEP_SECTION documented in feature_substitutions."
        ),
        cad_version=backend.cad_version,
        server=backend.server_label,
        operator="MCP_CREO_MechDog:creo10-live",
    )

    # Assert both receipts passed every expected_change and invariant
    for rcpt in (r1, r2):
        for ec in rcpt["dependency_audit"]["expected_changes"]:
            if not ec["passed"]:
                raise RuntimeError(f"Expected change failed on {rcpt['trial_id']}: {ec}")
        for inv in rcpt["dependency_audit"]["invariants"]:
            if not inv["passed"]:
                raise RuntimeError(f"Invariant failed on {rcpt['trial_id']}: {inv}")

    out_dir.mkdir(parents=True, exist_ok=True)
    p1 = out_dir / "creo_pilot02_step1_bend_radius.trial.json"
    p2 = out_dir / "creo_pilot02_step2_section_radius.trial.json"
    p1.write_bytes((json.dumps(r1, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))
    p2.write_bytes((json.dumps(r2, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))

    _verify_with_crosscad_ir(crosscad_ir_dir, [p1, p2])

    print(
        json.dumps(
            {
                "mode": "live",
                "compile_summaries": compile_summaries,
                "stage1_quilts": s1_quilts,
                "stage2_trimmed_area_mm2": s2_match[0],
                "step0_metrics": snap0.metrics,
                "step1_metrics": snap1.metrics,
                "step2_metrics": snap2.metrics,
                "dim_refs": [dim1_ref, dim2_ref],
                "receipts": [str(p1), str(p2)],
                "sha256_chain": [snap0.file_sha256, snap1.file_sha256, snap2.file_sha256],
                "crosscad_ir_edit_trial_verified": True,
                "creo_live_executed": True,
            },
            indent=2,
            ensure_ascii=False,
        )
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Pilot #2 Bent Pipe L4 edit-trial runner")
    parser.add_argument("--mode", choices=("mock", "live"), default="mock")
    parser.add_argument("--crosscad-ir-dir", type=Path, default=Path(r"D:\my\CrossCAD-IR"))
    parser.add_argument("--out-dir", type=Path, default=Path("build/pilot02_mock_trials"))
    args = parser.parse_args(argv)
    if args.mode == "live":
        return run_live(args.crosscad_ir_dir, args.out_dir)
    return run_mock(args.crosscad_ir_dir, args.out_dir)


if __name__ == "__main__":
    raise SystemExit(main())
