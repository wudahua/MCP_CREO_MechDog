"""Compile and run tests/native/test_surface_boundary_topology.cpp without Creo.

Uses explicit compiler environment (INCLUDE/LIB/PATH) from config.json's vcvars64_env
and invokes cl.exe directly (no vcvars64.bat or registry lookup). No Creo session or
Toolkit connection is created.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _compiler_env() -> dict[str, str]:
    candidates = [ROOT / "config.json", Path("D:/my/MCP_CREO_MechDog/config.json")]
    settings = None
    for path in candidates:
        if path.is_file():
            settings = json.loads(path.read_text(encoding="utf-8-sig"))
            break
    if settings is None:
        raise RuntimeError("config.json not found; provide vcvars64_env for standalone cl.exe")
    vc = settings.get("vcvars64_env")
    if not isinstance(vc, dict) or not all(k in vc for k in ("INCLUDE", "LIB", "PATH")):
        raise RuntimeError("config.json lacks complete vcvars64_env INCLUDE/LIB/PATH")

    native_dir = str(ROOT / "native")
    parts = vc["INCLUDE"].split(";")
    parts = [p for p in parts if p and Path(p).resolve() != native_dir]
    include = ";".join([native_dir, *parts])
    env = dict(os.environ)
    env["INCLUDE"] = include
    env["LIB"] = vc["LIB"]
    env["PATH"] = vc["PATH"] + os.pathsep + os.environ.get("PATH", "")
    return env


def main() -> int:
    env = _compiler_env()
    cl = shutil.which("cl.exe", path=env["PATH"]) or shutil.which("cl", path=env["PATH"])
    if not cl:
        print("cl.exe not found on vcvars64_env PATH", file=sys.stderr)
        return 2
    source = ROOT / "tests" / "native" / "test_surface_boundary_topology.cpp"
    with tempfile.TemporaryDirectory(prefix="t31-topology-") as tmp:
        tmp_path = Path(tmp)
        exe = tmp_path / "test_surface_boundary_topology.exe"
        obj = tmp_path / "test_surface_boundary_topology.obj"
        cmd = [
            cl,
            "/nologo",
            "/std:c++17",
            "/EHsc",
            "/W4",
            "/utf-8",
            f"/I{ROOT / 'native'}",
            str(source),
            f"/Fe:{exe}",
            f"/Fo:{obj}",
        ]
        built = subprocess.run(
            cmd, cwd=tmp_path, env=env, capture_output=True, text=True, errors="replace"
        )
        if built.stdout:
            print(built.stdout, end="")
        if built.stderr:
            print(built.stderr, end="", file=sys.stderr)
        if built.returncode != 0:
            return built.returncode
        run = subprocess.run([str(exe)], cwd=tmp_path, capture_output=True, text=True)
        print(run.stdout, end="")
        if run.stderr:
            print(run.stderr, end="", file=sys.stderr)
        return run.returncode


if __name__ == "__main__":
    raise SystemExit(main())
