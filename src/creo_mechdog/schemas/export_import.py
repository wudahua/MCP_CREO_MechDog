"""Export and import operation models (DEV-118 / T3.2).

Moved verbatim out of :mod:`creo_mechdog.schema` so the public module stays a
facade. This module holds the STL/JPEG option models, the export entry and the
geometry import entry."""

from __future__ import annotations

import hashlib
import math
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import BeforeValidator, Field, field_validator, model_validator

from creo_mechdog.schema_base import Label, StrictModel


def _stl_chord_height(value: Any) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("chord_height_mm must be a number of millimeters, not a boolean")
    number = float(value)
    if not math.isfinite(number) or number <= 0.0:
        raise ValueError("chord_height_mm must be a finite positive number of millimeters")
    return number


def _stl_angle_control(value: Any) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("angle_control must be a number, not a boolean")
    number = float(value)
    if not math.isfinite(number) or not 0.0 <= number <= 1.0:
        raise ValueError("angle_control must be finite and within 0.0..1.0")
    return number


class StlOptions(StrictModel):
    """Optional STL quality request (BUG-130 Task 6).

    ``chord_height_mm`` and ``angle_control`` are passed to the tessellation
    input; the receipt repeats both the requested millimeters and the native
    value actually given to the SDK, and never claims they were measured.
    """

    chord_height_mm: Annotated[float, BeforeValidator(_stl_chord_height)] = 0.05
    angle_control: Annotated[float, BeforeValidator(_stl_angle_control)] = 0.1


def _validate_view_matrix(value: Any) -> list[list[float]] | None:
    if value is None:
        return None
    if not isinstance(value, (list, tuple)) or len(value) != 3:
        raise ValueError("jpeg_options.view_matrix must be a 3x3 rotation matrix")
    rows: list[list[float]] = []
    for r_idx, row in enumerate(value):
        if not isinstance(row, (list, tuple)) or len(row) != 3:
            raise ValueError(f"jpeg_options.view_matrix[{r_idx}] must have 3 finite numbers")
        parsed_row: list[float] = []
        for c_idx, item in enumerate(row):
            if isinstance(item, bool) or not isinstance(item, (int, float)):
                raise ValueError(
                    f"jpeg_options.view_matrix[{r_idx}][{c_idx}] must be a finite number"
                )
            num = float(item)
            if not math.isfinite(num):
                raise ValueError(f"jpeg_options.view_matrix[{r_idx}][{c_idx}] must be finite")
            parsed_row.append(num)
        rows.append(parsed_row)
    for i in range(3):
        for j in range(3):
            dot_val = sum(rows[i][k] * rows[j][k] for k in range(3))
            target = 1.0 if i == j else 0.0
            if abs(dot_val - target) > 1e-4:
                raise ValueError(
                    "jpeg_options.view_matrix must be orthonormal (M * M^T = I within 1e-4). "
                    "Rows are orthonormal view axes (row0=right, row1=up, row2=view direction; "
                    "ProMatrix row-vector convention: v' = v * M, i.e. dot products of rows). "
                    "If you computed a Gram-Schmidt basis from cross products, re-check row vs "
                    "column layout: a non-transposed [u, v, w] basis fails M*M^T=I while "
                    "[u, v, w] row placement passes. Verify with max(abs(M*M^T-I)) <= 1e-4."
                )
    det = (
        rows[0][0] * (rows[1][1] * rows[2][2] - rows[1][2] * rows[2][1])
        - rows[0][1] * (rows[1][0] * rows[2][2] - rows[1][2] * rows[2][0])
        + rows[0][2] * (rows[1][0] * rows[2][1] - rows[1][1] * rows[2][0])
    )
    if abs(det - 1.0) > 1e-4:
        raise ValueError(
            f"jpeg_options.view_matrix must be right-handed (det=+1 within 1e-4, got {det:.6f})"
        )
    return rows


#: BUG-240: natural-language shorthands accepted for ``JpegOptions.view``.
#: ``iso`` is the common shorthand for the isometric view and used to be refused
#: by the enum even though the native executor only ever receives the canonical
#: name, so the alias is normalized here instead of at the tool boundary.
JPEG_VIEW_ALIASES = {"iso": "isometric"}


def _validate_target_mm(value: Any) -> list[float] | None:
    if value is None:
        return None
    if not isinstance(value, (list, tuple)) or len(value) != 3:
        raise ValueError("jpeg_options.target_mm must be a 3-element [x, y, z] list in mm")
    out: list[float] = []
    for idx, item in enumerate(value):
        if isinstance(item, bool) or not isinstance(item, (int, float)):
            raise ValueError(f"jpeg_options.target_mm[{idx}] must be a finite number")
        num = float(item)
        if not math.isfinite(num):
            raise ValueError(f"jpeg_options.target_mm[{idx}] must be finite")
        out.append(num)
    return out


class JpegOptions(StrictModel):
    focus_box_mm: list[Annotated[list[float], BeforeValidator(_validate_target_mm)]] | None = Field(
        None, min_length=2, max_length=2
    )
    padding_ratio: float | None = Field(None, ge=0, le=1, strict=True)

    @model_validator(mode="after")
    def check_focus(self):
        if self.focus_box_mm is not None:
            lo, hi = self.focus_box_mm
            if any(a >= b for a, b in zip(lo, hi)) or self.target_mm is not None or self.zoom != 1:
                raise ValueError("focus_box_mm needs increasing bounds and excludes target_mm/zoom")
        elif self.padding_ratio is not None:
            raise ValueError("padding_ratio requires focus_box_mm")
        return self

    view: Literal["isometric", "front", "back", "top", "bottom", "left", "right"] = "isometric"
    view_matrix: Annotated[list[list[float]] | None, BeforeValidator(_validate_view_matrix)] = None
    width_px: Annotated[int, Field(strict=True, ge=200, le=2400)] = 800
    height_px: Annotated[int, Field(strict=True, ge=200, le=2400)] = 600
    fit: Literal["default", "tight", "bbox"] = "default"
    fit_scope: Literal["solids", "all_geometry"] = "solids"
    display_style: Literal["default", "shaded", "shaded_with_edges", "shaded_with_reflection"] = (
        "default"
    )
    zoom: Annotated[float, Field(ge=0.1, le=20.0)] = 1.0
    target_mm: Annotated[list[float] | None, BeforeValidator(_validate_target_mm)] = None

    @field_validator("view", mode="before")
    @classmethod
    def _normalize_view(cls, value: Any) -> Any:
        """Accept a documented alias and pass everything else to the enum."""
        if isinstance(value, str):
            return JPEG_VIEW_ALIASES.get(value.strip().lower(), value)
        return value

    def model_dump(self, **kwargs: Any) -> dict[str, Any]:
        data = super().model_dump(**kwargs)
        if data.get("view_matrix") is None:
            data.pop("view_matrix", None)
        else:
            # BUG-316: native dispatch ignores ``view`` when ``view_matrix`` is set,
            # so drop the default 'isometric' echo to avoid misleading receipts.
            data.pop("view", None)
        if data.get("fit") == "default":
            data.pop("fit", None)
        if data.get("fit_scope") == "solids":
            data.pop("fit_scope", None)
        if data.get("display_style") == "default":
            data.pop("display_style", None)
        if data.get("zoom") == 1.0:
            data.pop("zoom", None)
        for key in ("focus_box_mm", "padding_ratio"):
            if data.get(key) is None:
                data.pop(key, None)
        if data.get("target_mm") is None:
            data.pop("target_mm", None)
        return data


class ExportOp(StrictModel):
    op: Literal["export"]
    format: Literal["step", "stl", "iges", "jpeg", "pdf", "native_bundle"] = "step"
    stl_options: StlOptions | None = None
    jpeg_options: JpegOptions | None = None

    @model_validator(mode="after")
    def _options_match_format(self):
        if self.stl_options is not None and self.format != "stl":
            raise ValueError("stl_options is only valid when format is 'stl'")
        if self.jpeg_options is not None and self.format != "jpeg":
            raise ValueError("jpeg_options is only valid when format is 'jpeg'")
        return self


#: BUG-124/C1: the suffixes the two import formats actually ship with. The
#: extension is the only offline evidence that the file matches ``format``; the
#: native side re-checks neither name nor content beyond the importer's own code.
IMPORT_GEOMETRY_SUFFIXES = {
    "step": (".stp", ".step"),
    "iges": (".igs", ".iges"),
}


class ImportGeometryOp(StrictModel):
    """BUG-124/C1: import one STEP or IGES file into its own new part.

    ``ProIntfimportModelWithOptionsMdlnameCreate`` always creates a model, so
    this operation is the single operation of a new plan: the imported part is
    what ``assemble_component`` then places, and the job never writes into
    another model. ``profile`` is optional and defaults to Creo's own import
    settings: the header documents that once a profile is set it stays valid for
    the whole session, so a per-job tool only passes one when the caller insists
    (``profile_source`` in the receipt says which way the job went).

    Both digests are optional on input and filled in from the files on disk
    when omitted; the native side re-hashes them before importing, so a file
    swapped between submission and execution fails instead of being imported
    silently.
    """

    label: Label | None = None
    op: Literal["import_geometry"]
    file: Annotated[str, Field(min_length=1, max_length=220)]
    profile: Annotated[str, Field(min_length=1, max_length=220)] | None = None
    format: Literal["step", "iges"]
    mode: Literal["new_part", "add", "cut", "new_body"] = "new_part"
    step_units: Literal["meters", "millimeters"] | None = None
    frame_anchor: dict[str, Any] | None = None
    deferred_package_path: bool = False
    file_sha256: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")] | None = None
    profile_sha256: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")] | None = None

    @field_validator("profile", mode="before")
    @classmethod
    def _absolute_existing_profile(cls, value: str | None) -> str | None:
        if value is None:
            return None
        if not isinstance(value, str) or not value.strip():
            raise ValueError("import_geometry file/profile must be a non-empty path")
        candidate = Path(value).expanduser()
        resolved = (candidate if candidate.is_absolute() else Path.cwd() / candidate).resolve()
        if not resolved.is_file():
            raise ValueError(f"import_geometry path does not exist: {resolved}")
        return str(resolved)

    @model_validator(mode="after")
    def _format_matches_file_and_digests_are_real(self):
        if not isinstance(self.file, str) or not self.file.strip():
            raise ValueError("import_geometry file/profile must be a non-empty path")
        if self.deferred_package_path:
            raw_file = self.file.strip()
            if (
                "\\" in raw_file
                or ":" in raw_file
                or raw_file.startswith("/")
                or ".." in raw_file.split("/")
            ):
                raise ValueError(
                    "import_geometry deferred_package_path requires a safe relative POSIX path"
                )
            suffixes = IMPORT_GEOMETRY_SUFFIXES[self.format]
            actual_suffix = Path(raw_file).suffix.lower()
            if actual_suffix not in suffixes:
                raise ValueError(
                    f"import_geometry format={self.format} needs a {' or '.join(suffixes)} file, "
                    f"but file ends with {actual_suffix or 'no suffix'}"
                )
            if self.file_sha256 is None:
                raise ValueError(
                    "import_geometry deferred_package_path requires an explicit 64-hex file_sha256"
                )
            if self.profile is not None:
                raise ValueError(
                    "import_geometry deferred_package_path does not accept an inline profile path"
                )
            if self.profile_sha256 is not None:
                raise ValueError("import_geometry profile_sha256 was given without a profile")
            self.file = raw_file
            return self
        candidate = Path(self.file).expanduser()
        resolved = (candidate if candidate.is_absolute() else Path.cwd() / candidate).resolve()
        if not resolved.is_file():
            raise ValueError(f"import_geometry path does not exist: {resolved}")
        self.file = str(resolved)
        suffixes = IMPORT_GEOMETRY_SUFFIXES[self.format]
        actual_suffix = Path(self.file).suffix.lower()
        if actual_suffix not in suffixes:
            raise ValueError(
                f"import_geometry format={self.format} needs a {' or '.join(suffixes)} file, "
                f"but file ends with {actual_suffix or 'no suffix'}; the extension is the only "
                "offline check that the file is the format it claims"
            )
        if self.profile is None and self.profile_sha256 is not None:
            raise ValueError(
                "import_geometry profile_sha256 was given without a profile; Creo's default "
                "import settings are not a file this tool can hash"
            )
        for field, path in (
            ("file_sha256", self.file),
            ("profile_sha256", self.profile),
        ):
            if path is None:
                continue
            digest = hashlib.sha256(Path(path).read_bytes()).hexdigest()
            declared = getattr(self, field)
            if declared is None:
                setattr(self, field, digest)
            elif declared != digest:
                raise ValueError(
                    f"import_geometry {field} does not match the file on disk ({digest}); "
                    "recompute it instead of importing changed input"
                )
        return self
