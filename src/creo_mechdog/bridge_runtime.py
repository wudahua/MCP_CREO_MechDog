"""Injected runtime seam shared by ``bridge.py`` and its extracted domains (DEV-119).

``bridge.py`` must stay the only owner of the module-level objects that tests
replace through ``unittest.mock.patch.object(bridge, name)`` — ``ROOT``,
``JOBS``, ``time``, ``_REAL_POPEN``, ``config``, ``read_json`` and friends.
Extracted ``bridge_parts`` modules cannot import ``bridge`` (that would be a
reverse import cycle), so ``bridge.runtime()`` forwards the live bindings in
this dataclass instead.

Every field is a snapshot taken at call time, so a patched ``ROOT`` / ``JOBS`` /
``time`` is still what the extracted code executes against. Patchable
collaborators are resolved through ``runtime.module`` per call, never captured
at import time.
"""

from __future__ import annotations

import ctypes
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class BridgeRuntime:
    """Live view of bridge state handed to extracted domains."""

    #: The ``creo_mechdog.bridge`` module itself. Patchable collaborators such as
    #: ``read_json``, ``write_json``, ``config``, ``job_path`` and ``now`` are
    #: looked up on it per call so ``patch.object(bridge, name)`` keeps working.
    module: Any
    root: Path
    jobs: Path
    clock: Any
    hidden_flags: int


def runtime() -> BridgeRuntime:
    """Snapshot the live, patchable bridge bindings for extracted domains (DEV-119).

    The bridge module is looked up in ``sys.modules`` so the composition root can
    live here without a reverse import. Values are read on every call, which
    keeps ``patch.object(bridge, name)`` effective for the executed code.
    """
    module = sys.modules["creo_mechdog.bridge"]
    return BridgeRuntime(
        module=module,
        root=module.ROOT,
        jobs=module.JOBS,
        clock=module.time,
        hidden_flags=module.HIDDEN,
    )


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _pid_alive(pid: object) -> bool:
    """True only when pid provably names a running process.

    An unverifiable identity (None, malformed, or an OS answer other than
    "no such process") keeps the channel claim: the channel is never freed by
    guessing from missing evidence.
    """
    if not isinstance(pid, int) or pid <= 0:
        return True
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    open_process = kernel.OpenProcess
    open_process.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32]
    open_process.restype = ctypes.c_void_p
    handle = open_process(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        # Only ERROR_INVALID_PARAMETER states the process is gone; anything
        # else (e.g. access denied) still proves the process exists.
        return ctypes.get_last_error() != 87
    try:
        get_exit_code = kernel.GetExitCodeProcess
        get_exit_code.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint32)]
        get_exit_code.restype = ctypes.c_int
        exit_code = ctypes.c_uint32()
        if not get_exit_code(handle, ctypes.byref(exit_code)):
            return True  # cannot determine; keep the claim
        return exit_code.value == 0x103  # STILL_ACTIVE
    finally:
        kernel.CloseHandle(ctypes.c_void_p(handle))
