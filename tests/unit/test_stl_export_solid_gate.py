"""BUG-407 (R-T04): reject STL export for pure-surface models before writing."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from creo_mechdog import bridge, creo_startup
from creo_mechdog import generic_bridge as general
from tools.native_code import read_native


def _make_model(
    model_id: str,
    *,
    has_solid: bool,
    with_material: int,
    quilts: int = 2,
    verify_mode: str = "final_reload",
    inspection_available: bool = True,
) -> dict:
    model = {
        "model_id": model_id,
        "model_name": "test_part",
        "model_type": "part",
        "status": "ready",
        "revision": 2,
        "verify_mode": verify_mode,
        "part_file": "C:/fake/test_part.prt.2",
        "part_sha256": "a" * 64,
        "aliases": {},
    }
    if inspection_available:
        model["inspection"] = {
            "has_solid": has_solid,
            "surfaces": [] if not has_solid else [{"id": 1}],
            "quilts": [{"id": i} for i in range(quilts)],
            "bodies": [{"id": 1, "material": with_material > 0}],
            "body_counts": {
                "objects": 1,
                "records": 1,
                "active": 1,
                "with_material": with_material,
                "without_material": 0 if with_material else 1,
                "connected_lumps": 1 if with_material else 0,
                "disconnected_lump_detected": False,
            },
        }
    return model


class StlExportSolidGateTests(unittest.TestCase):
    def _run_submit_stl(self, model: dict, tmp_path: Path):
        jobs_dir = tmp_path / "jobs"
        models_dir = tmp_path / "models"
        jobs_dir.mkdir(exist_ok=True)
        models_dir.mkdir(exist_ok=True)
        orig_is_file = Path.is_file
        with (
            patch.object(general, "MODELS", models_dir),
            # The mocked runner cannot release a real channel reservation.
            patch.object(bridge, "ROOT", tmp_path),
            patch.object(bridge, "JOBS", jobs_dir),
            patch.object(
                bridge,
                "toolkit_lock",
                return_value=MagicMock(__enter__=lambda s: None, __exit__=lambda s, *a: False),
            ),
            patch.object(bridge, "config", return_value={"creo_root": str(tmp_path)}),
            patch.object(bridge, "admission_holder", return_value=None),
            patch.object(general, "model_info", return_value=model),
            patch.object(
                creo_startup,
                "check_blocking_dialogs",
                return_value={"status": "none", "blocking": False},
            ),
            patch.object(
                bridge,
                "spawn_detached_runner",
                return_value=(MagicMock(pid=12345), False),
            ) as spawn_mock,
            patch.object(
                Path,
                "is_file",
                lambda p: True if p.name == "mmns_part_solid_abs.prt" else orig_is_file(p),
            ),
            patch("creo_mechdog.model_registry.write_model"),
        ):
            try:
                general.submit(
                    [{"op": "export", "format": "stl"}],
                    model["model_id"],
                    None,
                    model["revision"],
                    readonly=True,
                )
            except Exception as exc:
                return exc, spawn_mock, list(jobs_dir.iterdir())
            return None, spawn_mock, list(jobs_dir.iterdir())

    def test_pure_surface_rejected_before_job_creation(self):
        with tempfile.TemporaryDirectory() as tmp:
            exc, spawn, jobs = self._run_submit_stl(
                _make_model("1" * 32, has_solid=False, with_material=0, quilts=2),
                Path(tmp),
            )
        self.assertIsInstance(exc, ValueError)
        text = str(exc)
        self.assertIn("STL_REQUIRES_ACTIVE_SOLID", text)
        self.assertIn("step", text.lower())
        spawn.assert_not_called()
        self.assertEqual(jobs, [])

    def test_solid_model_not_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            exc, spawn, jobs = self._run_submit_stl(
                _make_model("2" * 32, has_solid=True, with_material=1, quilts=1),
                Path(tmp),
            )
            self.assertTrue((Path(tmp) / bridge.CHANNEL_CLAIM_FILE).is_file())
        self.assertIsNone(exc)
        spawn.assert_called_once()
        self.assertEqual(len(jobs), 1)

    def test_multibody_solid_and_mixed_not_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            exc, spawn, _ = self._run_submit_stl(
                _make_model("3" * 32, has_solid=True, with_material=2, quilts=3),
                Path(tmp),
            )
        self.assertIsNone(exc)
        spawn.assert_called_once()

    def test_missing_or_memory_inspection_defers_to_native(self):
        for kwargs in (
            dict(has_solid=False, with_material=0, inspection_available=False),
            dict(has_solid=False, with_material=0, verify_mode="memory"),
        ):
            with self.subTest(kwargs=kwargs), tempfile.TemporaryDirectory() as tmp:
                exc, spawn, _ = self._run_submit_stl(
                    _make_model("4" * 32, **kwargs),
                    Path(tmp),
                )
                self.assertIsNone(exc)
                spawn.assert_called_once()

    def test_native_write_stl_has_precheck_guard(self):
        shell_export_cpp = read_native("generic_shell_export.cpp")
        self.assertIn("!assembly_model() && !model_has_solid()", shell_export_cpp)
        self.assertIn("STL_REQUIRES_ACTIVE_SOLID", shell_export_cpp)
        self.assertIn('"staging_file_written", false', shell_export_cpp)
