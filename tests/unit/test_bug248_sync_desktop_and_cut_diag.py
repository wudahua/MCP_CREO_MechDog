"""BUG-248 regression tests: WorkBuddy sync desktop fallback (PSF license, utility retry)
and zero-material cut diagnostics (B-spline & missing target solid)."""

import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from creo_mechdog import bridge, cut_geometry_context, desktop_worker, session_models


class Bug248DesktopPsfLicenseTests(unittest.TestCase):
    def test_launcher_allows_psf_matching_license_without_writing_secret_to_disk(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            psf = directory / "parametric.psf"
            psf.write_text("ENV=PTC_D_LICENSE_FILE=7788@license.example.local\n", encoding="utf-8")
            with patch.dict(os.environ, {}, clear=False):
                os.environ.pop("PTC_D_LICENSE_FILE", None)
                request = desktop_worker._launcher(
                    directory,
                    [sys.executable, "-c", "print(1)"],
                    directory,
                    {
                        "PATH": r"C:\creo\bin",
                        "PTC_D_LICENSE_FILE": "7788@license.example.local",
                    },
                    time.monotonic() + 30,
                    psf_path=psf,
                )
            raw = request.read_text(encoding="utf-8")
            self.assertNotIn("7788@license.example.local", raw)
            payload = json.loads(raw)
            self.assertEqual(payload["license_psf"], str(psf))
            self.assertNotIn("PTC_D_LICENSE_FILE", payload["env"])

    def test_launcher_still_refuses_mismatched_license_even_with_psf(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            psf = directory / "parametric.psf"
            psf.write_text("ENV=PTC_D_LICENSE_FILE=7788@license.example.local\n", encoding="utf-8")
            with patch.dict(os.environ, {}, clear=False):
                os.environ.pop("PTC_D_LICENSE_FILE", None)
                with self.assertRaisesRegex(
                    desktop_worker.DesktopUnavailable, "license environment"
                ):
                    desktop_worker._launcher(
                        directory,
                        [sys.executable, "-c", "print(1)"],
                        directory,
                        {"PTC_D_LICENSE_FILE": "9999@other.example.local"},
                        time.monotonic() + 30,
                        psf_path=psf,
                    )

    def test_helper_restores_license_from_psf_when_host_env_is_stripped(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            psf = directory / "parametric.psf"
            psf.write_text("ENV=PTC_D_LICENSE_FILE=7788@license.example.local\n", encoding="utf-8")
            command = [
                sys.executable,
                "-c",
                "import os; print(os.environ.get('PTC_D_LICENSE_FILE', ''))",
            ]
            clean_env = {k: v for k, v in os.environ.items() if k != "PTC_D_LICENSE_FILE"}
            with patch.dict(os.environ, clean_env, clear=True):
                request = desktop_worker._launcher(
                    directory,
                    command,
                    directory,
                    {"PTC_D_LICENSE_FILE": "7788@license.example.local"},
                    time.monotonic() + 30,
                    psf_path=psf,
                )
                subprocess.run(
                    [sys.executable, "-I", desktop_worker.__file__, str(request)],
                    cwd=directory,
                    env=clean_env,
                    check=True,
                    timeout=30,
                )
            stdout = (directory / "stdout.txt").read_text(encoding="utf-8").strip()
            self.assertEqual(stdout, "7788@license.example.local")


class Bug248SessionUtilityDesktopRetryTests(unittest.TestCase):
    def test_session_models_probe_retries_via_desktop_on_code_minus_4(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            result_path = directory / "native_result.json"
            result_path.write_text(
                json.dumps(
                    {
                        "success": False,
                        "toolkit_code": -4,
                        "message": "Toolkit call connect_creo(&process) failed with code -4 during connect",
                    }
                ),
                encoding="utf-8",
            )

            def fake_desktop_run(command, cwd, env, timeout, parent, **kwargs):
                result_path.write_text(
                    json.dumps(
                        {
                            "success": True,
                            "delivery_complete": True,
                            "disconnect_code": 0,
                            "models": [{"name": "FRIGATE_MAIN", "type": "PRT"}],
                        }
                    ),
                    encoding="utf-8",
                )
                return subprocess.CompletedProcess(command, 0, b"desktop ok\n", b"")

            with (
                patch.object(bridge, "build_native", return_value=directory / "creo_worker.exe"),
                patch.object(bridge, "native_environment", return_value={"PATH": ""}),
                patch.object(bridge, "_worker_launch_mode_for_readonly_probe", return_value="auto"),
                patch.object(bridge, "config", return_value={"creo_root": str(directory)}),
                patch.object(
                    session_models.subprocess,
                    "run",
                    return_value=subprocess.CompletedProcess([], 20),
                ),
                patch.object(desktop_worker, "run", side_effect=fake_desktop_run) as mocked_desktop,
            ):
                result = session_models._probe(directory, {})

            self.assertTrue(result["success"])
            self.assertEqual(result["models"][0]["name"], "FRIGATE_MAIN")
            self.assertEqual(mocked_desktop.call_count, 1)


class Bug248CutDiagnosticsTests(unittest.TestCase):
    def test_zero_material_bspline_cut_suggests_approximation_segments_and_missing_solid(self):
        block = {
            "status": "no_material_removed",
            "operation": "extrude",
            "mode": "cut",
            "direction": "symmetric",
            "direction_sign": 0,
            "sketch_frame": {
                "available": True,
                "origin": [0.0, 0.0, 0.0],
                "normal": [0.0, -1.0, 0.0],
            },
            "depth_interval_mm": {"start_offset_mm": -10000.0, "end_offset_mm": 10000.0},
            "volume_mm3": {"before": 1000.0, "after": 1000.0, "removed": 0.0},
            "native_section": {
                "available": True,
                "query_code": 0,
                "closed_contours": 1,
                "b_spline_entities": 1,
                "open_ends": 0,
                "solved_section_area_mm2": 500.0,
            },
        }
        normalized = cut_geometry_context.normalize_cut_geometry_context(block)
        self.assertTrue(normalized["available"])
        suggestions = normalized["suggestions"]
        self.assertTrue(suggestions)
        self.assertIn("b_spline_cut_approximation_segments", suggestions[0])
        self.assertTrue(any("no target solid exists" in s for s in suggestions))


if __name__ == "__main__":
    unittest.main()
