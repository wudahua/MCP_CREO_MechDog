"""Offline C++ test runner for FEAT-271 Task 2.1 chain/branch math (mm).

Compiles and runs ``tests/native/test_wireframe_chain_math.cpp`` against
``native/wireframe_chain_math.h`` (zero Creo Toolkit dependency) in a temporary
directory. Does not require ``config.json``, ``vcvars`` or ``reg.exe``: it locates
``cl.exe`` and the Windows Kits 10 headers/libraries directly.

Options:
  --native-syntax-check   also run MSVC ``/Zs`` syntax checks on
                          ``native/spatial_curve.cpp`` and ``native/generic_dispatch.cpp``
                          using the repository NATIVE_BUILD_FLAGS and Toolkit includes.
  --skip-cpp-test         skip building/running the standalone C++ test executable
                          (only useful together with ``--native-syntax-check``).
  --sdk-includes PATH     override Creo Toolkit ``includes`` directory for ``/Zs``.

Exit code 0 means every requested check passed.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# Keep byte-identical to bridge_parts/native_build.py NATIVE_BUILD_FLAGS.
NATIVE_BUILD_FLAGS = (
    "/nologo /MD /EHsc /std:c++17 /utf-8 /bigobj /W3 /we4552 "
    "/DPRO_MACHINE=36 /DPRO_OS=4 /DPRO_USE_VAR_ARGS"
)

PURE_TEST_FLAGS = "/nologo /MD /EHsc /std:c++17 /utf-8 /W3 /WX /we4552"

CPP_TEST_REL = Path("tests/native/test_wireframe_chain_math.cpp")
NATIVE_SYNTAX_TUS = ("native/spatial_curve.cpp", "native/generic_dispatch.cpp")


def _version_key(name: str) -> tuple[int, ...]:
    parts: list[int] = []
    for piece in name.split("."):
        try:
            parts.append(int(piece))
        except ValueError:
            parts.append(0)
    return tuple(parts)


def find_msvc_toolchain() -> tuple[Path, Path, Path]:
    """Return ``(cl.exe, msvc_include_dir, msvc_lib_x64_dir)`` without vcvars/reg.exe."""
    candidates: list[Path] = []
    for env_key in ("ProgramFiles", "ProgramFiles(x86)"):
        base = os.environ.get(env_key)
        if not base:
            continue
        for edition in ("Enterprise", "Professional", "Community", "BuildTools"):
            msvc_root = (
                Path(base) / "Microsoft Visual Studio" / "2022" / edition / "VC" / "Tools" / "MSVC"
            )
            if msvc_root.is_dir():
                candidates.extend(p for p in msvc_root.iterdir() if p.is_dir())
    vs_drive = Path("D:/vs/Enterprise/VC/Tools/MSVC")
    if vs_drive.is_dir():
        candidates.extend(p for p in vs_drive.iterdir() if p.is_dir())
    for root_env in ("VSINSTALLDIR",):
        value = os.environ.get(root_env)
        if value:
            root = Path(value) / "VC" / "Tools" / "MSVC"
            if root.is_dir():
                candidates.extend(p for p in root.iterdir() if p.is_dir())

    valid: list[tuple[tuple[int, ...], Path]] = []
    for msvc_dir in candidates:
        cl = msvc_dir / "bin" / "Hostx64" / "x64" / "cl.exe"
        inc = msvc_dir / "include"
        lib = msvc_dir / "lib" / "x64"
        if cl.is_file() and inc.is_dir() and lib.is_dir():
            valid.append((_version_key(msvc_dir.name), msvc_dir))
    if not valid:
        raise RuntimeError(
            "No MSVC 2022 x64 cl.exe toolchain found (checked ProgramFiles and D:/vs/Enterprise)"
        )
    valid.sort(key=lambda item: item[0])
    msvc_dir = valid[-1][1]
    return (
        msvc_dir / "bin" / "Hostx64" / "x64" / "cl.exe",
        msvc_dir / "include",
        msvc_dir / "lib" / "x64",
    )


def find_windows_sdk() -> tuple[list[Path], list[Path]]:
    """Return (ucrt/um/shared/winrt Include dirs, ucrt/um Lib x64 dirs) of common version."""
    kits = Path(r"C:\Program Files (x86)\Windows Kits\10")
    versions: set[str] = set()
    for sub in ("Include", "Lib"):
        if (kits / sub).is_dir():
            for p in (kits / sub).iterdir():
                if p.is_dir() and p.name.startswith("10."):
                    versions.add(p.name)
    common: list[str] = []
    for ver in versions:
        if (
            (kits / "Include" / ver / "ucrt").is_dir()
            and (kits / "Include" / ver / "um").is_dir()
            and (kits / "Include" / ver / "shared").is_dir()
            and (kits / "Lib" / ver / "ucrt" / "x64").is_dir()
            and (kits / "Lib" / ver / "um" / "x64").is_dir()
        ):
            common.append(ver)
    if not common:
        raise RuntimeError(f"No matching Windows Kits 10 Include/Lib pair under {kits}")
    ver = max(common, key=_version_key)
    inc = [kits / "Include" / ver / part for part in ("ucrt", "um", "shared", "winrt")]
    lib = [kits / "Lib" / ver / part / "x64" for part in ("ucrt", "um")]
    return inc, lib


def _compiler_env(cl: Path, inc_dirs: list[Path], lib_dirs: list[Path]) -> dict[str, str]:
    env = os.environ.copy()
    env["INCLUDE"] = ";".join(str(p) for p in inc_dirs)
    env["LIB"] = ";".join(str(p) for p in lib_dirs)
    bin_dir = str(cl.parent)
    ide_dir = bin_dir
    # Walk up from MSVC/.../bin/Hostx64/x64 to find Common7/IDE (msobj140.dll / mspdb140.dll).
    parts = list(cl.parents)
    vs_root = None
    for parent in parts:
        if parent.name.lower() == "vs" or (parent / "Common7").is_dir():
            vs_root = parent
            break
    extra = [bin_dir]
    if vs_root is not None and (vs_root / "Common7" / "IDE").is_dir():
        ide_dir = str(vs_root / "Common7" / "IDE")
        extra.append(ide_dir)
    env["PATH"] = ";".join(extra) + ";" + env.get("PATH", "")
    # Keep intermediate compiler temp files in a fresh temp dir.
    return env


def default_sdk_includes() -> Path:
    creo_root = os.environ.get("CREO_ROOT", r"D:\Program Files\PTC\Creo 10.0.0.0")
    cand = Path(creo_root) / "Common Files" / "protoolkit" / "includes"
    if cand.is_dir():
        return cand
    fallback = ROOT / "references/creo13.4.0.0-sdk/includes"
    if fallback.is_dir():
        return fallback
    return cand


def run_pure_cpp_test() -> dict:
    cl, msvc_inc, msvc_lib = find_msvc_toolchain()
    win_inc, win_lib = find_windows_sdk()
    inc_dirs = [msvc_inc, *win_inc]
    lib_dirs = [msvc_lib, *win_lib]
    env = _compiler_env(cl, inc_dirs, lib_dirs)
    with tempfile.TemporaryDirectory(prefix="wf_chain_cpp_") as tmp:
        tmp_path = Path(tmp)
        exe = tmp_path / "test_wireframe_chain_math.exe"
        src = ROOT / CPP_TEST_REL
        cmd = [
            str(cl),
            *PURE_TEST_FLAGS.split(),
            f"/I{msvc_inc}",
            f"/I{ROOT / 'native'}",
            str(src),
            f"/Fe:{exe}",
            f"/Fo:{tmp_path / 'test.obj'}",
        ]
        comp = subprocess.run(
            cmd,
            cwd=str(tmp_path),
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=180,
        )
        compile_out = (comp.stdout or "") + (comp.stderr or "")
        if comp.returncode != 0:
            print(compile_out)
            return {
                "name": "pure_cpp_chain_math",
                "passed": False,
                "returncode": comp.returncode,
                "output": compile_out,
            }
        run = subprocess.run(
            [str(exe)],
            cwd=str(tmp_path),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=60,
        )
        run_out = (run.stdout or "") + (run.stderr or "")
        print(run_out.strip())
        return {
            "name": "pure_cpp_chain_math",
            "passed": comp.returncode == 0 and run.returncode == 0,
            "compile_returncode": comp.returncode,
            "run_returncode": run.returncode,
            "compiler": str(cl),
            "output": run_out.strip(),
        }


def run_native_syntax_check(sdk_includes: Path) -> list[dict]:
    cl, msvc_inc, msvc_lib = find_msvc_toolchain()
    win_inc, win_lib = find_windows_sdk()
    inc_dirs = [msvc_inc, *win_inc, sdk_includes, ROOT / "native"]
    lib_dirs = [msvc_lib, *win_lib]
    env = _compiler_env(cl, inc_dirs, lib_dirs)
    flags = NATIVE_BUILD_FLAGS.split() + ["/Zs"]
    results = []
    for rel in NATIVE_SYNTAX_TUS:
        cmd = [
            str(cl),
            *flags,
            *[f"/I{p}" for p in inc_dirs],
            str(ROOT / rel),
        ]
        proc = subprocess.run(
            cmd,
            cwd=str(ROOT / "native"),
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=240,
        )
        text = (proc.stdout or "") + (proc.stderr or "")
        # Only surface warnings attributed to our changed header/TU (SDK C4828 is pre-existing).
        relevant_lines = [
            line
            for line in text.splitlines()
            if "wireframe_chain_math" in line
            or (
                rel.split("/")[-1] in line
                and ("warning" in line.lower() or "error" in line.lower())
            )
        ]
        passed = proc.returncode == 0 and not relevant_lines
        print(
            f"[/Zs] {rel}: returncode={proc.returncode}, own_warnings_or_errors={len(relevant_lines)}"
        )
        for line in relevant_lines[:40]:
            print("  ", line)
        results.append(
            {
                "name": f"native_syntax:{rel}",
                "passed": passed,
                "returncode": proc.returncode,
                "sdk_includes": str(sdk_includes),
                "relevant_diagnostics": relevant_lines,
            }
        )
    return results


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--native-syntax-check", action="store_true")
    parser.add_argument("--skip-cpp-test", action="store_true")
    parser.add_argument("--sdk-includes", type=Path, default=None)
    args = parser.parse_args(argv)

    report: list[dict] = []
    if not args.skip_cpp_test:
        report.append(run_pure_cpp_test())
    if args.native_syntax_check:
        report.extend(run_native_syntax_check(args.sdk_includes or default_sdk_includes()))

    if not report:
        parser.error("Nothing selected: provide --native-syntax-check with --skip-cpp-test")

    passed = all(item["passed"] for item in report)
    for item in report:
        print(f"{'PASS' if item['passed'] else 'FAIL'}: {item['name']}")
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
