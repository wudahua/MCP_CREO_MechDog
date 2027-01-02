"""Solid feature operation models (DEV-118 / T3.2).

Moved verbatim out of :mod:`creo_mechdog.schema` so the public module stays a
facade. This module holds extrude/revolve/hole/round/chamfer/sweep/loft/draft,
the boolean and rib entries, and the region/scope selectors they publish.
"""

from __future__ import annotations

import math
import re
from typing import Annotated, Any, Literal

from pydantic import Field, StrictBool, field_validator, model_validator

from creo_mechdog import geometry_selectors
from creo_mechdog import region_selection as _region_selection
from creo_mechdog.hole_standards import resolve_standard_hole, tip_cone_height_mm
from creo_mechdog.references import RevolveAxis
from creo_mechdog.schema_base import Dimension, Label, Point3, Positive, StrictModel
from creo_mechdog.schemas.entities import Entity, SketchConstraint, SketchDimension, SketchRef
from creo_mechdog.schemas.sketch import SketchOp


class ExtrudeScope(StrictModel):
    """B4/F08 + FEAT-155: optional cut scope. Shape only; ``f08_contract`` owns the rules."""

    kind: Literal["bodies"]
    body_ids: Annotated[list[int], Field(min_length=1, max_length=100)] | None = None
    body_labels: Annotated[list[str], Field(min_length=1, max_length=100)] | None = None

    @model_validator(mode="after")
    def require_body_ids_or_labels(self):
        if self.body_ids is None and self.body_labels is None:
            raise ValueError("scope requires at least one of body_ids or body_labels")
        return self


class SketchRegionSelector(StrictModel):
    """P1/FEAT-069 + FEAT-083 + FEAT-092: one closed region of an earlier sketch.

    Selects one closed loop by ``signature_yz_mm`` (boundary endpoint pairs), by
    ``interior_point_yz_mm`` (a 2D ``[y, z]`` point inside the desired loop,
    evaluated against exact sampled lines, arcs and B-splines), by both
    together (using the interior point to disambiguate loops sharing endpoints),
    or by ``closed_chain`` (an ordered sequence of ``{"geo": i, "reversed": bool}``,
    ``{"spline": j, "reversed": bool}``, or ``{"entity": name, "reversed": bool}``
    items referencing the source sketch entities directly).
    ``frame`` is the sketch's local-to-world basis (``origin + u*xdir + v*ydir``);
    it may be omitted for a named YZ plane or when ``closed_chain`` is used.
    """

    signature_yz_mm: str | None = None
    interior_point_yz_mm: list[float] | None = None
    closed_chain: Annotated[list[dict[str, Any]], Field(min_length=2, max_length=64)] | None = None
    frame: dict[str, Any] | None = None
    tolerance_mm: Annotated[float, Field(gt=0, le=10)] | None = None

    @field_validator("closed_chain", mode="before")
    @classmethod
    def closed_chain_valid(cls, value: Any) -> Any:
        if value is None:
            return None
        if not isinstance(value, (list, tuple)):
            raise ValueError("region.closed_chain must be a list of segment selectors")
        normalized: list[dict[str, Any]] = []
        for idx, item in enumerate(value):
            if not isinstance(item, dict):
                raise ValueError(f"region.closed_chain[{idx}] must be an object")
            allowed = {"geo", "spline", "entity", "reversed"}
            extra = set(item) - allowed
            if extra:
                raise ValueError(f"region.closed_chain[{idx}] has unknown fields: {sorted(extra)}")
            keys = [k for k in ("geo", "spline", "entity") if k in item and item[k] is not None]
            if len(keys) != 1:
                raise ValueError(
                    f"region.closed_chain[{idx}] requires exactly one of 'geo', 'spline', or 'entity'"
                )
            key = keys[0]
            raw_ref = item[key]
            if key in ("geo", "spline"):
                if isinstance(raw_ref, bool) or not isinstance(raw_ref, int) or raw_ref < 0:
                    raise ValueError(
                        f"region.closed_chain[{idx}].{key} must be a nonnegative integer"
                    )
            else:
                if not isinstance(raw_ref, str) or not raw_ref.strip():
                    raise ValueError(
                        f"region.closed_chain[{idx}].entity must be a non-empty string"
                    )
            rev = item.get("reversed", False)
            if type(rev) is not bool:
                raise ValueError(f"region.closed_chain[{idx}].reversed must be true or false")
            normalized.append({key: raw_ref, "reversed": rev})
        return normalized

    @field_validator("signature_yz_mm")
    @classmethod
    def signature_parses(cls, value: Any) -> Any:
        if value is None:
            return None
        if not isinstance(value, str):
            raise ValueError("region.signature_yz_mm must be a string")
        try:
            _region_selection.parse_region_signature(value)
        except ValueError as error:
            raise ValueError(f"region.signature_yz_mm is not usable: {error}") from None
        return value

    @field_validator("interior_point_yz_mm", mode="before")
    @classmethod
    def interior_point_valid(cls, value: Any) -> Any:
        if value is None:
            return None
        if not isinstance(value, (list, tuple)) or len(value) != 2:
            raise ValueError("region.interior_point_yz_mm must be [y, z]")
        parsed: list[float] = []
        for idx, item in enumerate(value):
            if isinstance(item, bool) or not isinstance(item, (int, float)):
                raise ValueError(f"region.interior_point_yz_mm[{idx}] must be a finite number")
            num = float(item)
            if not math.isfinite(num):
                raise ValueError(f"region.interior_point_yz_mm[{idx}] must be finite")
            parsed.append(num)
        return parsed

    @model_validator(mode="after")
    def require_selector_mode(self):
        if self.closed_chain is not None:
            if self.signature_yz_mm is not None or self.interior_point_yz_mm is not None:
                raise ValueError(
                    "region.closed_chain cannot be combined with signature_yz_mm or "
                    "interior_point_yz_mm"
                )
            return self
        if self.signature_yz_mm is None and self.interior_point_yz_mm is None:
            raise ValueError(
                "region requires at least one of signature_yz_mm, interior_point_yz_mm, or "
                "closed_chain"
            )
        return self


class ExtrudeOp(StrictModel):
    op: Literal["extrude"]
    label: Label
    sketch: SketchRef
    #: FEAT-069/P1: select one closed region of an earlier sketch instead of
    #: consuming the whole sketch. Expanded into a derived sketch before the
    #: plan reaches the worker; ``sketch`` must then be the source label string.
    region: SketchRegionSelector | None = None
    #: BUG-221: depth_type/direction/depth carry their coupling in the schema
    #: so a client learns "through_all is cut-only" and "symmetric depth is the
    #: total length" from tools/list instead of from a refused plan.
    depth: Positive = Field(
        default=1,
        description=(
            "Blind extrusion length in mm along direction (ignored by through_all). With "
            "direction='symmetric' this is the TOTAL length: depth/2 on each side of the "
            "sketch plane."
        ),
    )
    #: FEAT-093: optional blind depth in mm along the opposite of ``direction``
    #: (PRO_EXT_DEPTH_FROM_BLIND) for two-sided asymmetric extrusions.
    depth2: Positive | None = Field(
        default=None,
        description=(
            "Optional blind length in mm along the opposite of direction for a two-sided "
            "asymmetric extrusion (PRO_EXT_DEPTH_FROM_BLIND); mutually exclusive with "
            "depth2_type='to_next' and direction='symmetric' (use depth as the total length there)."
        ),
    )
    #: FEAT-126 / FEAT-124: optional second-side termination type ('blind', 'to_next', or
    #: 'to_surface') opposite to ``direction``.
    depth2_type: Literal["blind", "to_next", "to_surface"] | None = Field(
        default=None,
        description=(
            "Optional second-side termination type opposite to direction: 'blind' (requires depth2), "
            "'to_next' (PRO_EXT_DEPTH_FROM_NEXT, solid add/cut only), or 'to_surface' "
            "(PRO_EXT_DEPTH_FROM_REF, requires depth2_surface_ref; not with direction='symmetric' "
            "or depth_type='through_all')."
        ),
    )
    #: FEAT-124: terminating surface or datum plane reference for depth2_type='to_surface'.
    depth2_surface_ref: dict[str, Any] | None = Field(
        default=None,
        description=(
            "Target surface or datum plane reference (surface, datum_plane, datum_feature, or "
            "geometry_selector) required when depth2_type='to_surface'."
        ),
    )
    mode: Literal["add", "cut", "surface"] = Field(
        default="add",
        description=(
            "add joins the extrusion to the model, cut removes it, surface creates a quilt. "
            "depth_type='through_all' is supported for cut only."
        ),
    )
    direction: Literal["positive", "negative", "symmetric"] = Field(
        default="positive",
        description=(
            "positive/negative extrude along/opposite the sketch-plane normal (see SketchOp "
            "offset: on XZ 'positive' moves toward smaller Y); symmetric extrudes depth/2 to "
            "each side, so depth is the total length. A through_all cut with symmetric pierces "
            "both directions."
        ),
    )
    #: BUG-240 / gap 5.8: higher-level direction semantics. The native executor
    #: measures the material extent along the sketch normal before creating the
    #: cut and flips the sign so the cut travels into the existing material, so
    #: the caller no longer has to derive the face normal by hand.
    into_material: bool = Field(
        default=False,
        description=(
            "cut only: measure the existing solid's extent along the sketch normal and cut into "
            "the material, overriding direction. The measured interval and the applied sign are "
            "published in the operation result as cut_direction. Refused when the solid cannot be "
            "measured, and it is the recipe for 'sketch on a face, cut into the part'."
        ),
    )
    both_sides: bool = Field(
        default=False,
        description=(
            "Alias for direction='symmetric': depth is the total length, depth/2 on each side. "
            "When both_sides=true you may omit direction; combining it with an explicit "
            "positive/negative direction is refused. It is the natural-language 'both sides' "
            "recipe and does not depend on the material side."
        ),
    )
    depth_type: Literal["blind", "through_all", "to_next", "to_surface"] = Field(
        default="blind",
        description=(
            "blind uses depth (and optional depth2 / depth2_type); through_all is supported for "
            "cuts only (mode='cut') and ignores depth; to_next (PRO_EXT_DEPTH_TO_NEXT) extends "
            "solid add/cut extrusions up to the next intersecting surface and ignores depth; "
            "to_surface (PRO_EXT_DEPTH_TO_REF) extends up to an explicit surface or datum plane "
            "named by to_surface_ref (not with direction='symmetric')."
        ),
    )
    #: FEAT-124: terminating surface or datum plane reference for depth_type='to_surface'.
    to_surface_ref: dict[str, Any] | None = Field(
        default=None,
        description=(
            "Target surface or datum plane reference (surface, datum_plane, datum_feature, or "
            "geometry_selector) required when depth_type='to_surface'."
        ),
    )
    new_body: bool = False
    thin: float | None = Field(default=None, gt=0)
    #: FEAT-127: native thin-wall material offset side (PRO_E_STD_MATRLSIDE).
    thin_side: Literal["both", "side_one", "side_two"] = Field(
        default="both",
        description=(
            "Material offset side for thin extrude (requires thin > 0): 'both' centers the "
            "thickness on the sketch curve (PRO_EXT_MATERIAL_BOTH_SIDES, default); 'side_one' "
            "or 'side_two' offsets the full thickness to one side of the curve "
            "(PRO_EXT_MATERIAL_SIDE_ONE / PRO_EXT_MATERIAL_SIDE_TWO)."
        ),
    )
    #: FEAT-156: native solid-cut side (PRO_E_STD_MATRLSIDE).
    cut_side: Literal["inside", "outside"] = Field(
        default="inside",
        description=(
            "Solid cut only (mode='cut', no thin): 'inside' (default, PRO_EXT_MATERIAL_SIDE_TWO) "
            "removes material inside the closed contour; 'outside' (PRO_EXT_MATERIAL_SIDE_ONE, "
            "Creo flip-side-to-cut) removes material outside the closed contour and keeps the "
            "interior. The applied PRO_E_STD_MATRLSIDE value is read back from the created "
            "feature tree."
        ),
    )
    #: FEAT-156: semantic alias for cut_side ('inside' -> cut_side='outside', 'outside' -> cut_side='inside').
    keep: Annotated[Literal["outside", "inside"] | None, Field(default=None, exclude=True)] = None
    scope: ExtrudeScope | None = None
    #: FEAT-107 / BUG-226: native extrude draft/taper angle in degrees (PRO_E_EXT_COMP_DRFT_ANG).
    draft_angle: Annotated[float, Field(gt=-85, lt=85)] | None = Field(
        default=None,
        description=(
            "Native extrude draft/taper angle in degrees (blind/to_surface solid add/cut or "
            "surface extrudes, neutral plane = sketch plane). Positive angles flare OUTWARD; "
            "negative angles taper INWARD. Each wall offsets by delta = effective_depth * "
            "tan(|draft_angle|) (effective_depth = depth/2 for direction='symmetric'), so full "
            "width/diameter changes by 2*delta and half-width/radius changes by delta. For an "
            "ellipse (semi-axes a, b), inward offset self-intersects once delta reaches the "
            "minimum radius of curvature min(a,b)^2 / max(a,b). A negative angle that collapses "
            "the section is rejected pre-submission with DRAFT_COLLAPSES_SECTION."
        ),
    )
    #: FEAT-106 / BUG-229: opt-in polyline approximation segment count for b_spline entities
    #: when mode='cut', expanded into a derived sketch before dispatch.
    b_spline_cut_approximation_segments: Annotated[int, Field(ge=2, le=199)] | None = Field(
        default=None,
        description=(
            "Opt-in polyline approximation segment count (2-199, typical 24-64) for b_spline "
            "entities when mode='cut'. Creo can report zero material removal on exact closed "
            "B-spline cuts; set this to expand B-splines into a sampled polyline derived sketch "
            "before dispatch without silently altering exact-spline default behavior."
        ),
    )
    #: FEAT-108: declarative plan-level symmetry mirror about a principal plane
    #: ('XY', 'XZ', or 'YZ'), expanded into a mirrored sketch + extrude pair.
    mirror_plane: Literal["XY", "XZ", "YZ"] | None = None
    as_quilt: Label | None = None
    #: FEAT-184: optional offset (mm) along the sketch plane's positive normal
    #: before extruding (equivalent to SolidWorks Extrude 'Offset from sketch plane').
    #: Expanded into a derived offset sketch before dispatch; excluded from native payload.
    start_offset: float | None = Field(
        default=None,
        ge=-100000,
        le=100000,
        exclude=True,
        description=(
            "FEAT-184: shift the sketch start plane by start_offset (mm) along the sketch "
            "plane's positive normal before extruding (XY: +Z, YZ: +X, XZ: -Y). Expanded "
            "into a derived sketch before native dispatch."
        ),
    )

    @model_validator(mode="after")
    def through_cut(self):
        if self.keep is not None:
            implied_cut_side = "outside" if self.keep == "inside" else "inside"
            if "cut_side" in self.model_fields_set and self.cut_side != implied_cut_side:
                raise ValueError(
                    f"keep={self.keep!r} implies cut_side={implied_cut_side!r}, which conflicts "
                    f"with explicit cut_side={self.cut_side!r}"
                )
            self.cut_side = implied_cut_side
        if self.cut_side == "outside":
            if self.mode != "cut":
                raise ValueError(
                    "cut_side='outside' (or keep='inside') is supported for solid cuts only (mode='cut')"
                )
            if self.thin is not None:
                raise ValueError(
                    "cut_side='outside' cannot be combined with thin extrude; use thin_side for thin walls"
                )
        if self.both_sides:
            if self.into_material:
                raise ValueError(
                    "both_sides and into_material are different direction semantics: both_sides "
                    "cuts depth/2 to each side, into_material picks the side with material. Keep "
                    "one of them"
                )
            if "direction" in self.model_fields_set and self.direction != "symmetric":
                raise ValueError(
                    "both_sides=true already selects direction='symmetric'; omit direction "
                    "instead of passing a conflicting positive/negative value"
                )
            self.direction = "symmetric"
        if self.into_material:
            if self.mode not in ("cut", "add"):
                raise ValueError(
                    "into_material is supported for solid extrusions only (mode='cut' or "
                    "mode='add'); surface extrusions have no solid material side"
                )
            if self.direction == "symmetric":
                raise ValueError(
                    "into_material picks one material side; it cannot be combined with "
                    "direction='symmetric' (use both_sides=true for a two-sided extrusion)"
                )
        if self.depth_type == "through_all" and self.mode != "cut":
            # BUG-221: keep the historical prefix (tests and clients match it)
            # and add the rewrite the client needs.
            raise ValueError(
                "through_all is supported for cuts only (mode='cut'); for an add or surface "
                "extrusion use depth_type='blind' with the known total length, or "
                "direction='symmetric' with depth equal to the total length for a "
                "both-sides boss"
            )
        if self.depth_type == "to_next":
            if self.mode == "surface":
                raise ValueError(
                    "depth_type='to_next' is supported for solid add/cut extrusions only"
                )
            if self.direction == "symmetric":
                raise ValueError(
                    "depth_type='to_next' cannot be combined with direction='symmetric'; use "
                    "direction='positive' or 'negative' (with optional depth2_type='to_next')"
                )
        if self.depth_type == "to_surface":
            if self.direction == "symmetric":
                raise ValueError(
                    "depth_type='to_surface' cannot be combined with direction='symmetric'; use "
                    "direction='positive' or 'negative' (with optional depth2_type='to_surface')"
                )
            if not self.to_surface_ref:
                raise ValueError(
                    "depth_type='to_surface' requires to_surface_ref (surface, datum_plane, "
                    "datum_feature, or geometry_selector)"
                )
        elif self.to_surface_ref is not None:
            raise ValueError("to_surface_ref is only valid when depth_type='to_surface'")
        if self.depth2_type is not None:
            if self.mode == "surface" and self.depth2_type == "to_next":
                raise ValueError(
                    "depth2_type='to_next' is supported for solid add/cut extrusions only"
                )
            if self.direction == "symmetric":
                raise ValueError(
                    "depth2_type cannot be combined with direction='symmetric'; use "
                    "direction='positive' or 'negative'"
                )
            if self.depth_type == "through_all":
                raise ValueError("depth2_type cannot be combined with depth_type='through_all'")
            if self.depth2_type == "to_next" and self.depth2 is not None:
                raise ValueError(
                    "depth2_type='to_next' cannot be combined with a blind depth2 value"
                )
            if self.depth2_type == "to_surface":
                if self.depth2 is not None:
                    raise ValueError(
                        "depth2_type='to_surface' cannot be combined with a blind depth2 value"
                    )
                if not self.depth2_surface_ref:
                    raise ValueError(
                        "depth2_type='to_surface' requires depth2_surface_ref (surface, "
                        "datum_plane, datum_feature, or geometry_selector)"
                    )
            if self.depth2_type == "blind" and self.depth2 is None:
                raise ValueError("depth2_type='blind' requires a positive depth2 value")
        if self.depth2_surface_ref is not None and self.depth2_type != "to_surface":
            raise ValueError("depth2_surface_ref is only valid when depth2_type='to_surface'")
        if self.thin_side != "both" and self.thin is None:
            raise ValueError("thin_side requires thin thickness to be set")
        if self.draft_angle is not None:
            if self.depth_type == "through_all":
                raise ValueError("draft_angle requires depth_type='blind'")
            if self.thin is not None:
                raise ValueError("draft_angle cannot be combined with thin extrude")
        if self.b_spline_cut_approximation_segments is not None and self.mode != "cut":
            raise ValueError("b_spline_cut_approximation_segments is only valid when mode='cut'")
        if self.depth2 is not None:
            if self.depth_type == "through_all":
                raise ValueError("depth2 requires depth_type='blind'")
            if self.direction == "symmetric":
                raise ValueError(
                    "depth2 cannot be combined with direction='symmetric'; use "
                    "direction='positive' or 'negative' with depth and depth2, or "
                    "direction='symmetric' with total depth alone"
                )
        if self.region is not None:
            if not isinstance(self.sketch, str):
                raise ValueError(
                    "region requires the source sketch to be named by its label string; "
                    "a numeric sketch id cannot be matched against an earlier plan sketch"
                )
            if self.mode == "surface":
                raise ValueError(
                    "region applies to a solid add/cut extrusion; a surface extrude has "
                    "no material to remove"
                )
        if self.as_quilt is not None and self.mode != "surface":
            raise ValueError("QUILT_ALIAS_UNSUPPORTED_OP: extrude as_quilt requires mode='surface'")
        return self


REVOLVE_FULL_CIRCLE_CLAMP_DEG = 1e-3


class RevolveOp(StrictModel):
    op: Literal["revolve"]
    label: Label
    sketch: SketchRef
    angle: float | None = None
    angle_rad: Annotated[float | None, Field(default=None, exclude=True)] = None
    angle_clamped_from_deg: float | None = None
    mode: Literal["add", "cut", "surface"] = "add"
    direction: Literal["positive", "negative", "symmetric"] = Field(
        default="positive",
        description=(
            "Sweep direction relative to the sketch plane's +normal (NOT the right-hand rule "
            "around the revolve axis): 'positive' sweeps toward +normal, 'negative' toward "
            "-normal, 'symmetric' sweeps angle/2 on both sides."
        ),
    )
    axis: RevolveAxis | None = Field(
        default=None,
        description=(
            "Omit for sketch centerline; or {'kind':'datum_axis_feature','label':'a'} / "
            "{'kind':'sketch_points','start_mm':[u,v],'end_mm':[u,v]}."
        ),
    )
    new_body: bool = False
    thin: float | None = Field(default=None, gt=0)
    thin_side: Literal["both", "side_one", "side_two"] = Field(
        default="both",
        description=(
            "FEAT-144: thin-wall offset side when thin is set, matching creo_extrude: "
            "'both' (symmetric +-t/2, default), 'side_one' (PRO_REV_MATERIAL_SIDE_ONE), "
            "or 'side_two' (PRO_REV_MATERIAL_SIDE_TWO)."
        ),
    )
    as_quilt: Label | None = None

    @model_validator(mode="after")
    def _validate_thin_side(self):
        if self.thin_side != "both" and self.thin is None:
            raise ValueError("thin_side requires thin thickness to be set")
        if self.as_quilt is not None and self.mode != "surface":
            raise ValueError("QUILT_ALIAS_UNSUPPORTED_OP: revolve as_quilt requires mode='surface'")
        return self

    @field_validator("angle", "angle_rad", "angle_clamped_from_deg", mode="before")
    @classmethod
    def _reject_bool_angle(cls, value: Any) -> Any:
        if value is None:
            return None
        if isinstance(value, bool):
            raise ValueError("Revolve angle must be a finite positive number, not a boolean")
        return value

    @model_validator(mode="after")
    def _normalize_angle(self):
        if self.angle is not None and self.angle_rad is not None:
            raise ValueError(
                "Provide either angle (degrees) or angle_rad (radians) for revolve, not both"
            )
        if self.angle_rad is not None:
            if not math.isfinite(self.angle_rad) or self.angle_rad <= 0:
                raise ValueError("Revolve angle_rad must be a finite positive number of radians")
            deg = math.degrees(self.angle_rad)
        elif self.angle is not None:
            if not math.isfinite(self.angle) or self.angle <= 0:
                raise ValueError("Revolve angle must be a finite positive number of degrees")
            deg = float(self.angle)
        else:
            deg = 360.0
        if deg > 360.0:
            if deg <= 360.0 + REVOLVE_FULL_CIRCLE_CLAMP_DEG:
                self.angle_clamped_from_deg = deg
                deg = 360.0
            else:
                raise ValueError(
                    f"Revolve angle {deg:.6g} deg exceeds 360 deg "
                    f"(full-circle clamp tolerance is {REVOLVE_FULL_CIRCLE_CLAMP_DEG:g} deg)"
                )
        self.angle = deg
        return self


class Counterbore(StrictModel):
    diameter: Positive
    depth: Positive


class Countersink(StrictModel):
    diameter: Positive
    angle: Annotated[float, Field(gt=0, lt=180)]


class StandardHoleSpec(StrictModel):
    """FEAT-035 frozen shape: a table row plus a usable thread depth.

    ``fastener_id`` is the installed hole chart's own name for the row
    ("M6x1"). It is optional here because the resolver supplies it; a caller
    value is only accepted when it matches the frozen table row.
    """

    series: str
    size: str
    thread_depth: Annotated[float, Field(gt=0)] | None = None
    through_thread: bool = False
    fastener_id: str | None = None
    nominal_diameter_mm: float | None = None
    tap_drill_mm: float | None = None
    thread_depth_limit_mm: float | None = None

    @field_validator("series", "size", "fastener_id", mode="before")
    @classmethod
    def table_name(cls, value: Any) -> Any:
        if value is None:
            return None
        if isinstance(value, bool):
            raise ValueError("standard hole series and size are table names, not booleans")
        if not isinstance(value, str) or not value.strip():
            raise ValueError("standard hole series and size must not be empty")
        text = value.strip()
        if text in {".", ".."} or "/" in text or "\\" in text or ":" in text:
            raise ValueError("standard hole series and size must be table names, not paths")
        return text

    @field_validator("thread_depth", mode="before")
    @classmethod
    def thread_depth_is_finite(cls, value: Any) -> Any:
        # A bool is an int in Python and Inf passes a plain gt=0 bound; both
        # would otherwise become a hole depth instead of a refused request.
        if isinstance(value, bool):
            raise ValueError("standard hole thread depth must be a number, not a boolean")
        if isinstance(value, float) and not math.isfinite(value):
            raise ValueError("standard hole thread depth must be finite")
        return value


class HoleOp(StrictModel):
    op: Literal["hole"]
    label: Label
    placement: dict[str, Any]
    reference1: dict[str, Any] | None = None
    reference2: dict[str, Any] | None = None
    offset1: float = 0
    offset2: float = 0
    diameter: Positive | None = None
    depth: Positive | None = None
    flip: bool = False
    counterbore: Counterbore | None = None
    countersink: Countersink | None = None
    standard: StandardHoleSpec | None = None

    @model_validator(mode="after")
    def hole_options_valid(self):
        if self.counterbore is not None and self.countersink is not None:
            raise ValueError("counterbore and countersink are mutually exclusive")
        if self.standard is not None:
            if self.counterbore is not None or self.countersink is not None:
                raise ValueError(
                    "standard threaded holes cannot be combined with counterbore or countersink"
                )
            self._check_standard_hole()
            return self
        if self.diameter is None:
            raise ValueError("a hole without standard requires diameter")
        self._check_plain_hole(self.diameter)
        return self

    def _check_plain_hole(self, diameter: float) -> None:
        if self.counterbore is not None:
            if self.counterbore.diameter <= diameter:
                raise ValueError("counterbore diameter must exceed hole diameter")
            if self.depth is not None and self.counterbore.depth >= self.depth:
                raise ValueError("counterbore depth must be less than blind hole depth")
        if self.countersink is not None:
            if self.countersink.diameter <= diameter:
                raise ValueError("countersink diameter must exceed hole diameter")
            sink_depth = (self.countersink.diameter - diameter) / (
                2 * math.tan(math.radians(self.countersink.angle / 2))
            )
            if self.depth is not None and sink_depth >= self.depth:
                raise ValueError("countersink cone must be shallower than blind hole depth")

    def _check_standard_hole(self) -> None:
        assert self.standard is not None
        row = resolve_standard_hole(self.standard.series, self.standard.size)
        if "fastener_id" not in row:
            raise ValueError(
                f"standard hole {row['series']} {row['size']} has no hole-chart fastener id"
            )
        if self.standard.fastener_id not in (None, row["fastener_id"]):
            raise ValueError(
                f"standard hole {row['series']} {row['size']} fastener id is "
                f"{row['fastener_id']!r}, not {self.standard.fastener_id!r}"
            )
        if self.standard.tap_drill_mm is not None and (
            abs(self.standard.tap_drill_mm - row["tap_drill_diameter_mm"]) > 1e-9
        ):
            raise ValueError(
                f"standard hole {row['series']} {row['size']} tap drill is "
                f"{row['tap_drill_diameter_mm']} mm, not {self.standard.tap_drill_mm} mm"
            )
        if self.standard.nominal_diameter_mm is not None and (
            abs(self.standard.nominal_diameter_mm - row["nominal_diameter_mm"]) > 1e-9
        ):
            raise ValueError(
                f"standard hole {row['series']} {row['size']} nominal diameter is "
                f"{row['nominal_diameter_mm']} mm, not {self.standard.nominal_diameter_mm} mm"
            )
        if self.standard.thread_depth_limit_mm is not None and (
            abs(self.standard.thread_depth_limit_mm - row["thread_depth_limit_mm"]) > 1e-9
        ):
            raise ValueError(
                f"standard hole {row['series']} {row['size']} thread depth limit is "
                f"{row['thread_depth_limit_mm']} mm, not "
                f"{self.standard.thread_depth_limit_mm} mm"
            )
        if self.diameter is not None and (abs(self.diameter - row["nominal_diameter_mm"]) > 1e-9):
            raise ValueError(
                f"standard hole {row['series']} {row['size']} has a nominal diameter of "
                f"{row['nominal_diameter_mm']} mm, but diameter is {self.diameter} mm"
            )
        if self.standard.through_thread:
            if self.standard.thread_depth is not None:
                raise ValueError(
                    "standard hole cannot set both through_thread=true and thread_depth"
                )
            return
        if self.standard.thread_depth is None:
            raise ValueError("standard hole requires thread_depth when through_thread is false")
        if self.standard.thread_depth > row["thread_depth_limit_mm"]:
            raise ValueError(
                f"thread depth {self.standard.thread_depth} mm exceeds the "
                f"{row['series']} {row['size']} table limit of "
                f"{row['thread_depth_limit_mm']} mm"
            )
        if self.depth is None:
            raise ValueError(
                "a standard threaded hole requires an explicit depth: the usable thread must "
                "stay strictly inside the drilled tip depth"
            )
        tip_depth = self.depth + tip_cone_height_mm(row["tap_drill_diameter_mm"])
        if self.standard.thread_depth >= tip_depth:
            raise ValueError(
                f"thread depth {self.standard.thread_depth} mm must be strictly inside the "
                f"{row['series']} {row['size']} tip depth {tip_depth:.4f} mm"
            )


class RoundOp(StrictModel):
    op: Literal["round"]
    label: Label
    size: Annotated[
        Positive | None,
        Field(
            default=None,
            description="Constant fillet radius or chamfer leg distance in mm; "
            "round also accepts the radius alias and chamfer the distance alias",
        ),
    ]
    radius: Annotated[
        Positive | None,
        Field(
            default=None,
            exclude=True,
            description="Alias for size when op=round (mm); rejected when size is also given",
        ),
    ]
    distance: Annotated[
        Positive | None,
        Field(
            default=None,
            exclude=True,
            description="Alias for size when op=chamfer (mm); rejected when size is also given",
        ),
    ]
    references: Annotated[list[dict[str, Any]], Field(min_length=1, max_length=100)]
    surface_type: Annotated[
        Literal["circular", "full_round"] | None,
        Field(
            default=None,
            description=(
                "BUG-267: omitted (or 'circular') keeps the constant-radius round tree. "
                "'full_round' writes PRO_ROUND_TYPE_FULL (radius implicit): references must be "
                "exactly one set, either {'edges': [edge_ref, edge_ref]} (edge-pair full round, "
                "PRO_ROUND_REF_EDGE_EDGE) or "
                "{'surfaces': [surface1, surface2, replace_surface]} (surface-surface-surface "
                "full round, PRO_ROUND_REF_SURF_SURF + REPLACE_SURFACE). size/radius is optional "
                "and echoed only; curvature_continuous, reference_mode and on_reference_failure "
                "are not applicable."
            ),
        ),
    ] = None
    curvature_continuous: Annotated[
        bool | None,
        Field(
            default=None,
            description="G2 probe (DEV-090): write PRO_ROUND_CURV_CONTINUOUS instead of "
            "PRO_ROUND_CONIC_DISABLE. The 2026-11-16 SDK help documents the value as "
            "'curvature continuous rounds' and does not require CONIC_VALUE/CONIC_DEP_OPT "
            "for it; it stays opt-in until the live probe records acceptance and geometry",
        ),
    ] = None
    conic_rho: Annotated[
        float | None,
        Field(
            default=None,
            ge=0.05,
            le=0.95,
            description=(
                "FEAT-244: ProRound.h PRO_E_RNDCH_CONIC_VALUE (range 0.05..0.95). Enables conic "
                "cross-section round (PRO_ROUND_CONIC_ENABLE + PRO_ROUND_CONIC_INDEPENDENT). "
                "Mutually exclusive with surface_type='full_round' and curvature_continuous=True."
            ),
        ),
    ] = None
    propagate: Literal["single", "chain"] | None = Field(
        default=None,
        description=(
            "BUG-332: omitted/'single' (default) rounds only the explicitly listed edges; 'chain' "
            "enables Creo's native G1 tangent-chain propagation (PRO_CURVCOLL_TAN_CRV) so "
            "split cylinder-cylinder intersection curves flow smoothly across seam vertices."
        ),
    )
    expected_round_kind: Annotated[
        Literal["convex", "concave"] | None,
        Field(
            default=None,
            description="Optional assertion (FEAT-091): reject and roll back if measured "
            "round_kind differs",
        ),
    ] = None
    expected_material_delta_sign: Annotated[
        Literal["negative", "positive"] | None,
        Field(
            default=None,
            description="Optional assertion (FEAT-091): reject and roll back if measured "
            "material_delta_mm3 sign differs",
        ),
    ] = None
    expected_material_delta_mm3: Annotated[
        dict[str, float] | None,
        Field(
            default=None,
            description="Optional magnitude assertion (FEAT-153): {'min': float, 'max': float}; "
            "reject and roll back if measured material_delta_mm3 falls outside [min, max]",
        ),
    ] = None
    reference_mode: Annotated[
        Literal["single_feature", "sequential"] | None,
        Field(
            default=None,
            description=(
                "Multi-reference execution mode (BUG-231): 'single_feature' (default) creates "
                "one round feature with all sets; 'sequential' creates one round feature per "
                "reference in order, avoiding cross-set interaction conflicts while keeping "
                "atomic rollback if any reference fails. BUG-265: 'batch' is accepted as an "
                "alias of 'single_feature'."
            ),
        ),
    ] = None
    on_reference_failure: Annotated[
        Literal["fail_all", "skip_failed"] | None,
        Field(
            default=None,
            description=(
                "FEAT-130: 'fail_all' (default) rolls the whole op back when any reference "
                "fails. 'skip_failed' keeps every reference that regenerates on its own and "
                "reports the failures: the op result carries degraded=true, "
                "skipped_reference_count and failed_references (single_feature falls back to "
                "per-edge features, sequential skips only the failing ones)."
            ),
        ),
    ] = None
    prefilter_g1: bool | None = None
    deduplicate_same_circle: Annotated[
        StrictBool | None,
        Field(
            default=None,
            description=(
                "FEAT-164 / BUG-357: when omitted or true (default), multiple edge references "
                "lying on the same continuous/seam-split circle are automatically deduplicated to "
                "the smallest edge id and reported in deduplicated_same_circle_refs; disconnected "
                "arcs on an interrupted/trimmed circle are preserved. Set false to disable "
                "deduplication and pass all explicit arc references through to Creo as-is."
            ),
        ),
    ] = None
    dry_run: StrictBool | None = Field(
        default=None,
        description=(
            "FEAT-142: read-only preview mode. Resolves all edge_filter / geometry_selector / "
            "semantic_ref / explicit references and returns resolved_references, edge_diagnostics, "
            "duplicate_circle_pairs, degenerate_full_round and radius_feasibility_warnings without "
            "creating any feature, mutating geometry, bumping revision, or invalidating edge IDs."
        ),
    )
    variable_radii: Annotated[
        list[dict[str, Any]] | None,
        Field(
            default=None,
            min_length=2,
            max_length=32,
            description=(
                "FEAT-040: variable-radius round control points (PRO_ROUND_TYPE_VARIABLE). "
                "Each entry specifies {'radius': float>0} plus either {'ratio': float in [0, 1]} "
                "along the set edge or {'point': {kind:'point', id:N} | {kind:'datum_point_feature', label:...}}. "
                "Mutually exclusive with surface_type='full_round'."
            ),
        ),
    ] = None
    transitions: Annotated[
        list[dict[str, Any]] | None,
        Field(
            default=None,
            max_length=16,
            description=(
                "FEAT-040: optional round transition overrides (PRO_E_RNDCH_TRANSITIONS). "
                "Each entry: {'type': 'intersect'|'blend'|'stop'|'continue'|'sphere_corner'|'patch'|'rball', "
                "'cap': bool (default false)}."
            ),
        ),
    ] = None

    @field_validator("reference_mode", mode="before")
    @classmethod
    def normalize_reference_mode(cls, value: Any) -> Any:
        # BUG-265: 'batch' is an alias of 'single_feature' (all references solved
        # together as one feature set).
        if value == "batch":
            return "single_feature"
        return value

    @field_validator("curvature_continuous", mode="before")
    @classmethod
    def real_flag(cls, value: Any) -> Any:
        if value is not None and type(value) is not bool:
            raise ValueError("curvature_continuous must be true or false")
        return value

    @field_validator("conic_rho", mode="before")
    @classmethod
    def reject_bool_conic_rho(cls, value: Any) -> Any:
        if isinstance(value, bool):
            raise ValueError("conic_rho must be a finite float in [0.05, 0.95], not bool")
        return value

    @model_validator(mode="after")
    def resolve_size(self):
        # Standalone-tool compatibility: round accepts radius and chamfer accepts
        # distance as an alias for size. Aliases are excluded from serialization,
        # so the native request always carries a single size field.
        alias, other = "radius", "distance"
        if getattr(self, other) is not None:
            raise ValueError(f"op '{self.op}' does not accept '{other}'; use '{alias}' or 'size'")
        if self.size is not None and getattr(self, alias) is not None:
            raise ValueError(f"Provide either '{alias}' or 'size' for op '{self.op}', not both")
        if self.variable_radii is not None:
            if self.surface_type == "full_round":
                raise ValueError("variable_radii cannot be combined with surface_type='full_round'")
            max_r = 0.0
            for idx, item in enumerate(self.variable_radii):
                if not isinstance(item, dict):
                    raise ValueError(f"variable_radii[{idx}] must be an object")
                rad = item.get("radius")
                if isinstance(rad, bool) or not isinstance(rad, (int, float)) or float(rad) <= 0.0:
                    raise ValueError(f"variable_radii[{idx}].radius must be > 0")
                has_ratio = "ratio" in item and item["ratio"] is not None
                has_point = "point" in item and item["point"] is not None
                if has_ratio == has_point:
                    raise ValueError(
                        f"variable_radii[{idx}] must specify exactly one of 'ratio' or 'point'"
                    )
                if has_ratio:
                    rat = item["ratio"]
                    if (
                        isinstance(rat, bool)
                        or not isinstance(rat, (int, float))
                        or not (0.0 <= float(rat) <= 1.0)
                    ):
                        raise ValueError(f"variable_radii[{idx}].ratio must be in [0.0, 1.0]")
                max_r = max(max_r, float(rad))
            if self.size is None:
                self.size = max_r
        if self.transitions is not None:
            valid_trans = {
                "intersect",
                "blend",
                "stop",
                "continue",
                "sphere_corner",
                "patch",
                "rball",
            }
            for idx, tr in enumerate(self.transitions):
                if not isinstance(tr, dict) or tr.get("type") not in valid_trans:
                    raise ValueError(
                        f"transitions[{idx}].type must be one of {sorted(valid_trans)}"
                    )
        if self.size is None:
            if getattr(self, alias) is not None:
                self.size = getattr(self, alias)
            elif self.surface_type != "full_round":
                raise ValueError(f"Provide 'size' or '{alias}' for op '{self.op}'")
        if self.surface_type == "full_round":
            if self.curvature_continuous is not None:
                raise ValueError("surface_type='full_round' does not accept curvature_continuous")
            if self.conic_rho is not None:
                raise ValueError("surface_type='full_round' does not accept conic_rho")
            if self.expected_round_kind is not None:
                raise ValueError(
                    "surface_type='full_round' always produces round_kind='full'; "
                    "expected_round_kind ('convex'/'concave') does not apply"
                )
        if self.conic_rho is not None and self.curvature_continuous is True:
            raise ValueError("conic_rho cannot be combined with curvature_continuous=True")
        if self.expected_round_kind is not None and self.expected_material_delta_sign is not None:
            want_sign = "negative" if self.expected_round_kind == "convex" else "positive"
            if self.expected_material_delta_sign != want_sign:
                raise ValueError(
                    f"expected_round_kind={self.expected_round_kind!r} conflicts with "
                    f"expected_material_delta_sign={self.expected_material_delta_sign!r}"
                )
        if self.expected_material_delta_mm3 is not None:
            allowed_keys = {"min", "max"}
            bad_keys = set(self.expected_material_delta_mm3.keys()) - allowed_keys
            if bad_keys or not self.expected_material_delta_mm3:
                raise ValueError(
                    "expected_material_delta_mm3 must be a non-empty object with 'min' and/or 'max'"
                )
            lo = self.expected_material_delta_mm3.get("min")
            hi = self.expected_material_delta_mm3.get("max")
            if lo is not None and hi is not None and lo > hi:
                raise ValueError(f"expected_material_delta_mm3 min ({lo}) must be <= max ({hi})")
        # DEV-089 T1: a reference may be a geometric anchor selector instead of
        # a rebuild-unstable id. Validate the frozen selector shape here so the
        # executor never receives a malformed filter.
        geometry_selectors.validate_reference_list(
            self.references,
            f"{self.op}.references",
            full_round=self.surface_type == "full_round",
        )
        return self


def _normalize_chamfer_reference_surface(value: Any, where: str, selector_path: str) -> Any:
    """Normalize one chamfer surface reference (operation level or per set).

    A geometry_selector must name exactly one surface (no ``coaxial='any'``);
    explicit face references pass through untouched, mirroring the historical
    operation-level contract.
    """
    if isinstance(value, dict) and value.get("kind") == geometry_selectors.GEOMETRY_SELECTOR_KIND:
        normalized = geometry_selectors.validate_geometry_selector(value, selector_path)
        if normalized["target"] != "surface":
            raise ValueError(f"{where} geometry_selector must target a surface")
        if "coaxial" in normalized:
            raise ValueError(f"{where} cannot use coaxial='any'; it must name one face")
        return normalized
    return value


def _normalize_chamfer_angle_reference(value: Any, where: str, selector_path: str) -> Any:
    """Normalize one distance_angle chamfer reference (operation level or per set).

    Accepts ``'auto_planar_neighbor'`` (shorthand or dict with optional ``prefer`` /
    ``prefer_normal``) so multi-face angle chamfers can resolve each edge's own planar
    neighbor without hard-coding face IDs.
    """
    if isinstance(value, str):
        if value.strip() == "auto_planar_neighbor":
            return {"kind": "auto_planar_neighbor"}
        raise ValueError(f"{where} string shorthand must be 'auto_planar_neighbor' (got {value!r})")
    if isinstance(value, dict) and value.get("kind") == "auto_planar_neighbor":
        allowed = {"kind", "prefer", "prefer_normal"}
        extra = set(value) - allowed
        if extra:
            raise ValueError(f"{where} auto_planar_neighbor got unknown key(s): {sorted(extra)}")
        normalized: dict[str, Any] = {"kind": "auto_planar_neighbor"}
        prefer = value.get("prefer")
        if prefer is not None:
            if prefer not in ("planar", "largest_area", "smallest_area"):
                raise ValueError(
                    f"{where} auto_planar_neighbor prefer must be 'planar', 'largest_area', or "
                    f"'smallest_area' (got {prefer!r})"
                )
            normalized["prefer"] = prefer
        prefer_normal = value.get("prefer_normal")
        if prefer_normal is not None:
            if (
                not isinstance(prefer_normal, (list, tuple))
                or len(prefer_normal) != 3
                or any(
                    isinstance(c, bool) or not isinstance(c, (int, float)) or not math.isfinite(c)
                    for c in prefer_normal
                )
            ):
                raise ValueError(
                    f"{where} auto_planar_neighbor prefer_normal must be 3 finite numbers [nx,ny,nz]"
                )
            nx, ny, nz = (float(c) for c in prefer_normal)
            norm = math.sqrt(nx * nx + ny * ny + nz * nz)
            if norm <= 1e-12:
                raise ValueError(f"{where} auto_planar_neighbor prefer_normal cannot be zero")
            normalized["prefer_normal"] = [nx / norm, ny / norm, nz / norm]
        return normalized
    return _normalize_chamfer_reference_surface(value, where, selector_path)


class ChamferOp(StrictModel):
    """Equal-distance, distance-angle and explicitly referenced two-distance chamfers.

    ``equal_distance`` keeps the historical ``size``/``distance`` payload. In
    ``distance_angle`` the leg distance is measured on ``angle_reference`` (the
    face the angle is taken from) and ``angle_deg`` is the angle between the
    chamfer face and that reference face; the probe that fixes this reading is
    recorded in docs/work-items/DEV-089.md. ``d1_d2`` writes the two explicit
    Creo legs and the SDK-required ``reference_surface`` without inferring a
    face direction from edge or face-pair ordering. FEAT-177: with
    ``reference_mode='sequential'`` every reference set may carry its own
    ``reference_surface`` so one op can chamfer edges on different faces (each
    expanded feature writes its own ``PRO_E_RNDCH_REFERENCE_SURFACE``); the
    operation-level field stays the per-set fallback.
    """

    op: Literal["chamfer"]
    label: Label
    size: Annotated[
        Positive | None,
        Field(
            default=None,
            description="Chamfer leg distance in mm; the distance alias is accepted too",
        ),
    ]
    distance: Annotated[
        Positive | None,
        Field(
            default=None,
            exclude=True,
            description="Alias for size when op=chamfer (mm); rejected when size is also given",
        ),
    ]
    radius: Annotated[
        Positive | None,
        Field(
            default=None,
            exclude=True,
            description="Rejected: a chamfer has no radius; use size or distance",
        ),
    ]
    references: Annotated[list[dict[str, Any]], Field(min_length=1, max_length=100)]
    chamfer_type: Annotated[
        Literal["equal_distance", "distance_angle", "d1_d2"],
        Field(
            default="equal_distance",
            exclude=True,
            description="equal_distance keeps the historical size-only tree; "
            "distance_angle requires angle_deg and angle_reference; d1_d2 requires "
            "distance_1, distance_2 and reference_surface. "
            "Note: excluded from the final native payload (exclude=True) for backward "
            "compatibility; use dump_plan_operations() when round-tripping through "
            "validate_operations() so chamfer_type is preserved.",
        ),
    ]
    angle_deg: Annotated[
        float | None,
        Field(
            default=None,
            description="Angle between the chamfer face and angle_reference in degrees "
            "(distance_angle only)",
        ),
    ]
    angle_reference: Annotated[
        dict[str, Any] | str | None,
        Field(
            default=None,
            description="Surface the angle is measured from and the leg distance is taken on "
            "(distance_angle only); a face reference such as {kind:'surface',id:N}, a "
            "geometry_selector targeting a surface, or 'auto_planar_neighbor' "
            "({kind:'auto_planar_neighbor', prefer?:'largest_area'|'smallest_area'|'planar', "
            "prefer_normal?:[nx,ny,nz]}). FEAT-189: with reference_mode='sequential' each "
            "reference set may carry its own 'angle_reference' key (this field is the fallback).",
        ),
    ]
    distance_1: Annotated[
        Positive | None,
        Field(
            default=None,
            description="First explicit Creo D1/LEG1 distance in mm (d1_d2 only)",
        ),
    ]
    distance_2: Annotated[
        Positive | None,
        Field(
            default=None,
            description="Second explicit Creo D2/LEG2 distance in mm (d1_d2 only)",
        ),
    ]
    reference_surface: Annotated[
        dict[str, Any] | None,
        Field(
            default=None,
            description="Explicit PRO_E_RNDCH_REFERENCE_SURFACE required by the SDK for d1_d2. "
            "It is never inferred from edge or face-pair order. The installed SDK does not "
            "establish which adjacent face receives D1; swapping distance_1/distance_2 swaps "
            "the two Creo leg values, while the per-face direction remains to be verified on "
            "the target Creo. FEAT-177: with reference_mode='sequential' each reference set "
            "may instead carry its own 'reference_surface' key; this operation-level value is "
            "then the fallback for sets without one",
        ),
    ]
    propagate: Annotated[
        Literal["single", "chain"] | None,
        Field(
            default=None,
            description="Edge collection propagation mode: 'single' (default, PRO_CURVCOLL_ADD_ONE_INSTR) "
            "selects only the listed edge(s), though Creo's default open-end chamfer transition can "
            "still extend the chamfer plane into a tangent/oblique neighbor face; 'chain' adds "
            "PRO_CURVCOLL_ADD_TANGENT_INSTR to follow the full tangent chain.",
        ),
    ]
    reference_mode: Annotated[
        Literal["single_feature", "sequential"] | None,
        Field(
            default=None,
            description=(
                "FEAT-164: multi-reference execution mode aligned with round: 'single_feature' "
                "(default) creates one chamfer feature with all sets; 'sequential' creates one "
                "chamfer feature per reference in order, avoiding cross-set interaction conflicts "
                "while keeping atomic rollback if any reference fails. 'batch' is accepted as an "
                "alias of 'single_feature'. FEAT-177 / FEAT-189: per-set reference_surface "
                "(d1_d2) and per-set angle_reference (distance_angle) keys are applied with "
                "'sequential' only (one chamfer feature per reference, each writing its own "
                "PRO_E_RNDCH_REFERENCE_SURFACE); outside 'sequential' they are refused and the "
                "operation-level field is shared by all sets."
            ),
        ),
    ] = None
    on_reference_failure: Annotated[
        Literal["fail_all", "skip_failed"] | None,
        Field(
            default=None,
            description=(
                "FEAT-130 / BUG-315: 'fail_all' (default) rolls the whole op back when any "
                "reference fails. 'skip_failed' skips zero-match edge_filter entries cleanly, "
                "keeps every reference that regenerates on its own, and reports degraded=true, "
                "skipped_reference_count and failed_references."
            ),
        ),
    ] = None
    deduplicate_same_circle: Annotated[
        StrictBool | None,
        Field(
            default=None,
            description=(
                "FEAT-164 / BUG-357: when omitted or true (default), multiple edge references "
                "lying on the same continuous/seam-split circle are automatically deduplicated to "
                "the smallest edge id and reported in deduplicated_same_circle_refs; disconnected "
                "arcs on an interrupted/trimmed circle are preserved. Set false to disable "
                "deduplication and pass all explicit arc references through to Creo as-is."
            ),
        ),
    ] = None
    dry_run: StrictBool | None = Field(
        default=None,
        description=(
            "FEAT-142: read-only preview mode. Resolves all edge_filter / geometry_selector / "
            "semantic_ref / explicit references and returns resolved_references, edge_diagnostics, "
            "duplicate_circle_pairs and radius_feasibility_warnings without creating any feature, "
            "mutating geometry, bumping revision, or invalidating edge IDs."
        ),
    )

    @field_validator("reference_mode", mode="before")
    @classmethod
    def normalize_reference_mode(cls, value: Any) -> Any:
        if value == "batch":
            return "single_feature"
        return value

    @field_validator("angle_deg", mode="before")
    @classmethod
    def real_angle(cls, value: Any) -> Any:
        if value is not None and (
            isinstance(value, bool) or type(value) not in (int, float) or not math.isfinite(value)
        ):
            raise ValueError("angle_deg must be a finite number of degrees")
        return value

    @model_validator(mode="after")
    def resolve_mode(self):
        if self.radius is not None:
            raise ValueError("op 'chamfer' does not accept 'radius'; use 'distance' or 'size'")
        if self.size is not None and self.distance is not None:
            raise ValueError("Provide either 'distance' or 'size' for op 'chamfer', not both")
        has_two_distance_fields = any(
            value is not None
            for value in (self.distance_1, self.distance_2, self.reference_surface)
        )
        if self.chamfer_type != "d1_d2":
            if has_two_distance_fields:
                raise ValueError(
                    "distance_1/distance_2/reference_surface require chamfer_type='d1_d2'"
                )
            if self.size is None:
                if self.distance is None:
                    raise ValueError("Provide 'size' or 'distance' for op 'chamfer'")
                self.size = self.distance
            geometry_selectors.validate_reference_list(self.references, f"{self.op}.references")
            if self.chamfer_type == "equal_distance":
                if self.angle_deg is not None or self.angle_reference is not None:
                    raise ValueError(
                        "angle_deg/angle_reference require chamfer_type='distance_angle'; an "
                        "equal-distance chamfer is defined by size alone"
                    )
            else:
                if self.angle_deg is None:
                    raise ValueError("chamfer_type='distance_angle' requires angle_deg")
                if not 0 < self.angle_deg < 180:
                    raise ValueError("angle_deg must be between 0 and 180 degrees")
                # FEAT-189: mirror FEAT-177 per-set surface support for distance_angle.
                per_set_angle = [
                    (index, reference)
                    for index, reference in enumerate(self.references)
                    if isinstance(reference, dict) and reference.get("angle_reference") is not None
                ]
                if per_set_angle and self.reference_mode != "sequential":
                    raise ValueError(
                        "chamfer per-set angle_reference is applied with "
                        "reference_mode='sequential' only (one chamfer feature per reference, "
                        "each writing its own PRO_E_RNDCH_REFERENCE_SURFACE); set "
                        "reference_mode='sequential', or move angle_reference to the operation "
                        "level so a single_feature chamfer shares it"
                    )
                for index, reference in per_set_angle:
                    self.references[index] = {
                        **reference,
                        "angle_reference": _normalize_chamfer_angle_reference(
                            reference["angle_reference"],
                            f"{self.op}.references[{index}].angle_reference",
                            f"{self.op}.references[{index}].angle_reference",
                        ),
                    }
                if self.angle_reference is not None:
                    self.angle_reference = _normalize_chamfer_angle_reference(
                        self.angle_reference,
                        "chamfer angle_reference",
                        "surface",
                    )
                else:
                    missing = [
                        index
                        for index, reference in enumerate(self.references)
                        if not isinstance(reference, dict)
                        or reference.get("angle_reference") is None
                    ]
                    if not per_set_angle:
                        raise ValueError(
                            "chamfer_type='distance_angle' requires angle_reference: the face the "
                            "angle is measured from and the leg distance is taken on (or "
                            "'auto_planar_neighbor' / per-set angle_reference in sequential mode)"
                        )
                    if missing:
                        raise ValueError(
                            "chamfer_type='distance_angle' has no operation-level angle_reference "
                            f"and reference set(s) {missing} omit angle_reference; supply "
                            "angle_reference on every set or add an operation-level fallback"
                        )
            return self
        if self.size is not None or self.distance is not None:
            raise ValueError("chamfer_type='d1_d2' uses distance_1/distance_2, not size/distance")
        if self.angle_deg is not None or self.angle_reference is not None:
            raise ValueError("angle_deg/angle_reference require chamfer_type='distance_angle'")
        geometry_selectors.validate_reference_list(self.references, f"{self.op}.references")
        if self.distance_1 is None or self.distance_2 is None:
            raise ValueError("chamfer_type='d1_d2' requires distance_1 and distance_2")
        # FEAT-177: a reference set may carry its own reference_surface so one op
        # can chamfer edges on different faces. Per set the resolution order is
        # set value > operation-level value > refusal.
        per_set_surfaces = [
            (index, reference)
            for index, reference in enumerate(self.references)
            if isinstance(reference, dict) and reference.get("reference_surface") is not None
        ]
        if per_set_surfaces and self.reference_mode != "sequential":
            raise ValueError(
                "chamfer per-set reference_surface is applied with reference_mode='sequential' "
                "only (one chamfer feature per reference, each writing its own "
                "PRO_E_RNDCH_REFERENCE_SURFACE); set reference_mode='sequential', or move "
                "reference_surface to the operation level so a single_feature chamfer shares it"
            )
        for index, reference in per_set_surfaces:
            self.references[index] = {
                **reference,
                "reference_surface": _normalize_chamfer_reference_surface(
                    reference["reference_surface"],
                    f"{self.op}.references[{index}].reference_surface",
                    f"{self.op}.references[{index}].reference_surface",
                ),
            }
        if self.reference_surface is not None:
            self.reference_surface = _normalize_chamfer_reference_surface(
                self.reference_surface, "chamfer reference_surface", "surface"
            )
        elif any(
            not (isinstance(reference, dict) and reference.get("reference_surface") is not None)
            for reference in self.references
        ):
            raise ValueError(
                "chamfer_type='d1_d2' requires reference_surface: the SDK-required "
                "PRO_E_RNDCH_REFERENCE_SURFACE; it is not inferred from reference order"
            )
        return self


class SweepOp(StrictModel):
    """Constant-section sweep along a trajectory sketch/curve.

    Frame modes:
    - Default (no ``pivot_direction``): Creo ``PRO_FRAME_NORM_ORIGIN`` + ``PRO_FRAME_MIN``
      + ``PRO_FRAME_DEFAULT_START_X``. Note that Creo's default start X does **not**
      guarantee ``+X`` projection (it may flip to ``-X``), and ``PRO_FRAME_MIN``
      accumulates geometric torsion along 3D non-planar trajectories (e.g. helices).
      Always inspect ``sweep_geometry.section_frame`` in the receipt.
    - With ``pivot_direction`` (e.g. ``{"kind": "datum_plane", "axis": "z"}`` or a
      ``datum_feature``/``datum_axis`` reference): uses Creo ``PRO_FRAME_PIVOT_DIR`` +
      ``PRO_FRAME_CONSTANT`` so the section plane stays parallel to the pivot direction
      with zero cumulative twist along 3D trajectories.
    - With ``constant_normal_direction`` (FEAT-190, e.g. ``{"kind": "datum_plane",
      "axis": "z"}`` or a planar/axis reference): uses Creo ``PRO_FRAME_CONST_Z_DIR`` +
      ``PRO_FRAME_MIN`` so the section plane **normal** stays constant along that
      direction (e.g. section stays parallel to the XY/FRONT plane along a 3D helix).
      Mutually exclusive with ``pivot_direction``.
    - Optional ``profile_frame`` (``{"u_axis": [x,y,z], "v_axis": [x,y,z]}``): aligns
      the 2D profile coordinates deterministically to the requested world axes inside
      Creo's runtime section plane (reported in ``sweep_geometry.profile_frame_alignment``).
    The exact runtime frame and vertex deviation check are returned in
    ``sweep_geometry``.
    """

    op: Literal["sweep"]
    label: Label
    trajectory: str | int | list[dict[str, Any]]
    profile: Annotated[list[Entity], Field(min_length=1, max_length=500)]
    dimensions: list[SketchDimension] = []
    constraints: list[SketchConstraint] = []
    mode: Literal["add", "cut", "surface"] = "add"
    new_body: bool = False
    thin: float | None = Field(default=None, gt=0)
    capped: bool = False
    pivot_direction: dict[str, Any] | None = None
    constant_normal_direction: dict[str, Any] | None = None
    profile_frame: dict[str, Any] | None = Field(
        default=None,
        description=(
            "Optional {'u_axis':[dx,dy,dz],'v_axis':[dx,dy,dz]} orthogonal vectors in the "
            "section plane to deterministically align the 2D profile axes."
        ),
    )
    trajectory_start: Literal["start", "end"] | None = Field(
        default=None,
        description=(
            "FEAT-242: request sweep start at the trajectory chain logical start "
            "('start' = trajectory_start_point_mm) or end ('end' = trajectory_end_point_mm). "
            "Native orders curve refs toward that end and measures actual section_frame. "
            "Creo kernel fixes chain start for some sketch trajectories: if Creo cannot "
            "start at the requested end, job fails fast with SWEEP_TRAJECTORY_START_NOT_ACHIEVED "
            "and returns the measured section_frame (origin/normal) instead of silently "
            "sweeping from the wrong end. Check trajectory_start_verified in receipts."
        ),
    )
    flip_trajectory: bool = Field(
        default=False,
        description=(
            "FEAT-242: shorthand for trajectory_start='end' (logical chain end) when "
            "trajectory_start is omitted. Same verified-or-fail-fast contract."
        ),
    )
    helical_sweep: dict[str, Any] | None = None
    as_quilt: Label | None = None

    @model_validator(mode="after")
    def profile_valid(self):
        if self.as_quilt is not None and self.mode != "surface":
            raise ValueError("QUILT_ALIAS_UNSUPPORTED_OP: sweep as_quilt requires mode='surface'")
        if self.pivot_direction is not None and self.constant_normal_direction is not None:
            raise ValueError(
                "Provide either pivot_direction or constant_normal_direction for sweep, not both"
            )
        SketchOp(
            label=self.label,
            op="sketch",
            entities=self.profile,
            dimensions=self.dimensions,
            constraints=self.constraints,
        )
        if isinstance(self.trajectory, list) and not self.trajectory:
            raise ValueError("Sweep trajectory cannot be empty")
        return self


class HelicalSweepOp(StrictModel):
    """Helical sweep along a 3D helix trajectory (FEAT-123 / BUG-298 / FEAT-174).

    Expands deterministically into 3D ``curve_from_points`` helix curve(s) plus
    native ``sweep`` feature(s) so springs and real 3D screw threads work in add,
    cut, and surface modes across Creo 9/10/12.4.

    - ``frame_mode="constant_axis"`` (default, 0.82.0+): uses Creo
      ``PRO_FRAME_PIVOT_DIR`` + ``PRO_FRAME_CONSTANT`` along ``axis`` with
      ``profile_frame`` aligned so ``u`` is **+radial outward** (away from axis)
      and ``v`` is **+axis** in the exact axial plane—zero cumulative twist even
      across hundreds of turns. For ``mode="cut"`` on a cylinder, extend the outer
      profile edge slightly past the cylinder radius (e.g. +0.02..0.05 mm along the
      flank slope) to avoid tangent cut regeneration failures.
    - ``frame_mode="constant_normal"`` (FEAT-190): uses Creo
      ``PRO_FRAME_CONST_Z_DIR`` + ``PRO_FRAME_MIN`` along ``axis`` so the section
      plane stays **perpendicular** to ``axis`` (parallel to the start plane, e.g.
      XY/FRONT for a Z helix) without rotating around ``axis`` (pure parallel
      translation).
    - ``frame_mode="constant_normal_follow_axis"`` (FEAT-205): splits the helix
      into ``twist_segments`` phase-continuous ``constant_normal`` sub-sweeps
      whose ``profile_frame`` rotates around ``axis`` to each segment's midpoint
      angle, approximating SolidWorks Follow-Path helical twist (flat Z-normal
      ends without radial drift on wide-angle treads/ribs) while remaining
      compatible with ``axis_pattern`` and ``mirror``.
    - ``start_direction`` (FEAT-206, optional): explicit 3D reference vector
      projected perpendicular to ``axis`` to define ``0 deg`` (eliminating the
      ``v = axis x u`` sign flip when ``axis=[0,0,-1]``).
    - ``trajectory`` (FEAT-190, optional): supply an existing 3D curve label/id
      (e.g. from ``curve_from_points`` or ``composite_curve``) instead of generating
      an internal helix; ``radius``/``pitch``/``turns``/``height`` become optional.
    - ``frame_mode="normal_to_trajectory"``: legacy ``PRO_FRAME_NORM_ORIGIN`` +
      ``PRO_FRAME_MIN`` (normal to helix tangent; accumulates torsion twist on
      multi-turn helices).
    - ``auto_chunk=True`` (default): when ``turns * points_per_turn > 2047``,
      automatically splits into phase-continuous chunks of <=2047 segments instead
      of silently reducing ``points_per_turn``. Receipt metadata is returned in
      ``helical_sweep`` on each expanded sweep operation.
    """

    op: Literal["helical_sweep"]
    label: Label
    trajectory: str | int | list[dict[str, Any]] | None = None
    origin: Point3 = [0.0, 0.0, 0.0]
    axis: Point3 = [0.0, 0.0, 1.0]
    start_direction: Point3 | None = None
    radius: Dimension | None = None
    pitch: Dimension | None = None
    turns: Annotated[float | None, Field(default=None, gt=0, le=2000)] = None
    height: Annotated[float | None, Field(default=None, gt=0, le=100000)] = None
    start_angle_deg: float = 0.0
    handedness: Literal["right", "left"] = "right"
    points_per_turn: Annotated[int, Field(strict=True, ge=8, le=64)] = 16
    frame_mode: Literal[
        "constant_axis",
        "constant_normal",
        "constant_normal_follow_axis",
        "normal_to_trajectory",
    ] = "constant_axis"
    twist_segments: Annotated[int | None, Field(default=None, ge=1, le=32)] = None
    pivot_direction: dict[str, Any] | None = None
    constant_normal_direction: dict[str, Any] | None = None
    profile_frame: dict[str, Any] | None = Field(
        default=None,
        description=(
            "{'u_axis':[x,y,z],'v_axis':[x,y,z]} base frame. Z-axis constant_normal/_follow_axis "
            "omits->world XY (not local_u/v)."
        ),
    )
    auto_chunk: bool = True
    profile: Annotated[list[Entity], Field(min_length=1, max_length=200)]
    mode: Literal["add", "cut", "surface"] = "add"
    new_body: bool = False
    thin: Dimension | None = None
    capped: bool = False

    @model_validator(mode="after")
    def valid_helix(self):
        if self.pivot_direction is not None and self.constant_normal_direction is not None:
            raise ValueError(
                "Provide either pivot_direction or constant_normal_direction for helical_sweep, "
                "not both"
            )
        if self.frame_mode == "constant_normal_follow_axis" and self.trajectory is not None:
            raise ValueError(
                "helical_sweep frame_mode='constant_normal_follow_axis' requires parametric "
                "helix fields (radius/pitch/turns or height) and cannot be combined with "
                "an external trajectory"
            )
        if self.trajectory is None:
            if self.radius is None or self.pitch is None:
                raise ValueError(
                    "helical_sweep requires radius and pitch when trajectory is not provided"
                )
            if (self.turns is None) == (self.height is None):
                raise ValueError("Provide either turns or height for helical_sweep, not both")
        else:
            if isinstance(self.trajectory, list) and not self.trajectory:
                raise ValueError("helical_sweep trajectory cannot be empty")
        ax_len = math.sqrt(sum(v * v for v in self.axis))
        if ax_len <= 1e-12:
            raise ValueError("helical_sweep axis must be non-zero")
        if self.start_direction is not None:
            w = [v / ax_len for v in self.axis]
            dot_sw = sum(self.start_direction[i] * w[i] for i in range(3))
            perp = [self.start_direction[i] - dot_sw * w[i] for i in range(3)]
            if math.sqrt(sum(v * v for v in perp)) <= 1e-9:
                raise ValueError(
                    "helical_sweep start_direction must have a non-zero component "
                    "perpendicular to axis"
                )
        if isinstance(self.start_angle_deg, bool) or not math.isfinite(self.start_angle_deg):
            raise ValueError("helical_sweep start_angle_deg must be finite")
        SketchOp(label=self.label, op="sketch", entities=self.profile)
        return self


class CosmeticThreadOp(StrictModel):
    """Native Creo cosmetic thread feature via ProThread.h (FEAT-123)."""

    op: Literal["cosmetic_thread"]
    label: Label
    surface: dict[str, Any]
    start_ref: dict[str, Any]
    thread_diameter: Annotated[float, Field(ge=0.1, le=100000)]
    depth: Annotated[float | None, Field(default=None, ge=0.1, le=100000)] = None
    end_ref: dict[str, Any] | None = None
    flip: bool = False

    @model_validator(mode="after")
    def valid_depth(self):
        if (self.depth is None) == (self.end_ref is None):
            raise ValueError("Provide either depth (blind) or end_ref (to selected), not both")
        return self


class LoftOp(StrictModel):
    op: Literal["loft"]
    label: Label
    sections: Annotated[list[str | int], Field(min_length=2, max_length=20)]
    mode: Literal["add", "cut", "surface"] = "add"
    interpolation: Literal["straight", "smooth"] = "straight"
    new_body: bool = False
    # FEAT-135: optional 1-based section indices to reverse winding/entity order,
    # and per-section cyclic vertex/entity start index to align vertices cleanly.
    reverse_sections: list[Annotated[int, Field(ge=1, le=20)]] = []
    start_vertex_indices: list[Annotated[int, Field(ge=0, le=500)]] | None = None

    @field_validator("sections", mode="before")
    @classmethod
    def normalize_section_ids(cls, values: Any) -> Any:
        # Some public clients stringify integer branches of anyOf. Numeric
        # strings cannot be valid feature labels (labels start with a letter).
        if isinstance(values, list):
            values = [
                int(value) if isinstance(value, str) and re.fullmatch(r"[0-9]+", value) else value
                for value in values
            ]
            if any(type(value) is int and not 0 <= value <= 2147483647 for value in values):
                raise ValueError("Loft section feature IDs must be nonnegative 32-bit integers")
            if any(isinstance(value, bool) for value in values):
                raise ValueError("Loft section feature IDs cannot be booleans")
        return values

    @model_validator(mode="after")
    def unique_sections(self):
        if len(self.sections) != len(set(self.sections)):
            raise ValueError("Loft sections must be distinct")
        if self.start_vertex_indices is not None and len(self.start_vertex_indices) != len(
            self.sections
        ):
            raise ValueError(
                f"loft start_vertex_indices length ({len(self.start_vertex_indices)}) must match "
                f"sections count ({len(self.sections)})"
            )
        if any(idx > len(self.sections) for idx in self.reverse_sections):
            raise ValueError("loft reverse_sections index exceeds sections count")
        return self


class DraftOp(StrictModel):
    op: Literal["draft"]
    label: Label
    surfaces: Annotated[list[dict[str, Any]], Field(min_length=1, max_length=200)]
    neutral_plane: dict[str, Any]
    pull_direction: dict[str, Any] | None = None
    angle: Annotated[float, Field(gt=-85, lt=85)]
    flip: bool = False
    include_tangent: bool = False

    @model_validator(mode="after")
    def nonzero_angle(self):
        if abs(self.angle) < 1e-9:
            raise ValueError("Draft angle must be nonzero")
        return self


class BooleanOp(StrictModel):
    op: Literal["boolean_bodies"]
    label: Label
    method: Literal["union", "subtract", "intersect"]
    targets: Annotated[list[dict[str, Any]], Field(min_length=1, max_length=100)]
    tools: Annotated[list[dict[str, Any]], Field(min_length=1, max_length=100)]
    keep_tools: bool = False

    @model_validator(mode="after")
    def valid_bodies(self):
        if self.method != "subtract" and len(self.targets) != 1:
            raise ValueError("Union/intersection require one target body")
        if self.method == "subtract" and len(self.tools) != 1:
            raise ValueError("Subtract requires one tool body")
        if self.method != "subtract" and self.keep_tools:
            raise ValueError("keep_tools only applies to subtraction")
        refs = [*self.targets, *self.tools]
        seen_keys: set[tuple[str, Any]] = set()
        for r in refs:
            if not isinstance(r, dict) or r.get("kind") != "body":
                raise ValueError("Explicit body IDs or body labels are required")
            has_id = "id" in r and r["id"] is not None
            has_label = "label" in r and r["label"] is not None
            if has_id == has_label:
                raise ValueError(
                    "Each body reference requires either an integer id or a string label, not both"
                )
            if has_id:
                if type(r["id"]) is not int:
                    raise ValueError("Explicit body IDs are required")
                if r["id"] < 0 and r["id"] != -5778:
                    raise ValueError(
                        "BOOLEAN_BODY_REFERENCE_UNSUPPORTED: negative body IDs other than Creo's "
                        "initial body ID (-5778) are not supported by this Boolean feature path; "
                        "sheetmetal-to-solid fusion remains unverified even with valid IDs"
                    )
                key = ("id", r["id"])
            else:
                if not isinstance(r["label"], str) or not r["label"].strip():
                    raise ValueError("Body label must be a non-empty string")
                key = ("label", r["label"])
            if key in seen_keys:
                raise ValueError("Target and tool bodies must be distinct")
            seen_keys.add(key)
        return self


class RibOp(StrictModel):
    op: Literal["rib"]
    label: Label
    sketch: SketchRef
    thickness: Positive
    side: Literal["positive", "negative", "symmetric"] = "symmetric"
    flip: bool = False
