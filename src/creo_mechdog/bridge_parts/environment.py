"""Installation config and process-environment resolution (DEV-119).

Extracted from ``bridge.py``. ``config`` is one of the most frequently patched
bridge bindings, so every internal caller here reads it through
``runtime.module`` and the facade keeps returning the same values.
"""

from __future__ import annotations

import os
import re
import shutil
import sys
from pathlib import Path

from creo_mechdog.bridge_runtime import BridgeRuntime


def config(runtime: BridgeRuntime) -> dict:
    if not (runtime.root / "config.json").is_file():
        raise ValueError(
            "Missing config.json: run setup.ps1, or copy config.example.json and set your installation paths"
        )
    value = runtime.module.read_json(runtime.root / "config.json")
    runtime.module.validate_local_path(value.get("creo_root"), "creo_root")
    value["vcvars64_env"] = runtime.module.validate_compiler_env(value.get("vcvars64_env"))
    if value["vcvars64_env"] is None:
        runtime.module.validate_local_path(value.get("vcvars64"), "vcvars64")
    return value


def license_setting_state(value: str | None) -> str:
    """Describe local paths/server specs without exposing the license value."""
    if not value or not value.strip():
        return "unset"
    states = []
    for item in value.split(";"):
        item = os.path.expandvars(item.strip().strip('"'))
        if not item:
            continue
        if re.fullmatch(r"(?:\d+)?@[^\s;]+", item):
            states.append("server_unverified")
        elif Path(item).is_file():
            states.append("local_file_exists")
        elif Path(item).is_dir():
            states.append("local_directory_exists")
        elif any(c in item for c in "\\/:") or item.lower().endswith((".dat", ".lic")):
            states.append("missing_local_path")
        else:
            states.append("unrecognized_unverified")
    if not states:
        return "unset"
    if len(set(states)) == 1:
        return states[0]
    return "partially_missing" if "missing_local_path" in states else "mixed_unverified"


def resolve_license_environment(runtime: BridgeRuntime) -> tuple[str | None, dict]:
    """Fallback only for an unset value or an entirely missing local path list."""
    configured = os.environ.get("PTC_D_LICENSE_FILE")
    env_state = runtime.module.license_setting_state(configured)
    psf_value = None
    psf = Path(runtime.module.config()["creo_root"]) / "Parametric/bin/parametric.psf"
    if psf.is_file():
        for line in psf.read_text(encoding="utf-8", errors="replace").splitlines():
            match = re.search(r"PTC_D_LICENSE_FILE[^=]*=(.+)$", line, re.I)
            if match and not line.lstrip().startswith("#"):
                psf_value = match[1].strip()
                break
    psf_state = runtime.module.license_setting_state(psf_value)
    use_psf = env_state in ("unset", "missing_local_path") and psf_state not in (
        "unset",
        "missing_local_path",
    )
    selected = psf_value if use_psf else configured
    selected_state = psf_state if use_psf else env_state
    warnings = []
    if env_state == "missing_local_path":
        warnings.append(
            "Environment license paths do not exist; using parametric.psf"
            if use_psf
            else "Environment license paths do not exist and parametric.psf has no usable fallback; correct the local license setting"
        )
    if selected_state == "partially_missing":
        warnings.append("Some local license paths do not exist; retained other configured entries")
    return selected, {
        "source": "parametric.psf" if use_psf else ("environment" if configured else "unset"),
        "environment_state": env_state,
        "psf_state": psf_state,
        "selected_state": selected_state,
        "fallback_used": use_psf and env_state != "unset",
        "warnings": warnings,
    }


def windows_process_environment() -> dict[str, str]:
    """Supply Windows prerequisites omitted by restricted stdio host environments."""
    import win32api
    import win32profile
    import win32security

    env = os.environ.copy()
    token = win32security.OpenProcessToken(win32api.GetCurrentProcess(), 10)
    try:
        defaults = win32profile.CreateEnvironmentBlock(token, False)
    finally:
        token.Close()
    # Restore only Windows runtime variables, without importing unrelated user
    # credentials, third-party configuration or overriding the MCP host's PATH.
    prerequisites = {
        "ALLUSERSPROFILE",
        "COMPUTERNAME",
        "COMSPEC",
        "COMMONPROGRAMFILES",
        "COMMONPROGRAMFILES(X86)",
        "COMMONPROGRAMW6432",
        "NUMBER_OF_PROCESSORS",
        "OS",
        "PROCESSOR_IDENTIFIER",
        "PROCESSOR_LEVEL",
        "PROCESSOR_REVISION",
        "PROGRAMDATA",
        "PROGRAMFILES",
        "PROGRAMFILES(X86)",
        "PROGRAMW6432",
        "PUBLIC",
        "SYSTEMROOT",
        "SYSTEMDRIVE",
        "TMP",
        "USERDOMAIN",
        "USERDOMAIN_ROAMINGPROFILE",
        "WINDIR",
    }
    for key, value in defaults.items():
        if key.upper() in prerequisites:
            env.setdefault(key.upper(), value)
    windows_root = env.get("SYSTEMROOT") or env.get("SystemRoot")
    if not windows_root:
        raise ValueError("SYSTEMROOT is required for Creo processes")
    env.setdefault("COMSPEC", str(Path(windows_root) / "System32/cmd.exe"))
    if "TEMP" in env and "TMP" not in os.environ:
        env["TMP"] = env["TEMP"]
    return env


def native_environment(runtime: BridgeRuntime) -> dict[str, str]:
    settings = runtime.module.config()
    common = Path(settings["creo_root"]) / "Common Files"
    env = runtime.module.windows_process_environment()
    # FEAT-072: a session selected at runtime outranks config.json for every
    # worker this service starts, so a client can leave `selection_required`
    # without editing the file or restarting the connector. The native worker
    # still rejects a fallback when the id is gone.
    selected = runtime.module.selected_session(settings)
    if selected:
        env["MECHDOG_CREO_SESSION_ID"] = selected
    else:
        env.pop("MECHDOG_CREO_SESSION_ID", None)
    # An explicit setting overrides the inherited diagnostic environment.
    if settings.get("stl_deviation") is True:
        env["MECHDOG_STL_DEVIATION"] = "1"
    elif settings.get("stl_deviation") is False:
        env.pop("MECHDOG_STL_DEVIATION", None)
    env["PRO_COMM_MSG_EXE"] = str(common / "x86e_win64/obj/pro_comm_msg.exe")
    env["PATH"] = (
        os.pathsep.join(
            str(common / p) for p in ("x86e_win64/lib", "x86e_win64/obj", "libs/dfor/lib")
        )
        + os.pathsep
        + env.get("PATH", "")
    )
    # Child-process environment only; do not return or log the license value.
    license_value, _ = runtime.module.resolve_license_environment()
    if license_value:
        env["PTC_D_LICENSE_FILE"] = license_value
    return env


def check_environment(runtime: BridgeRuntime) -> dict:
    c = runtime.module.config()
    root = Path(c["creo_root"])
    common = root / "Common Files"
    sdk = common / "protoolkit"
    files = {
        "creo_executable": root / "Parametric/bin/parametric.exe",
        "toolkit_headers": sdk / "includes/ProToolkit.h",
        "async_library": sdk / "x86e_win64/obj/ptasyncmd.lib",
        "toolkit_library": sdk / "x86e_win64/obj/protkmd_NU.lib",
        "toolkit_dll_library": sdk / "x86e_win64/obj/protk_dllmd_NU.lib",
        "ucore_library": sdk / "x86e_win64/obj/ucore.lib",
        "udata_library": sdk / "x86e_win64/obj/udata.lib",
        "communication_executable": common / "x86e_win64/obj/pro_comm_msg.exe",
        "metric_template": common / "templates/mmns_part_solid_abs.prt",
        "metric_assembly_template": common / "templates/mmns_asm_design_abs.asm",
    }
    checks = {key: {"exists": p.is_file(), "path": str(p)} for key, p in files.items()}
    explicit_env = runtime.module.validate_compiler_env(c.get("vcvars64_env")) is not None
    checks["compiler_setup"] = (
        {"exists": True, "path": "config.json:vcvars64_env", "source": "vcvars64_env"}
        if explicit_env
        else {"exists": Path(c["vcvars64"]).is_file(), "path": c["vcvars64"]}
    )
    license_value, license_diagnostics = runtime.module.resolve_license_environment()
    return {
        "platform": sys.platform,
        "creo_root": str(root),
        "checks": checks,
        "ready_to_build": all(item["exists"] for item in checks.values()),
        "compiler_environment": (
            "unverified_here; build uses explicit vcvars64_env and checks compiler, UCRT and Windows SDK"
            if explicit_env
            else "unverified_here; build runs vcvars64 and checks compiler, UCRT and Windows SDK"
        ),
        "license_setting_present": bool(license_value),
        "license_diagnostics": license_diagnostics,
        "license_usable": "unverified_here; only successful native feature creation proves it",
        "transport": "stdio",
        "development_tools": {
            "git_available": shutil.which("git") is not None,
            "git_required_for_mcp": False,
            "scope": "Optional Git provenance only; extracted releases use directory source hashes",
        },
        "supported_features": [
            op
            for op in runtime.module.REGISTERED_OPERATIONS
            if op not in runtime.module.UNAVAILABLE_OPERATIONS
        ],
        "complete_creo_coverage": False,
    }
