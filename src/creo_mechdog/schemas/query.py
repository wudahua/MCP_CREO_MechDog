"""UDF, tree dump and mass property query models (DEV-118 / T3.2).

Moved verbatim out of :mod:`creo_mechdog.schema` so the public module stays a
facade. This module holds the UDF inspect/create entries, the tree dump entry
and the mass properties entry."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import Field, StrictBool

from creo_mechdog.schema_base import Label, StrictModel


class ExportIrSourceOp(StrictModel):
    """C3 read-only native export of source feature tree, sections, anchors, and baseline."""

    op: Literal["export_ir_source"]
    include_history_anchors: StrictBool = True
    include_constraints: StrictBool = True
    include_suppressed: StrictBool = True


class UdfInspectOp(StrictModel):
    op: Literal["udf_inspect"]
    file_path: Annotated[str, Field(min_length=1, max_length=250)]
    instance: Label | None = None


class UdfCreateOp(StrictModel):
    op: Literal["udf_create"]
    label: Label
    file_path: Annotated[str, Field(min_length=1, max_length=250)]
    instance: Label | None = None
    references: dict[str, dict[str, Any]]
    dimensions: dict[str, float] = {}


class DumpTreeOp(StrictModel):
    op: Literal["dump_tree"]
    feature: str | int


class MassPropertiesOp(StrictModel):
    """FEAT-057: read-only mass properties of the model itself.

    Parts, sheetmetal parts and assemblies are read. ``density_g_cm3`` is an
    explicit what-if input, used only when the model's own material carries no
    usable density. It never replaces a real material density, and the receipt
    reports which source produced the mass. An assembly total is only reported
    when every active component has a material and resolved.
    """

    op: Literal["mass_properties"]
    density_g_cm3: Annotated[float | None, Field(gt=0, le=30)] = None
