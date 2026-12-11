"""Unit tests for FEAT-150 bounded inline wait-on-submit and server version drift."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import server
from creo_mechdog import bridge, inline_wait


class InlineWaitTests(unittest.IsolatedAsyncioTestCase):
    async def test_mock_submit_without_manifest_returns_immediately(self) -> None:
        receipt = {"job_id": "a" * 32, "status": "queued", "revision": 0}
        out = await inline_wait.await_terminal_if_requested(receipt, wait_seconds=10.0)
        self.assertEqual(out, receipt)

    async def test_wait_zero_returns_original_receipt(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            job_id = "b" * 32
            job_dir = Path(tmp) / job_id
            job_dir.mkdir()
            (job_dir / "job.json").write_text(json.dumps({"job_id": job_id, "status": "queued"}))
            receipt = {"job_id": job_id, "status": "queued"}
            with patch.object(bridge, "job_path", return_value=job_dir):
                out = await inline_wait.await_terminal_if_requested(receipt, wait_seconds=0.0)
            self.assertEqual(out, receipt)

    async def test_completes_inline_and_preserves_metadata(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            job_id = "c" * 32
            job_dir = Path(tmp) / job_id
            job_dir.mkdir()
            (job_dir / "job.json").write_text(json.dumps({"job_id": job_id, "status": "queued"}))
            receipt = {
                "job_id": job_id,
                "status": "queued",
                "ir_compilation": {"node_count": 2},
            }
            calls = {"n": 0}

            def fake_get_job(jid: str, detail: str = "compact"):
                calls["n"] += 1
                if calls["n"] == 1:
                    return {"job_id": jid, "status": "running"}
                return {
                    "job_id": jid,
                    "status": "succeeded",
                    "revision": 1,
                    "saved_file_reloaded_and_verified": True,
                }

            with (
                patch.object(bridge, "job_path", return_value=job_dir),
                patch.object(bridge, "get_job", side_effect=fake_get_job),
            ):
                out = await inline_wait.await_terminal_if_requested(receipt, wait_seconds=2.0)

            self.assertTrue(out["inline_completed"])
            self.assertEqual(out["status"], "succeeded")
            self.assertEqual(out["revision"], 1)
            self.assertEqual(out["ir_compilation"], {"node_count": 2})
            self.assertGreaterEqual(out["inline_wait_ms"], 0)

    async def test_timeout_falls_back_gracefully_to_running_receipt(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            job_id = "d" * 32
            job_dir = Path(tmp) / job_id
            job_dir.mkdir()
            (job_dir / "job.json").write_text(json.dumps({"job_id": job_id, "status": "queued"}))
            receipt = {"job_id": job_id, "status": "queued"}
            with (
                patch.object(bridge, "job_path", return_value=job_dir),
                patch.object(
                    bridge, "get_job", return_value={"job_id": job_id, "status": "running"}
                ),
            ):
                out = await inline_wait.await_terminal_if_requested(receipt, wait_seconds=0.12)

            self.assertFalse(out["inline_completed"])
            self.assertEqual(out["status"], "running")
            self.assertEqual(out["job_id"], job_id)

    async def test_creo_server_info_exposes_version_drift_fields(self) -> None:
        info = await server.creo_server_info()
        self.assertEqual(info["version"], server.VERSION)
        self.assertEqual(info["startup_version"], server.VERSION)
        self.assertIn("source_version", info)
        self.assertIn("source_changed_since_startup", info)
        self.assertIsInstance(info["source_changed_since_startup"], bool)


if __name__ == "__main__":
    unittest.main()
