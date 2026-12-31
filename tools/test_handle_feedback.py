"""Offline C++ core checks for FEAT-277 / FEAT-278 (handle feedback core rules).

Compiles ``tests/native/test_handle_feedback_core.cpp`` with local MSVC and runs
it against pure headers ``native/curve_continuity.h`` and
``native/loft_craft_precheck.h``. No Toolkit calls or Creo session required.

    .venv\\Scripts\\python.exe tools\\test_handle_feedback.py
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
from datetime import datetime, timezone

from creo_mechdog.build_support import compiler_setup_script, validate_local_path
from creo_mechdog.paths import SOURCE_PATHS


def main() -> int:
    root = SOURCE_PATHS.resource_root
    settings = json.loads((root / "config.json").read_text(encoding="utf-8-sig"))
    directory = root / "build/handle_feedback_core_test"
    directory.mkdir(parents=True, exist_ok=True)
    source = root / "tests/native/test_handle_feedback_core.cpp"
    headers = [
        root / "native/curve_continuity.h",
        root / "native/loft_craft_precheck.h",
    ]
    executable = directory / "handle_feedback_core_test.exe"
    for path in (directory, root / "native", source):
        validate_local_path(str(path), "handle feedback core test path")
    lines = ["@echo off", compiler_setup_script(settings)]
    lines.append(
        f'cl /nologo /std:c++17 /EHsc /W3 /utf-8 /I "{root / "native"}" '
        f'/Fo:"{directory / "handle_feedback_core_test.obj"}" /Fe:"{executable}" "{source}"'
    )
    lines.append("if errorlevel 1 exit /b %errorlevel%")
    lines.append("exit /b 0")
    batch = directory / "build.cmd"
    batch.write_text("\n".join(lines) + "\n", encoding="utf-8")
    flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    with (directory / "build.log").open("wb") as log:
        built = subprocess.run(
            ["cmd.exe", "/d", "/c", str(batch)],
            cwd=directory,
            stdout=log,
            stderr=subprocess.STDOUT,
            timeout=300,
            creationflags=flags,
        )
    report = {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "build_exit_code": built.returncode,
        "compiler_setup": settings["vcvars64"],
        "source_sha256": {
            path.relative_to(root).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
            for path in [source, *headers]
        },
        "toolkit_calls": "none; pure curve/craft math only; no Creo connection",
        "success": False,
    }
    if built.returncode == 0:
        result = subprocess.run(
            [str(executable)], capture_output=True, text=True, timeout=120, creationflags=flags
        )
        report["run"] = {
            "exit_code": result.returncode,
            "stdout": result.stdout,
            "stderr": result.stderr,
        }
        report["success"] = result.returncode == 0
    else:
        report["build_log_tail"] = (directory / "build.log").read_text(
            encoding="utf-8", errors="replace"
        )[-3000:]
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["success"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
