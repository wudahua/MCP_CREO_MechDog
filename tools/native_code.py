"""Shared reader for the native sources that used to live in native/generic.cpp.

DEV-004 P3 split generic.cpp into one core file plus domain translation units,
so a wiring test that reads ``native/generic.cpp`` now has to read the whole
family.  ``read_native("generic.cpp")`` returns that concatenation while every
other name still reads exactly one file.
"""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NATIVE = ROOT / "native"

#: server.py plus the tool handler modules split out of it (DEV-119).
SERVER_SPLIT = [
    "src/creo_mechdog/server.py",
    "src/creo_mechdog/server_parts/base.py",
    "src/creo_mechdog/server_parts/capabilities.py",
    "src/creo_mechdog/server_parts/registry.py",
    "src/creo_mechdog/server_parts/tools_assembly.py",
    "src/creo_mechdog/server_parts/tools_attributes.py",
    "src/creo_mechdog/server_parts/tools_drawing.py",
    "src/creo_mechdog/server_parts/tools_drawing_edit.py",
    "src/creo_mechdog/server_parts/tools_feature.py",
    "src/creo_mechdog/server_parts/tools_inspection.py",
    "src/creo_mechdog/server_parts/tools_jobs.py",
    "src/creo_mechdog/server_parts/tools_model.py",
    "src/creo_mechdog/server_parts/tools_model_io.py",
    "src/creo_mechdog/server_parts/tools_server.py",
    "src/creo_mechdog/server_parts/tools_service.py",
    "src/creo_mechdog/server_parts/tools_sheetmetal.py",
    "src/creo_mechdog/server_parts/tools_sketch_solid.py",
    "src/creo_mechdog/server_parts/tools_surface.py",
    "src/creo_mechdog/server_parts/tools_udf.py",
]


def read_server() -> str:
    """Return server.py plus its DEV-119 tool modules as one source string."""
    return "\n".join((ROOT / item).read_text(encoding="utf-8") for item in SERVER_SPLIT)


#: bridge.py plus the domain modules split out of it (DEV-119).
BRIDGE_SPLIT = [
    "src/creo_mechdog/bridge.py",
    "src/creo_mechdog/bridge_runtime.py",
    "src/creo_mechdog/bridge_parts/__init__.py",
    "src/creo_mechdog/bridge_parts/channel.py",
    "src/creo_mechdog/bridge_parts/json_io.py",
    "src/creo_mechdog/bridge_parts/jobs_view.py",
    "src/creo_mechdog/bridge_parts/environment.py",
    "src/creo_mechdog/bridge_parts/job_submit.py",
    "src/creo_mechdog/bridge_parts/native_build.py",
    "src/creo_mechdog/bridge_parts/observations.py",
    "src/creo_mechdog/bridge_parts/process_launch.py",
    "src/creo_mechdog/bridge_parts/session_probe.py",
    "src/creo_mechdog/bridge_parts/callback_status.py",
    "src/creo_mechdog/bridge_parts/job_compact.py",
    "src/creo_mechdog/bridge_parts/model_spec.py",
    "src/creo_mechdog/bridge_parts/win32_file_api.py",
    "src/creo_mechdog/bridge_parts/cli.py",
]


def read_bridge() -> str:
    """Return bridge.py plus its DEV-119 domain modules as one source string."""
    return "\n".join((ROOT / item).read_text(encoding="utf-8") for item in BRIDGE_SPLIT)


#: capabilities.py plus the family tables split out of it (DEV-119).
CAPABILITIES_SPLIT = [
    "src/creo_mechdog/capabilities.py",
    "src/creo_mechdog/capabilities_parts/__init__.py",
    "src/creo_mechdog/capabilities_parts/data.py",
    "src/creo_mechdog/capabilities_parts/families_service.py",
    "src/creo_mechdog/capabilities_parts/families_modeling.py",
    "src/creo_mechdog/capabilities_parts/families_surface.py",
    "src/creo_mechdog/capabilities_parts/families_assembly.py",
]


def read_capabilities() -> str:
    """Return capabilities.py plus its DEV-119 family modules as one source string."""
    return "\n".join((ROOT / item).read_text(encoding="utf-8") for item in CAPABILITIES_SPLIT)


#: generic.cpp itself and every split domain TU of the generic job.
GENERIC_SPLIT = [
    "generic.cpp",
    "generic_inspection.cpp",
    "generic_refs.cpp",
    "generic_sketch.cpp",
    "generic_solid.cpp",
    "generic_hole.cpp",
    "generic_round.cpp",
    "generic_pattern.cpp",
    "generic_dispatch.cpp",
    "generic_verify.cpp",
    "generic_session.cpp",
    "generic_run.cpp",
]

#: advanced.cpp is split into these domain TUs; reading "advanced.cpp" returns
#: their concatenation so source-wiring tests keep one name for the family.
ADVANCED_SPLIT = [
    "mirror_draft_sweep.cpp",
    "smt_wall_bend.cpp",
    "smt_flange.cpp",
    "assembly_constraints.cpp",
]

#: domain implementation files that generic.cpp used to text-include.
FORMER_INCLUDES = [
    "geometry_selectors.cpp",
    "sketch_coordinates.cpp",
    "sketch_solver.cpp",
    "mirror_draft_sweep.cpp",
    "smt_wall_bend.cpp",
    "smt_flange.cpp",
    "assembly_constraints.cpp",
    "sheetmetal_candidates.cpp",
    "surfaces.cpp",
    "surface_trim.cpp",
    "surface_group.cpp",
    "surface_curvature.cpp",
    "surface_quality.cpp",
    "spatial_curve.cpp",
    "edge_nearest.cpp",
    "surface_round.cpp",
    "surface_boundary_fill.cpp",
    "quilt_merge.cpp",
    "project_curve.cpp",
    "import_geometry.cpp",
    "udf.cpp",
    "loft_mode.cpp",
    "loft_seed.cpp",
    "blend_create.cpp",
    "sketch_edit.cpp",
    "planar_wall.cpp",
    "base_flange.cpp",
    "placement.cpp",
    "linear_pattern.cpp",
    "feature_state.cpp",
]


def read_native(name: str) -> str:
    if name == "generic.cpp":
        return "\n".join((NATIVE / item).read_text(encoding="utf-8") for item in GENERIC_SPLIT)
    if name == "advanced.cpp":
        return "\n".join((NATIVE / item).read_text(encoding="utf-8") for item in ADVANCED_SPLIT)
    return (NATIVE / name).read_text(encoding="utf-8")
