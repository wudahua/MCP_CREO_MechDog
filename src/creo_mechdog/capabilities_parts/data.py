"""Shared capability data constants (DEV-119).

``UNAVAILABLE_FIELDS`` is read by both ``capabilities.require_available`` and the
``surface_loft`` family table, so it lives in this dependency-free module; both
import the same dict object and a mutation is visible on either side.
"""

from __future__ import annotations

# FEAT-065/M4: optional fields of a published operation whose native route is
# not proved, keyed "<op>.<field>". A non-empty value is refused before a job
# exists, in the same words as UNAVAILABLE_OPERATIONS. Deleting an entry is the
# only switch. Empty since 2026-11-11: surface_loft.boundary_conditions left
# after FEAT-065 T2b measured 'tangent' on Creo 12.4.0.0; the conditions that
# were not proved (curvature, normal, any non-free guide boundary) are refused
# by the SurfaceLoftOp schema and again by native/surface_loft.cpp.
UNAVAILABLE_FIELDS: dict[str, str] = {}
