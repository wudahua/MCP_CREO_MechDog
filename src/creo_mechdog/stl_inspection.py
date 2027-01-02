"""Bounded inspection of an explicit local STL. No Creo, registry or file writes."""

from __future__ import annotations

import hashlib
import math
import os
import re
import stat
import struct
from collections.abc import Iterator
from pathlib import Path
from typing import BinaryIO

from .stl_diagnostics import MeshDiagnostics
from .stl_recognition import MAX_RECOGNITION_FACETS, recognize

MAX_BYTES = 128 * 1024 * 1024
MAX_FACETS = 2_000_000
MAX_LINE = 4096
FACET = struct.Struct("<12fH")
NUMBER = re.compile(rb"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?")


def _vector(tokens: list[bytes]) -> tuple[float, ...]:
    if len(tokens) != 3 or not all(NUMBER.fullmatch(t) for t in tokens):
        raise ValueError("Invalid STL vector")
    return tuple(map(float, tokens))


def _ascii(lines: Iterator[list[bytes]]) -> Iterator[tuple[float, ...]]:
    if next(lines, [])[:1] != [b"solid"]:
        raise ValueError("Expected ASCII solid or a binary STL with exact facet count")
    for tokens in lines:
        if tokens[0] == b"endsolid":
            if next(lines, None) is not None:
                raise ValueError("Expected a single STL solid without trailing data")
            return
        if tokens[:2] != [b"facet", b"normal"]:
            raise ValueError("Expected STL facet normal")
        values = _vector(tokens[2:])
        if next(lines, []) != [b"outer", b"loop"]:
            raise ValueError("Expected STL outer loop")
        for _ in range(3):
            vertex = next(lines, [])
            if vertex[:1] != [b"vertex"]:
                raise ValueError("Expected three STL vertices")
            values += _vector(vertex[1:])
        if next(lines, []) != [b"endloop"] or next(lines, []) != [b"endfacet"]:
            raise ValueError("Incomplete STL facet")
        yield values
    raise ValueError("Missing STL endsolid")


def _signature(info: os.stat_result) -> tuple[int, ...]:
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns


def _read_mesh(
    stream: BinaryIO, size: int, offset: int, limit: int, mesh=None, diagnostics=None
) -> dict:
    head = stream.read(84)
    n = struct.unpack_from("<I", head, 80)[0] if len(head) == 84 else 0
    binary = size == 84 + n * FACET.size and len(head) == 84
    digest = hashlib.sha256()
    stream.seek(0)

    def lines() -> Iterator[list[bytes]]:
        left = size
        while left:
            line = stream.readline(min(MAX_LINE + 1, left))
            if not line or len(line) > MAX_LINE or b"\x00" in line:
                raise ValueError("Truncated or invalid ASCII STL line")
            digest.update(line)
            if left == size:
                tokens = line.removeprefix(b"\xef\xbb\xbf").lower().split()
            else:
                tokens = line.lower().split()
            left -= len(line)
            if tokens:
                yield tokens

    def records() -> Iterator[tuple[float, ...]]:
        if n > MAX_FACETS:
            raise ValueError("STL exceeds facet limit")
        digest.update(stream.read(84))
        for _ in range(n):
            record = stream.read(FACET.size)
            if len(record) != FACET.size:
                raise ValueError("Truncated binary STL")
            digest.update(record)
            yield FACET.unpack(record)[:12]

    lower, upper = [math.inf] * 3, [-math.inf] * 3
    triangles = []
    total = 0
    for face in records() if binary else _ascii(lines()):
        if total >= MAX_FACETS:
            raise ValueError("STL exceeds facet limit")
        if not all(map(math.isfinite, face)):
            raise ValueError("Non-finite STL coordinate or normal")
        if diagnostics is not None:
            diagnostics.add(face)
        if mesh is not None:
            if total >= MAX_RECOGNITION_FACETS:
                raise ValueError(
                    "Recognition supports at most 50000 facets; inspect without recognition"
                )
            mesh.append((face[3:6], face[6:9], face[9:12]))
        for axis in range(3):
            values = face[3 + axis :: 3]
            lower[axis] = min(lower[axis], *values)
            upper[axis] = max(upper[axis], *values)
        if offset <= total < offset + limit:
            triangles.append([list(face[i : i + 3]) for i in (3, 6, 9)])
        total += 1
    if not total or offset >= total:
        raise ValueError("Empty STL or offset outside mesh")
    if stream.tell() != size or stream.read(1):
        raise ValueError("STL changed during inspection")
    end = offset + len(triangles)
    return {
        "source_kind": "stl_file",
        "format": "binary" if binary else "ascii",
        "sha256": digest.hexdigest(),
        "size_bytes": size,
        "triangle_count": total,
        "units": "unspecified",
        "bounding_box": {"min": lower, "max": upper},
        "offset": offset,
        "triangles": triangles,
        "next_offset": end if triangles and end < total else None,
        "model_id": None,
        "note": (
            "Raw STL coordinates. Confirm scale before using millimeters. "
            "No session model association, solid validation or feature tree."
        ),
    }


def inspect_stl(
    file_path: str,
    offset: int = 0,
    limit: int = 0,
    expected_sha256: str | None = None,
    recognize_geometry: bool = False,
    length_unit: str | None = None,
    diagnose_mesh: bool = False,
) -> dict:
    """Rescan a regular file on each request, pinning subsequent pages to its bytes."""
    if type(limit) is not int or not 0 <= limit <= 64 or type(offset) is not int or offset < 0:
        raise ValueError("Expected nonnegative offset and limit 0..64")
    if offset and (not limit or not expected_sha256):
        raise ValueError("Nonzero offset requires limit and expected_sha256 from the first page")
    if type(diagnose_mesh) is not bool or (
        diagnose_mesh and (offset or limit or recognize_geometry)
    ):
        raise ValueError("Use boolean diagnose_mesh alone on the complete mesh without paging")
    if type(recognize_geometry) is not bool or length_unit not in (None, "mm", "cm", "m", "in"):
        raise ValueError("Expected boolean recognize_geometry and optional length_unit mm/cm/m/in")
    if length_unit is not None and not recognize_geometry:
        raise ValueError("length_unit requires recognize_geometry")
    if recognize_geometry and (offset or limit):
        raise ValueError("Use recognition on the complete mesh with offset=limit=0")
    mesh = [] if recognize_geometry else None
    diagnostics = MeshDiagnostics() if diagnose_mesh else None
    if expected_sha256 is not None and not re.fullmatch(r"[0-9a-fA-F]{64}", expected_sha256):
        raise ValueError("Invalid expected_sha256")
    path = Path(file_path)
    if (
        not path.is_absolute()
        or path.suffix.lower() != ".stl"
        or file_path.startswith(("\\\\", "//"))
        or (os.name == "nt" and not re.fullmatch(r"[a-zA-Z]:", path.drive))
        or (
            os.name == "nt"
            and (
                os.path.isreserved(file_path)
                if hasattr(os.path, "isreserved")
                else path.is_reserved()
            )
        )
        or ":" in file_path[len(path.drive) :]
    ):
        raise ValueError("Provide an absolute local .stl file path")
    try:
        resolved = path.resolve(strict=True)
        if resolved.suffix.lower() != ".stl" or resolved.drive.startswith("\\\\"):
            raise ValueError("Expected a local STL file")
        info = resolved.stat()
        if not stat.S_ISREG(info.st_mode) or not 0 < info.st_size <= MAX_BYTES:
            raise ValueError("Expected a non-empty regular STL file up to 128 MiB")
        with resolved.open("rb") as stream:
            if _signature(os.fstat(stream.fileno())) != _signature(info):
                raise ValueError("STL changed before inspection")
            result = _read_mesh(stream, info.st_size, offset, limit, mesh, diagnostics)
            if _signature(os.fstat(stream.fileno())) != _signature(info) or _signature(
                path.stat()
            ) != _signature(info):
                raise ValueError("STL changed during inspection")
    except OSError as exc:
        raise ValueError("Cannot read local STL file") from exc
    if expected_sha256 is not None and expected_sha256.lower() != result["sha256"]:
        raise ValueError("STL digest mismatch; restart from offset 0")
    if mesh is not None:
        result["recognition"] = recognize(mesh, length_unit)
    if diagnostics is not None:
        result["mesh_diagnostics"] = diagnostics.summary()
    return result
