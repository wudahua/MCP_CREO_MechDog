"""FEAT-271 Task 3.3 offline C++ math test and surface_round.cpp SDK syntax check.

Compiles ``tests/native/test_surface_round_math.cpp`` with MSVC and runs it (no
Toolkit library, no Creo process). Optional ``--syntax-check`` additionally runs
``cl /Zs`` on ``native/surface_round.cpp`` against the local Creo 10 SDK headers
to catch header/API signature errors without linking or starting Creo.

Usage:
    .venv\\Scripts\\python.exe tools\\test_surface_round_math.py
    .venv\\Scripts\\python.exe tools\\test_surface_round_math.py --syntax-check
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from creo_mechdog.build_support import compiler_setup_script, validate_local_path  # noqa: E402


def _load_settings(root: Path) -> dict:
    candidates = [root / "config.json"]
    env_config = os.environ.get("MECHDOG_CONFIG")
    if env_config:
        candidates.append(Path(env_config))
    for path in candidates:
        if path.is_file():
            return json.loads(path.read_text(encoding="utf-8-sig"))
    raise RuntimeError(
        "config.json with vcvars64 is required for MSVC compilation (pass --config or set MECHDOG_CONFIG)"
    )


def _run_batch(directory: Path, lines: list[str]) -> tuple[int, str]:
    batch = directory / "build.cmd"
    header = ["@echo off", "chcp 65001 >nul", "set VSLANG=1033"]
    batch.write_text("\n".join(header + lines) + "\nexit /b %errorlevel%\n", encoding="utf-8")
    flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    log_path = directory / "build.log"
    with log_path.open("wb") as log:
        proc = subprocess.run(
            ["cmd.exe", "/d", "/c", str(batch)],
            cwd=directory,
            stdout=log,
            stderr=subprocess.STDOUT,
            timeout=240,
            creationflags=flags,
        )
    return proc.returncode, log_path.read_text(encoding="utf-8", errors="replace")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=None, help="Optional config.json path")
    parser.add_argument(
        "--syntax-check",
        action="store_true",
        help="Also run cl /Zs on native/surface_round.cpp against local Creo SDK headers",
    )
    args = parser.parse_args(argv)

    if args.config is not None:
        settings = json.loads(args.config.read_text(encoding="utf-8-sig"))
    else:
        settings = _load_settings(ROOT)
    setup = compiler_setup_script(settings)

    directory = ROOT / "build/surface_round_math_test"
    directory.mkdir(parents=True, exist_ok=True)
    source = ROOT / "tests/native/test_surface_round_math.cpp"
    header = ROOT / "native/surface_round_math.h"
    executable = directory / "surface_round_math_test.exe"
    for path in (directory, ROOT / "native", source, header):
        validate_local_path(str(path), "surface_round math test path")

    build_code, build_log = _run_batch(
        directory,
        [
            setup,
            (
                f'cl /nologo /std:c++17 /EHsc /W4 /I "{ROOT / "native"}" '
                f'/Fo:"{directory / "surface_round_math_test.obj"}" /Fe:"{executable}" "{source}"'
            ),
        ],
    )
    report: dict = {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "build_exit_code": build_code,
        "source_sha256": {
            path.relative_to(ROOT).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
            for path in (source, header, ROOT / "native/surface_round.cpp")
        },
        "toolkit_calls": "none (pure C++17 header math; cl /Zs is parse-only)",
        "success": False,
    }

    failures: list[str] = []
    if build_code != 0:
        failures.append("C++ math test build failed")
        report["build_log_tail"] = build_log[-6000:]
    else:
        flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        run = subprocess.run(
            [str(executable)], capture_output=True, timeout=60, creationflags=flags
        )
        stdout = run.stdout.decode("utf-8", errors="replace")
        match = re.search(r"checks=(\d+) failures=(\d+)", stdout)
        report["cpp_math"] = {
            "exit_code": run.returncode,
            "checks": int(match.group(1)) if match else None,
            "failures": int(match.group(2)) if match else None,
            "stdout": stdout.strip(),
        }
        if run.returncode != 0 or not match or int(match.group(2)) != 0:
            failures.append("C++ math assertions failed")
            report["cpp_stderr"] = run.stderr.decode("utf-8", errors="replace")[-4000:]

    if args.syntax_check:
        creo_root = Path(settings["creo_root"])
        sdk_includes = creo_root / "Common Files" / "protoolkit" / "includes"
        if not sdk_includes.is_dir():
            # Offline header-only fallback when full Creo is not installed.
            fallback = ROOT / "references/creo10.0.0.0-sdk/includes"
            sdk_includes = fallback if fallback.is_dir() else sdk_includes
        flags = [
            setup,
            (
                f"cl /nologo /Zs /std:c++17 /EHsc /utf-8 /W3 /wd4828 /DPRO_MACHINE=36 /DPRO_OS=4 "
                f'/I"{sdk_includes}" /I"{ROOT / "native"}" '
                f'/I"{ROOT}" "{ROOT / "native/surface_round.cpp"}"'
            ),
        ]
        # Separate syntax-check log so it does not overwrite the math build log.
        syn_dir = ROOT / "build/surface_round_syntax_check"
        syn_dir.mkdir(parents=True, exist_ok=True)
        syn_code, syn_log = _run_batch(syn_dir, flags)
        report["native_syntax_check"] = {
            "compiler_exit_code": syn_code,
            "sdk_includes": str(sdk_includes),
            "success": syn_code == 0,
            "log_tail": syn_log[-8000:] if syn_code != 0 else "",
        }
        if syn_code != 0:
            failures.append("native/surface_round.cpp cl /Zs syntax check failed")

    report["success"] = not failures
    if failures:
        report["errors"] = failures
    report_path = directory / "report.json"
    report_path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    summary = {k: v for k, v in report.items() if k != "native_syntax_check"}
    if "native_syntax_check" in report:
        summary["native_syntax_check"] = {
            k: v for k, v in report["native_syntax_check"].items() if k != "log_tail"
        }
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return 0 if report["success"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
