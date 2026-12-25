"""Phase 4 unit tests: FEAT-021 controlled cancel/recovery, FEAT-236 D19 retirement, FEAT-181."""

from __future__ import annotations

import asyncio
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from creo_mechdog import bridge, generic_bridge, model_registry, server, worker_daemon
from creo_mechdog.schema import validate_operations

ROOT = Path(__file__).resolve().parents[2]


class Feat021ControlledCancelAndRecoveryTests(unittest.TestCase):
    def _seed_running_job(
        self,
        tmp_root: Path,
        *,
        job_id: str,
        model_id: str,
        new_model: bool,
        revision: int,
        worker_started: bool,
        with_native_artifact: bool,
    ) -> tuple[Path, Path]:
        jobs_dir = tmp_root / "jobs" / job_id
        jobs_dir.mkdir(parents=True, exist_ok=True)
        models_dir = tmp_root / "models" / model_id
        models_dir.mkdir(parents=True, exist_ok=True)
        (tmp_root / "build").mkdir(parents=True, exist_ok=True)
        model_record = {
            "model_id": model_id,
            "model_name": "p4_cancel_test",
            "model_type": "part",
            "status": "building" if new_model else "updating",
            "revision": revision,
            "pending_job": job_id,
            "created_at": "2026-12-25T00:00:00+00:00",
            "updated_at": "2026-12-25T00:00:00+00:00",
        }
        model_registry.write_model(models_dir, model_record)
        request = {
            "new": new_model,
            "readonly": False,
            "model": {"model_id": model_id, "model_name": "p4_cancel_test"},
            "operations": [{"op": "sketch", "label": "sk1"}],
        }
        manifest = {
            "job_id": job_id,
            "model_id": model_id,
            "status": "running",
            "stage": "execute_extrude",
            "worker_started": worker_started,
            "runner_pid": 999991,
            "created_at": "2026-12-25T00:00:00+00:00",
        }
        bridge.write_json(jobs_dir / "request.json", request)
        bridge.write_json(jobs_dir / "job.json", manifest)
        if with_native_artifact:
            bridge.write_json(jobs_dir / "native_owner.json", {"pid": 999992, "job_id": job_id})
        # Create a stale daemon state file to verify terminate_active_daemon cleans it up.
        (tmp_root / "build" / "worker_daemon.json").write_text(
            json.dumps({"pid": 999993, "pipe_name": r"\\.\pipe\test"}), encoding="utf-8"
        )
        return jobs_dir, models_dir

    def test_auto_recover_retires_unsaved_new_model_and_clears_daemon_state(self) -> None:
        job_id = "1" * 32
        model_id = "2" * 32
        with tempfile.TemporaryDirectory() as tmp:
            tmp_root = Path(tmp)
            _, models_dir = self._seed_running_job(
                tmp_root,
                job_id=job_id,
                model_id=model_id,
                new_model=True,
                revision=0,
                worker_started=True,
                with_native_artifact=True,
            )
            with (
                patch.object(bridge, "ROOT", tmp_root),
                patch.object(bridge, "JOBS", tmp_root / "jobs"),
                patch.object(generic_bridge, "MODELS", tmp_root / "models"),
                patch.object(bridge, "_pid_alive", return_value=False),
                patch.object(
                    generic_bridge,
                    "_terminate_process_tree",
                    return_value={"returncode": 0, "pid": 999991},
                ),
            ):
                res = generic_bridge.cancel_job(
                    job_id, auto_recover=True, reason="user_timeout_abort"
                )
            self.assertTrue(res["cancelled"])
            self.assertEqual(res["status"], "unknown_outcome")
            self.assertEqual(res["model_status"], "failed")
            rec = res["channel_recovery"]
            self.assertTrue(rec["channel_claim_cleared"])
            self.assertTrue(rec["toolkit_lock_free"])
            self.assertTrue(rec["auto_reconciled"])
            self.assertEqual(rec["auto_reconcile_action"], "abandon_new")
            self.assertTrue(rec["channel_ready_for_next_job"])
            self.assertFalse((tmp_root / "build" / "worker_daemon.json").exists())
            updated = bridge.read_json(models_dir / "model.json")
            self.assertIsNone(updated["pending_job"])
            self.assertEqual(updated["status"], "failed")

    def test_auto_recover_keeps_existing_model_with_artifacts_fail_closed(self) -> None:
        job_id = "3" * 32
        model_id = "4" * 32
        with tempfile.TemporaryDirectory() as tmp:
            tmp_root = Path(tmp)
            _, models_dir = self._seed_running_job(
                tmp_root,
                job_id=job_id,
                model_id=model_id,
                new_model=False,
                revision=2,
                worker_started=True,
                with_native_artifact=True,
            )
            with (
                patch.object(bridge, "ROOT", tmp_root),
                patch.object(bridge, "JOBS", tmp_root / "jobs"),
                patch.object(generic_bridge, "MODELS", tmp_root / "models"),
                patch.object(bridge, "_pid_alive", return_value=False),
                patch.object(
                    generic_bridge,
                    "_terminate_process_tree",
                    return_value={"returncode": 0, "pid": 999991},
                ),
            ):
                res = generic_bridge.cancel_job(job_id, auto_recover=True)
            self.assertTrue(res["cancelled"])
            self.assertEqual(res["model_status"], "unknown_outcome")
            rec = res["channel_recovery"]
            self.assertFalse(rec["auto_reconciled"])
            self.assertEqual(rec["auto_reconcile_action"], "reconcile_required")
            self.assertTrue(rec["channel_ready_for_next_job"])
            updated = bridge.read_json(models_dir / "model.json")
            self.assertEqual(updated["pending_job"], job_id)
            self.assertEqual(updated["status"], "unknown_outcome")

    def test_terminate_active_daemon_clears_stale_state_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_root = Path(tmp)
            state_path = worker_daemon.daemon_state_file(tmp_root)
            state_path.parent.mkdir(parents=True, exist_ok=True)
            state_path.write_text(json.dumps({"pid": 999999}), encoding="utf-8")
            with patch.object(bridge, "_pid_alive", return_value=False):
                out = worker_daemon.terminate_active_daemon(tmp_root, reason="unit_test")
            self.assertTrue(out["found"])
            self.assertTrue(out["state_cleared"])
            self.assertFalse(state_path.exists())


class Feat236D19LegacyIRRetirementTests(unittest.TestCase):
    def test_creo_ir_1_0_rejected_offline_with_migration_guidance(self) -> None:
        legacy = {
            "schema_version": "creo-ir/1.0",
            "units": "mm",
            "nodes": [{"id": "b1", "type": "box", "width_mm": 10, "depth_mm": 10, "height_mm": 10}],
        }
        with patch.object(server.general, "submit") as mock_submit:
            res = asyncio.run(server.creo_execute_ir(legacy))
        mock_submit.assert_not_called()
        self.assertTrue(getattr(res, "is_error", False))
        payload = json.loads(res.content[0].text)
        self.assertEqual(payload["error_code"], "IR_SCHEMA_VERSION_REMOVED")
        self.assertFalse(payload["native_called"])
        self.assertIn("crosscad-ir/1.1", payload["message"])

    def test_blackbox_scenarios_have_no_legacy_creo_ir_1_0(self) -> None:
        scenarios_dir = ROOT / "tools" / "blackbox" / "scenarios"
        for path in sorted(scenarios_dir.glob("*.json")):
            text = path.read_text(encoding="utf-8")
            self.assertNotIn(
                '"schema_version": "creo-ir/1.0"',
                text,
                f"Legacy schema_version creo-ir/1.0 still in {path.name}",
            )


class Feat181HelicalSweepClosureTests(unittest.TestCase):
    def test_helical_sweep_schema_supported_and_validated(self) -> None:
        ops = validate_operations(
            [
                {
                    "op": "helical_sweep",
                    "label": "hs_1",
                    "axis": [0.0, 0.0, 1.0],
                    "radius": 10.0,
                    "pitch": 4.0,
                    "turns": 2.0,
                    "profile": [
                        {"type": "circle", "name": "c0", "center": [0.0, 0.0], "radius": 1.0}
                    ],
                    "frame_mode": "constant_normal_follow_axis",
                }
            ]
        )
        self.assertEqual(ops[0]["op"], "curve_from_points")
        self.assertTrue(any(op["op"] == "sweep" for op in ops))


if __name__ == "__main__":
    unittest.main()
