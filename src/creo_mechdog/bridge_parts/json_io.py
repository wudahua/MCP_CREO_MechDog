"""Atomic JSON/text file I/O extracted from ``bridge.py`` (DEV-119).

The retry budgets, Win32 handle helpers and the atomic-replace primitive stay
patchable on ``creo_mechdog.bridge``; this module resolves them through
``runtime.module`` on every call so ``patch.object(bridge, name)`` keeps
reaching the code that actually executes.
"""

from __future__ import annotations

import json
import os
import stat
import uuid
from pathlib import Path
from typing import TextIO

from creo_mechdog.bridge_runtime import BridgeRuntime


def _open_json_reader(runtime: BridgeRuntime, path: Path) -> TextIO:
    if os.name != "nt":
        return path.open(encoding="utf-8-sig")
    # CRT readers omit FILE_SHARE_DELETE and can block an otherwise atomic rename.
    # Share read/write/delete; the handle still reads one complete file version.
    handle = runtime.module._create_file(
        str(path), 0x80000000, 0x1 | 0x2 | 0x4, None, 3, 0x80, None
    )
    if handle == runtime.module.ctypes.c_void_p(-1).value:
        error = runtime.module.ctypes.WinError(runtime.module.ctypes.get_last_error())
        error.filename = str(path)
        raise error
    try:
        descriptor = runtime.module.msvcrt.open_osfhandle(handle, os.O_RDONLY | os.O_BINARY)
    except BaseException:
        runtime.module._close_handle(handle)
        raise
    # open_osfhandle transfers ownership to the descriptor; never close both.
    try:
        return os.fdopen(descriptor, encoding="utf-8-sig")
    except BaseException:
        os.close(descriptor)
        raise


def read_json(runtime: BridgeRuntime, path: Path) -> dict:
    with runtime.module._open_json_reader(path) as stream:
        return json.load(stream)


def _atomic_replace(runtime: BridgeRuntime, temp: Path, path: Path) -> None:
    if os.name != "nt":
        os.replace(temp, path)
        return
    # MoveFileEx (os.replace) rejects an open destination even with shared delete.
    # FileRenameInfoEx replaces in one filesystem operation, keeping old readers
    # on the old file. Do not use ReplaceFileW: some failures remove the target.
    module = runtime.module
    ctypes = module.ctypes
    rename_info = module._FileRenameInfo
    handle = module._create_file(str(temp), 0x10000, 0x1 | 0x2 | 0x4, None, 3, 0x80, None)
    if handle == ctypes.c_void_p(-1).value:
        error = ctypes.WinError(ctypes.get_last_error())
        error.filename = str(temp)
        raise error
    try:
        name = str(path.absolute()).encode("utf-16-le")
        buffer = ctypes.create_string_buffer(
            max(ctypes.sizeof(rename_info), rename_info.name.offset + len(name) + 2)
        )
        info = rename_info.from_buffer(buffer)
        info.flags = 0x1 | 0x2  # REPLACE_IF_EXISTS | POSIX_SEMANTICS; respects read-only/ACLs.
        info.name_length = len(name)
        ctypes.memmove(ctypes.addressof(buffer) + rename_info.name.offset, name, len(name))
        if not module._set_file_information(handle, 22, buffer, len(buffer)):  # FileRenameInfoEx
            code = ctypes.get_last_error()
            if code in (1, 50, 87):  # Filesystem/Windows lacks the extended rename API.
                os.replace(temp, path)
            else:
                error = ctypes.WinError(code)
                error.filename = str(temp)
                error.filename2 = str(path)
                raise error
    finally:
        module._close_handle(handle)


def _is_readonly_file(target: Path) -> bool:
    """True only when ``target`` exists and carries FILE_ATTRIBUTE_READONLY.

    Missing destinations (first write) or transient AV/indexer locks on stat()
    are not proof of a permanent read-only or ACL failure.
    """
    try:
        return bool(target.stat().st_file_attributes & stat.FILE_ATTRIBUTE_READONLY)
    except OSError:
        return False


def _unlink_with_retry(runtime: BridgeRuntime, temp: Path) -> None:
    """Remove a writer's own temporary file, tolerating brief Windows sharing locks."""
    module = runtime.module
    clock = runtime.clock
    deadline = clock.monotonic() + module.JSON_UNLINK_RETRY_TIMEOUT
    delay = 0.01
    for attempt in range(1, module.JSON_UNLINK_MAX_ATTEMPTS + 1):
        try:
            temp.unlink(missing_ok=True)
            return
        except OSError as exc:
            winerror = getattr(exc, "winerror", None)
            retryable = os.name == "nt" and winerror in (5, 32, 33)
            if retryable and winerror == 5 and module._is_readonly_file(temp):
                retryable = False
            remaining = deadline - clock.monotonic()
            if not retryable or remaining <= 0 or attempt == module.JSON_UNLINK_MAX_ATTEMPTS:
                raise
            clock.sleep(min(delay, remaining))
            delay = min(delay * 2, 0.05)


def _replace_json(runtime: BridgeRuntime, temp: Path, path: Path) -> None:
    module = runtime.module
    clock = runtime.clock
    deadline = clock.monotonic() + module.JSON_REPLACE_TIMEOUT
    delay = 0.005
    for attempt in range(1, module.JSON_REPLACE_MAX_ATTEMPTS + 1):
        try:
            module._atomic_replace(temp, path)
            return
        except OSError as exc:
            winerror = getattr(exc, "winerror", None)
            retryable = os.name == "nt" and winerror in (5, 32, 33)
            # WinError 5 also covers permanent ACL/read-only failures. Only a
            # confirmed FILE_ATTRIBUTE_READONLY on path or temp is non-retryable;
            # transient AV/indexer locks on stat() keep retryable=True within budget.
            if retryable and winerror == 5:
                retryable = not (module._is_readonly_file(path) or module._is_readonly_file(temp))
            remaining = deadline - clock.monotonic()
            if not retryable or remaining <= 0 or attempt == module.JSON_REPLACE_MAX_ATTEMPTS:
                exc.add_note(
                    f"JSON atomic replace failed: {path}; attempts={attempt}; "
                    f"budget={module.JSON_REPLACE_TIMEOUT}s"
                )
                raise
            clock.sleep(min(delay, remaining))
            delay = min(delay * 2, 0.05)


def write_json(runtime: BridgeRuntime, path: Path, value: dict, *, durable: bool = False) -> None:
    content = json.dumps(value, ensure_ascii=False, indent=2)
    # The final path can fit under the Windows limit while the old name with
    # an appended UUID does not. Only the directory must match for replacement.
    temp = path.with_name(f".{uuid.uuid4().hex}.tmp")
    owned = False
    try:
        with temp.open("x", encoding="utf-8") as stream:
            owned = True
            stream.write(content)
            if durable:
                stream.flush()
                os.fsync(stream.fileno())
        runtime.module._replace_json(temp, path)
    except BaseException as exc:
        if owned:
            try:
                runtime.module._unlink_with_retry(temp)
            except OSError as cleanup_error:
                exc.add_note(
                    f"Could not remove this writer's temporary file {temp}: {cleanup_error}"
                )
        raise


def _write_stamp_text(runtime: BridgeRuntime, path: Path, text: str) -> None:
    """Replace a plain-text cache marker atomically."""
    temp = path.with_suffix(path.suffix + f".{uuid.uuid4().hex}.tmp")
    try:
        temp.write_text(text, encoding="utf-8")
        runtime.module._replace_json(temp, path)
    except BaseException:
        runtime.module._unlink_with_retry(temp)
        raise
