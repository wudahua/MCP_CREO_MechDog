"""Surface-chain operation schemas (FEAT-039 S02/S03/S04/S07).

The trim, merge and projection operators live here instead of inside the
general schema module, so the package owns the surface chain by name. The
shared primitives come from creo_mechdog.schema_base; the general module
re-exports these classes, so both import paths stay valid.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import Field, field_validator, model_validator

from creo_mechdog.boundary_fill_probe import CONTINUITY_UNAVAILABLE_CODE
from creo_mechdog.boundary_fill_probe import (
    analyze_boundary_fill_chain as analyze_boundary_fill_chain,
)
from creo_mechdog.geometry_selectors import (
    is_semantic_edge_selector,
    validate_semantic_edge_selector,
)
from creo_mechdog.quilt_aliases import extract_alias_name, quilt_alias_reference_problem
from creo_mechdog.schema_base import Label, Point2, Point3, Positive, StrictModel
from creo_mechdog.seam_g1 import SURFACE_QUALITY_MAX_EDGE_SAMPLES, SURFACE_QUALITY_MIN_EDGE_SAMPLES
from creo_mechdog.wireframe_chain import validate_member_refs


def quilt_reference_problem(
    reference: Any,
    *,
    allow_datum_plane: bool,
    allow_curve: bool = False,
    allow_sketch: bool = False,
) -> str | None:
    """FEAT-039/S02: describe why a surface_trim reference is unusable.

    Quilt references are always accepted; a datum plane, a curve (by id), and
    (for ``tool`` with ``allow_sketch=True``) a sketch label are opt-in. A sketch
    tool is expanded into a surface curtain extrude before native dispatch.
    """
    if not isinstance(reference, dict):
        return "must be a single {kind:...} reference object"
    kind = reference.get("kind")
    if kind is None:
        return "must carry a kind"
    if kind == "quilt":
        value = reference.get("id")
        if type(value) is not int or value < 0:
            return "quilt reference requires a nonnegative integer id"
        return None
    if kind == "quilt_feature":
        if not isinstance(reference.get("label"), str) or not reference["label"]:
            return "quilt_feature reference requires a label"
        return None
    if kind == "quilt_alias":
        return quilt_alias_reference_problem(reference)
    if allow_datum_plane and kind == "datum_plane":
        if not isinstance(reference.get("label"), str) or not reference["label"]:
            return "datum_plane reference requires a label"
        return None
    if allow_curve and kind == "curve":
        value = reference.get("id")
        if type(value) is not int or value < 0:
            return "curve reference requires a nonnegative integer id"
        return None
    if allow_sketch and kind == "sketch":
        label = reference.get("label")
        if isinstance(label, str) and label:
            return None
        value = reference.get("id")
        if type(value) is int and value >= 0:
            return None
        return "sketch reference requires a sketch label (or sketch feature id)"
    return f"unsupported kind '{kind}'"


class SurfaceTrimOp(StrictModel):
    """High-level surface trim (FEAT-039/S02).

    The target is one quilt; the tool is one quilt, one datum plane, one
    sketch label (``{"kind":"sketch","label":...,"depth":200,"direction":"symmetric"}``,
    FEAT-241, expanded into a surface curtain extrude before trimming) or one
    curve. Bodies and multiple tools are refused before a job is queued. For a
    curve tool ProTrim.h defines the two sides along the curve direction, which
    the 2026-11-04 probe measured: reversing the curve swaps the retained
    region, so ``kept_side_basis`` reports ``side_reference=curve_direction``.
    ``keep_side``
    is ``one``/``two`` only — its physical direction is read back through
    ``kept_side_basis`` instead of being named after a GUI view.
    FEAT-102: ``keep_near_point=[x, y, z]`` (mm) is the alternative; the
    native side decides the flag from the point's projection and reports
    ``keep_near_point.projection_kept`` plus ``retained_area_mm2``.
    """

    op: Literal["surface_trim"]
    label: Label
    target: dict[str, Any] = Field(
        description="Target quilt to trim: {'kind':'quilt_feature','label':...} or {'kind':'quilt','id':N} (sketch is not valid for target)."
    )
    tool: dict[str, Any] = Field(
        description="Trimming tool: quilt_feature/quilt, datum_plane, curve, or {'kind':'sketch','label':...} (auto-expanded to symmetric curtain extrude, default depth=200)."
    )
    keep_side: Literal["one", "two"] | None = None
    # FEAT-102: name the region to keep with a reference point instead of a
    # one/two flag. The native side decides the flag from the point's
    # projection onto the target quilt and verifies after the trim that the
    # projection still belongs to the retained region.
    keep_near_point: Point3 | None = None
    # FEAT-039/S07: the documented thin-trim route offsets the trimming
    # surface by a distance before it cuts (ProTrim.h §4.1). The distance and
    # its direction are given explicitly, never derived from a GUI view.
    offset_mm: Positive | None = None
    offset_side: Literal["one", "two"] | None = None
    as_quilt: Label | None = None

    @model_validator(mode="after")
    def valid_references(self):
        if (self.keep_side is None) == (self.keep_near_point is None):
            raise ValueError(
                "surface_trim needs exactly one of keep_side or keep_near_point; pass the "
                "one/two flag or the [x, y, z] point to keep near, not both and not neither"
            )
        if self.keep_near_point is not None:
            if self.tool.get("kind") not in (
                "datum_plane",
                "quilt",
                "quilt_feature",
                "quilt_alias",
                "sketch",
            ):
                raise ValueError(
                    "surface_trim keep_near_point needs a datum plane or a quilt tool; a curve "
                    "tool has no normal to decide a side from"
                )
            if self.offset_mm is not None:
                raise ValueError(
                    "surface_trim keep_near_point is not combined with offset_mm; thin trim "
                    "writes no keep_side at all"
                )
        problem = quilt_reference_problem(self.target, allow_datum_plane=False)
        if problem:
            raise ValueError(f"surface_trim target {problem}")
        problem = quilt_reference_problem(
            self.tool, allow_datum_plane=True, allow_curve=True, allow_sketch=True
        )
        if problem:
            raise ValueError(f"surface_trim tool {problem}")
        if self.tool.get("kind") == "sketch":
            if self.keep_near_point is None:
                raise ValueError(
                    "surface_trim sketch tool requires keep_near_point=[x, y, z]; "
                    "keep_side one/two on an extruded sketch curtain is ambiguous"
                )
            if self.offset_mm is not None:
                raise ValueError("surface_trim sketch tool does not combine with offset_mm")
            depth = self.tool.get("depth", 200.0)
            if (
                isinstance(depth, bool)
                or not isinstance(depth, (int, float))
                or not math.isfinite(depth)
                or depth <= 0
            ):
                raise ValueError("surface_trim sketch tool depth must be a positive number (mm)")
            if self.tool.get("direction", "symmetric") not in ("symmetric", "positive", "negative"):
                raise ValueError(
                    "surface_trim sketch tool direction must be symmetric/positive/negative"
                )
        # The same reference object cannot be both sides of the trim. Two
        # different spellings of one quilt are caught at run time by the native
        # resolver, which already refuses ambiguous quilt references.
        if self.target == self.tool:
            raise ValueError(
                "surface_trim target and tool must be distinct quilts; one quilt cannot trim itself"
            )
        if (self.offset_mm is None) != (self.offset_side is None):
            raise ValueError("surface_trim offset_mm and offset_side must be given together")
        if self.offset_mm is not None and self.tool.get("kind") == "curve":
            raise ValueError(
                "surface_trim offset applies to the use-quilt trimming variant; a curve "
                "tool has no surface to offset"
            )
        return self


def normalize_loft_feature_refs(values: Any, what: str) -> Any:
    """FEAT-009/H02: accepted section/guide references, normalized once.

    Same public-client tolerance as LoftOp: digit-only strings are integer
    feature IDs, because a label must start with a letter. Booleans and
    out-of-range integers are refused instead of being coerced. FEAT-065/M3
    reference objects pass through unchanged; their shape is checked by
    ``loft_input_problem``.
    """
    if isinstance(values, list):
        normalized = []
        for value in values:
            if isinstance(value, dict) and (
                "open_confirmed" in value or set(value) == {"feature_id"}
            ):
                keys = set(value)
                if keys in (
                    {"feature_id", "open_confirmed"},
                    {"feature_id"},
                    PANEL_SECTION_KEYS,
                    {"label"},
                ):
                    key = "feature_id" if "feature_id" in value else "label"
                    ref = value[key]
                    if isinstance(ref, str) and re.fullmatch(r"[0-9]+", ref):
                        ref = int(ref)
                    if key == "feature_id" or type(ref) is int:
                        if type(ref) is not int or not 0 < ref <= 2147483647:
                            raise ValueError(
                                f"Panel {what} feature_id must be a positive 32-bit integer"
                            )
                        if "open_confirmed" in value:
                            value = {"label": str(ref), "open_confirmed": value["open_confirmed"]}
                        else:
                            value = {"label": str(ref)}
            normalized.append(value)
        values = [
            int(value) if isinstance(value, str) and re.fullmatch(r"[0-9]+", value) else value
            for value in normalized
        ]
        if any(type(value) is int and not 0 <= value <= 2147483647 for value in values):
            raise ValueError(f"Surface loft {what} IDs must be nonnegative 32-bit integers")
        if any(isinstance(value, bool) for value in values):
            raise ValueError(f"Surface loft {what} IDs cannot be booleans")
    return values


#: FEAT-065/M3: reference objects a loft section or guide accepts beside a
#: sketch label or feature id. A chain kind names one existing geometry item
#: that becomes one chain holder; a point kind is a convergence end and is
#: accepted only as the first or last section. The native executor proves each
#: id exists and has that type. All four forms were live-verified on Creo
#: 12.4.0.0 on 2026-11-11 (FEAT-065 T3), so the receipt's
#: ``unverified_input_forms`` stays for compatibility and is always empty.
LOFT_CHAIN_KINDS = ("curve", "edge")
LOFT_POINT_KINDS = ("point", "datum_point_feature")
LOFT_INPUT_LIVE_STATUS = "Creo 12.4.0.0 live-verified on 2026-11-11 (FEAT-065 M3/T3)"

#: BUG-120/D1: the only object form the resident panel route takes. ``label`` names
#: an MCP-owned sketch; ``open_confirmed`` is the caller's proof that the curve is
#: open, because this build has no verified way to read a standalone curve's closure.
#: A bare label string carries no such proof, so it is refused here (2026-11-19):
#: the worker repeating that refusal is a late failure that can leave the session
#: guard behind, while this one happens before a job or the Toolkit channel exists.
PANEL_SECTION_KEYS = frozenset({"label", "open_confirmed"})


def _panel_bare_label_message(field: str, index: int, label: str) -> str:
    return (
        f"creation_route='resident_panel' {field}[{index}] is the bare label {label!r}: this "
        "build cannot read whether a standalone curve is closed, so the route needs the "
        "caller's explicit openness proof instead of assuming it. Pass "
        f'{{"label": "{label}", "open_confirmed": true}} (the sketch or curve-only feature '
        "must hold one open non-composite curve). No job was created and the Toolkit channel "
        "was not touched."
    )


def _panel_position_object_error(
    field: str,
    index: int,
    value: Any,
    *,
    allow_point: bool,
) -> str:
    """Shared error formatter for resident_panel sections and guides (BUG-406)."""
    if isinstance(value, dict) and value.get("kind") == "curve":
        cid = value.get("id")
        return (
            f"creation_route='resident_panel' {field}[{index}] uses {{kind:'curve',id:{cid!r}}}: "
            "a curve geometry id (PRO_CURVE) is NOT a feature id (PRO_FEATURE) and cannot be "
            "substituted directly. Look up the owning sketch or curve-only feature label/id via "
            "creo_inspect_model and pass "
            '{"label": "<feature_label>", "open_confirmed": true} or '
            '{"feature_id": <owning_feature_id>, "open_confirmed": true}. '
            "No job was created and the Toolkit channel was not touched."
        )
    if isinstance(value, int) and not isinstance(value, bool):
        return (
            f"creation_route='resident_panel' {field}[{index}] is a bare feature id ({value}): "
            "this route requires explicit openness confirmation. Pass "
            f'{{"feature_id": {value}, "open_confirmed": true}} (or '
            '{"label": "<feature_label>", "open_confirmed": true}) for an open sketch or '
            "curve-only feature. No job was created and the Toolkit channel was not touched."
        )
    end_hint = (
        ', or at a convergence end {"kind": "datum_point_feature", "label": "<point_label>"}'
        if allow_point
        else ""
    )
    return (
        f"creation_route='resident_panel' {field}[{index}] is the reference "
        f"{_loft_input_text(value)}: pass "
        '{"label": "<feature_label>", "open_confirmed": true} or '
        '{"feature_id": <feature_id>, "open_confirmed": true}'
        f"{end_hint}. A curve/edge geometry id is NOT interchangeable with a feature id. "
        "No job was created and the Toolkit channel was not touched."
    )


#: BUG-120/D7: an MCP-owned datum point may close one end of the blend. The panel
#: route resolves it by label (the same alias table as a sketch), never by a bare
#: geometry id, because a point id is not an owner the worker can re-check.
PANEL_POINT_KIND = "datum_point_feature"
#: BUG-120/D7: 7 first-direction curves + 1 convergence point + 3 guides is the
#: largest shape the recorded workflow is accepted for. Sections stay 2-8 and
#: guides 2-8; this cap is their combined position budget.
PANEL_POSITION_LIMIT = 11

LOFT_INPUT_FORMS = (
    "a sketch label or integer feature id, {kind:'curve',id:N} (a PRO_CURVE geometry id, "
    "e.g. a project_curve curve_id) or {kind:'edge',id:N} (an edge geometry id from "
    "creo_inspect_model)"
)
LOFT_POINT_FORMS = "{kind:'point',id:N} or {kind:'datum_point_feature',label:'...'}"
_LOFT_POINT_RULE_SECTION = (
    "a point is only accepted as the first or last section (a convergence end); "
    "move it to sections[0] or the last section"
)
_LOFT_POINT_RULE_GUIDE = (
    "a guide is a curve that crosses every section and cannot be a point; use " + LOFT_INPUT_FORMS
)


def loft_input_problem(
    value: Any, where: str, *, point_allowed: bool, point_rule: str
) -> str | None:
    """FEAT-065/M3: describe why one section/guide entry is unusable.

    Strings and integers are sketch references (already normalized by
    ``normalize_loft_feature_refs``) and are left to the native sketch resolver.
    A reference object must be one of the documented forms, carry only its own
    keys and, for a point, sit where a convergence end is allowed.
    """
    if not isinstance(value, dict):
        return None
    if is_semantic_edge_selector(value):
        try:
            validate_semantic_edge_selector(value, where)
        except ValueError as exc:
            return str(exc)
        return None
    kind = value.get("kind")
    if not isinstance(kind, str) or not kind:
        return f"{where} must carry a string kind; use {LOFT_INPUT_FORMS}"
    if kind in LOFT_CHAIN_KINDS or kind == "point":
        if "label" in value:
            alternative = (
                "name a sketch by its label directly"
                if kind == "curve"
                else "use {kind:'datum_point_feature',label:...} for a datum point feature"
                if kind == "point"
                else "read the edge id from creo_inspect_model"
            )
            return (
                f"{where} {{kind:'{kind}'}} is a geometry kind and takes an id, not a label; "
                + alternative
            )
        if set(value) != {"kind", "id"}:
            return f"{where} {{kind:'{kind}',id:N}} accepts only kind and id"
        identifier = value.get("id")
        if type(identifier) is not int or not 0 <= identifier <= 2147483647:
            return f"{where}.id must be a nonnegative 32-bit integer geometry id"
    elif kind == "datum_point_feature":
        if set(value) != {"kind", "label"}:
            return f"{where} {{kind:'datum_point_feature',label:...}} accepts only kind and label"
        label = value.get("label")
        if not isinstance(label, str) or not label:
            return (
                f"{where}.label must be the non-empty label of a single-point datum_points feature"
            )
    else:
        hint = (
            "; a quilt or face is not a chain - pass one of its edges as {kind:'edge',id:N}"
            if kind in ("quilt", "quilt_feature", "surface", "plane", "datum_plane")
            else ""
        )
        return f"{where} kind '{kind}' is not a loft input{hint}; use {LOFT_INPUT_FORMS}" + (
            f", or at a convergence end {LOFT_POINT_FORMS}" if point_allowed else ""
        )
    if kind in LOFT_POINT_KINDS and not point_allowed:
        return f"{where} is a point: {point_rule}"
    return None


def loft_input_key(value: Any) -> tuple[str, Any]:
    """Identity of one section/guide entry for the distinctness checks."""
    if isinstance(value, dict):
        if is_semantic_edge_selector(value):
            return (str(value.get("kind")), json.dumps(value, sort_keys=True, ensure_ascii=True))
        kind = value.get("kind")
        if kind is None and "label" in value:
            # BUG-120/D1: a panel section object is still a sketch reference; its
            # identity is the label, so two positions naming one sketch collide.
            return ("sketch", value.get("label"))
        return (str(kind), value.get("label") if kind == "datum_point_feature" else value.get("id"))
    return ("sketch", value)


def _loft_input_text(value: Any) -> str:
    if isinstance(value, dict):
        key = loft_input_key(value)
        if key[0] == "sketch":
            return repr(key[1])
        field = "label" if key[0] == "datum_point_feature" else "id"
        return f"{{kind:'{key[0]}',{field}:{key[1]!r}}}"
    return repr(value)


def _first_repeat(values: list[Any]) -> tuple[int, int] | None:
    seen: dict[tuple[str, Any], int] = {}
    for index, value in enumerate(values):
        key = loft_input_key(value)
        if key in seen:
            return seen[key], index
        seen[key] = index
    return None


# Public JSON element of sections/guides: a sketch reference or one of the
# FEAT-065/M3 reference objects. Shape is enforced by the model validators.
LoftInput = str | int | dict[str, Any]

#: FEAT-065/M4: the four loft boundaries a continuity condition can name, and
#: the slot that supplies each one. A guide boundary needs guides.
LOFT_BOUNDARY_SLOTS = {
    "first_section": ("sections", 0),
    "last_section": ("sections", -1),
    "first_guide": ("guides", 0),
    "last_guide": ("guides", -1),
}

#: FEAT-065/M4 (T2b, 2026-11-11, Creo 12.4.0.0): the boundaries where a
#: non-free condition was measured. Two vertical 40 x 10 mm strips 20 mm apart
#: bridged by their top edges became an arch (982.5888 mm2) meeting both strips
#: at G1 0.0 deg with ``tangent`` at both sections; the free bridge is the
#: 800 mm2 plane at 90 deg. Guide boundaries were not measured.
LOFT_TANGENT_BOUNDARIES = ("first_section", "last_section")

#: FEAT-065/M4: why a condition the field can spell is still refused. Probbl.h
#: documents only TAN_COND_FREE, so each reason is the measured result of the
#: one candidate value tried for it on the same two-strip bridge.
LOFT_CONDITION_REFUSALS = {
    "curvature": (
        "the candidate PRO_E_BNBLN_TAN_COND_TYPE value 3 changed the bridge (915.99 mm2) but "
        "kept a 90 deg seam on Creo 12.4.0.0, so it is not curvature continuity"
    ),
    "normal": (
        "the candidate value 4 built the same 800 mm2 plane as 'free' on Creo 12.4.0.0, so "
        "normal cannot be told apart from free"
    ),
}


class LoftBoundaryCondition(StrictModel):
    """FEAT-065/M4: continuity between one loft boundary and its neighbour face.

    ``free`` keeps the kernel's own default and is accepted on any boundary.
    ``tangent`` is the only published non-free condition: it needs a
    ``first_section``/``last_section`` boundary whose source is an edge
    ``{kind:'edge',id:N}``, and the neighbour is that edge's single adjacent
    face, resolved natively. The surface leaves the boundary continuing that
    face; the direction is fixed (measured, not a parameter). ``curvature`` and
    ``normal`` stay spellable so the refusal can name the measured reason
    (``LOFT_CONDITION_REFUSALS``); guide boundaries take ``free`` only.
    """

    boundary: Literal["first_section", "last_section", "first_guide", "last_guide"]
    condition: Literal["free", "tangent", "curvature", "normal"]
    stretch: Annotated[float | None, Field(default=None, gt=0.0, le=5.0)] = None


class LoftTemplate(StrictModel):
    """BUG-123: build the blend from an element tree dumped by another release.

    ``file`` is the XML ``creo_dump_feature_tree`` wrote for a real boundary
    blend; the native side replaces only its curve collections and keeps every
    other default, so the holder counts must match the request exactly (checked
    natively, where the tree is parsed). The digest is optional but recommended:
    a template that changes under the model would otherwise be applied silently.
    """

    file: str
    sha256: str | None = None

    @field_validator("file")
    @classmethod
    def _existing_xml(cls, value: str) -> str:
        if not isinstance(value, str) or not value.strip():
            raise ValueError("template.file must be a non-empty path")
        candidate = Path(value).expanduser()
        if candidate.suffix.lower() != ".xml":
            raise ValueError("template.file must be the XML written by creo_dump_feature_tree")
        resolved = (candidate if candidate.is_absolute() else Path.cwd() / candidate).resolve()
        if not resolved.is_file():
            raise ValueError(f"template.file does not exist: {resolved}")
        return str(resolved)

    @field_validator("sha256")
    @classmethod
    def _digest_shape(cls, value: str | None) -> str | None:
        if value is None:
            return None
        text = str(value).strip().lower()
        if not re.fullmatch(r"[0-9a-f]{64}", text):
            raise ValueError("template.sha256 must be a 64-character hex digest")
        return text

    @model_validator(mode="after")
    def _digest_matches_the_file(self):
        if self.sha256 is not None:
            actual = hashlib.sha256(Path(self.file).read_bytes()).hexdigest()
            if actual != self.sha256:
                raise ValueError(
                    "template.sha256 does not match the file on disk (" + actual + "); "
                    "re-export or update the digest instead of loading a changed tree"
                )
        return self


class SurfaceLoftOp(StrictModel):
    """Boundary blend with one or two directions (FEAT-009/H02, FEAT-065 M1/M2/M3).

    Two to 32 sections (hard schema and native cap: 32 sections including any
    convergence point; resident_panel caps at 8). For high-density fluted
    patterns above 32 slots, reduce stations and link twist so per-station phase
    step stays <= 0.30 lobe periods rather than splitting into unconditioned
    seam segments. Each section is an MCP-owned sketch that owns one
    non-composite curve (two for one closed profile), or - FEAT-065/M3, Creo
    12.4.0.0 live-verified on 2026-11-11 - one existing curve
    ``{kind:'curve',id:N}`` (PRO_CURVE geometry ID, type 62, NOT a feature ID;
    BUG-415 auto-resolves an id that hits a PRO_FEATURE owning exactly one
    non-composite PRO_CURVE and reports ``resolved_from_feature_id``, and rejects
    non-curve or multi-curve features before create with candidate curve ids) or
    edge ``{kind:'edge',id:N}``; the first or the
    last section may instead be one convergence point ``{kind:'point',id:N}`` /
    ``{kind:'datum_point_feature',label:...}``. The sections feed the same
    PRO_E_BNBLN_1DIR tree the two-section release used, so a third (or more)
    section is one more chain holder rather than a new feature family.

    Interpolation follows what the kernel actually builds, measured on
    2026-11-11 (Creo 12.4.0.0): exactly two sections are ruled, so
    ``interpolation="straight"`` is exact there; three or more sections are
    fitted as one blend through every section instead of piecewise ruled
    patches (40/60/40 mm measured 2101.25 mm2 where piecewise linear would be
    2000.00), so ``"smooth"`` is required and ``"straight"`` is refused.

    ``guides`` is the optional second direction (``PRO_E_BNBLN_2DIR``): two to
    eight sketches, each holding one curve, or (M3) curve/edge references, that
    the surface is built through as well. A guide is never a point. Whether a
    guide actually crosses every section is left to the kernel; the measured
    shape follows the guides (2026-11-11: semicircular guides widened the quilt
    to x = 44.24 mm on a 40 mm section). Closed surfaces and solid output are
    still refused before a job exists, and the operator never falls back to a
    solid Blend. ``boundary_conditions`` (FEAT-065/M4) publishes ``tangent``
    at an edge first/last section only; curvature, normal and any non-free
    guide boundary are refused here with the measured reason.
    """

    op: Literal["surface_loft"]
    label: Label
    # 32 keeps one element tree and one receipt bounded; the kernel publishes no
    # maximum of its own (native/surface_loft.cpp enforces the same number).
    sections: Annotated[list[LoftInput], Field(min_length=2, max_length=32)]
    interpolation: Literal["straight", "smooth"] = "straight"
    # FEAT-065/M2: guides are the second direction (PRO_E_BNBLN_2DIR). Each one
    # is an MCP-owned sketch holding one curve, or (M3) one curve/edge id; every
    # guide must cross every section, and that crossing is the kernel's call.
    guides: Annotated[list[LoftInput], Field(max_length=8)] = []
    # FEAT-065/M4: None keeps the dumped plan of every earlier request unchanged.
    boundary_conditions: Annotated[list[LoftBoundaryCondition], Field(max_length=4)] | None = None
    # BUG-123/B2: read the tree from a dumped template instead of building it.
    # The receipt then reports tree_source="template_xml" and the parsed counts.
    template: LoftTemplate | None = None
    # BUG-120/D1: which creation path the request asks for. Omitted keeps every
    # earlier request on the element tree; "resident_panel" replays recorded Creo
    # UI commands through the resident callback instead. The panel route has its
    # own narrower input subset (see the validator below) and never falls back to
    # the tree.
    creation_route: Literal["element_tree", "resident_panel"] | None = None
    # BUG-135: Creo 10 creates the blend but refuses ProFeatureElemtreeExtract
    # (-18). A caller that explicitly accepts geometry-only verification keeps
    # the created quilt instead of the whole job rolling it back; the receipt
    # still reports kernel_completion="unsupported" and the measured
    # feature_incomplete value, so "kept" never reads as "verified". None keeps
    # the dumped plan of every earlier request byte-identical.
    accept_unverified_completion: bool | None = None
    # FEAT-271: restricted public control point sets for resident_panel only
    # (2 open curve sections, no guides, 1-2 sets, ready resident callback).
    control_points: Annotated[
        list[list[dict[str, Any]]] | None,
        Field(
            default=None,
            description=(
                "FEAT-271 restricted public control point sets for creation_route='resident_panel' "
                "only: 1-2 sets, each with 2 entries [{'section': 0, 't': <0..1>}, {'section': 1, 't': <0..1>}]. "
                "Requires exactly 2 open curve sections, no guides, and a ready resident callback; "
                "per section, t must strictly increase across sets."
            ),
        ),
    ] = None
    as_quilt: Label | None = None

    @model_validator(mode="before")
    @classmethod
    def validate_or_refuse_controls(cls, values):
        if not isinstance(values, dict) or values.get("control_points") is None:
            return values
        base = values.copy()
        groups = base.pop("control_points")
        if base.get("creation_route") != "resident_panel":
            # Legacy element_tree probe payloads carry explicit xyz coordinates;
            # keep diagnosing them before refusing with LOFT_CP_BINDING_UNVERIFIED.
            has_xyz = isinstance(groups, list) and any(
                isinstance(row, list)
                and any(isinstance(cell, dict) and "xyz" in cell for cell in row)
                for row in groups
            )
            if has_xyz:
                validate_loft_control_probe(cls.model_validate(base), groups)
                raise ValueError(
                    "LOFT_CP_BINDING_UNVERIFIED: element_tree control_points is probe-only; "
                    "use creation_route='resident_panel'"
                )
            raise ValueError(
                "LOFT_CP_ROUTE: control_points is only supported with "
                "creation_route='resident_panel' (2 open curve sections, no guides, 1-2 sets, "
                "and a ready resident callback)"
            )
        normalized = validate_resident_panel_control_points(cls.model_validate(base), groups)
        return {**values, "control_points": normalized}

    @field_validator("sections", "guides", mode="after")
    @classmethod
    def curve_chains_require_offline_preflight(cls, values, info):
        for index, value in enumerate(values):
            if isinstance(value, dict) and value.get("kind") == "curve_chain":
                raise ValueError(
                    f"surface_loft {info.field_name}[{index}] is a multi-curve chain. "
                    "Use creo_surface_loft mode='preflight_references' to check its endpoints; "
                    "native creation with curve_chain is not verified on either route."
                )
        return values

    @model_validator(mode="after")
    def resident_panel_is_a_curve_subset(self):
        # BUG-120/D1 stage A: the panel route replays the recorded boundary-blend
        # UI on real source curves, so it accepts 2-8 MCP-owned sketch labels and
        # nothing the tree route's SDK-bound reference forms add. Refusing here
        # keeps the request out of the native panel queue: the client learns the
        # limit before a job exists instead of after a UI run.
        if self.creation_route != "resident_panel":
            return self
        if len(self.sections) > 8:
            raise ValueError(
                "creation_route='resident_panel' publishes 2-8 sections in this version "
                f"(the request has {len(self.sections)}); split the surface or use the "
                "element_tree route, which keeps 2-32"
            )
        last = len(self.sections) - 1
        point_count = 0
        for index, value in enumerate(self.sections):
            if isinstance(value, str):
                raise ValueError(_panel_bare_label_message("sections", index, value))
            if isinstance(value, dict) and value.get("kind") == PANEL_POINT_KIND:
                point_count += 1
                if set(value) != {"kind", "label"}:
                    raise ValueError(
                        f"creation_route='resident_panel' sections[{index}] "
                        "{kind:'datum_point_feature'} accepts only kind and label"
                    )
                label = value.get("label")
                if not isinstance(label, str) or not label:
                    raise ValueError(
                        f"creation_route='resident_panel' sections[{index}] point label must be "
                        "the non-empty label of an MCP-owned single-point datum_points feature"
                    )
                if index not in (0, last):
                    raise ValueError(
                        f"creation_route='resident_panel' sections[{index}] is a point: a point "
                        "is only accepted as the first or last section (a convergence end); "
                        "move it to sections[0] or the last section"
                    )
                continue
            if isinstance(value, dict) and value.get("kind") == "point":
                raise ValueError(
                    f"creation_route='resident_panel' sections[{index}] uses {{kind:'point',id:N}}: "
                    "the panel route resolves a point by its MCP-owned label; pass "
                    "{kind:'datum_point_feature',label:'...'} instead"
                )
            if isinstance(value, dict) and set(value) <= PANEL_SECTION_KEYS:
                label = value.get("label")
                if isinstance(label, str) and label and value.get("open_confirmed") is True:
                    continue
                example = (
                    f'{{"label": "{label}", "open_confirmed": true}}'
                    if isinstance(label, str) and label
                    else '{"label": "<feature_label>", "open_confirmed": true}'
                )
                raise ValueError(
                    f"creation_route='resident_panel' sections[{index}] must carry a non-empty "
                    "label (or positive feature_id) and open_confirmed=true: this build cannot "
                    "read whether a standalone curve is closed, so the caller supplies that proof "
                    f"instead of the route assuming it. Example: {example}"
                )
            raise ValueError(
                _panel_position_object_error("sections", index, value, allow_point=True)
            )
        if point_count > 1:
            raise ValueError(
                "creation_route='resident_panel' accepts one convergence point per run "
                f"(this request has {point_count}); keep one point at one end"
            )
        for index, value in enumerate(self.guides):
            # BUG-120/D7: guides are the second direction. They are the same kind of
            # MCP-owned open sketch as a section, selected after the recorded
            # collector switch, so they are admitted under the same form rules.
            if isinstance(value, str):
                raise ValueError(_panel_bare_label_message("guides", index, value))
            if isinstance(value, dict) and value.get("kind") in (PANEL_POINT_KIND, "point"):
                raise ValueError(
                    f"creation_route='resident_panel' guides[{index}] is a point: a guide is a "
                    "curve crossing every section and cannot be a convergence point"
                )
            if isinstance(value, dict) and set(value) <= PANEL_SECTION_KEYS:
                label = value.get("label")
                if isinstance(label, str) and label and value.get("open_confirmed") is True:
                    continue
                example = (
                    f'{{"label": "{label}", "open_confirmed": true}}'
                    if isinstance(label, str) and label
                    else '{"label": "<feature_label>", "open_confirmed": true}'
                )
                raise ValueError(
                    f"creation_route='resident_panel' guides[{index}] must carry a non-empty "
                    "label (or positive feature_id) and open_confirmed=true: this build cannot "
                    "read whether a standalone curve is closed, so the caller supplies that proof "
                    f"instead of the route assuming it. Example: {example}"
                )
            raise ValueError(
                _panel_position_object_error("guides", index, value, allow_point=False)
            )
        if self.guides and len(self.guides) < 2:
            raise ValueError(
                "creation_route='resident_panel' needs 2 or more guides for a second direction; "
                "one guide is not a direction, and the native route refuses it before the dialog "
                "opens"
            )
        if len(self.sections) + len(self.guides) > PANEL_POSITION_LIMIT:
            raise ValueError(
                f"creation_route='resident_panel' selects at most {PANEL_POSITION_LIMIT} positions "
                f"per run in this version (the request has {len(self.sections)} sections + "
                f"{len(self.guides)} guides); split the surface or use the element_tree route"
            )
        for field, value in (
            ("boundary_conditions", self.boundary_conditions),
            ("template", self.template),
        ):
            if value:
                raise ValueError(
                    f"creation_route='resident_panel' does not accept {field} in this version: "
                    "the panel route builds direction curves only, and a boundary condition or a "
                    "template tree is not part of its recorded command sequence. Remove the "
                    "field or use creation_route='element_tree'"
                )
        return self

    @model_validator(mode="after")
    def template_route_limits(self):
        if self.template is not None and self.boundary_conditions:
            raise ValueError(
                "template trees keep the exporting run's TAN_COND subtree, so "
                "boundary_conditions cannot be applied on the template route; remove the "
                "template to use tangent boundaries"
            )
        return self

    @model_validator(mode="after")
    def unverified_completion_needs_no_tree_consumers(self):
        if not self.accept_unverified_completion:
            return self
        if self.creation_route == "resident_panel":
            raise ValueError(
                "accept_unverified_completion applies to the element_tree route only; the panel "
                "route reports its own completion evidence"
            )
        if self.boundary_conditions or self.template is not None:
            raise ValueError(
                "accept_unverified_completion only skips the element-tree readback; boundary "
                "conditions and a template tree are written through that tree, so remove them "
                "or drop the flag"
            )
        return self

    @field_validator("sections", mode="before")
    @classmethod
    def normalize_section_ids(cls, values: Any) -> Any:
        return normalize_loft_feature_refs(values, "section")

    @field_validator("guides", mode="before")
    @classmethod
    def normalize_guide_ids(cls, values: Any) -> Any:
        return normalize_loft_feature_refs(values, "guide")

    @model_validator(mode="after")
    def distinct_sections(self):
        if self.creation_route == "resident_panel":
            # The panel route takes sketch labels (or the label/open_confirmed
            # object) only; its native resolver refuses any other form, so this
            # validator checks repeated sketches and leaves the reference rules to
            # that refusal.
            repeat = _first_repeat(self.sections)
            if repeat:
                first, second = repeat
                raise ValueError(
                    "Surface loft sections must be distinct sketches: "
                    f"sections[{second}] repeats sections[{first}] "
                    f"({_loft_input_text(self.sections[second])})"
                )
            positions = list(self.sections) + list(self.guides)
            repeat = _first_repeat(positions)
            if repeat:
                first, second = repeat
                raise ValueError(
                    "Surface loft sections and guides must be distinct sketches: "
                    f"position {second} repeats position {first} "
                    f"({_loft_input_text(positions[second])})"
                )
            return self
        last = len(self.sections) - 1
        for index, value in enumerate(self.sections):
            problem = loft_input_problem(
                value,
                f"sections[{index}]",
                point_allowed=index in (0, last),
                point_rule=_LOFT_POINT_RULE_SECTION,
            )
            if problem:
                raise ValueError(f"surface_loft {problem}")
        points = [
            index
            for index, value in enumerate(self.sections)
            if isinstance(value, dict) and value.get("kind") in LOFT_POINT_KINDS
        ]
        if len(points) > 1:
            raise ValueError(
                f"surface_loft accepts one convergence point: sections[{points[0]}] and "
                f"sections[{points[-1]}] are both points; keep the point at one end and give "
                "the other end a curve, edge or sketch section"
            )
        repeat = _first_repeat(self.sections)
        if repeat:
            first, second = repeat
            raise ValueError(
                "Surface loft sections must be distinct sketches or references: "
                f"sections[{second}] repeats sections[{first}] "
                f"({_loft_input_text(self.sections[second])})"
            )
        return self

    @model_validator(mode="after")
    def guides_form_a_second_direction(self):
        # Measured 2026-11-11 on Creo 12.4.0.0: a PRO_E_BNBLN_2DIR list with a
        # single holder is created but never regenerates (feature stays
        # PRO_FEAT_UNREGENERATED with no quilt); two holders build the surface
        # and its geometry follows them. Probbl.h states the same minimum, so a
        # one-guide request is refused here instead of failing after a job.
        if not self.guides:
            return self
        if self.creation_route == "resident_panel":
            # BUG-120/D7: the panel route takes the same sketch-label forms as its
            # sections, and its own validator already checked each guide and the
            # two-guide minimum. The reference rules below belong to the tree route.
            return self
        for index, value in enumerate(self.guides):
            problem = loft_input_problem(
                value, f"guides[{index}]", point_allowed=False, point_rule=_LOFT_POINT_RULE_GUIDE
            )
            if problem:
                raise ValueError(f"surface_loft {problem}")
        if len(self.guides) < 2:
            raise ValueError(
                "surface_loft guides are a second direction: give at least two guide "
                "sketches. A single guide is created but does not regenerate (2DIR needs "
                "two curves), and one guide cannot define a direction"
            )
        repeat = _first_repeat(self.guides)
        if repeat:
            first, second = repeat
            raise ValueError(
                "Surface loft guides must be distinct sketches or references: "
                f"guides[{second}] repeats guides[{first}] "
                f"({_loft_input_text(self.guides[second])})"
            )
        section_keys = {loft_input_key(value) for value in self.sections}
        shared = [
            _loft_input_text(value)
            for value in self.guides
            if loft_input_key(value) in section_keys
        ]
        if shared:
            raise ValueError(
                "surface_loft guides must not repeat a section sketch or reference; one sketch "
                "or geometry item cannot be both a section and a guide: " + ", ".join(shared)
            )
        return self

    @model_validator(mode="after")
    def section_count_matches_interpolation(self):
        # Measured 2026-11-11 on Creo 12.4.0.0: with three or more sections the
        # kernel fits one blend through all of them, so calling that "straight"
        # would promise a piecewise ruled surface the operator never builds.
        if len(self.sections) > 2 and self.interpolation != "smooth":
            raise ValueError(
                "surface_loft with "
                f"{len(self.sections)} sections is a smooth blend through every section, not "
                'piecewise ruled patches; pass interpolation="smooth" (straight is exact only '
                "with exactly two sections)"
            )
        return self

    @model_validator(mode="after")
    def boundary_conditions_name_edge_boundaries(self):
        # FEAT-065/M4: one entry per boundary; only the measured conditions
        # pass (free anywhere, tangent at an edge first/last section); a guide
        # boundary needs guides; tangent needs an edge there, because the
        # neighbour face is the edge's own adjacent face and a sketch or curve
        # has none. native/surface_loft.cpp repeats these refusals before any
        # feature exists, for a hand-written plan that skips this model.
        seen: dict[str, int] = {}
        for index, item in enumerate(self.boundary_conditions or []):
            where = f"surface_loft boundary_conditions[{index}]"
            if item.boundary in seen:
                raise ValueError(
                    f"{where} repeats boundary '{item.boundary}' from "
                    f"boundary_conditions[{seen[item.boundary]}]; give each boundary once"
                )
            seen[item.boundary] = index
            refusal = LOFT_CONDITION_REFUSALS.get(item.condition)
            if refusal:
                raise ValueError(
                    f"{where} condition '{item.condition}' is not available: {refusal}; use "
                    "'tangent' at an edge first_section/last_section, or 'free'"
                )
            if item.condition != "free" and item.boundary not in LOFT_TANGENT_BOUNDARIES:
                raise ValueError(
                    f"{where} '{item.condition}' on '{item.boundary}' is not available: guide "
                    "boundaries were not measured on Creo 12.4.0.0 (FEAT-065 T2b), so they "
                    "accept 'free' only; tangent applies to first_section/last_section"
                )
            field, position = LOFT_BOUNDARY_SLOTS[item.boundary]
            slots = self.sections if field == "sections" else self.guides
            if not slots:
                raise ValueError(
                    f"{where} names '{item.boundary}' but the loft has no guides; add 2-8 "
                    "guides or use first_section/last_section"
                )
            if item.condition == "free":
                continue
            slot = position if position >= 0 else len(slots) - 1
            value = slots[slot]
            if not isinstance(value, dict) or value.get("kind") != "edge":
                raise ValueError(
                    f"{where} '{item.condition}' needs {field}[{slot}] to be an edge "
                    f"{{kind:'edge',id:N}}, not {_loft_input_text(value)}; the neighbour face "
                    "is that edge's adjacent face"
                )
        return self


def validate_resident_panel_control_points(
    loft: SurfaceLoftOp, groups: Any
) -> list[list[dict[str, Any]]]:
    """FEAT-271 restricted public control_points validation for resident_panel.

    Enforces the Creo 10 live-verified subset before any job is queued:
    - creation_route='resident_panel'
    - exactly 2 open curve sections (no convergence point section)
    - no guides
    - 1-2 control point sets, each covering sections 0 and 1 in order
    - each cell is {'section': i, 't': float in [0, 1]}
    - per section, t strictly increases across sets (tol 1e-8)
    """
    if loft.creation_route != "resident_panel":
        raise ValueError(
            "LOFT_CP_ROUTE: control_points is only supported with creation_route='resident_panel'"
        )
    if loft.guides:
        raise ValueError(
            "LOFT_CP_GUIDES_UNSUPPORTED: control_points cannot be combined with guides in this "
            "version (supported scope: 2 open curve sections, no guides, 1-2 control point sets)"
        )
    if len(loft.sections) != 2:
        raise ValueError(
            f"LOFT_CP_SECTION_COUNT: control_points requires exactly 2 sections in this version "
            f"(got {len(loft.sections)})"
        )
    if any(
        isinstance(section, dict) and section.get("kind") in (PANEL_POINT_KIND, "point")
        for section in loft.sections
    ):
        raise ValueError(
            "LOFT_CP_POINT_SECTION: control_points cannot be combined with a convergence point "
            "section; both sections must be open non-composite curves"
        )
    if not isinstance(groups, list) or not (1 <= len(groups) <= 2):
        got = len(groups) if isinstance(groups, list) else type(groups).__name__
        raise ValueError(
            f"LOFT_CP_SET_COUNT: control_points supports 1-2 sets in this version (got {got})"
        )
    normalized: list[list[dict[str, Any]]] = []
    prev_t = [-1.0, -1.0]
    for g, row in enumerate(groups):
        if not isinstance(row, list) or len(row) != 2:
            raise ValueError(
                f"LOFT_CP_COUNT: control_points[{g}] must contain exactly 2 entries "
                "(one per section)"
            )
        norm_row: list[dict[str, Any]] = []
        for i, cell in enumerate(row):
            if not isinstance(cell, dict) or set(cell) != {"section", "t"}:
                raise ValueError(
                    f"LOFT_CP_FORMAT: control_points[{g}][{i}] must have exact keys "
                    "{{'section', 't'}}"
                )
            sec = cell["section"]
            if type(sec) is not int or sec != i:
                raise ValueError(
                    f"LOFT_CP_SECTION: control_points[{g}][{i}].section must be integer {i}"
                )
            t_val = cell["t"]
            if (
                type(t_val) not in (int, float)
                or not math.isfinite(t_val)
                or not (0.0 <= t_val <= 1.0)
            ):
                raise ValueError(
                    f"LOFT_CP_RANGE: control_points[{g}][{i}].t must be a finite number in [0, 1]"
                )
            t_float = float(t_val)
            if g > 0:
                if abs(t_float - prev_t[i]) <= 1e-8:
                    raise ValueError(
                        f"LOFT_CP_DUPLICATE: section {i} repeats t={t_float} across sets"
                    )
                if t_float < prev_t[i] - 1e-8:
                    raise ValueError(
                        f"LOFT_CP_ORDER: section {i} t={t_float} must be strictly greater than "
                        f"previous set t={prev_t[i]}"
                    )
            prev_t[i] = t_float
            norm_row.append({"section": i, "t": t_float})
        normalized.append(norm_row)
    return normalized


def validate_loft_control_probe(loft: SurfaceLoftOp, groups: Any) -> None:
    """Private FEAT-271 probe only. Native evaluation must still verify XYZ on each line."""
    if loft.creation_route not in (None, "element_tree") or loft.guides or loft.template:
        raise ValueError("LOFT_CP_ROUTE")
    if any(
        isinstance(section, dict) and section.get("kind") not in {"curve", "edge"}
        for section in loft.sections
    ):
        raise ValueError("LOFT_CP_CHAIN")
    count = len(loft.sections)
    if (
        not isinstance(groups, list)
        or not groups
        or any(not isinstance(group, list) or len(group) != count for group in groups)
    ):
        raise ValueError("LOFT_CP_COUNT")

    def bounded(value: Any, low: float, high: float) -> bool:
        return type(value) in (int, float) and low <= value <= high

    eps = 1e-6
    for i in range(count):
        previous_x = first_y = first_z = 0.0
        previous_t = -1.0
        for group in groups:
            point = group[i]
            if not isinstance(point, dict) or set(point) != {"section", "t", "xyz"}:
                raise ValueError("LOFT_CP_FORMAT")
            if type(point["section"]) is not int or point["section"] != i:
                raise ValueError("LOFT_CP_SECTION")
            t, xyz = point["t"], point["xyz"]
            if (
                not bounded(t, 0, 1)
                or not isinstance(xyz, list)
                or len(xyz) != 3
                or not all(bounded(v, -1e6, 1e6) for v in xyz)
            ):
                raise ValueError("LOFT_CP_RANGE")
            if t <= previous_t:
                raise ValueError("LOFT_CP_DUPLICATE" if t == previous_t else "LOFT_CP_ORDER")
            x, y, z = xyz
            if i and z - group[i - 1]["xyz"][2] <= 4 * eps:
                raise ValueError("LOFT_CP_AMBIGUOUS")
            if previous_t >= 0:
                if abs(x - previous_x) <= eps:
                    raise ValueError("LOFT_CP_DUPLICATE")
                if x < previous_x or abs(y - first_y) > eps or abs(z - first_z) > eps:
                    raise ValueError("LOFT_CP_AMBIGUOUS")
            else:
                first_y, first_z = y, z
            previous_t, previous_x = t, x


class QuiltMergeOp(StrictModel):
    """Surface merge of two quilts (FEAT-039/S03, FEAT-102 step 3b).

    ``mode='join'`` (the default) is the documented ProMerge.h join of exactly
    two quilts; no keep points are accepted there, because a JOIN trims nothing
    by point. ``mode='intersect'`` trims both quilts against their common
    intersection and needs one reference point per quilt
    (``target_keep_near_point`` / ``tool_keep_near_point``, mm): the native side
    decides each member's side flag from that projection and fails if either
    projection no longer belongs to the merged quilt. No tolerance is accepted:
    an unproved tolerance would just be ignored by the SDK tree.
    """

    op: Literal["quilt_merge"]
    knit_tolerance_mm: Positive | None = None
    label: Label
    target: dict[str, Any]
    tool: dict[str, Any]
    mode: Literal["join", "intersect"] = "join"
    target_keep_near_point: Point3 | None = None
    tool_keep_near_point: Point3 | None = None
    as_quilt: Label | None = None

    @model_validator(mode="after")
    def two_distinct_quilts(self):
        if self.knit_tolerance_mm is not None and self.mode != "join":
            raise ValueError("knit_tolerance_mm requires JOIN")
        for field, reference in (("target", self.target), ("tool", self.tool)):
            problem = quilt_reference_problem(reference, allow_datum_plane=False)
            if problem:
                raise ValueError(f"quilt_merge {field} {problem}")
        if self.target == self.tool:
            raise ValueError(
                "quilt_merge target and tool must be distinct quilts; a quilt cannot be "
                "merged with itself"
            )
        points = (self.target_keep_near_point is not None, self.tool_keep_near_point is not None)
        if self.mode == "intersect" and not all(points):
            raise ValueError(
                "quilt_merge mode='intersect' needs both target_keep_near_point and "
                "tool_keep_near_point; the side kept from each quilt is named by its own point"
            )
        if self.mode == "join" and any(points):
            raise ValueError(
                "quilt_merge keep points apply to mode='intersect' only; a JOIN trims nothing by "
                "point, so pass mode='intersect' or drop the points"
            )
        return self


def _curve_reference_problem(reference: Any) -> str | None:
    """FEAT-039/S04: describe why a projection source is unusable.

    The source is one ``PRO_CURVE`` geometry id from
    ``creo_inspect_model``; a feature label is not accepted because a sketch
    feature may own several curves and the projection would have to pick one.
    """
    if not isinstance(reference, dict):
        return "must be a single {kind:...} reference object"
    kind = reference.get("kind")
    if kind is None:
        return "must carry a kind"
    if kind != "curve":
        return f"must be {{kind:'curve',id:<int>}}, not kind '{kind}'"
    value = reference.get("id")
    if type(value) is not int or not 0 <= value <= 2147483647:
        return "curve reference requires a nonnegative 32-bit integer id"
    return None


def _direction_reference_problem(reference: Any) -> str | None:
    """FEAT-039/S04: describe why a projection direction is unusable.

    Only references that yield a real vector are accepted: a datum plane or
    datum axis feature label, or a straight curve id. ``datum_plane`` labels are
    refused because the resolver drops the label and falls back to the default
    axis filter (live 2026-11-04, S02); a raw vector is refused because the
    reported side would then have no measurable basis.
    """
    if not isinstance(reference, dict):
        return "must be a single {kind:...} reference object"
    kind = reference.get("kind")
    if kind is None:
        return "must carry a kind"
    if kind in ("datum_feature", "datum_axis_feature"):
        label = reference.get("label")
        if not isinstance(label, str) or not label:
            return f"{kind} reference requires a label"
        return None
    if kind == "curve":
        value = reference.get("id")
        if type(value) is not int or not 0 <= value <= 2147483647:
            return "curve direction reference requires a nonnegative 32-bit integer id"
        return None
    if kind == "datum_plane":
        return (
            "must not be {kind:'datum_plane',label:...}: that resolver drops the label and "
            "picks the default plane; use {kind:'datum_feature',label:...} for a plane feature"
        )
    return f"unsupported kind '{kind}': use datum_feature, datum_axis_feature or a curve id"


class SurfaceGroupMeasureOp(StrictModel):
    """Read-only group-level boundary measurement (FEAT-039/H04).

    The group is one or more quilts; every member face is part of it. Per-quilt
    ``closed`` (ProQuiltVolumeEval) cannot say whether two members are joined,
    slightly apart or overlapping, so the native side measures boundary edges,
    seam gaps and overlapping face area separately. ``tolerance_mm`` is the
    join/flush tolerance (0.01 mm by default); ``gap_search_mm`` is the widest
    boundary-to-boundary distance still reported as a seam gap (1 mm by
    default). Gaps wider than that are exposed boundary, not a measured gap.
    """

    op: Literal["surface_group_measure"]
    references: Annotated[list[dict[str, Any]], Field(min_length=1, max_length=8)]
    tolerance_mm: Positive = 0.01
    gap_search_mm: Positive = 1.0

    @model_validator(mode="after")
    def valid_references(self):
        for index, reference in enumerate(self.references):
            problem = quilt_reference_problem(reference, allow_datum_plane=False)
            if problem:
                raise ValueError(f"surface_group_measure references[{index}] {problem}")
        if len({repr(sorted(reference.items())) for reference in self.references}) != len(
            self.references
        ):
            raise ValueError("surface_group_measure references must be distinct quilts")
        if self.gap_search_mm < self.tolerance_mm:
            raise ValueError(
                "surface_group_measure gap_search_mm must be at least tolerance_mm; a gap "
                "search narrower than the join tolerance could never report a gap"
            )
        return self


class ProjectionSketch(StrictModel):
    kind: Literal["sketch"]
    label: Label


class ProjectCurveOp(StrictModel):
    """Project one curve onto one solid face or quilt along an explicit direction (FEAT-039/S04).

    Exactly one target, exactly one curve source and one direction
    reference. ``side`` only flips the direction read from ``direction_ref``;
    which side is "positive" is measured on hardware, never named after a GUI
    view. A multi-branch projection is refused at run time by the native side
    instead of being reported as one curve.
    """

    op: Literal["project_curve"]
    label: Label
    target: dict[str, Any]
    source: dict[str, Any]
    direction_ref: dict[str, Any]
    side: Literal["positive", "negative"] = "positive"

    @model_validator(mode="after")
    def valid_references(self):
        from creo_mechdog.surface_targets import SurfaceSelector

        if self.target.get("kind") == "surface":
            if set(self.target) != {"kind", "surface_selector"}:
                raise ValueError("project_curve target requires one surface_selector")
            SurfaceSelector.model_validate(self.target["surface_selector"])
        elif "surface_selector" in self.target:
            raise ValueError("project_curve target surface_selector requires kind=surface")
        else:
            problem = quilt_reference_problem(self.target, allow_datum_plane=False)
            if problem:
                raise ValueError(f"project_curve target {problem}")
        if self.source.get("kind") == "sketch":
            ProjectionSketch.model_validate(self.source)
            problem = None
        else:
            problem = _curve_reference_problem(self.source)
        if problem:
            raise ValueError(f"project_curve source {problem}")
        problem = _direction_reference_problem(self.direction_ref)
        if problem:
            raise ValueError(f"project_curve direction_ref {problem}")
        return self


BOUNDARY_FILL_MIN_CURVES = 3
BOUNDARY_FILL_MAX_CURVES = 200
BOUNDARY_FILL_MAX_TOLERANCE_MM = 10.0


def _boundary_fill_curve_problem(reference: Any, index: int) -> str | None:
    """DEV-074/H09: describe why one boundary-fill curve reference is unusable.

    A boundary curve is one ``PRO_CURVE`` geometry id (a sketch curve, a
    projected curve or a composite curve). Quilts, faces, edges, bodies and
    feature labels are refused: the native route walks curve endpoints, and a
    label would name a whole sketch rather than one edge of the loop.
    """
    if not isinstance(reference, dict):
        return (
            f"boundary[{index}] must be a single {{kind:'curve',id:N}} object in chain order; "
            "nested loops, holes and multi-loop lists are not supported"
        )
    kind = reference.get("kind")
    if kind != "curve":
        return (
            f"boundary[{index}] must be {{kind:'curve',id:N}}; a quilt, face, edge, body or "
            "feature label is not a boundary curve"
        )
    if set(reference) != {"kind", "id"}:
        return (
            f"boundary[{index}] accepts only kind and id; a curve id is the geometry id from "
            "creo_inspect_model, not a feature label or a loop marker"
        )
    value = reference.get("id")
    if type(value) is not int or not 0 <= value <= 2147483647:
        return f"boundary[{index}].id must be a nonnegative 32-bit integer"
    return None


class SurfaceBoundaryFillCondition(StrictModel):
    """Perimeter-side continuity condition; non-free modes stay Fail-Closed."""

    side: int = Field(ge=0, strict=True)
    type: Literal["free", "tangent", "curvature", "normal"]

    @model_validator(mode="after")
    def continuity_requires_live_proof(self):
        if self.type != "free":
            raise ValueError(
                f"surface_boundary_fill boundary condition '{self.type}' on side {self.side} "
                f"is unavailable before live G0/G1/G2 geometric proof "
                f"({CONTINUITY_UNAVAILABLE_CODE}): Probbl.h only documents four direction "
                "end tangent slots rather than N perimeter sides, and TAN_COND_* enum "
                "macros are absent from Creo SDK headers. Neighbor tangent/curvature/"
                "normal constraints stay Fail-Closed; only type='free' is schema-valid."
            )
        return self


class SurfaceBoundaryFillOp(StrictModel):
    """Gated N-sided closed-perimeter boundary fill contract (FEAT-271 Task 3.1).

    Offline Schema accepts 3 to 200 distinct PRO_CURVE geometry ids in one closed
    loop. The public operation remains in ``UNAVAILABLE_OPERATIONS`` and the native
    ``surface_boundary_fill.cpp`` executor keeps its 4-curve guard until Creo 10
    hardware proves an N-sided nonplanar route. ``closure_tolerance_mm`` bounds
    endpoint chain closure (mm); ``direction_mode`` requests either the submitted
    order or topology-derived reorder (native must still verify endpoint reality).
    Neighbor ``tangent``/``curvature``/``normal`` boundary conditions are refused
    with ``CREO_E_CONTINUITY_UNAVAILABLE`` before a job exists until live G0/G1/G2
    evidence exists. Holes and nested loops remain unsupported.
    """

    op: Literal["surface_boundary_fill"]
    label: Label
    boundary: Annotated[list[dict[str, Any]], Field()]
    closed: bool = Field(default=True, strict=True)
    closure_tolerance_mm: float = Field(
        default=0.01, gt=0.0, le=BOUNDARY_FILL_MAX_TOLERANCE_MM, strict=True
    )
    direction_mode: Literal["submitted", "reorder"] = "submitted"
    boundary_conditions: list[SurfaceBoundaryFillCondition] | None = Field(
        default=None, max_length=BOUNDARY_FILL_MAX_CURVES
    )
    as_quilt: Label | None = None

    @model_validator(mode="after")
    def closed_perimeter_shape(self):
        if self.closed is not True:
            raise ValueError(
                "surface_boundary_fill requires a closed perimeter (closed=true); open chain "
                "cannot be filled - use surface_loft for a surface through two or more sections"
            )
        count = len(self.boundary)
        if not BOUNDARY_FILL_MIN_CURVES <= count <= BOUNDARY_FILL_MAX_CURVES:
            raise ValueError(
                f"surface_boundary_fill needs {BOUNDARY_FILL_MIN_CURVES} to "
                f"{BOUNDARY_FILL_MAX_CURVES} ordered perimeter curves (got {count}); "
                "use surface_loft for two or more sections"
            )
        ids: list[int] = []
        for index, reference in enumerate(self.boundary):
            problem = _boundary_fill_curve_problem(reference, index)
            if problem:
                raise ValueError(f"surface_boundary_fill {problem}")
            ids.append(reference["id"])
        duplicates = sorted({value for value in ids if ids.count(value) > 1})
        if duplicates:
            raise ValueError(
                "surface_boundary_fill boundary curves must be distinct; repeated curve id(s): "
                + ", ".join(str(value) for value in duplicates)
                + ". Remove the duplicate edges from the chain"
            )
        if self.boundary_conditions:
            seen_sides: set[int] = set()
            for cond in self.boundary_conditions:
                if cond.side >= count:
                    raise ValueError(
                        "surface_boundary_fill boundary_conditions side out of range: "
                        f"{cond.side} >= boundary curve count {count}"
                    )
                if cond.side in seen_sides:
                    raise ValueError(
                        f"surface_boundary_fill duplicate boundary_conditions side {cond.side}"
                    )
                seen_sides.add(cond.side)
        return self


class SurfaceRoundOp(StrictModel):
    """Constant round on the edge shared by two member faces of one quilt.

    DEV-074/H08 measured this route on hardware: ``PRO_FEAT_ROUND`` with
    ``PRO_ROUND_REF_SURF_SURF`` keeps the result on the same quilt. The
    reference set uses the same shape the generic round already takes
    (``[{"surfaces": [{kind:"surface",id:N}, {kind:"surface",id:M}]}]``), so
    one operation has exactly one set and exactly two faces. An edge chain, a
    second set, variable radii and custom transitions are refused before a job
    exists. Chordal / Conic / G2 fields exist only to emit structured Fail-Closed
    refusals before a job exists (FEAT-271 Task 3.3): they are unverified on Creo
    10 Quilt hardware and never silently fall back to constant radius. Validated
    plans dump with ``exclude_none=True``, so constant requests stay unchanged.

    The pair must be two distinct member faces of the target quilt. Face
    membership is checked natively against the quilt's own face visit, which
    also refuses a solid face or another quilt's face. Adjacency (sharing one
    edge) is deliberately left to the kernel: the 2026-11-08 hardware probe
    showed a non-adjacent pair failing regeneration with a full rollback, so a
    guessed topology test here would only second-guess the kernel.
    """

    op: Literal["surface_round"]
    label: Label
    target: dict[str, Any]
    references: Annotated[list[dict[str, Any]], Field(min_length=1, max_length=1)]
    radius: Positive
    round_type: Literal["constant", "chordal", "conic", "g2"] | None = None
    chordal: bool | None = None
    chordal_length_mm: float | None = None
    conic: bool | None = None
    conic_rho: float | None = None
    curvature_continuous: bool | None = None
    g2: bool | None = None
    as_quilt: Label | None = None

    @model_validator(mode="before")
    @classmethod
    def refuse_unverified_advanced(cls, values: Any) -> Any:
        from creo_mechdog.surface_round_probe import reject_public_advanced_options

        if isinstance(values, dict):
            reject_public_advanced_options(values)
        return values

    @field_validator("radius", mode="before")
    @classmethod
    def radius_is_a_number(cls, value: Any) -> Any:
        # Pydantic would accept True as 1.0 and "3" as 3.0; a radius is a real
        # number, not a boolean or a string.
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError("surface_round radius must be a finite value greater than zero")
        return value

    @model_validator(mode="after")
    def one_constant_surface_pair(self):
        problem = quilt_reference_problem(self.target, allow_datum_plane=False)
        if problem:
            raise ValueError(f"surface_round target {problem}")
        if len(self.references) != 1:
            raise ValueError(
                "surface_round accepts exactly one {'surfaces':[...]} reference set; "
                "multiple sets are not supported"
            )
        reference = self.references[0]
        if not isinstance(reference, dict):
            raise ValueError("surface_round references[0] must be a {'surfaces':[...]} object")
        if set(reference) != {"surfaces"}:
            raise ValueError(
                "SURFACE_ROUND_EDGE_CHAIN_UNSUPPORTED: surface_round references[0] accepts only "
                "the 'surfaces' key; edge chains, variable radii and transitions are not supported"
            )
        faces = reference.get("surfaces")
        if not isinstance(faces, list) or len(faces) != 2:
            raise ValueError(
                "SURFACE_ROUND_REFERENCE_PAIR_INVALID: surface_round requires exactly two "
                "member faces as {'surfaces':[{kind:'surface',id:N}, {kind:'surface',id:M}]}"
            )
        ids = set()
        for index, face in enumerate(faces):
            if not isinstance(face, dict) or face.get("kind") != "surface":
                code = (
                    "SURFACE_ROUND_EDGE_CHAIN_UNSUPPORTED"
                    if isinstance(face, dict) and face.get("kind") in ("edge", "curve")
                    else "SURFACE_ROUND_FACE_REF_INVALID"
                )
                raise ValueError(
                    f"{code}: surface_round faces[{index}] must be {{kind:'surface',id:N}}; an edge, "
                    "a plane or a body is not a member face"
                )
            if set(face) != {"kind", "id"}:
                raise ValueError(
                    f"surface_round faces[{index}] accepts only kind and id; a face id is "
                    "the geometry id from creo_inspect_model, not a feature label"
                )
            value = face.get("id")
            if type(value) is not int or not 0 <= value <= 2147483647:
                raise ValueError(
                    f"surface_round faces[{index}].id must be a nonnegative 32-bit integer"
                )
            ids.add(value)
        if len(ids) != 2:
            raise ValueError("surface_round faces must be two distinct surfaces")
        return self


CURVATURE_MIN_SAMPLES = 5
CURVATURE_MAX_SAMPLES = 50


def _curvature_face_problem(reference: Any, index: int) -> str | None:
    """DEV-074/H08: describe why one curvature member face is unusable.

    A member is named either by its geometry id (``{kind:"surface",id:N}``, the
    id ``creo_inspect_model`` reports) or by its zero-based position in the
    quilt's own member-face order. A feature label, an edge or a body is not a
    face.
    """
    if type(reference) is int and not isinstance(reference, bool):
        if reference < 0:
            return f"faces[{index}] member index must be nonnegative"
        return None
    if not isinstance(reference, dict):
        return f"faces[{index}] must be {{kind:'surface',id:N}} or a zero-based member index"
    if reference.get("kind") != "surface":
        return (
            f"faces[{index}] must be {{kind:'surface',id:N}}; an edge, plane or body is not a face"
        )
    if set(reference) != {"kind", "id"}:
        return f"faces[{index}] accepts only kind and id"
    value = reference.get("id")
    if type(value) is not int or not 0 <= value <= 2147483647:
        return f"faces[{index}].id must be a nonnegative 32-bit integer"
    return None


class SurfaceCurvatureOp(StrictModel):
    """Read-only principal-curvature and G1 analysis of quilt member faces.

    DEV-074/H08: the SDK has no zebra-stripe or curvature-comb API, so the
    equivalent deliverable is numeric. Each requested face is sampled on a
    bounded UV raster (``samples_per_direction`` 5..50, default 12) and the
    native side returns the principal curvatures, radii and directions of every
    sample that lies inside the trimmed face. When two shared-edge member faces
    are given, the normals are sampled along the shared edge and the angle is
    reported; the 0.5 degree threshold is only a ``within_g1`` marker, not a
    substitute for the measured angle.

    The analysis is read-only: it creates no feature and does not advance the
    revision. One or two faces are accepted; more than two has no field here.
    """

    op: Literal["surface_curvature"]
    target: dict[str, Any]
    faces: Annotated[list[Any], Field(min_length=1, max_length=2)]
    samples_per_direction: int = 12

    @field_validator("samples_per_direction", mode="before")
    @classmethod
    def density_is_a_bounded_integer(cls, value: Any) -> Any:
        # A density is a real integer; booleans, strings, floats and NaN are
        # refused before a job exists. The range keeps a raster bounded.
        if isinstance(value, bool) or not isinstance(value, int):
            raise ValueError(
                "surface_curvature samples_per_direction must be an integer between "
                f"{CURVATURE_MIN_SAMPLES} and {CURVATURE_MAX_SAMPLES}"
            )
        if not CURVATURE_MIN_SAMPLES <= value <= CURVATURE_MAX_SAMPLES:
            raise ValueError(
                "surface_curvature samples_per_direction must be between "
                f"{CURVATURE_MIN_SAMPLES} and {CURVATURE_MAX_SAMPLES}"
            )
        return value

    @model_validator(mode="after")
    def one_or_two_distinct_member_faces(self):
        problem = quilt_reference_problem(self.target, allow_datum_plane=False)
        if problem:
            raise ValueError(f"surface_curvature target {problem}")
        for index, reference in enumerate(self.faces):
            problem = _curvature_face_problem(reference, index)
            if problem:
                raise ValueError(f"surface_curvature {problem}")
        if len(self.faces) == 2 and self.faces[0] == self.faces[1]:
            raise ValueError("surface_curvature faces must be two different member faces")
        return self


EDGE_NEAREST_MIN_SAMPLES = 8
EDGE_NEAREST_MAX_SAMPLES = 512
EDGE_NEAREST_MAX_EDGES = 64
EDGE_NEAREST_MAX_LIMIT = 64
EDGE_NEAREST_MAX_MINIMA = 16


class EdgeNearestOp(StrictModel):
    """FEAT-096/097: exact nearest point on edges for one query point (read-only).

    The snapshot ``near`` query answers from the stored 64-point polyline and
    never connects to Creo; this operation is the explicit single-channel job
    that measures the live model. Per edge the kernel curve is sampled, every
    local minimum of the distance is refined on the exact curve (golden
    section, then a Newton polish on the kernel derivatives) and compared with
    ``ProEdgeParamEval``; all distinct local minima are listed so a point with
    several near-equal candidates is reported as such. The receipt carries the
    polyline distance next to the exact one, so the polyline overestimate for
    this point is visible instead of assumed.

    ``edges`` omitted measures every edge of the active bodies (bounded by the
    native budget); given, it measures only those edges. ``limit`` bounds the
    emitted edges, not the scan.
    """

    op: Literal["edge_nearest"]
    point: Point3
    edges: (
        Annotated[list[dict[str, Any]], Field(min_length=1, max_length=EDGE_NEAREST_MAX_EDGES)]
        | None
    ) = None
    limit: int = 8
    max_distance_mm: float | None = None
    samples: int = 64
    local_minima_limit: int = 4

    @field_validator("point", mode="before")
    @classmethod
    def point_is_finite(cls, value: Any) -> Any:
        # Checked before pydantic coercion so "1", True and NaN are refused
        # rather than converted to a coordinate.
        if (
            not isinstance(value, (list, tuple))
            or len(value) != 3
            or any(
                isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v)
                for v in value
            )
        ):
            raise ValueError("edge_nearest point must be three finite numbers in mm")
        return list(value)

    @field_validator("max_distance_mm", mode="before")
    @classmethod
    def distance_bound_is_a_number(cls, value: Any) -> Any:
        if value is None:
            return value
        if (
            isinstance(value, bool)
            or not isinstance(value, (int, float))
            or not math.isfinite(value)
            or value < 0
        ):
            raise ValueError("edge_nearest max_distance_mm must be a finite nonnegative number")
        return value

    @field_validator("edges")
    @classmethod
    def edges_are_edge_references(cls, value: Any) -> Any:
        if value is None:
            return value
        seen = set()
        for index, reference in enumerate(value):
            problem = _id_ref_problem(reference, "edge", f"edges[{index}]")
            if problem:
                raise ValueError(f"edge_nearest {problem}")
            if reference["id"] in seen:
                raise ValueError(f"edge_nearest edges[{index}] repeats id {reference['id']}")
            seen.add(reference["id"])
        return value

    @field_validator("limit", "samples", "local_minima_limit", mode="before")
    @classmethod
    def bounded_integers(cls, value: Any) -> Any:
        # A count is a real integer; booleans, strings and floats are refused
        # before pydantic could coerce them.
        if isinstance(value, bool) or not isinstance(value, int):
            raise ValueError("edge_nearest limit, samples and local_minima_limit must be integers")
        return value

    @model_validator(mode="after")
    def ranges(self):
        if not 1 <= self.limit <= EDGE_NEAREST_MAX_LIMIT:
            raise ValueError(f"edge_nearest limit must be between 1 and {EDGE_NEAREST_MAX_LIMIT}")
        if not EDGE_NEAREST_MIN_SAMPLES <= self.samples <= EDGE_NEAREST_MAX_SAMPLES:
            raise ValueError(
                f"edge_nearest samples must be between {EDGE_NEAREST_MIN_SAMPLES} "
                f"and {EDGE_NEAREST_MAX_SAMPLES}"
            )
        if not 1 <= self.local_minima_limit <= EDGE_NEAREST_MAX_MINIMA:
            raise ValueError(
                f"edge_nearest local_minima_limit must be between 1 and {EDGE_NEAREST_MAX_MINIMA}"
            )
        return self


PROBE_POINTS_MAX_POINTS = 64


class ProbePointsOp(StrictModel):
    """Read-only point-in-solid and ray-material-interval probe (P1-6 / FEAT-129 / BUG-336)."""

    op: Literal["probe_points"]
    points: Annotated[
        list[Point3],
        Field(
            min_length=1,
            max_length=PROBE_POINTS_MAX_POINTS,
            description="1..64 3D points [x,y,z] in mm; inside_solid uses three non-axis rays majority vote.",
        ),
    ]
    direction: Annotated[
        Point3 | None,
        Field(
            default=None,
            description=(
                "Optional ray [dx,dy,dz]; material_intervals_mm are signed offsets from point_mm along unit direction, "
                "paired with interval_origin_mm and material_intervals_world_mm."
            ),
        ),
    ] = None

    @field_validator("points", mode="before")
    @classmethod
    def points_are_finite(cls, value: Any) -> Any:
        if not isinstance(value, (list, tuple)) or not value:
            raise ValueError("probe_points points must be a non-empty list of [x, y, z] mm points")
        if len(value) > PROBE_POINTS_MAX_POINTS:
            raise ValueError(
                f"probe_points accepts at most {PROBE_POINTS_MAX_POINTS} points per call"
            )
        cleaned = []
        for index, pt in enumerate(value):
            if (
                not isinstance(pt, (list, tuple))
                or len(pt) != 3
                or any(
                    isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v)
                    for v in pt
                )
            ):
                raise ValueError(f"probe_points points[{index}] must be three finite numbers in mm")
            cleaned.append([float(v) for v in pt])
        return cleaned

    @field_validator("direction", mode="before")
    @classmethod
    def direction_is_nonzero(cls, value: Any) -> Any:
        if value is None:
            return None
        if (
            not isinstance(value, (list, tuple))
            or len(value) != 3
            or any(
                isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v)
                for v in value
            )
        ):
            raise ValueError("probe_points direction must be three finite numbers [dx, dy, dz]")
        dx, dy, dz = float(value[0]), float(value[1]), float(value[2])
        if math.sqrt(dx * dx + dy * dy + dz * dz) <= 1e-12:
            raise ValueError("probe_points direction must be a non-zero vector")
        return [dx, dy, dz]


SURFACE_QUALITY_MIN_DENSITY = 5
SURFACE_QUALITY_MAX_DENSITY = 50


def _id_ref_problem(reference: Any, expected_kind: str, label: str) -> str | None:
    if not isinstance(reference, dict):
        return f"{label} must be {{kind:'{expected_kind}',id:N}}"
    if reference.get("kind") != expected_kind:
        return f"{label} must be {{kind:'{expected_kind}',id:N}}"
    if set(reference) != {"kind", "id"}:
        return f"{label} accepts only kind and id"
    value = reference.get("id")
    if type(value) is not int or not 0 <= value <= 2147483647:
        return f"{label}.id must be a nonnegative 32-bit integer"
    return None


class SeamPlane(StrictModel):
    origin: Point3
    normal: Point3

    @model_validator(mode="after")
    def finite_plane(self):
        if (
            not all(math.isfinite(x) for x in (*self.origin, *self.normal))
            or not 1e-12 < math.hypot(*self.normal) < math.inf
        ):
            raise ValueError("seam_plane requires a finite origin and non-zero finite normal")
        return self


class SurfaceQuery(StrictModel):
    @field_validator("origin", "direction", "target_point", mode="before")
    @classmethod
    def vector(cls, value):
        if value is not None and (
            not isinstance(value, (list, tuple)) or any(type(v) not in (int, float) for v in value)
        ):
            raise ValueError("expected a numeric vector")
        return value

    origin: tuple[float, float, float] | None = None
    direction: tuple[float, float, float] | None = None
    target_point: tuple[float, float, float] | None = None
    quilt_id: Annotated[int, Field(strict=True, ge=0)] | None = None

    @model_validator(mode="after")
    def check_query(self):
        ray = self.target_point is None
        if ray != (self.origin is not None) or ray != (self.direction is not None):
            raise ValueError("provide either origin and direction or target_point")
        if any(
            not math.isfinite(x)
            for v in (self.origin, self.direction, self.target_point)
            if v
            for x in v
        ):
            raise ValueError("nonfinite vector")
        if ray and math.hypot(*self.direction) < 1e-12:
            raise ValueError("zero direction")
        return self


class SurfaceQualityInspectOp(StrictModel):
    """Read-only two-edge seam inspection and face smoothness check (FEAT-099)."""

    op: Literal["surface_quality_inspect"]
    queries: list[SurfaceQuery] | None = Field(None, min_length=1, max_length=128)
    shared_edge: dict[str, Any] | None = None
    seam_plane: SeamPlane | None = None
    seam_faces: Annotated[list[dict[str, Any]], Field(min_length=1, max_length=2)] | None = None
    seam_quilt: dict[str, Any] | None = None
    edges: Annotated[list[dict[str, Any]], Field(min_length=2, max_length=2)] | None = None
    faces: Annotated[list[dict[str, Any]], Field(min_length=1, max_length=8)] | None = None
    edge_samples: int = 33
    tolerance_mm: float = 0.01
    gap_search_mm: float = 1.0
    angle_tolerance_deg: float = 0.5
    smoothness_density: int = 15
    curvature_jump_threshold_per_mm: float = 0.005
    curvature_relative_factor: float = 3.0
    curvature_tolerance_per_mm: float = 0.005
    relative_epsilon_per_mm: float = 1e-9
    pull_direction: Point3 | None = None
    draft_tolerance_deg: float = 0.0
    wall_thickness_mm: float = 2.5
    curvature_epsilon_per_mm: float = 1e-9

    @field_validator("edge_samples", mode="before")
    @classmethod
    def check_edge_samples(cls, value: Any) -> Any:
        if isinstance(value, bool) or not isinstance(value, int):
            raise ValueError(
                "surface_quality_inspect edge_samples must be an integer between "
                f"{SURFACE_QUALITY_MIN_EDGE_SAMPLES} and {SURFACE_QUALITY_MAX_EDGE_SAMPLES}"
            )
        if not SURFACE_QUALITY_MIN_EDGE_SAMPLES <= value <= SURFACE_QUALITY_MAX_EDGE_SAMPLES:
            raise ValueError(
                "surface_quality_inspect edge_samples must be between "
                f"{SURFACE_QUALITY_MIN_EDGE_SAMPLES} and {SURFACE_QUALITY_MAX_EDGE_SAMPLES}"
            )
        return value

    @field_validator("smoothness_density", mode="before")
    @classmethod
    def check_smoothness_density(cls, value: Any) -> Any:
        if isinstance(value, bool) or not isinstance(value, int):
            raise ValueError(
                "surface_quality_inspect smoothness_density must be an integer between "
                f"{SURFACE_QUALITY_MIN_DENSITY} and {SURFACE_QUALITY_MAX_DENSITY}"
            )
        if not SURFACE_QUALITY_MIN_DENSITY <= value <= SURFACE_QUALITY_MAX_DENSITY:
            raise ValueError(
                "surface_quality_inspect smoothness_density must be between "
                f"{SURFACE_QUALITY_MIN_DENSITY} and {SURFACE_QUALITY_MAX_DENSITY}"
            )
        return value

    @model_validator(mode="after")
    def validate_targets_and_bounds(self):
        modes = sum(v is not None for v in (self.edges, self.shared_edge, self.seam_plane))
        if modes > 1:
            raise ValueError("edges, shared_edge and seam_plane are mutually exclusive")
        if (self.seam_faces is not None) + (self.seam_quilt is not None) != int(
            self.seam_plane is not None
        ):
            raise ValueError("seam_plane requires exactly one of seam_faces or seam_quilt")
        if self.shared_edge is not None:
            if problem := _id_ref_problem(self.shared_edge, "edge", "shared_edge"):
                raise ValueError(problem)
        if self.seam_faces:
            for i, ref in enumerate(self.seam_faces):
                if problem := _id_ref_problem(ref, "surface", f"seam_faces[{i}]"):
                    raise ValueError(problem)
            if len({r["id"] for r in self.seam_faces}) != len(self.seam_faces):
                raise ValueError("seam_faces must be distinct")
        if self.seam_quilt is not None:
            if problem := quilt_reference_problem(self.seam_quilt, allow_datum_plane=False):
                raise ValueError(problem)
        if not modes and self.faces is None and not self.queries:
            raise ValueError("surface_quality_inspect requires edges and/or faces")
        if self.edges is not None:
            if len(self.edges) != 2:
                raise ValueError("surface_quality_inspect edges must contain exactly 2 items")
            for idx, ref in enumerate(self.edges):
                problem = _id_ref_problem(ref, "edge", f"edges[{idx}]")
                if problem:
                    raise ValueError(f"surface_quality_inspect {problem}")
            if self.edges[0]["id"] == self.edges[1]["id"]:
                raise ValueError("surface_quality_inspect edges must be two distinct edges")
        if self.faces is not None:
            seen: set[int] = set()
            for idx, ref in enumerate(self.faces):
                problem = _id_ref_problem(ref, "surface", f"faces[{idx}]")
                if problem:
                    raise ValueError(f"surface_quality_inspect {problem}")
                sid = ref["id"]
                if sid in seen:
                    raise ValueError("surface_quality_inspect faces must be distinct")
                seen.add(sid)
        for name in (
            "tolerance_mm",
            "gap_search_mm",
            "angle_tolerance_deg",
            "curvature_jump_threshold_per_mm",
            "curvature_relative_factor",
            "curvature_tolerance_per_mm",
            "relative_epsilon_per_mm",
            "draft_tolerance_deg",
            "wall_thickness_mm",
            "curvature_epsilon_per_mm",
        ):
            val = getattr(self, name)
            if not math.isfinite(val):
                raise ValueError(f"surface_quality_inspect {name} must be finite")
        if not (self.tolerance_mm > 0.0) or not (self.gap_search_mm >= self.tolerance_mm):
            raise ValueError(
                "surface_quality_inspect needs tolerance_mm > 0 and gap_search_mm >= tolerance_mm"
            )
        if not (self.angle_tolerance_deg >= 0.0):
            raise ValueError("surface_quality_inspect angle_tolerance_deg must be >= 0")
        if not (self.curvature_jump_threshold_per_mm > 0.0):
            raise ValueError("surface_quality_inspect curvature_jump_threshold_per_mm must be > 0")
        if not (self.curvature_relative_factor >= 1.0):
            raise ValueError("surface_quality_inspect curvature_relative_factor must be >= 1.0")
        if not (self.curvature_tolerance_per_mm > 0.0):
            raise ValueError("surface_quality_inspect curvature_tolerance_per_mm must be > 0")
        if not (self.relative_epsilon_per_mm > 0.0):
            raise ValueError("surface_quality_inspect relative_epsilon_per_mm must be > 0")
        if not (self.draft_tolerance_deg >= 0.0):
            raise ValueError("surface_quality_inspect draft_tolerance_deg must be >= 0")
        if not (self.wall_thickness_mm > 0.0):
            raise ValueError("surface_quality_inspect wall_thickness_mm must be > 0")
        if not (self.curvature_epsilon_per_mm > 0.0):
            raise ValueError("surface_quality_inspect curvature_epsilon_per_mm must be > 0")
        if self.pull_direction is not None:
            length = math.sqrt(sum(component * component for component in self.pull_direction))
            if length <= 1e-12:
                raise ValueError("surface_quality_inspect pull_direction must be non-zero")
            self.pull_direction = [component / length for component in self.pull_direction]
        return self


class CurveFromPointsOp(StrictModel):
    """Create a 3D datum curve from ordered points via in-memory PRO_INTF_NEUTRAL.

    Mechanism: fits a C2 clamped degree-3 cubic B-spline (periodic when ``closed=true``,
    or an exact line for 2 open points) and imports it in memory via
    ``ProImportfeatCreate(PRO_INTF_NEUTRAL)`` with zero external IBL file or ATB link.
    Non-associative (no per-point parametric editing).
    """

    op: Literal["curve_from_points"]
    label: Label
    points: Annotated[list[Point3], Field(min_length=2, max_length=2048)]
    closed: bool = False
    # None keeps dumped plans of earlier requests byte-identical.
    include_continuity: bool | None = Field(
        default=None,
        description=(
            "Set true to attach continuity_report with multi-resolution (180/360/720/1440 "
            "intervals) chord tangent-jump convergence ratios, g0_degenerated (ratio-based, "
            "not a fixed angle cut), peak curvature and min_curvature_radius_mm."
        ),
    )

    @model_validator(mode="after")
    def validate_closed_point_count(self):
        if self.closed:
            distinct: list[tuple[float, float, float]] = []
            for p in self.points:
                pt = (float(p[0]), float(p[1]), float(p[2]))
                if (
                    not distinct
                    or (
                        (pt[0] - distinct[-1][0]) ** 2
                        + (pt[1] - distinct[-1][1]) ** 2
                        + (pt[2] - distinct[-1][2]) ** 2
                    )
                    ** 0.5
                    >= 1e-6
                ):
                    distinct.append(pt)
            if (
                len(distinct) >= 2
                and (
                    (distinct[0][0] - distinct[-1][0]) ** 2
                    + (distinct[0][1] - distinct[-1][1]) ** 2
                    + (distinct[0][2] - distinct[-1][2]) ** 2
                )
                ** 0.5
                <= 1e-4
            ):
                distinct.pop()
            if len(distinct) < 3:
                raise ValueError(
                    "curve_from_points with closed=true requires at least 3 distinct points"
                )
        return self


class CurveTwoProjectionsOp(StrictModel):
    """Create a 3D curve from two sketches via PRO_CURVE_TYPE_TWO_PROJ (FEAT-100)."""

    op: Literal["curve_two_projections"]
    label: Label
    first_sketch: Label
    second_sketch: Label

    @model_validator(mode="after")
    def distinct_sketches(self):
        if self.first_sketch == self.second_sketch:
            raise ValueError("curve_two_projections requires two distinct sketches")
        return self


class CurveFromSurfaceUvOp(StrictModel):
    """Prototype: evaluate surface UV points into an in-memory PRO_INTF_NEUTRAL curve (no .ibl file, FEAT-100)."""

    op: Literal["curve_from_surface_uv"]
    label: Label
    surface: dict[str, Any]
    uv_points: Annotated[list[Point2], Field(min_length=2, max_length=512)]
    closed: bool = False

    @model_validator(mode="after")
    def validate_surface_ref(self):
        if not isinstance(self.surface, dict) or self.surface.get("kind") != "surface":
            raise ValueError("curve_from_surface_uv surface must be {kind:'surface',id:N}")
        if set(self.surface) != {"kind", "id"}:
            raise ValueError("curve_from_surface_uv surface accepts only kind and id")
        sid = self.surface.get("id")
        if type(sid) is not int or not 0 <= sid <= 2147483647:
            raise ValueError(
                "curve_from_surface_uv surface.id must be a nonnegative 32-bit integer"
            )
        return self


def _reject_non_dict_ref(value: Any, name: str) -> Any:
    if not isinstance(value, dict):
        raise ValueError(
            f"{name} must be a single {{kind:...}} reference object, not a list or scalar"
        )
    return value


def _validate_branch_policy_fields(op: Any, policy_owner: str) -> None:
    if op.branch_policy == "nearest_midpoint":
        if op.near_point_mm is None:
            raise ValueError(
                f"{policy_owner} branch_policy='nearest_midpoint' requires near_point_mm"
            )
    else:
        if op.near_point_mm is not None:
            raise ValueError(
                f"{policy_owner} near_point_mm is only valid with branch_policy='nearest_midpoint'"
            )
        if "selection_margin_mm" in op.model_fields_set:
            raise ValueError(
                f"{policy_owner} selection_margin_mm is only used with branch_policy='nearest_midpoint'"
            )


def _datum_plane_ref_problem(ref: dict[str, Any]) -> str | None:
    kind = ref.get("kind")
    if kind == "datum_feature":
        if set(ref) - {"kind", "label"}:
            return "datum_feature accepts only kind and label"
        if not isinstance(ref.get("label"), str) or not ref["label"]:
            return "datum_feature requires a non-empty label"
        return None
    if kind == "datum_plane":
        if "label" in ref:
            return (
                "kind='datum_plane' does not honour label (it would resolve a different plane); "
                "use {kind:'datum_feature',label:...} for a named plane feature"
            )
        keys = [k for k in ("id", "name", "axis", "normal") if k in ref]
        if len(keys) != 1:
            return "datum_plane requires exactly one of id, name, axis or normal"
        key = keys[0]
        if key == "id" and (type(ref["id"]) is not int or not 0 <= ref["id"] <= 2147483647):
            return "datum_plane.id must be a nonnegative 32-bit integer"
        if key == "name" and (not isinstance(ref["name"], str) or not ref["name"]):
            return "datum_plane.name must be a non-empty plane name such as FRONT/TOP/RIGHT"
        if key == "axis" and ref["axis"] not in ("x", "y", "z"):
            return "datum_plane.axis must be 'x', 'y' or 'z'"
        if key == "normal":
            vec = ref["normal"]
            if (
                not isinstance(vec, list)
                or len(vec) != 3
                or not all(
                    isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)
                    for v in vec
                )
            ):
                return "datum_plane.normal must be a finite 3-vector"
        allowed = {"kind", key, "offset"}
        if set(ref) - allowed:
            return f"datum_plane with {key} only accepts kind, {key} and optional offset"
        if "offset" in ref and (
            isinstance(ref["offset"], bool)
            or not isinstance(ref["offset"], (int, float))
            or not math.isfinite(ref["offset"])
        ):
            return "datum_plane.offset must be finite (mm)"
        return None
    return f"expected datum_feature or datum_plane reference, got kind={kind!r}"


class IntersectCurveOp(StrictModel):
    """Schema for Quilt–Quilt / Quilt–datum-plane intersection (FEAT-271 Task 2.1).

    Published plan op (Creo 10 live-verified). SDK basis: ``ProDtmCrv.h`` lines
    144-234 (INTERSECT tree and Table 2 selection rules), lines 686-728
    (``PRO_CURVE_TYPE_INTSRF=2``, ``ProCrvIpSelType`` ``MULTIPLE_SEL=1`` / ``WHOLE=2``)
    and Creo 10 ``protkdoc/manual0/Datum_curves.html`` "Intersect Curves".
    ``mode='quilt_datum_plane'`` is locked to ``PRO_CURVE_TYPE_MULTIPLE_SEL`` +
    ``PRO_SURFACE``. Branches are reported individually and never merged.
    """

    op: Literal["intersect_curve"]
    label: Label
    mode: Literal["quilt_quilt", "quilt_datum_plane"] = "quilt_quilt"
    first: dict[str, Any]
    second: dict[str, Any]
    branch_policy: Literal["all_branches", "require_single", "nearest_midpoint"] = "all_branches"
    near_point_mm: Point3 | None = None
    selection_margin_mm: float | None = Field(default=None, strict=True, gt=0, le=10000)

    @field_validator("first", "second", mode="before")
    @classmethod
    def single_ref_objects(cls, value: Any, info):
        return _reject_non_dict_ref(value, f"intersect_curve.{info.field_name}")

    @model_validator(mode="after")
    def check_references_and_policy(self):
        p1 = quilt_reference_problem(self.first, allow_datum_plane=False)
        if p1:
            raise ValueError(f"intersect_curve first must be a single quilt reference ({p1})")
        if self.mode == "quilt_quilt":
            p2 = quilt_reference_problem(self.second, allow_datum_plane=False)
            if p2:
                raise ValueError(
                    "intersect_curve mode='quilt_quilt' requires second to be a quilt reference "
                    f"({p2}); use mode='quilt_datum_plane' for a datum plane"
                )
            same_id = (
                self.first.get("kind") == "quilt"
                and self.second.get("kind") == "quilt"
                and self.first["id"] == self.second["id"]
            )
            same_label = (
                self.first.get("kind") == "quilt_feature"
                and self.second.get("kind") == "quilt_feature"
                and self.first["label"] == self.second["label"]
            )
            same_alias = (
                self.first.get("kind") == "quilt_alias"
                and self.second.get("kind") == "quilt_alias"
                and extract_alias_name(self.first) == extract_alias_name(self.second)
            )
            if same_id or same_label or same_alias:
                raise ValueError("INTERSECT_SELF_REFERENCE: first and second name the same quilt")
        else:
            dp_problem = _datum_plane_ref_problem(self.second)
            if dp_problem:
                raise ValueError(
                    f"intersect_curve second datum plane reference is invalid: {dp_problem}"
                )
        _validate_branch_policy_fields(self, "intersect_curve")
        return self


class SurfaceCurveOffsetOp(StrictModel):
    """Restricted-public schema for kernel normal-to-surface curve offset (FEAT-271 Task 2.1).

    Published plan op (Creo 10 live-verified) restricted strictly to
    ``offset_semantics='kernel_normal_to_surface'`` (``PRO_CURVE_TYPE_OFFSET=13`` with
    ``PRO_E_CRV_OFFS_FEAT_TYPE = PRO_OFFSET_FROM_SURFACE=1``, fixed minimal tree).
    Its ``distance_mm`` is the kernel normal-to-surface offset value in mm, never geodesic
    or on-surface arc length. Offset along a quilt (``PRO_CURVE_TYPE_OFFSET_IN_QUILT=52`` /
    ``PRO_OFFSET_TANGENT=0``), Boundary Offset (``PRO_OFFSET_BOUNDARY=2``) and legacy
    tangent offset creation are explicitly unsupported by C TOOLKIT and refused Fail-Closed.
    """

    op: Literal["surface_curve_offset"]
    label: Label
    source: dict[str, Any]
    surface: dict[str, Any]
    distance_mm: Positive
    side: Literal["positive", "negative"] = "positive"
    offset_semantics: Literal["kernel_normal_to_surface"]
    branch_policy: Literal["all_branches", "require_single", "nearest_midpoint"] = "require_single"
    near_point_mm: Point3 | None = None
    selection_margin_mm: float | None = Field(default=None, strict=True, gt=0, le=10000)

    @field_validator("source", "surface", mode="before")
    @classmethod
    def single_refs(cls, value: Any, info):
        return _reject_non_dict_ref(value, f"surface_curve_offset.{info.field_name}")

    @field_validator("distance_mm", mode="before")
    @classmethod
    def finite_distance_not_bool(cls, value: Any):
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError("distance_mm must be a finite number in mm, not a boolean")
        return value

    @field_validator("offset_semantics", mode="before")
    @classmethod
    def explicit_offset_semantics(cls, value: Any):
        if value == "kernel_normal_to_surface":
            return value
        raise ValueError(
            "SURFACE_OFFSET_SEMANTICS_UNSUPPORTED: only 'kernel_normal_to_surface' "
            "(PRO_CURVE_TYPE_OFFSET=13, PRO_OFFSET_FROM_SURFACE=1) has a documented tree. "
            "Along-surface/geodesic/boundary offset (PRO_CURVE_TYPE_OFFSET_IN_QUILT=52, "
            "PRO_OFFSET_TANGENT=0, PRO_OFFSET_BOUNDARY=2) is not supported by Creo TOOLKIT; "
            "3D straight-line distance must never be substituted for it."
        )

    @model_validator(mode="after")
    def check_source_and_surface(self):
        skind = self.source.get("kind")
        if skind == "feature":
            has_label = "label" in self.source
            has_id = "id" in self.source
            if has_label == has_id or set(self.source) != (
                {"kind", "label"} if has_label else {"kind", "id"}
            ):
                raise ValueError(
                    "source kind='feature' requires exactly one of label (string) or id (int)"
                )
            if has_label and (
                not isinstance(self.source["label"], str) or not self.source["label"]
            ):
                raise ValueError("source feature label must be a non-empty string")
            if has_id and (
                type(self.source["id"]) is not int or not 0 <= self.source["id"] <= 2147483647
            ):
                raise ValueError("source feature id must be a nonnegative 32-bit integer")
        elif skind == "curve":
            if set(self.source) != {"kind", "id"}:
                raise ValueError("source curve id form requires only kind='curve' and id")
            sid = self.source["id"]
            if type(sid) is not int or not 0 <= sid <= 2147483647:
                raise ValueError("source.id must be a nonnegative 32-bit integer")
        else:
            raise ValueError(
                "SURFACE_OFFSET_SOURCE_UNSUPPORTED: source must be {'kind':'curve','id':N} or "
                "{'kind':'feature','label':...} (or feature id); PRO_E_CRV_OFFS_CRV_REF is a "
                "PRO_CURVE reference (ProDtmCrv.h Table 3), while boundary/edge-chain offset "
                "on a quilt is not supported by C TOOLKIT"
            )

        kind = self.surface.get("kind")
        if kind == "surface":
            if (
                set(self.surface) != {"kind", "id"}
                or type(self.surface.get("id")) is not int
                or not (0 <= self.surface["id"] <= 2147483647)
            ):
                raise ValueError("surface {kind:'surface'} requires only a nonnegative integer id")
        elif kind in ("quilt", "quilt_feature", "quilt_alias"):
            problem = quilt_reference_problem(self.surface, allow_datum_plane=False)
            if kind == "quilt_alias":
                if problem:
                    raise ValueError(f"invalid quilt surface reference ({problem})")
            else:
                expected_keys = {"kind", "id"} if kind == "quilt" else {"kind", "label"}
                if problem or set(self.surface) != expected_keys:
                    raise ValueError(
                        f"invalid quilt surface reference ({problem or 'unexpected keys'})"
                    )
        elif kind == "feature_face":
            if not set(self.surface).issubset({"kind", "feature", "face", "normal"}):
                raise ValueError("feature_face surface allows only kind/feature/face/normal")
            fref = self.surface.get("feature")
            if not ((isinstance(fref, str) and fref) or (type(fref) is int and fref >= 0)):
                raise ValueError(
                    "feature_face surface requires a non-empty feature label or nonnegative feature id"
                )
        else:
            raise ValueError(
                "surface_curve_offset surface must be {kind:'surface',id:N}, "
                "{kind:'feature_face',feature:...,face:...}, {kind:'quilt',id:N} or "
                "{kind:'quilt_feature',label:...}"
            )
        _validate_branch_policy_fields(self, "surface_curve_offset")
        return self


class ProjectCurveChainOp(StrictModel):
    """Draft/probe schema for relaxing ``project_curve`` to multi-segment/multi-target.

    NOT published and intentionally NOT an extension of published ``project_curve``:
    official ``PRO_CURVE_TYPE_PROJECTED=8`` is marked "Reserved for future use" in
    ``ProDtmCrv.h`` and ``Datum_curves.html`` "Other Datum Curve Types" states Project
    has no element-tree access (``PRO_E_PROJ_CRV_*`` IDs exist without a tree). Native
    dispatch refuses creation with ``PROJECT_CURVE_CHAIN_ELEMENT_TREE_UNAVAILABLE``
    and reports SDK element-ID presence diagnostics instead of guessing a tree.
    """

    op: Literal["project_curve_chain"]
    label: Label
    source_chain: list[dict[str, Any]]
    targets: Annotated[list[dict[str, Any]], Field(min_length=1, max_length=16)]
    direction: Point3 | None = None

    @field_validator("source_chain")
    @classmethod
    def valid_source_chain(cls, value: Any):
        return validate_member_refs(
            value,
            field="source_chain",
            min_items=2,
            max_items=64,
            allowed_kinds=("curve", "edge"),
            allow_direction=True,
            allow_feature_ref=True,
        )

    @field_validator("targets")
    @classmethod
    def valid_targets(cls, value: Any):
        if not isinstance(value, list) or not 1 <= len(value) <= 16:
            raise ValueError("targets must be a list of 1 to 16 surface/quilt references")
        seen: set[tuple] = set()
        for index, target in enumerate(value):
            if not isinstance(target, dict):
                raise ValueError(f"targets[{index}] must be a reference object")
            kind = target.get("kind")
            if kind in ("quilt", "quilt_feature", "quilt_alias"):
                problem = quilt_reference_problem(target, allow_datum_plane=False)
                if kind == "quilt_alias":
                    if problem:
                        raise ValueError(f"targets[{index}] invalid quilt reference ({problem})")
                    key = ("quilt_alias", extract_alias_name(target))
                else:
                    expected = {"kind", "id"} if kind == "quilt" else {"kind", "label"}
                    if problem or set(target) != expected:
                        raise ValueError(
                            f"targets[{index}] invalid quilt reference ({problem or 'unexpected keys'})"
                        )
                    key = (
                        ("quilt_label", target["label"])
                        if kind == "quilt_feature"
                        else ("quilt", target["id"])
                    )
            elif kind == "surface":
                if (
                    set(target) != {"kind", "id"}
                    or type(target.get("id")) is not int
                    or not (0 <= target["id"] <= 2147483647)
                ):
                    raise ValueError(
                        f"targets[{index}] {{kind:'surface'}} requires only nonnegative integer id"
                    )
                key = ("surface", target["id"])
            else:
                raise ValueError(
                    f"targets[{index}] kind {kind!r} unsupported; expected quilt/quilt_feature/surface"
                )
            if key in seen:
                raise ValueError(
                    f"PROJECT_CURVE_DUPLICATE_TARGET: duplicate target at index {index}"
                )
            seen.add(key)
        return value

    @model_validator(mode="after")
    def valid_direction(self):
        if self.direction is not None:
            norm = math.sqrt(sum(float(v) ** 2 for v in self.direction))
            if not math.isfinite(norm) or norm <= 1e-12:
                raise ValueError("direction vector must be finite and non-zero")
        return self


class WireframeChainLoftOp(StrictModel):
    """Draft/probe schema for two multi-segment chains forming one 2DIR blend patch.

    NOT published and separate from ``surface_loft``. Each ``chains[i].members``
    is an open multi-segment chain in traversal order (>=2 segments; ``curve`` or
    ``edge`` numeric ids, or ``{kind:'feature',label:...}`` for a single-curve feature
    created earlier in the same isolated probe plan). ``direction`` is ``forward``
    (native parameter start->end), ``reverse`` (end->start) or ``auto``. For a closed
    four-sided wireframe A-B-C-D-A, pass traversal-ordered chains such as
    ``[AB, BC]`` (A->B->C) and ``[DA, DC]`` ordered A->D->C (first member endpoints
    span A-D and second member endpoints span D-C).
    The last member of chain 0 and first of chain 1 are the two guides.
    Native code runs ``wireframe_chain_math.h`` on measured model endpoints before
    creating any feature and refuses disconnected, branching, out-of-order, duplicate
    or non-corner-paired rails.
    """

    op: Literal["wireframe_chain_loft"]
    label: Label
    chains: list[dict[str, Any]]
    tolerance_mm: float = Field(default=0.05, strict=True, gt=0, le=10.0)
    verify_points_mm: list[Point3] | None = Field(default=None, max_length=256)
    verify_tolerance_mm: float = Field(default=0.5, strict=True, gt=0, le=50.0)

    @field_validator("chains")
    @classmethod
    def two_open_chains(cls, value: Any):
        if not isinstance(value, list) or len(value) != 2:
            raise ValueError("wireframe_chain_loft requires exactly two chains (2DIR patch)")
        out: list[dict[str, Any]] = []
        global_seen: dict[tuple[str, object], int] = {}
        for index, chain in enumerate(value):
            if not isinstance(chain, dict) or set(chain) != {"members"}:
                raise ValueError(
                    f"chains[{index}] must be an object containing only 'members' "
                    "(closed=False open rail; single-segment rails belong to surface_loft)"
                )
            members = validate_member_refs(
                chain.get("members"),
                field=f"chains[{index}].members",
                min_items=2,
                max_items=64,
                allowed_kinds=("curve", "edge"),
                allow_direction=True,
                allow_feature_ref=True,
            )
            for m in members:
                if m["kind"] == "feature":
                    key = ("feature_label", m["label"]) if "label" in m else ("feature_id", m["id"])
                else:
                    key = (m["kind"], m["id"])
                if key in global_seen:
                    raise ValueError(
                        f"CHAIN_DUPLICATE_MEMBER: {key} appears in both chains "
                        f"(chains[{global_seen[key]}] and chains[{index}])"
                    )
                global_seen[key] = index
            out.append({"members": members})
        return out

    @model_validator(mode="after")
    def valid_verify_points(self):
        if self.verify_points_mm is not None and len(self.verify_points_mm) < 1:
            raise ValueError("verify_points_mm must be non-empty when supplied")
        return self
