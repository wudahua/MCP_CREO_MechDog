"""Compile the actual missing-header branch; never link or call Toolkit."""

import json
import os
import subprocess
import unittest
from pathlib import Path

from creo_mechdog.build_support import compiler_setup_script

ROOT = Path(__file__).resolve().parents[2]


class OptionalLoftHeaderTests(unittest.TestCase):
    def test_missing_header_branch_compiles_and_refuses_the_operation(self):
        config = ROOT / "config.json"
        if os.name != "nt" or not config.is_file():
            self.skipTest("local Windows compiler configuration not available")
        settings = json.loads(config.read_text(encoding="utf-8-sig"))
        if isinstance(settings.get("vcvars64_env"), dict) and isinstance(
            settings["vcvars64_env"].get("INCLUDE"), str
        ):
            # Strip any Creo Toolkit SDK header paths so this test always exercises the
            # missing-header fallback even when vcvars64_env cached protoolkit\includes.
            settings["vcvars64_env"]["INCLUDE"] = ";".join(
                part
                for part in settings["vcvars64_env"]["INCLUDE"].split(";")
                if "protoolkit" not in part.lower()
            )
        directory = ROOT / "build/optional_loft_header_test"
        directory.mkdir(parents=True, exist_ok=True)
        exe = directory / "header_gate.exe"
        source = ROOT / "tests/native/test_surface_loft_header_gate.cpp"
        # DEV-004 P3: surface_loft.cpp is its own TU and starts with
        # #include "pch.h" for the /Yu build. Compile a local copy next to an
        # empty pch.h so the harness never reaches the real Toolkit headers, and
        # pass MECHDOG_SURFACE_LOFT_HEADER_GATE so the generic helper headers are
        # skipped. The element-id detection then falls through to the missing-SDK
        # branch, which is exactly what this test exercises.
        (directory / "surface_loft.cpp").write_bytes(
            (ROOT / "native/surface_loft.cpp").read_bytes()
        )
        (directory / "pch.h").write_text(
            "// offline header-gate harness: intentionally empty precompiled header\n",
            encoding="utf-8",
        )
        batch = directory / "build.cmd"
        batch.write_text(
            "@echo off\n"
            + compiler_setup_script(settings)
            + f'\ncl /nologo /std:c++17 /EHsc /W3 /DMECHDOG_SURFACE_LOFT_HEADER_GATE /I "{directory}" '
            + f'/Fo:"{directory / "header_gate.obj"}" /Fe:"{exe}" "{source}"\n'
            + "exit /b %errorlevel%\n",
            encoding="utf-8",
        )
        built = subprocess.run(
            ["cmd.exe", "/d", "/c", str(batch)],
            cwd=directory,
            capture_output=True,
            timeout=120,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        (directory / "build.log").write_bytes(built.stdout + built.stderr)
        self.assertEqual(
            built.returncode, 0, (built.stdout + built.stderr).decode(errors="replace")[-4000:]
        )
        result = subprocess.run(
            [str(exe)], capture_output=True, timeout=15, creationflags=subprocess.CREATE_NO_WINDOW
        )
        self.assertEqual(result.returncode, 0, result.stderr.decode(errors="replace"))
        self.assertIn(b"SURFACE_LOFT_SDK_UNAVAILABLE", result.stdout)

    def test_optional_include_is_gated_in_the_handwritten_source(self):
        text = (ROOT / "native/surface_loft.cpp").read_text(encoding="utf-8")
        self.assertLess(
            text.index("#if MECHDOG_HAS_BNBLN_TREE"), text.index("SURFACE_LOFT_TREE_SAMPLE_LIMIT")
        )
        self.assertIn("#if defined(PRO_E_BNBLN_CURVES)", text)
