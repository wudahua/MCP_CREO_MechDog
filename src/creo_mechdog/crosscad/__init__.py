"""Offline SW Feature Graph IR -> Creo native plan compiler package (MIT)."""

from creo_mechdog.crosscad.baseline import (
    APPROX_TOLERANCES,
    CALIBRATION_METADATA,
    DEFAULT_CORE_TOLERANCES,
    GeometricBaseline,
    ToleranceProfile,
    compare_against_baseline,
    extract_creo_measurement,
    extract_sw_baseline,
    symmetric_eigen_3x3,
)
from creo_mechdog.crosscad.compiler import (
    CompiledCrossCAD,
    CrossCADCompilationError,
    compile_sw_graph,
)
from creo_mechdog.crosscad.profile import (
    ALLOWED_SCHEMA_VERSIONS,
    MATRIX_PATH,
    PROFILE_VERSION,
    ProfileReport,
    load_ir_document,
    load_ir_with_envelope,
    load_mapping_matrix,
    validate_profile,
)

__all__ = [
    "ALLOWED_SCHEMA_VERSIONS",
    "APPROX_TOLERANCES",
    "CALIBRATION_METADATA",
    "DEFAULT_CORE_TOLERANCES",
    "MATRIX_PATH",
    "PROFILE_VERSION",
    "CompiledCrossCAD",
    "CrossCADCompilationError",
    "GeometricBaseline",
    "ProfileReport",
    "ToleranceProfile",
    "compare_against_baseline",
    "compile_sw_graph",
    "extract_creo_measurement",
    "extract_sw_baseline",
    "load_ir_document",
    "load_ir_with_envelope",
    "load_mapping_matrix",
    "symmetric_eigen_3x3",
    "validate_profile",
]
