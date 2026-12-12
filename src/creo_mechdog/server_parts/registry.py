"""Ordered MCP tool registration (DEV-119).

``server.py`` registers these callables in exactly this order so
``mcp.list_tools()`` keeps its names, descriptions, schemas and order.
"""

from __future__ import annotations

from creo_mechdog.server_parts import (
    tools_assembly,
    tools_attributes,
    tools_drawing,
    tools_drawing_annotations,
    tools_drawing_edit,
    tools_feature,
    tools_inspection,
    tools_jobs,
    tools_model,
    tools_model_io,
    tools_server,
    tools_service,
    tools_sheetmetal,
    tools_sketch_solid,
    tools_surface,
    tools_udf,
)

TOOLS = (
    tools_service.TOOLS
    + tools_jobs.TOOLS
    + tools_server.TOOLS
    + tools_model.TOOLS
    + tools_feature.TOOLS
    + tools_sketch_solid.TOOLS
    + tools_sheetmetal.TOOLS
    + tools_assembly.TOOLS
    + tools_attributes.TOOLS
    + tools_inspection.TOOLS
    + tools_model_io.TOOLS
    + tools_drawing.TOOLS
    + tools_surface.TOOLS
    + tools_drawing_edit.TOOLS
    + tools_drawing_annotations.TOOLS
    + tools_udf.TOOLS
)
