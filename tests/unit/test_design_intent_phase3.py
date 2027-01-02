"""Unit tests for FEAT-299 Phase 3: zero-residue parameter perturbation gate."""

from __future__ import annotations

import copy
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from creo_mechdog import bridge, intent_perturbation


def _setup_source_model(
    root: Path, *, verify_mode: str = "final_reload", sha_ok: bool = True
) -> tuple[str, Path, dict]:
    mid = "ab" * 16
    mdir = root / mid
    mdir.mkdir(parents=True, exist_ok=True)
    prt = mdir / "plate.prt.1"
    prt.write_bytes(b"SOURCE-PRT-BASELINE-BYTES")
    sha = hashlib.sha256(prt.read_bytes()).hexdigest()
    insp = {
        "model_type": "part",
        "has_solid": True,
        "volume_mm3": 10000.0,
        "total_surface_area_mm2": 4000.0,
        "bounding_box_mm": {"min": [-50.0, -25.0, 0.0], "max": [50.0, 25.0, 10.0]},
        "center_of_gravity": [0.0, 0.0, 5.0],
        "body_counts": {
            "with_material": 1,
            "connected_lumps": 1,
            "disconnected_lump_detected": False,
        },
        "features": [
            {
                "id": 49,
                "name": "PLATE_BODY",
                "status": 0,
                "incomplete": False,
                "dimensions": [{"id": 20, "symbol": "d20", "value": 10.0, "type": 9}],
            }
        ],
        "surfaces": [
            {
                "id": 10,
                "type": 36,
                "radius": 5.0,
                "axis": [0.0, 0.0, 1.0],
                "axis_start_mm": [0.0, 0.0, 0.0],
                "axis_end_mm": [0.0, 0.0, 10.0],
                "axis_midpoint_mm": [0.0, 0.0, 5.0],
            }
        ],
    }
    model = {
        "model_id": mid,
        "model_name": "p3_plate",
        "model_type": "part",
        "status": "ready",
        "revision": 1,
        "verify_mode": verify_mode,
        "part_file": str(prt),
        "part_sha256": sha if sha_ok else "0" * 64,
        "inspection": insp,
        "intent_card": {
            "schema_version": 1,
            "semantic_roles": {},
            "invariants": [
                {"id": "solid_ok", "kind": "single_material_solid"},
                {
                    "id": "hole_clear",
                    "kind": "through_hole_clear",
                    "params": {"xy_mm": [0.0, 0.0], "radius_mm": 5.0},
                },
            ],
        },
    }
    (mdir / "model.json").write_text(json.dumps(model), encoding="utf-8")
    return mid, mdir, model


class IntentPerturbationPhase3Tests(unittest.TestCase):
    def test_all_four_verdicts_and_rollback_verified(self) -> None:
        (bridge.ROOT / "build").mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=bridge.ROOT / "build") as tmp:
            troot = Path(tmp)
            mid, mdir, src = _setup_source_model(troot)
            tx_root = troot / "tx"

            def _mock_model_path(x: str) -> Path:
                return troot / x

            # 1. PASS
            def _exec_pass(_sm, insp, dim_id, tval, **_kw):
                aft = copy.deepcopy(insp)
                aft["features"][0]["dimensions"][0]["value"] = tval
                aft["volume_mm3"] = 1000.0 * tval
                aft["bounding_box_mm"]["max"][2] = tval
                aft["surfaces"][0]["axis_end_mm"][2] = tval
                return {"success": True, "revision": 2, "inspection": aft}

            with mock.patch(
                "creo_mechdog.intent_perturbation.generic_bridge.model_path",
                side_effect=_mock_model_path,
            ):
                r_pass = intent_perturbation.run_perturbation_gate(
                    mid,
                    [{"symbol": "d20", "delta_pct": 10.0}],
                    trial_executor=_exec_pass,
                    transaction_root=tx_root,
                )
            self.assertEqual(r_pass["overall_status"], "PASS")
            self.assertTrue(r_pass["rollback_verified"])

            # 2. BROKEN_CHILD_FEATURE
            def _exec_broken(_sm, insp, _dim_id, _tval, **_kw):
                aft = copy.deepcopy(insp)
                aft["features"][0]["status"] = 6
                return {"success": True, "revision": 2, "inspection": aft}

            with mock.patch(
                "creo_mechdog.intent_perturbation.generic_bridge.model_path",
                side_effect=_mock_model_path,
            ):
                r_brk = intent_perturbation.run_perturbation_gate(
                    mid,
                    [{"symbol": "d20", "trial_values": [12.0]}],
                    trial_executor=_exec_broken,
                    transaction_root=tx_root,
                )
            self.assertEqual(r_brk["overall_status"], "BROKEN_CHILD_FEATURE")
            self.assertTrue(r_brk["rollback_verified"])

            # 3. INVARIANT_VIOLATED (plate grows to 14, hole stays 10 -> no longer through-hole!)
            def _exec_inv(_sm, insp, _dim_id, tval, **_kw):
                aft = copy.deepcopy(insp)
                aft["features"][0]["dimensions"][0]["value"] = tval
                aft["volume_mm3"] = 1000.0 * tval
                aft["bounding_box_mm"]["max"][2] = tval
                return {"success": True, "revision": 2, "inspection": aft}

            with mock.patch(
                "creo_mechdog.intent_perturbation.generic_bridge.model_path",
                side_effect=_mock_model_path,
            ):
                r_inv = intent_perturbation.run_perturbation_gate(
                    mid,
                    [{"symbol": "d20", "trial_values": [14.0]}],
                    trial_executor=_exec_inv,
                    transaction_root=tx_root,
                )
            self.assertEqual(r_inv["overall_status"], "INVARIANT_VIOLATED")
            self.assertTrue(r_inv["rollback_verified"])

            # 4. SILENT_NOOP
            def _exec_noop(_sm, insp, _dim_id, _tval, **_kw):
                return {"success": True, "revision": 2, "inspection": copy.deepcopy(insp)}

            with mock.patch(
                "creo_mechdog.intent_perturbation.generic_bridge.model_path",
                side_effect=_mock_model_path,
            ):
                r_noop = intent_perturbation.run_perturbation_gate(
                    mid,
                    [{"symbol": "d20", "trial_values": [12.0]}],
                    trial_executor=_exec_noop,
                    transaction_root=tx_root,
                )
            self.assertEqual(r_noop["overall_status"], "SILENT_NOOP")
            self.assertTrue(r_noop["rollback_verified"])

            # Confirm source bytes & revision untouched
            after_ctrl = json.loads((mdir / "model.json").read_text(encoding="utf-8"))
            self.assertEqual(after_ctrl["revision"], 1)
            self.assertEqual(
                hashlib.sha256((mdir / "plate.prt.1").read_bytes()).hexdigest(),
                src["part_sha256"],
            )

    def test_unverified_baseline_fail_closed(self) -> None:
        (bridge.ROOT / "build").mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=bridge.ROOT / "build") as tmp:
            troot = Path(tmp)
            mid, _, _ = _setup_source_model(troot, verify_mode="memory")
            with mock.patch(
                "creo_mechdog.intent_perturbation.generic_bridge.model_path",
                side_effect=lambda x: troot / x,
            ):
                rep = intent_perturbation.run_perturbation_gate(mid, [{"symbol": "d20"}])
            self.assertEqual(rep["overall_status"], "unverified_baseline")
            self.assertFalse(rep["rollback_verified"])

            mid2, _, _ = _setup_source_model(troot / "bad", sha_ok=False)
            with mock.patch(
                "creo_mechdog.intent_perturbation.generic_bridge.model_path",
                side_effect=lambda x: troot / "bad" / x,
            ):
                rep2 = intent_perturbation.run_perturbation_gate(mid2, [{"symbol": "d20"}])
            self.assertEqual(rep2["overall_status"], "unverified_baseline")

    def test_exception_still_runs_finally_transaction_close(self) -> None:
        (bridge.ROOT / "build").mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=bridge.ROOT / "build") as tmp:
            troot = Path(tmp)
            tx_root = troot / "tx"
            mid, _, _ = _setup_source_model(troot)

            def _boom(*_a, **_kw):
                raise RuntimeError("boom")

            with mock.patch(
                "creo_mechdog.intent_perturbation.generic_bridge.model_path",
                side_effect=lambda x: troot / x,
            ):
                with self.assertRaises(RuntimeError):
                    intent_perturbation.run_perturbation_gate(
                        mid,
                        [{"symbol": "d20", "trial_values": [12.0]}],
                        trial_executor=_boom,
                        transaction_root=tx_root,
                    )
            tx_files = list((tx_root / "transactions").glob("*.json"))
            self.assertEqual(len(tx_files), 1)
            tx_data = json.loads(tx_files[0].read_text(encoding="utf-8"))
            self.assertEqual(tx_data["stage"], "recovered")


if __name__ == "__main__":
    unittest.main()
