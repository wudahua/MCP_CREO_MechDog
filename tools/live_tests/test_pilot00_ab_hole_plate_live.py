"""Wave 2 live runner (with offline Mock backend) for Pilot 00 A/B hole plate (FEAT-265).

Orchestrates the full ``crosscad-edit-trial/0`` sequence defined in CrossCAD-IR
``trials/pilot_00_ab_hole_plate/spec.json``:
  - Step 0: Build Plate A (through_all) & Plate B (blind 10 mm) and reload
  - Step 1: ``in_place_l4`` edit ``pad_base.depth`` 0.01 -> 0.02 m
  - Cache clear + stateless recovery from disk & Step 1 receipt
  - Step 2: ``ai_stateless_second_edit`` edit ``pad_base.depth`` 0.02 -> 0.015 m
  - Guards 01..04: negative stop-write, conflict, stale/failed regen, silent-loss checks

Offline usage (zero Creo calls)::

    python tools/live_tests/test_pilot00_ab_hole_plate_live.py --mode mock \\
        --crosscad-ir-dir D:\\my\\CrossCAD-IR --out-dir build/pilot00_mock_trials

Wave 2 live usage (only after Creo 10 channel is free)::

    python tools/live_tests/test_pilot00_ab_hole_plate_live.py --mode live \\
        --crosscad-ir-dir D:\\my\\CrossCAD-IR --out-dir build/pilot00_live_trials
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

from creo_mechdog.blind_hole_check import check_blind_hole_z  # noqa: E402
from creo_mechdog.crosscad import (  # noqa: E402
    audit_pilot00_compilation,
    build_edit_trial_receipt,
    build_guard_01_receipt,
    build_guard_02_receipt,
    build_guard_03_receipt,
    build_guard_04_receipt,
    canonical_payload_sha256,
    compile_sw_graph,
    recover_stateless_edit_context,
    resolve_rebuilt_parameter_target,
    sha256_lf_bytes,
    write_edit_trial_receipt,
)

PLATE_W_MM = 80.0
PLATE_H_MM = 60.0
HOLE_DIAMETER_MM = 10.0
HOLE_RADIUS_MM = HOLE_DIAMETER_MM / 2.0
PLATE_AREA_MM2 = PLATE_W_MM * PLATE_H_MM
HOLE_AREA_MM2 = math.pi * HOLE_RADIUS_MM**2
PLATE_AREA_M2 = PLATE_AREA_MM2 * 1e-6
HOLE_RADIUS_M = HOLE_RADIUS_MM * 1e-3
BLIND_HOLE_DEPTH_M = 0.01

PLATE_A_FIXTURE_REL = "trials/pilot_00_ab_hole_plate/plate_a_through.ir.json"
PLATE_B_FIXTURE_REL = "trials/pilot_00_ab_hole_plate/plate_b_blind_10mm.ir.json"
SPEC_FIXTURE_REL = "trials/pilot_00_ab_hole_plate/spec.json"


@dataclass(frozen=True)
class Pilot00Fixtures:
    spec: dict[str, Any]
    plate_a_graph: dict[str, Any]
    plate_a_sha256: str
    plate_b_graph: dict[str, Any]
    plate_b_sha256: str


@dataclass(frozen=True)
class ModelSnapshot:
    model_id: str
    revision: int
    file_sha256: str
    volume_mm3: float
    surface_area_mm2: float
    plate_thickness_m: float
    through_hole: bool
    hole_depth_m: float
    top_wall_m: float
    saved_reloaded: bool
    inspection: dict[str, Any]
    probe_intervals_world_z_mm: list[list[float]] | None = None
    blind_hole_check: dict[str, Any] | None = None
    part_file: str | None = None
    feature_symbols: dict[str, Any] = field(default_factory=dict)

    @property
    def volume_m3(self) -> float:
        return self.volume_mm3 * 1e-9

    @property
    def surface_area_m2(self) -> float:
        return self.surface_area_mm2 * 1e-6


@dataclass(frozen=True)
class EditOutcome:
    write_called: bool
    write_call_count: int
    regen_ok: bool
    measured_on_state: str
    saved_reloaded: bool
    previous_file_preserved: bool
    post_snapshot: ModelSnapshot | None
    diagnostics: tuple[str, ...] = ()
    dimension_symbol: str | None = None
    requested_value_override_m: float | None = None


class Pilot00Backend(Protocol):
    cad_version: str
    server_label: str

    def build_from_ir(self, graph: Mapping[str, Any], *, model_name: str) -> ModelSnapshot: ...

    def inspect_model(self, model_id: str) -> ModelSnapshot: ...

    def clear_session_cache(self) -> None: ...

    def reopen_from_disk(self, model_id: str) -> ModelSnapshot: ...

    def list_matching_instances(
        self, model_id: str, *, simulate_duplicate: bool = False
    ) -> list[dict[str, Any]]: ...

    def read_parameter_m(
        self,
        model_id: str,
        *,
        node_id: str,
        parameter: str,
        graph: Mapping[str, Any] | None = None,
    ) -> float: ...

    def edit_parameter_m(
        self,
        model_id: str,
        *,
        node_id: str,
        parameter: str,
        new_value_m: float,
        expected_revision: int,
        graph: Mapping[str, Any] | None = None,
        fault_mode: str | None = None,
    ) -> EditOutcome: ...


def _read_fixture_bytes(crosscad_ir_dir: Path, rel_path: str, *, git_ref: str) -> bytes:
    disk_path = crosscad_ir_dir / Path(rel_path)
    if disk_path.is_file():
        return disk_path.read_bytes()
    return subprocess.check_output(
        ["git", "-C", str(crosscad_ir_dir), "show", f"{git_ref}:{rel_path}"],
    )


def load_pilot00_fixtures(
    crosscad_ir_dir: Path,
    *,
    git_ref: str = "origin/main",
) -> Pilot00Fixtures:
    """Load official Pilot 00 fixtures read-only (never modifies ``crosscad_ir_dir``)."""
    spec_raw = _read_fixture_bytes(crosscad_ir_dir, SPEC_FIXTURE_REL, git_ref=git_ref)
    plate_a_raw = _read_fixture_bytes(crosscad_ir_dir, PLATE_A_FIXTURE_REL, git_ref=git_ref)
    plate_b_raw = _read_fixture_bytes(crosscad_ir_dir, PLATE_B_FIXTURE_REL, git_ref=git_ref)

    spec = json.loads(spec_raw.decode("utf-8-sig"))
    plate_a_graph = json.loads(plate_a_raw.decode("utf-8-sig"))
    plate_b_graph = json.loads(plate_b_raw.decode("utf-8-sig"))
    sha_a = sha256_lf_bytes(plate_a_raw, normalize_lf=True)
    sha_b = sha256_lf_bytes(plate_b_raw, normalize_lf=True)

    exp_a = spec["fixtures"]["plate_a_through"]["sha256_lf"]
    exp_b = spec["fixtures"]["plate_b_blind_10mm"]["sha256_lf"]
    if sha_a != exp_a:
        raise ValueError(f"Plate A SHA-256 mismatch: expected {exp_a}, got {sha_a}")
    if sha_b != exp_b:
        raise ValueError(f"Plate B SHA-256 mismatch: expected {exp_b}, got {sha_b}")

    return Pilot00Fixtures(
        spec=spec,
        plate_a_graph=plate_a_graph,
        plate_a_sha256=sha_a,
        plate_b_graph=plate_b_graph,
        plate_b_sha256=sha_b,
    )


def _analytical_plate_metrics(
    thickness_m: float,
    *,
    is_through: bool,
    blind_depth_m: float = BLIND_HOLE_DEPTH_M,
) -> tuple[float, float, bool, float, float]:
    """Return ``(volume_mm3, surface_area_mm2, through_hole, hole_depth_m, top_wall_m)``."""
    t_mm = float(thickness_m) * 1000.0
    if is_through:
        hole_depth_mm = t_mm
        top_wall_mm = 0.0
        vol_mm3 = (PLATE_AREA_MM2 - HOLE_AREA_MM2) * t_mm
        area_mm2 = (
            2.0 * (PLATE_AREA_MM2 - HOLE_AREA_MM2)
            + 2.0 * (PLATE_W_MM + PLATE_H_MM) * t_mm
            + math.pi * HOLE_DIAMETER_MM * t_mm
        )
        through = True
    else:
        cap_mm = float(blind_depth_m) * 1000.0
        hole_depth_mm = min(cap_mm, t_mm)
        top_wall_mm = max(0.0, t_mm - cap_mm)
        through = top_wall_mm <= 1e-9
        vol_mm3 = PLATE_AREA_MM2 * t_mm - HOLE_AREA_MM2 * hole_depth_mm
        if through:
            area_mm2 = (
                2.0 * (PLATE_AREA_MM2 - HOLE_AREA_MM2)
                + 2.0 * (PLATE_W_MM + PLATE_H_MM) * t_mm
                + math.pi * HOLE_DIAMETER_MM * t_mm
            )
        else:
            # Flat-bottom hole removes bottom disk area and adds equal bottom cap area.
            area_mm2 = (
                2.0 * PLATE_AREA_MM2
                + 2.0 * (PLATE_W_MM + PLATE_H_MM) * t_mm
                + math.pi * HOLE_DIAMETER_MM * hole_depth_mm
            )
    return vol_mm3, area_mm2, through, hole_depth_mm * 1e-3, top_wall_mm * 1e-3


def derive_hole_geometry_from_inspection(
    inspection: Mapping[str, Any],
    *,
    plate_area_m2: float = PLATE_AREA_M2,
    hole_radius_m: float = HOLE_RADIUS_M,
) -> dict[str, Any]:
    """Derive thickness, hole depth, top wall, and through-hole flag from B-rep/mass props."""
    bb_mm = inspection.get("bounding_box_mm")
    if isinstance(bb_mm, Mapping) and isinstance(bb_mm.get("min"), list) and isinstance(
        bb_mm.get("max"), list
    ):
        plate_thickness_m = (float(bb_mm["max"][2]) - float(bb_mm["min"][2])) * 1e-3
    else:
        raise ValueError("inspection missing bounding_box_mm min/max for thickness derivation")

    vol_raw = inspection.get("volume_mm3")
    if vol_raw is None:
        raise ValueError("inspection missing volume_mm3 for hole depth derivation")
    volume_m3 = float(vol_raw) * 1e-9
    hole_area_m2 = math.pi * hole_radius_m * hole_radius_m
    removed_vol_m3 = plate_area_m2 * plate_thickness_m - volume_m3
    depth_from_vol_m = max(0.0, removed_vol_m3 / hole_area_m2)

    cyl_spans_m: list[float] = []
    for surf in inspection.get("surfaces") or []:
        if not isinstance(surf, Mapping):
            continue
        is_cyl = (
            surf.get("type") == 36
            or str(surf.get("surface_type") or "").upper() == "CYLINDER"
        )
        if not is_cyl:
            continue
        if isinstance(surf.get("axial_span_mm"), (int, float)):
            cyl_spans_m.append(float(surf["axial_span_mm"]) * 1e-3)
        elif (
            isinstance(surf.get("z_min_mm"), (int, float))
            and isinstance(surf.get("z_max_mm"), (int, float))
        ):
            cyl_spans_m.append((float(surf["z_max_mm"]) - float(surf["z_min_mm"])) * 1e-3)

    hole_depth_m = max(cyl_spans_m) if cyl_spans_m else depth_from_vol_m
    top_wall_m = max(0.0, plate_thickness_m - hole_depth_m)
    through_hole = top_wall_m <= 1e-5
    return {
        "plate_thickness_m": plate_thickness_m,
        "hole_depth_m": hole_depth_m,
        "hole_depth_from_volume_m": depth_from_vol_m,
        "top_wall_m": top_wall_m,
        "through_hole": through_hole,
        "volume_m3": volume_m3,
    }


def _digest_state(payload: Mapping[str, Any]) -> str:
    raw = json.dumps(dict(payload), sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


class MockPilot00Backend:
    """Pure-Python analytical simulator with separated session cache and disk store."""

    cad_version = "MOCK_CREO_10_OFFLINE"
    server_label = "MockPilot00Backend 0.1.0"

    def __init__(self) -> None:
        self._session_cache: dict[str, dict[str, Any]] = {}
        self._disk_store: dict[str, dict[str, Any]] = {}
        self._counter = 0

    def _make_snapshot(self, state: Mapping[str, Any], *, saved_reloaded: bool) -> ModelSnapshot:
        t_m = float(state["thickness_m"])
        is_through = bool(state["is_through"])
        blind_m = float(state["blind_depth_m"])
        vol_mm3, area_mm2, through, hole_depth_m, top_wall_m = _analytical_plate_metrics(
            t_m,
            is_through=is_through,
            blind_depth_m=blind_m,
        )
        inspection = {
            "volume_mm3": vol_mm3,
            "total_surface_area_mm2": area_mm2,
            "bounding_box_mm": {
                "min": [-PLATE_W_MM / 2.0, -PLATE_H_MM / 2.0, 0.0],
                "max": [PLATE_W_MM / 2.0, PLATE_H_MM / 2.0, t_m * 1000.0],
            },
            "surfaces": [
                {
                    "surface_type": "CYLINDER",
                    "type": 36,
                    "origin": [0.0, 0.0, 0.0],
                    "axis": [0.0, 0.0, 1.0],
                    "radius": HOLE_RADIUS_MM,
                    "z_min_mm": 0.0,
                    "z_max_mm": hole_depth_m * 1000.0,
                }
            ],
            "features": [
                {
                    "id": 1,
                    "name": "pad_base",
                    "dimensions": [
                        {
                            "id": 10,
                            "symbol": "d10",
                            "type": 9,
                            "value": t_m * 1000.0,
                            "editable": True,
                        }
                    ],
                }
            ],
        }
        return ModelSnapshot(
            model_id=str(state["model_id"]),
            revision=int(state["revision"]),
            file_sha256=str(state["file_sha256"]),
            volume_mm3=vol_mm3,
            surface_area_mm2=area_mm2,
            plate_thickness_m=t_m,
            through_hole=through,
            hole_depth_m=hole_depth_m,
            top_wall_m=top_wall_m,
            saved_reloaded=saved_reloaded,
            inspection=inspection,
        )

    def _persist(self, state: dict[str, Any]) -> None:
        state["file_sha256"] = _digest_state(
            {
                "model_id": state["model_id"],
                "revision": state["revision"],
                "thickness_m": state["thickness_m"],
                "is_through": state["is_through"],
                "blind_depth_m": state["blind_depth_m"],
            }
        )
        self._disk_store[state["model_id"]] = json.loads(json.dumps(state))
        self._session_cache[state["model_id"]] = json.loads(json.dumps(state))

    def build_from_ir(self, graph: Mapping[str, Any], *, model_name: str) -> ModelSnapshot:
        audit = audit_pilot00_compilation(graph)
        if audit["crosscad_ir_errors"] or audit["profile_gaps"] or not audit["profile_ok"]:
            raise ValueError(f"Offline compile failed for {model_name}: {audit}")
        cut_op = audit["cut_operations"].get("cut_hole") or {}
        pad_node = next(
            n for n in graph["nodes"] if isinstance(n, Mapping) and n.get("id") == "pad_base"
        )
        self._counter += 1
        model_id = f"{model_name}_{self._counter}"
        state = {
            "model_id": model_id,
            "revision": 1,
            "thickness_m": float(pad_node["depth"]),
            "is_through": cut_op.get("depth_type") == "through_all",
            "blind_depth_m": (
                float(cut_op["depth"]) * 1e-3 if cut_op.get("depth") is not None else 0.01
            ),
            "file_sha256": "",
        }
        self._persist(state)
        return self._make_snapshot(state, saved_reloaded=True)

    def inspect_model(self, model_id: str) -> ModelSnapshot:
        state = self._session_cache.get(model_id)
        if state is None:
            raise KeyError(f"Model {model_id!r} not loaded in session cache; call reopen_from_disk")
        return self._make_snapshot(state, saved_reloaded=True)

    def clear_session_cache(self) -> None:
        self._session_cache.clear()

    def reopen_from_disk(self, model_id: str) -> ModelSnapshot:
        if model_id not in self._disk_store:
            raise KeyError(f"Model {model_id!r} not found in disk store")
        state = json.loads(json.dumps(self._disk_store[model_id]))
        self._session_cache[model_id] = state
        return self._make_snapshot(state, saved_reloaded=True)

    def list_matching_instances(
        self, model_id: str, *, simulate_duplicate: bool = False
    ) -> list[dict[str, Any]]:
        if simulate_duplicate:
            return [
                {"model_id": model_id, "instance_path": "asm/plate_1"},
                {"model_id": model_id, "instance_path": "asm/plate_2"},
            ]
        return [{"model_id": model_id, "instance_path": "root/plate"}]

    def read_parameter_m(
        self,
        model_id: str,
        *,
        node_id: str,
        parameter: str,
        graph: Mapping[str, Any] | None = None,
    ) -> float:
        _ = (node_id, parameter, graph)
        state = self._session_cache[model_id]
        return float(state["thickness_m"])

    def simulate_human_edit_m(self, model_id: str, new_depth_m: float) -> ModelSnapshot:
        state = json.loads(json.dumps(self._disk_store[model_id]))
        state["revision"] += 1
        state["thickness_m"] = float(new_depth_m)
        self._persist(state)
        return self._make_snapshot(state, saved_reloaded=True)

    def edit_parameter_m(
        self,
        model_id: str,
        *,
        node_id: str,
        parameter: str,
        new_value_m: float,
        expected_revision: int,
        graph: Mapping[str, Any] | None = None,
        fault_mode: str | None = None,
    ) -> EditOutcome:
        _ = (node_id, parameter, graph)
        state = self._session_cache[model_id]
        if int(state["revision"]) != int(expected_revision):
            raise ValueError(
                f"Revision mismatch: expected {expected_revision}, got {state['revision']}"
            )
        if fault_mode == "regen_failed":
            return EditOutcome(
                write_called=True,
                write_call_count=1,
                regen_ok=False,
                measured_on_state="unmeasured",
                saved_reloaded=False,
                previous_file_preserved=True,
                post_snapshot=None,
            )
        if fault_mode == "regen_stale":
            stale_snap = self._make_snapshot(state, saved_reloaded=False)
            return EditOutcome(
                write_called=True,
                write_call_count=1,
                regen_ok=True,
                measured_on_state="stale_cached",
                saved_reloaded=False,
                previous_file_preserved=True,
                post_snapshot=stale_snap,
            )
        new_state = json.loads(json.dumps(state))
        new_state["revision"] += 1
        new_state["thickness_m"] = float(new_value_m)
        if fault_mode == "flatten_through_to_blind":
            new_state["is_through"] = False
            new_state["blind_depth_m"] = BLIND_HOLE_DEPTH_M
        self._persist(new_state)
        snap = self._make_snapshot(new_state, saved_reloaded=True)
        return EditOutcome(
            write_called=True,
            write_call_count=1,
            regen_ok=True,
            measured_on_state="post_reload",
            saved_reloaded=True,
            previous_file_preserved=True,
            post_snapshot=snap,
        )


def _wrap_graph_as_analysis_doc(graph: Mapping[str, Any], doc_key: str) -> dict[str, Any]:
    from creo_mechdog.crosscad.analysis_doc import _extract_parameters

    g_copy = json.loads(json.dumps(dict(graph)))
    bl = {"bbox": None, "volume_m3": None}
    params = _extract_parameters(g_copy, bl, [], executable=True)
    payload = {
        "root": doc_key,
        "documents": {
            doc_key: {
                "kind": "part",
                "geometry_kind": "part",
                "ir": {"schema_version": g_copy["schema_version"], "graph": g_copy},
                "baseline": bl,
                "parameters": params,
                "feature_map": [],
                "checks": [],
            }
        },
    }
    return {
        "schema_version": "creo-analysis/1",
        "kind": "single_file_package",
        "payload": payload,
        "integrity": {"payload_sha256": canonical_payload_sha256(payload)},
    }


class CreoMcpPilot00Backend:
    """Wave 2 live Creo 10 adapter (lazy imports only; never invoked in offline tests)."""

    cad_version = "Creo 10.0.0.0"
    server_label = "MCP_CREO_MechDog"

    @staticmethod
    def _graph_with_pad_depth(graph: Mapping[str, Any], depth_m: float) -> dict[str, Any]:
        g_copy = copy.deepcopy(dict(graph))
        for node in g_copy.get("nodes") or []:
            if isinstance(node, dict) and node.get("id") == "pad_base":
                node["depth"] = float(depth_m)
        return g_copy

    def _find_pad_base_dimension(
        self,
        inspection: Mapping[str, Any],
        *,
        expected_depth_mm: float | None = None,
    ) -> dict[str, Any] | None:
        """Locate the unique editable linear depth dimension on feature ``PAD_BASE``."""
        features = inspection.get("features") or []
        for feat in features:
            if not isinstance(feat, Mapping):
                continue
            fname = str(feat.get("label") or feat.get("name") or "")
            if fname.upper() != "PAD_BASE":
                continue
            dims = [
                d
                for d in (feat.get("dimensions") or [])
                if isinstance(d, Mapping)
                and d.get("editable") is not False
                and d.get("relation_driven") is not True
                and isinstance(d.get("value"), (int, float))
            ]
            linear_dims = [d for d in dims if d.get("type") == 9]
            pool = linear_dims if linear_dims else dims
            if len(pool) == 1:
                return dict(pool[0])
            if expected_depth_mm is not None:
                matched = [
                    d for d in pool if abs(float(d["value"]) - float(expected_depth_mm)) <= 1e-4
                ]
                if len(matched) == 1:
                    return dict(matched[0])
            # Exclude fixed sketch origin / rectangle half-extents (0, 30, 40 mm)
            # so a human-edited thickness (e.g. 18 mm) is read back uniquely without
            # assuming its new value.
            non_sketch = [
                d
                for d in pool
                if float(d["value"]) > 1e-4
                and abs(float(d["value"]) - PLATE_W_MM / 2.0) > 1e-3
                and abs(float(d["value"]) - PLATE_H_MM / 2.0) > 1e-3
            ]
            if len(non_sketch) == 1:
                return dict(non_sketch[0])
            # Fallback to the last positive linear dim (extrude depth is appended after sketch)
            pos_dims = [d for d in pool if float(d["value"]) > 1e-4]
            if pos_dims and len(pos_dims) == 1:
                return dict(pos_dims[0])
        return None

    def _extract_feature_symbols(self, inspection: Mapping[str, Any]) -> dict[str, Any]:
        dim = self._find_pad_base_dimension(inspection)
        if not dim:
            return {}
        return {
            "pad_base_dim_id": dim.get("id"),
            "pad_base_dim_symbol": dim.get("symbol"),
            "pad_base_dim_value_mm": dim.get("value"),
        }

    def _read_disk_prt_sha256(
        self,
        model_id: str,
        job_summary: Mapping[str, Any] | None = None,
    ) -> tuple[str, str, int]:
        """Return ``(part_file, sha256_hex, revision)`` verified directly against disk."""
        from creo_mechdog import generic_bridge

        info = generic_bridge.model_info(model_id)
        job_res: Mapping[str, Any] = {}
        if isinstance(job_summary, Mapping):
            raw_res = job_summary.get("result")
            if isinstance(raw_res, Mapping):
                job_res = raw_res
            elif job_summary.get("job_id"):
                manifest_path = REPO_ROOT / "jobs" / str(job_summary["job_id"]) / "job.json"
                if manifest_path.is_file():
                    man = json.loads(manifest_path.read_text(encoding="utf-8"))
                    if isinstance(man.get("result"), Mapping):
                        job_res = man["result"]
        part_file = info.get("part_file") or job_res.get("part_file")
        if not isinstance(part_file, str) or not Path(part_file).is_file():
            raise RuntimeError(f"Saved .prt file missing for model {model_id}: {part_file!r}")
        disk_sha = hashlib.sha256(Path(part_file).read_bytes()).hexdigest()
        recorded_info_sha = info.get("part_sha256")
        if isinstance(recorded_info_sha, str) and recorded_info_sha != disk_sha:
            raise RuntimeError(
                f"Disk .prt SHA-256 mismatch vs model.json for {model_id}: "
                f"disk={disk_sha}, model.json={recorded_info_sha}"
            )
        recorded_job_sha = job_res.get("sha256")
        if isinstance(recorded_job_sha, str) and recorded_job_sha != disk_sha:
            raise RuntimeError(
                f"Disk .prt SHA-256 mismatch vs job.json for {model_id}: "
                f"disk={disk_sha}, job.json={recorded_job_sha}"
            )
        rev = int(info.get("revision") or 0)
        if rev <= 0 and isinstance(job_summary, Mapping) and job_summary.get("revision"):
            rev = int(job_summary["revision"])
        if rev <= 0:
            raise RuntimeError(f"Missing valid revision for model {model_id}: {info}")
        return part_file, disk_sha, rev

    def _verify_saved_reloaded(self, job_summary: Mapping[str, Any]) -> None:
        job_res = job_summary.get("result")
        if not isinstance(job_res, Mapping) and job_summary.get("job_id"):
            manifest_path = REPO_ROOT / "jobs" / str(job_summary["job_id"]) / "job.json"
            if manifest_path.is_file():
                man = json.loads(manifest_path.read_text(encoding="utf-8"))
                job_res = man.get("result") if isinstance(man.get("result"), Mapping) else {}
        if isinstance(job_res, Mapping) and job_res.get("saved_file_reloaded_and_verified") is not True:
            raise RuntimeError(
                f"Job {job_summary.get('job_id')} missing saved_file_reloaded_and_verified=true: "
                f"{job_res.get('saved_file_reloaded_and_verified')!r}"
            )

    def _run_blind_hole_z_check(
        self,
        probe: Mapping[str, Any],
        *,
        model_id: str,
        revision: int,
        base_z_mm: float,
        top_z_mm: float,
        intervals_world_z_mm: list[list[float]],
    ) -> dict[str, Any]:
        """Run ``creo_mechdog.blind_hole_check.check_blind_hole_z`` on the real +Z probe."""
        if top_z_mm - base_z_mm <= 10.1:
            return {
                "status": "SKIPPED",
                "code": "NO_CAP_AT_INITIAL_THICKNESS",
                "raw_intervals_z_mm": intervals_world_z_mm,
            }
        if not intervals_world_z_mm:
            raw_check = check_blind_hole_z(
                dict(probe),
                model_id=model_id,
                revision=revision,
                xy_mm=(0.0, 0.0),
                base_z_mm=base_z_mm,
                top_z_mm=top_z_mm,
                depth_mm=10.0,
                tolerance_mm=0.05,
            )
            return {
                "mode": "raw_through_check",
                "status": raw_check["status"],
                "code": raw_check["code"],
                "actual_z_mm": raw_check["actual_z_mm"],
                "expected_z_mm": raw_check["expected_z_mm"],
            }
        # Plate B / Guard 04 blind cut starts at z=0 cutting +Z, so the solid cap lies on
        # [10.0, T]. Reflect Z around top_z_mm preserving exact probe invariants to check
        # the 10 mm flat-bottom blind depth with check_blind_hole_z.
        origin_z = -5.0
        reflected_spans = sorted(
            [[top_z_mm - b, top_z_mm - a] for a, b in intervals_world_z_mm],
            key=lambda s: s[0],
        )
        reflected_offsets = [[s - origin_z, e - origin_z] for s, e in reflected_spans]
        reflected_probe = dict(probe)
        reflected_probe["results"] = [
            {
                "point_mm": [0.0, 0.0, origin_z],
                "interval_origin_mm": [0.0, 0.0, origin_z],
                "on_boundary": False,
                "direction_query_code": 0,
                "ray_query_code": 0,
                "ray_hits_mm": [v for pair in reflected_offsets for v in pair],
                "material_intervals_mm": reflected_offsets,
                "material_intervals_world_mm": [
                    {"start_mm": [0.0, 0.0, s], "end_mm": [0.0, 0.0, e]}
                    for s, e in reflected_spans
                ],
            }
        ]
        bh = check_blind_hole_z(
            reflected_probe,
            model_id=model_id,
            revision=revision,
            xy_mm=(0.0, 0.0),
            base_z_mm=base_z_mm,
            top_z_mm=top_z_mm,
            depth_mm=10.0,
            tolerance_mm=0.05,
        )
        return {
            "mode": "z_reflected_bottom_up_blind_check",
            "status": bh["status"],
            "code": bh["code"],
            "actual_z_mm": bh["actual_z_mm"],
            "expected_z_mm": bh["expected_z_mm"],
            "raw_intervals_z_mm": intervals_world_z_mm,
        }

    def __init__(self) -> None:
        from version import VERSION

        self.cad_version = "Creo 10.0.0.0"
        self.server_label = f"MCP_CREO_MechDog {VERSION}"
        self._cached_selectors: dict[str, dict[str, Any]] = {}
        self._last_build_res: dict[str, Any] = {}
        self._startup_verified = False

    def _ensure_ready(self) -> None:
        if self._startup_verified:
            return
        import asyncio

        from creo_mechdog import server

        st = asyncio.run(server.creo_startup_status(retry=True, detail="compact"))
        deadline = time.monotonic() + 120.0
        transient_states = {"checking", "waiting_for_connection", "starting", "building", "probing"}
        while True:
            state = st.get("state") or st.get("status")
            print(
                f"[live] creo_startup_status: state={state} connected={st.get('connected')}",
                file=sys.stderr,
                flush=True,
            )
            if state == "ready" or st.get("connected") is True:
                self._startup_verified = True
                return
            is_transient = state in transient_states or st.get("coordinator_running") is True
            if not is_transient or time.monotonic() >= deadline:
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

    def _snapshot_from_model(
        self,
        model_id: str,
        revision: int,
        file_sha256: str,
        part_file: str,
        *,
        saved_reloaded: bool,
    ) -> ModelSnapshot:
        import asyncio

        from creo_mechdog import generic_bridge, model_queries, server

        mp_raw = asyncio.run(server.creo_get_mass_properties(model_id=model_id))
        mp = mp_raw.get("mass_properties", mp_raw) if isinstance(mp_raw, dict) else {}
        model = generic_bridge.model_info(model_id)
        full = model_queries.full_inspection_of_model(model) or {}
        if "volume_mm3" not in full and "volume_mm3" in mp:
            full["volume_mm3"] = mp["volume_mm3"]
        if "total_surface_area_mm2" not in full and "surface_area_mm2" in mp:
            full["total_surface_area_mm2"] = mp["surface_area_mm2"]
        geom = derive_hole_geometry_from_inspection(full)

        bb_mm = full["bounding_box_mm"]
        base_z_mm = float(bb_mm["min"][2])
        top_z_mm = float(bb_mm["max"][2])
        plate_thickness_mm = top_z_mm - base_z_mm

        probe = asyncio.run(
            server.creo_probe_points(
                model_id=model_id,
                points=[[0.0, 0.0, base_z_mm - 5.0]],
                direction=[0.0, 0.0, 1.0],
            )
        )
        results = probe.get("results") or []
        row0 = results[0] if results and isinstance(results[0], Mapping) else {}
        intervals_world = row0.get("material_intervals_world_mm") or []
        intervals_world_z_mm = [
            [float(iv["start_mm"][2]), float(iv["end_mm"][2])]
            for iv in intervals_world
            if isinstance(iv, Mapping)
            and isinstance(iv.get("start_mm"), list)
            and isinstance(iv.get("end_mm"), list)
        ]

        # Independent hole topology verdict from +Z ray probe at hole centerline (0, 0)
        if not intervals_world_z_mm:
            probe_through = True
            probe_hole_depth_m = plate_thickness_mm * 1e-3
            probe_top_wall_m = 0.0
        else:
            first_start_z = intervals_world_z_mm[0][0]
            last_end_z = intervals_world_z_mm[-1][1]
            probe_through = False
            probe_hole_depth_m = max(0.0, first_start_z - base_z_mm) * 1e-3
            probe_top_wall_m = max(0.0, last_end_z - first_start_z) * 1e-3

        # Cross-check ray probe against B-rep/mass-properties derivation
        if probe_through != bool(geom["through_hole"]):
            raise RuntimeError(
                f"Through-hole mismatch between ray probe ({probe_through}) and "
                f"inspection ({geom['through_hole']}) on {model_id}"
            )
        if abs(probe_hole_depth_m - float(geom["hole_depth_m"])) > 1e-4:
            raise RuntimeError(
                f"Hole depth mismatch between ray probe ({probe_hole_depth_m:.6f} m) and "
                f"inspection ({geom['hole_depth_m']:.6f} m) on {model_id}"
            )

        bh_check = self._run_blind_hole_z_check(
            probe,
            model_id=model_id,
            revision=revision,
            base_z_mm=base_z_mm,
            top_z_mm=top_z_mm,
            intervals_world_z_mm=intervals_world_z_mm,
        )

        return ModelSnapshot(
            model_id=model_id,
            revision=revision,
            file_sha256=file_sha256,
            volume_mm3=float(full["volume_mm3"]),
            surface_area_mm2=float(full.get("total_surface_area_mm2") or 0.0),
            plate_thickness_m=float(geom["plate_thickness_m"]),
            through_hole=probe_through,
            hole_depth_m=probe_hole_depth_m,
            top_wall_m=probe_top_wall_m,
            saved_reloaded=saved_reloaded,
            inspection=dict(full),
            probe_intervals_world_z_mm=intervals_world_z_mm,
            blind_hole_check=bh_check,
            part_file=part_file,
            feature_symbols=self._extract_feature_symbols(full),
        )

    def build_from_ir(self, graph: Mapping[str, Any], *, model_name: str) -> ModelSnapshot:
        import asyncio

        from creo_mechdog import server

        self._ensure_ready()
        print(f"[live] build_from_ir: {model_name}", file=sys.stderr, flush=True)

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
        if hasattr(sub, "structured_content") and isinstance(sub.structured_content, dict):
            res = sub.structured_content
        elif isinstance(sub, dict) and sub.get("job_id") and sub.get("status") in (
            "queued",
            "running",
        ):
            res = self._poll(server, asyncio, str(sub["job_id"]))
        else:
            res = dict(sub)
        if res.get("status") != "succeeded":
            raise RuntimeError(f"creo_execute_ir failed for {model_name}: {res}")
        self._verify_saved_reloaded(res)
        model_id = str(res["model_id"])
        part_file, disk_sha, rev = self._read_disk_prt_sha256(model_id, res)
        return self._snapshot_from_model(
            model_id, rev, disk_sha, part_file, saved_reloaded=True
        )

    def inspect_model(self, model_id: str) -> ModelSnapshot:
        part_file, disk_sha, rev = self._read_disk_prt_sha256(model_id)
        return self._snapshot_from_model(
            model_id, rev, disk_sha, part_file, saved_reloaded=True
        )

    def clear_session_cache(self) -> None:
        # Clear all Python-side cached selectors/handles so Step 2 recovers strictly from
        # disk (model.json + .prt SHA-256) and Step 1's receipt.
        self._cached_selectors.clear()
        self._last_build_res.clear()

    def reopen_from_disk(self, model_id: str) -> ModelSnapshot:
        return self.inspect_model(model_id)

    def list_matching_instances(
        self, model_id: str, *, simulate_duplicate: bool = False
    ) -> list[dict[str, Any]]:
        if simulate_duplicate:
            return [
                {"model_id": model_id, "instance_path": "asm/plate_1"},
                {"model_id": model_id, "instance_path": "asm/plate_2"},
            ]
        return [{"model_id": model_id, "instance_path": "root/plate"}]

    def read_parameter_m(
        self,
        model_id: str,
        *,
        node_id: str,
        parameter: str,
        graph: Mapping[str, Any] | None = None,
    ) -> float:
        _ = (node_id, parameter, graph)
        snap = self.inspect_model(model_id)
        dim = self._find_pad_base_dimension(snap.inspection)
        if dim is None or not isinstance(dim.get("value"), (int, float)):
            raise RuntimeError(f"Could not read pad_base depth dimension on {model_id}")
        return float(dim["value"]) * 1e-3

    def _resolve_pad_base_selector(
        self,
        model_id: str,
        expected_revision: int,
        snap: ModelSnapshot,
        graph: Mapping[str, Any] | None,
    ) -> tuple[dict[str, Any], str | None]:
        dim = self._find_pad_base_dimension(snap.inspection)
        if graph is not None and dim is not None and isinstance(dim.get("value"), (int, float)):
            cur_depth_m = float(dim["value"]) * 1e-3
            adj_graph = self._graph_with_pad_depth(graph, cur_depth_m)
            doc = _wrap_graph_as_analysis_doc(adj_graph, "pilot00")
            comp = compile_sw_graph(adj_graph)
            n2l = {k: list(v) for k, v in comp.node_to_labels.items()}
            resolved = resolve_rebuilt_parameter_target(
                doc,
                "pad_base_depth",
                {"model_id": model_id, "revision": snap.revision, "inspection": snap.inspection},
                node_to_labels=n2l,
                expected_model_id=model_id,
                expected_revision=expected_revision,
            )
            if resolved.get("ok"):
                sel = dict(resolved["dimension_selector"])
                sym = dim.get("symbol") or sel.get("symbol")
                return sel, (str(sym) if sym else None)
        if dim is not None and isinstance(dim.get("id"), int):
            sym = dim.get("symbol")
            owner = dim.get("owner_feature_name") or "PAD_BASE"
            sel = {
                "id": int(dim["id"]),
                "expected_value": float(dim["value"]),
                "expected_owner": str(owner),
            }
            if isinstance(sym, str) and sym.strip():
                sel["expected_symbol"] = sym.strip()
            return sel, (str(sym) if sym else None)
        raise RuntimeError(f"Failed to uniquely resolve pad_base.depth selector on {model_id}")

    def edit_parameter_m(
        self,
        model_id: str,
        *,
        node_id: str,
        parameter: str,
        new_value_m: float,
        expected_revision: int,
        graph: Mapping[str, Any] | None = None,
        fault_mode: str | None = None,
    ) -> EditOutcome:
        import asyncio

        from creo_mechdog import server

        _ = (node_id, parameter)
        print(
            f"[live] edit_parameter_m: model={model_id} rev={expected_revision} "
            f"val={new_value_m} fault={fault_mode}",
            file=sys.stderr,
            flush=True,
        )
        snap0 = self.inspect_model(model_id)
        sel, sym = self._resolve_pad_base_selector(model_id, expected_revision, snap0, graph)

        if fault_mode == "regen_failed":
            sha_before = snap0.file_sha256
            invalid_val_m = 0.0
            sel_bad = dict(sel)
            sel_bad["value"] = invalid_val_m * 1000.0
            diags: list[str] = []
            try:
                res = asyncio.run(
                    server.creo_set_dimensions(
                        model_id=model_id,
                        expected_revision=expected_revision,
                        values=[sel_bad],
                        verify_mode="final_reload",
                    )
                )
                if isinstance(res, dict) and res.get("job_id") and res.get("status") in (
                    "queued",
                    "running",
                ):
                    res = self._poll(server, asyncio, str(res["job_id"]))
                if isinstance(res, dict) and res.get("status") == "succeeded":
                    raise RuntimeError(
                        f"Expected Creo regen failure for depth={invalid_val_m} m, but succeeded: {res}"
                    )
                msg = (
                    (res.get("message") or res.get("error") or str(res))
                    if isinstance(res, dict)
                    else str(res)
                )
                diags.append(
                    f"creo_set_dimensions(pad_base={invalid_val_m * 1000.0:.3f} mm) failed as expected: {msg}"
                )
            except Exception as exc:
                if "Expected Creo regen failure" in str(exc):
                    raise
                diags.append(
                    f"creo_set_dimensions(pad_base={invalid_val_m * 1000.0:.3f} mm) raised as expected: {exc}"
                )

            _, sha_after, _ = self._read_disk_prt_sha256(model_id)
            preserved = sha_after == sha_before
            if not preserved:
                raise RuntimeError(
                    f"Previous .prt file was modified after failed regen! before={sha_before} after={sha_after}"
                )
            diags.append(
                f"Previous on-disk .prt SHA-256 preserved byte-identically: {sha_after}"
            )
            return EditOutcome(
                write_called=True,
                write_call_count=1,
                regen_ok=False,
                measured_on_state="unmeasured",
                saved_reloaded=False,
                previous_file_preserved=True,
                post_snapshot=None,
                diagnostics=tuple(diags),
                dimension_symbol=sym,
                requested_value_override_m=invalid_val_m,
            )

        sel_edit = dict(sel)
        sel_edit["value"] = float(new_value_m) * 1000.0
        res = asyncio.run(
            server.creo_set_dimensions(
                model_id=model_id,
                expected_revision=expected_revision,
                values=[sel_edit],
                verify_mode="final_reload",
            )
        )
        if isinstance(res, dict) and res.get("job_id") and res.get("status") in (
            "queued",
            "running",
        ):
            res = self._poll(server, asyncio, str(res["job_id"]))
        ok = isinstance(res, dict) and res.get("status") == "succeeded"
        if not ok:
            _, sha_after, _ = self._read_disk_prt_sha256(model_id)
            return EditOutcome(
                write_called=True,
                write_call_count=1,
                regen_ok=False,
                measured_on_state="unmeasured",
                saved_reloaded=False,
                previous_file_preserved=(sha_after == snap0.file_sha256),
                post_snapshot=None,
                diagnostics=(f"creo_set_dimensions failed: {res}",),
                dimension_symbol=sym,
            )
        self._verify_saved_reloaded(res)
        part_file, disk_sha, rev = self._read_disk_prt_sha256(model_id, res)
        post = self._snapshot_from_model(
            model_id, rev, disk_sha, part_file, saved_reloaded=True
        )
        return EditOutcome(
            write_called=True,
            write_call_count=1,
            regen_ok=True,
            measured_on_state="post_reload",
            saved_reloaded=True,
            previous_file_preserved=True,
            post_snapshot=post,
            dimension_symbol=sym,
        )


def _build_main_step_receipt(
    *,
    trial_id: str,
    plate_key: str,
    fixture_rel: str,
    fixture_sha256: str,
    edit_track: str,
    step_index: int,
    previous_trial_id: str | None,
    session_cleared: bool,
    initial_snap: ModelSnapshot,
    outcome: EditOutcome,
    expected_before_m: float,
    requested_value_m: float,
    expected_metrics: Mapping[str, Any],
    feature_substitutions: list[dict[str, Any]],
    backend: Pilot00Backend,
    operator: str,
    run_at: str | None,
) -> dict[str, Any]:
    post = outcome.post_snapshot
    writable_next = (
        ["pad_base.depth"]
        if plate_key == "plate_a_through"
        else ["pad_base.depth", "cut_hole.depth"]
    )
    regen_status = (
        "failed"
        if not outcome.regen_ok
        else ("stale" if outcome.measured_on_state == "stale_cached" else "current")
    )
    expected_vol = float(expected_metrics["volume_m3"])
    expected_through = bool(expected_metrics["through_hole"])
    expected_hole_depth = float(expected_metrics["hole_depth_m"])
    expected_top_wall = float(expected_metrics["top_wall_m"])

    expected_changes = [
        {
            "name": "plate_thickness_m",
            "expected": float(requested_value_m),
            "actual": post.plate_thickness_m if post is not None else None,
            "unit": "meters",
            "tol": 1e-5,
            "passed": (
                post is not None and abs(post.plate_thickness_m - float(requested_value_m)) <= 1e-5
            ),
        },
        {
            "name": "volume_m3",
            "expected": expected_vol,
            "actual": post.volume_m3 if post is not None else None,
            "unit": "m3",
            "tol": 1e-8,
            "passed": post is not None and abs(post.volume_m3 - expected_vol) <= 1e-8,
        },
    ]
    if "surface_area_m2" in expected_metrics:
        expected_area = float(expected_metrics["surface_area_m2"])
        expected_changes.append(
            {
                "name": "surface_area_m2",
                "expected": expected_area,
                "actual": post.surface_area_m2 if post is not None else None,
                "unit": "m2",
                "tol": 1e-6,
                "passed": (
                    post is not None and abs(post.surface_area_m2 - expected_area) <= 1e-6
                ),
            }
        )
    invariants = [
        {
            "name": "through_hole",
            "expected": expected_through,
            "actual": post.through_hole if post is not None else None,
            "measured_on_state": outcome.measured_on_state,
            "passed": post is not None and post.through_hole is expected_through,
        },
        {
            "name": "hole_depth_m",
            "expected": expected_hole_depth,
            "actual": post.hole_depth_m if post is not None else None,
            "unit": "meters",
            "tol": 1e-5,
            "measured_on_state": outcome.measured_on_state,
            "passed": (
                post is not None and abs(post.hole_depth_m - expected_hole_depth) <= 1e-5
            ),
        },
        {
            "name": "top_wall_m",
            "expected": expected_top_wall,
            "actual": post.top_wall_m if post is not None else None,
            "unit": "meters",
            "tol": 1e-5,
            "measured_on_state": outcome.measured_on_state,
            "passed": post is not None and abs(post.top_wall_m - expected_top_wall) <= 1e-5,
        },
    ]
    silent_loss = bool(expected_through and post is not None and not post.through_hole)
    lost_relations = ["cut_hole:through_all_flattened_to_blind"] if silent_loss else []
    match_basis = ["node_id:pad_base", "parameter:depth"]
    if outcome.dimension_symbol:
        match_basis.append(f"creo_dim:pad_base.{outcome.dimension_symbol}")
    metrics: dict[str, Any] | None = None
    if post is not None:
        metrics = {
            "plate_thickness_m": post.plate_thickness_m,
            "volume_m3": post.volume_m3,
            "surface_area_m2": post.surface_area_m2,
            "through_hole": post.through_hole,
            "hole_depth_m": post.hole_depth_m,
            "top_wall_m": post.top_wall_m,
        }
        if post.probe_intervals_world_z_mm is not None:
            metrics["probe_intervals_world_z_mm"] = post.probe_intervals_world_z_mm
        if post.blind_hole_check is not None:
            metrics["blind_hole_check"] = post.blind_hole_check
    return build_edit_trial_receipt(
        trial_id=trial_id,
        case_id=f"pilot_00_ab_hole_plate:{plate_key}",
        trial_kind="main_edit",
        edit_track=edit_track,
        source_cad="hand_authored",
        cad_version=backend.cad_version,
        server_label=backend.server_label,
        fixture_path=fixture_rel,
        fixture_sha256=fixture_sha256,
        initial_target_file_sha256=initial_snap.file_sha256,
        step_index=step_index,
        previous_trial_id=previous_trial_id,
        session_cleared=session_cleared,
        edit_request={
            "target_node_id": "pad_base",
            "parameter": "depth",
            "expected_before": float(expected_before_m),
            "requested_value": float(requested_value_m),
            "unit": "meters",
            "allowed_write_scope": ["pad_base.depth"],
            "instance_path": None,
            "binding_mode": "literal",
        },
        targeting={
            "anchor_state": "current",
            "candidate_count": 1,
            "match_basis": match_basis,
            "witness": {
                "point": [0.0, 0.0, float(expected_before_m)],
                "direction": [0.0, 0.0, 1.0],
            },
            "unresolved_reason": None,
            "readback_before": float(initial_snap.plate_thickness_m),
        },
        native_write={
            "write_called": outcome.write_called,
            "write_call_count": outcome.write_call_count,
            "regen_status": regen_status,
            "saved_reloaded": outcome.saved_reloaded,
            "post_edit_target_file_sha256": post.file_sha256 if post is not None else None,
            "previous_file_preserved": outcome.previous_file_preserved,
        },
        dependency_audit={
            "feature_substitutions": feature_substitutions,
            "expected_changes": expected_changes,
            "invariants": invariants,
            "lost_relations": lost_relations,
            "writable_next": writable_next,
            "issue_class": "B_adapter_codec" if silent_loss else None,
        },
        silent_loss_detected=silent_loss,
        operator=operator,
        run_at=run_at,
        metrics=metrics,
    )


def run_pilot00_suite(
    backend: Pilot00Backend,
    fixtures: Pilot00Fixtures,
    out_dir: Path,
    *,
    operator: str | None = None,
    guard03_mode: str | None = None,
    run_at: str | None = None,
) -> dict[str, Any]:
    """Execute Pilot 00 Steps 0..2 and Guards 01..04, writing ONLY 8 ``.trial.json`` files."""
    is_live = isinstance(backend, CreoMcpPilot00Backend)
    eff_operator = operator or (
        "MCP_CREO_MechDog:creo10-live" if is_live else "creo-pilot00-runner"
    )
    eff_guard03_mode = guard03_mode or ("failed" if is_live else "stale")
    if eff_guard03_mode not in ("stale", "failed"):
        raise ValueError(f"guard03_mode must be 'stale' or 'failed', got {eff_guard03_mode!r}")

    out_dir.mkdir(parents=True, exist_ok=True)
    tag = str(int(time.time()))[-6:]

    audit_a = audit_pilot00_compilation(fixtures.plate_a_graph)
    audit_b = audit_pilot00_compilation(fixtures.plate_b_graph)
    if not audit_a["through_all_preserved"]:
        raise RuntimeError(f"Plate A through_all unexpectedly flattened: {audit_a}")

    step1_spec = fixtures.spec["edit_sequence"][1]
    step2_spec = fixtures.spec["edit_sequence"][2]

    # Step 0: build initial 10 mm plates
    snap_a0 = backend.build_from_ir(fixtures.plate_a_graph, model_name=f"p00_a_{tag}")
    snap_b0 = backend.build_from_ir(fixtures.plate_b_graph, model_name=f"p00_b_{tag}")

    # Step 1: in_place_l4 edit 0.01 -> 0.02 m
    out_a1 = backend.edit_parameter_m(
        snap_a0.model_id,
        node_id="pad_base",
        parameter="depth",
        new_value_m=float(step1_spec["requested_value_m"]),
        expected_revision=snap_a0.revision,
        graph=fixtures.plate_a_graph,
    )
    out_b1 = backend.edit_parameter_m(
        snap_b0.model_id,
        node_id="pad_base",
        parameter="depth",
        new_value_m=float(step1_spec["requested_value_m"]),
        expected_revision=snap_b0.revision,
        graph=fixtures.plate_b_graph,
    )
    r_a1 = _build_main_step_receipt(
        trial_id="creo-pilot00-plate-a-step1",
        plate_key="plate_a_through",
        fixture_rel=PLATE_A_FIXTURE_REL,
        fixture_sha256=fixtures.plate_a_sha256,
        edit_track="in_place_l4",
        step_index=1,
        previous_trial_id=None,
        session_cleared=True,
        initial_snap=snap_a0,
        outcome=out_a1,
        expected_before_m=float(step1_spec["expected_before_m"]),
        requested_value_m=float(step1_spec["requested_value_m"]),
        expected_metrics=step1_spec["plate_a"],
        feature_substitutions=audit_a["feature_substitutions"],
        backend=backend,
        operator=eff_operator,
        run_at=run_at,
    )
    r_b1 = _build_main_step_receipt(
        trial_id="creo-pilot00-plate-b-step1",
        plate_key="plate_b_blind_10mm",
        fixture_rel=PLATE_B_FIXTURE_REL,
        fixture_sha256=fixtures.plate_b_sha256,
        edit_track="in_place_l4",
        step_index=1,
        previous_trial_id=None,
        session_cleared=True,
        initial_snap=snap_b0,
        outcome=out_b1,
        expected_before_m=float(step1_spec["expected_before_m"]),
        requested_value_m=float(step1_spec["requested_value_m"]),
        expected_metrics=step1_spec["plate_b"],
        feature_substitutions=audit_b["feature_substitutions"],
        backend=backend,
        operator=eff_operator,
        run_at=run_at,
    )

    # Clear session cache explicitly and recover Step 2 strictly from disk + Step 1 receipts
    backend.clear_session_cache()
    snap_a1_reopened = backend.reopen_from_disk(snap_a0.model_id)
    snap_b1_reopened = backend.reopen_from_disk(snap_b0.model_id)
    ctx_a2 = recover_stateless_edit_context(
        r_a1,
        reloaded_target_file_sha256=snap_a1_reopened.file_sha256,
        session_cleared=True,
    )
    ctx_b2 = recover_stateless_edit_context(
        r_b1,
        reloaded_target_file_sha256=snap_b1_reopened.file_sha256,
        session_cleared=True,
    )
    if not ctx_a2["reloaded_sha_matches_previous"]:
        raise RuntimeError(
            f"Plate A SHA-256 chain broken between Step 1 and Step 2: {ctx_a2}"
        )
    if not ctx_b2["reloaded_sha_matches_previous"]:
        raise RuntimeError(
            f"Plate B SHA-256 chain broken between Step 1 and Step 2: {ctx_b2}"
        )

    # Step 2: ai_stateless_second_edit 0.02 -> 0.015 m
    out_a2 = backend.edit_parameter_m(
        snap_a1_reopened.model_id,
        node_id="pad_base",
        parameter="depth",
        new_value_m=float(step2_spec["requested_value_m"]),
        expected_revision=snap_a1_reopened.revision,
        graph=fixtures.plate_a_graph,
    )
    out_b2 = backend.edit_parameter_m(
        snap_b1_reopened.model_id,
        node_id="pad_base",
        parameter="depth",
        new_value_m=float(step2_spec["requested_value_m"]),
        expected_revision=snap_b1_reopened.revision,
        graph=fixtures.plate_b_graph,
    )
    r_a2 = _build_main_step_receipt(
        trial_id="creo-pilot00-plate-a-step2",
        plate_key="plate_a_through",
        fixture_rel=PLATE_A_FIXTURE_REL,
        fixture_sha256=fixtures.plate_a_sha256,
        edit_track="ai_stateless_second_edit",
        step_index=ctx_a2["step_index"],
        previous_trial_id=ctx_a2["previous_trial_id"],
        session_cleared=ctx_a2["session_cleared"],
        initial_snap=snap_a1_reopened,
        outcome=out_a2,
        expected_before_m=float(ctx_a2["expected_before"]),
        requested_value_m=float(step2_spec["requested_value_m"]),
        expected_metrics=step2_spec["plate_a"],
        feature_substitutions=audit_a["feature_substitutions"],
        backend=backend,
        operator=eff_operator,
        run_at=run_at,
    )
    r_b2 = _build_main_step_receipt(
        trial_id="creo-pilot00-plate-b-step2",
        plate_key="plate_b_blind_10mm",
        fixture_rel=PLATE_B_FIXTURE_REL,
        fixture_sha256=fixtures.plate_b_sha256,
        edit_track="ai_stateless_second_edit",
        step_index=ctx_b2["step_index"],
        previous_trial_id=ctx_b2["previous_trial_id"],
        session_cleared=ctx_b2["session_cleared"],
        initial_snap=snap_b1_reopened,
        outcome=out_b2,
        expected_before_m=float(ctx_b2["expected_before"]),
        requested_value_m=float(step2_spec["requested_value_m"]),
        expected_metrics=step2_spec["plate_b"],
        feature_substitutions=audit_b["feature_substitutions"],
        backend=backend,
        operator=eff_operator,
        run_at=run_at,
    )

    # Guard 01: ambiguous duplicate instances without instance_path
    g1_snap = backend.build_from_ir(fixtures.plate_b_graph, model_name=f"p00_g1_{tag}")
    g1_candidates = backend.list_matching_instances(g1_snap.model_id, simulate_duplicate=True)
    r_g1 = build_guard_01_receipt(
        trial_id="creo-pilot00-guard-01-ambiguous-instance",
        fixture_path=PLATE_B_FIXTURE_REL,
        fixture_sha256=fixtures.plate_b_sha256,
        initial_target_file_sha256=g1_snap.file_sha256,
        candidates=g1_candidates,
        cad_version=backend.cad_version,
        server_label=backend.server_label,
        operator=eff_operator,
        feature_substitutions=audit_b["feature_substitutions"],
        run_at=run_at,
    )

    # Guard 02: human edit conflict (0.018 m vs expected 0.020 m)
    g2_snap = backend.build_from_ir(fixtures.plate_b_graph, model_name=f"p00_g2_{tag}")
    if isinstance(backend, MockPilot00Backend):
        g2_snap = backend.simulate_human_edit_m(g2_snap.model_id, 0.018)
        g2_readback = backend.read_parameter_m(
            g2_snap.model_id, node_id="pad_base", parameter="depth"
        )
        g2_sym = None
    else:
        g2_human_out = backend.edit_parameter_m(
            g2_snap.model_id,
            node_id="pad_base",
            parameter="depth",
            new_value_m=0.018,
            expected_revision=g2_snap.revision,
            graph=fixtures.plate_b_graph,
        )
        assert g2_human_out.post_snapshot is not None
        g2_snap = g2_human_out.post_snapshot
        g2_sym = g2_human_out.dimension_symbol
        backend.clear_session_cache()
        g2_sha_before = g2_snap.file_sha256
        g2_readback = backend.read_parameter_m(
            g2_snap.model_id, node_id="pad_base", parameter="depth", graph=fixtures.plate_b_graph
        )
        g2_recheck = backend.inspect_model(g2_snap.model_id)
        if g2_recheck.file_sha256 != g2_sha_before:
            raise RuntimeError("Guard 02 readback unexpectedly mutated disk file")
    g2_match_basis = ["node_id:pad_base", "parameter:depth"]
    if g2_sym:
        g2_match_basis.append(f"creo_dim:pad_base.{g2_sym}")
    r_g2 = build_guard_02_receipt(
        trial_id="creo-pilot00-guard-02-human-edit-conflict-18mm",
        previous_trial_id=r_b1["trial_id"],
        fixture_path=PLATE_B_FIXTURE_REL,
        fixture_sha256=fixtures.plate_b_sha256,
        initial_target_file_sha256=g2_snap.file_sha256,
        expected_before_m=0.02,
        readback_before_m=g2_readback,
        requested_value_m=0.015,
        cad_version=backend.cad_version,
        server_label=backend.server_label,
        operator=eff_operator,
        feature_substitutions=audit_b["feature_substitutions"],
        run_at=run_at,
        match_basis=g2_match_basis,
        witness={"point": [0.0, 0.0, g2_readback], "direction": [0.0, 0.0, 1.0]},
        metrics={
            "plate_thickness_m": g2_snap.plate_thickness_m,
            "volume_m3": g2_snap.volume_m3,
            "surface_area_m2": g2_snap.surface_area_m2,
            "through_hole": g2_snap.through_hole,
            "hole_depth_m": g2_snap.hole_depth_m,
            "top_wall_m": g2_snap.top_wall_m,
        },
        notes=(
            "Guard 02: live human edit to 18 mm detected via readback_before vs expected 20 mm; "
            "write refused and disk .prt preserved byte-identically."
            if is_live
            else "Guard 02: refused to overwrite human modification detected via readback_before."
        ),
    )

    # Guard 03: stale cached measurement or real failed regen
    g3_snap = backend.build_from_ir(fixtures.plate_b_graph, model_name=f"p00_g3_{tag}")
    g3_fault = "regen_stale" if eff_guard03_mode == "stale" else "regen_failed"
    g3_out = backend.edit_parameter_m(
        g3_snap.model_id,
        node_id="pad_base",
        parameter="depth",
        new_value_m=0.02,
        expected_revision=g3_snap.revision,
        graph=fixtures.plate_b_graph,
        fault_mode=g3_fault,
    )
    g3_match_basis = ["node_id:pad_base", "parameter:depth"]
    if g3_out.dimension_symbol:
        g3_match_basis.append(f"creo_dim:pad_base.{g3_out.dimension_symbol}")
    r_g3 = build_guard_03_receipt(
        trial_id="creo-pilot00-guard-03-stale-or-failed-regen",
        fixture_path=PLATE_B_FIXTURE_REL,
        fixture_sha256=fixtures.plate_b_sha256,
        initial_target_file_sha256=g3_snap.file_sha256,
        regen_ok=g3_out.regen_ok,
        measured_on_state=g3_out.measured_on_state,
        volume_before_m3=g3_snap.volume_m3,
        volume_after_m3=(
            g3_out.post_snapshot.volume_m3 if g3_out.post_snapshot is not None else None
        ),
        expected_volume_after_m3=float(step1_spec["plate_b"]["volume_m3"]),
        previous_file_preserved=g3_out.previous_file_preserved,
        cad_version=backend.cad_version,
        server_label=backend.server_label,
        operator=eff_operator,
        feature_substitutions=audit_b["feature_substitutions"],
        run_at=run_at,
        requested_value_m=(
            g3_out.requested_value_override_m
            if g3_out.requested_value_override_m is not None
            else 0.02
        ),
        match_basis=g3_match_basis,
        extra_diagnostics=g3_out.diagnostics,
        notes=(
            "Guard 03: live invalid pad_base depth (0.0 mm) failed regen cleanly; "
            "previous on-disk .prt SHA-256 preserved byte-identically."
            if is_live
            else "Guard 03: failed or stale regen quarantined while preserving previous file."
        ),
    )

    # Guard 04: plate_a through_all silently flattened to blind=10 mm (real fault injection on live)
    if is_live:
        faulty_plate_a = copy.deepcopy(fixtures.plate_a_graph)
        for node in faulty_plate_a.get("nodes") or []:
            if isinstance(node, dict) and node.get("id") == "cut_hole":
                node["end"] = "blind"
                node["depth"] = BLIND_HOLE_DEPTH_M
        g4_snap = backend.build_from_ir(faulty_plate_a, model_name=f"p00_g4_{tag}")
        g4_out = backend.edit_parameter_m(
            g4_snap.model_id,
            node_id="pad_base",
            parameter="depth",
            new_value_m=0.02,
            expected_revision=g4_snap.revision,
            graph=faulty_plate_a,
        )
        g4_subs = [
            {
                "source_node_id": "cut_hole",
                "source_type": "extrude",
                "target_op": "cut_hole (depth_type=blind depth=10 mm; simulated faulty lowering)",
                "valid_edit_domain": "plate_thickness <= 0.01 m",
                "breaks_on": "plate_thickness > 0.01 m (leaves blind floor instead of through_all)",
            }
        ]
    else:
        g4_snap = backend.build_from_ir(fixtures.plate_a_graph, model_name=f"p00_g4_{tag}")
        g4_out = backend.edit_parameter_m(
            g4_snap.model_id,
            node_id="pad_base",
            parameter="depth",
            new_value_m=0.02,
            expected_revision=g4_snap.revision,
            graph=fixtures.plate_a_graph,
            fault_mode="flatten_through_to_blind",
        )
        g4_subs = audit_a["feature_substitutions"]
    assert g4_out.post_snapshot is not None
    g4_post = g4_out.post_snapshot
    g4_match_basis = ["node_id:pad_base", "parameter:depth"]
    if g4_out.dimension_symbol:
        g4_match_basis.append(f"creo_dim:pad_base.{g4_out.dimension_symbol}")
    g4_metrics: dict[str, Any] = {
        "plate_thickness_m": g4_post.plate_thickness_m,
        "volume_m3": g4_post.volume_m3,
        "expected_through_volume_m3": float(step1_spec["plate_a"]["volume_m3"]),
        "volume_excess_m3": g4_post.volume_m3 - float(step1_spec["plate_a"]["volume_m3"]),
        "through_hole": g4_post.through_hole,
        "hole_depth_m": g4_post.hole_depth_m,
        "top_wall_m": g4_post.top_wall_m,
    }
    if g4_post.probe_intervals_world_z_mm is not None:
        g4_metrics["probe_intervals_world_z_mm"] = g4_post.probe_intervals_world_z_mm
    if g4_post.blind_hole_check is not None:
        g4_metrics["blind_hole_check"] = g4_post.blind_hole_check
    g4_extra_diags = (
        (
            f"SilentLoss caught post-reload: volume={g4_post.volume_m3:.12e} m3 vs expected "
            f"through_all {float(step1_spec['plate_a']['volume_m3']):.12e} m3 "
            f"(+{(g4_post.volume_m3 - float(step1_spec['plate_a']['volume_m3'])) * 1e9:.4f} mm3).",
        )
        if is_live
        else ()
    )
    r_g4 = build_guard_04_receipt(
        trial_id="creo-pilot00-guard-04-through-flattened-to-blind",
        fixture_path=PLATE_A_FIXTURE_REL,
        fixture_sha256=fixtures.plate_a_sha256,
        initial_target_file_sha256=g4_snap.file_sha256,
        post_edit_target_file_sha256=g4_post.file_sha256,
        plate_thickness_m=0.02,
        expected_volume_m3=float(step1_spec["plate_a"]["volume_m3"]),
        actual_volume_m3=g4_post.volume_m3,
        measured_through_hole=g4_post.through_hole,
        measured_hole_depth_m=g4_post.hole_depth_m,
        measured_top_wall_m=g4_post.top_wall_m,
        cad_version=backend.cad_version,
        server_label=backend.server_label,
        operator=eff_operator,
        feature_substitutions=g4_subs,
        run_at=run_at,
        match_basis=g4_match_basis,
        witness={"point": [0.0, 0.0, 0.01], "direction": [0.0, 0.0, 1.0]},
        metrics=g4_metrics,
        extra_diagnostics=g4_extra_diags,
        notes=(
            "Simulated faulty adapter flattening plate_a_through cut_hole into blind 10 mm cut; "
            "independent post-reload L4 audit (+Z ray probe & check_blind_hole_z) caught "
            "+250*pi mm3 silent loss and blocked task_satisfied."
            if is_live
            else "Guard 04: silent loss of through_all termination caught; task_satisfied blocked."
        ),
    )

    receipts = [
        ("creo_pilot00_plate_a_step1_in_place.trial.json", r_a1),
        ("creo_pilot00_plate_a_step2_stateless.trial.json", r_a2),
        ("creo_pilot00_plate_b_step1_in_place.trial.json", r_b1),
        ("creo_pilot00_plate_b_step2_stateless.trial.json", r_b2),
        ("creo_pilot00_guard_01_ambiguous_instance.trial.json", r_g1),
        ("creo_pilot00_guard_02_human_edit_conflict_18mm.trial.json", r_g2),
        ("creo_pilot00_guard_03_stale_or_failed_regen.trial.json", r_g3),
        ("creo_pilot00_guard_04_through_flattened_to_blind.trial.json", r_g4),
    ]
    written_files: list[str] = []
    for fname, rec in receipts:
        target_path = out_dir / fname
        write_edit_trial_receipt(rec, target_path)
        written_files.append(str(target_path))

    assert out_a1.post_snapshot is not None and out_b1.post_snapshot is not None
    assert out_a2.post_snapshot is not None and out_b2.post_snapshot is not None
    dv1_mm3 = out_b1.post_snapshot.volume_mm3 - out_a1.post_snapshot.volume_mm3
    dv2_mm3 = out_b2.post_snapshot.volume_mm3 - out_a2.post_snapshot.volume_mm3
    return {
        "pilot_id": "pilot_00_ab_hole_plate",
        "files_written": len(written_files),
        "paths": written_files,
        "step1": {
            "plate_a_volume_mm3": round(out_a1.post_snapshot.volume_mm3, 6),
            "plate_b_volume_mm3": round(out_b1.post_snapshot.volume_mm3, 6),
            "delta_b_minus_a_mm3": round(dv1_mm3, 6),
            "plate_a_verdict": r_a1["verdict"],
            "plate_b_verdict": r_b1["verdict"],
        },
        "step2": {
            "plate_a_volume_mm3": round(out_a2.post_snapshot.volume_mm3, 6),
            "plate_b_volume_mm3": round(out_b2.post_snapshot.volume_mm3, 6),
            "delta_b_minus_a_mm3": round(dv2_mm3, 6),
            "plate_a_verdict": r_a2["verdict"],
            "plate_b_verdict": r_b2["verdict"],
        },
        "guards": {
            "guard_01": r_g1["verdict"],
            "guard_02": r_g2["verdict"],
            "guard_03": r_g3["verdict"],
            "guard_04": r_g4["verdict"],
        },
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
        default=Path("build/pilot00_edit_trials"),
        help="Output directory receiving ONLY *.trial.json receipts",
    )
    parser.add_argument(
        "--mode",
        choices=("live", "mock"),
        default="live",
        help="Use 'mock' for offline analytical verification, 'live' for Wave 2 Creo 10",
    )
    parser.add_argument(
        "--git-ref",
        default="origin/main",
        help="Git ref used when reading fixtures read-only from --crosscad-ir-dir",
    )
    parser.add_argument(
        "--operator",
        default=None,
        help="Operator label recorded in receipts (defaults to mode-specific label)",
    )
    parser.add_argument(
        "--summary-out",
        type=Path,
        default=None,
        help="Optional path OUTSIDE --out-dir for suite summary JSON",
    )
    args = parser.parse_args(argv)
    fixtures = load_pilot00_fixtures(args.crosscad_ir_dir, git_ref=args.git_ref)
    backend: Pilot00Backend = MockPilot00Backend() if args.mode == "mock" else CreoMcpPilot00Backend()
    summary = run_pilot00_suite(
        backend,
        fixtures,
        args.out_dir,
        operator=args.operator,
    )
    if args.summary_out is not None:
        args.summary_out.parent.mkdir(parents=True, exist_ok=True)
        args.summary_out.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
