"""User-defined feature inspection and placement tools.

DEV-119: moved verbatim out of ``creo_mechdog.server``; registration order
lives in ``server_parts.registry`` and names patched through the server
facade are resolved at call time.
"""

from __future__ import annotations

from typing import Any

import creo_mechdog.server as _facade
from creo_mechdog import generic_bridge as general
from creo_mechdog.server_parts.base import CREATE, READ


async def creo_inspect_udf(
    model_id: str, file_path: str, instance: str | None = None
) -> dict[str, Any]:
    """Read a local Creo UDF (.gph) reference prompts and variable dimensions. Returns a job; inspect operations[].metadata.

    The library is copied into the job directory. It is not bundled with this server.
    """
    op = dict(op="udf_inspect", file_path=file_path)
    if instance is not None:
        op["instance"] = instance
    return await _facade.invoke(general.submit, [op], model_id, None, None, None, True)


async def creo_create_udf(
    model_id: str,
    expected_revision: int,
    label: str,
    file_path: str,
    references: dict[str, dict[str, Any]],
    dimensions: dict[str, float] | None = None,
    instance: str | None = None,
) -> dict[str, Any]:
    """Place a native independent UDF group, preserving editable features. First inspect the library.

    references maps each exact prompt to a native reference; dimensions maps variable names (e.g. d11)
    to values in target model units. Interactive placement and missing-reference dialogs are disabled.
    """
    op = dict(
        op="udf_create",
        label=label,
        file_path=file_path,
        references=references,
        dimensions=dimensions or {},
    )
    if instance is not None:
        op["instance"] = instance
    return await _facade.invoke(general.submit, [op], model_id, None, expected_revision)


TOOLS = (
    (creo_inspect_udf, READ),
    (creo_create_udf, CREATE),
)
