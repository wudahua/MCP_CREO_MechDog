"""C4 Pure-Python Creo Assembly ir_source -> MechDog Exchange Profile normalizer (MIT).

Normalizes recursive assembly data exported by read-only native op ``export_ir_source``
into a strict ``MECHDOG_EXCHANGE_PROFILE.md`` assembly Feature Graph IR:
  - All ``component`` nodes precede all ``mate`` nodes (§2.2).
  - Strictly relative ``source.path`` values (zero source-machine absolute paths).
  - 13-tuple row-major ``transform`` (R + [tx,ty,tz] m + scale=1.0), enforcing
    orthogonality and ``det(R) = +1`` (rejects chiral mirror ``det = -1`` as GAP).
  - Core mates mapped via inverse D8 calibration truth table with local geometric
    anchors in meters (anti-fake-zero-anchor and ``anchor_unresolved`` guards).
"""

from __future__ import annotations

import math
import re
from typing import Any

from creo_mechdog.crosscad.assembly_map import derive_part_key
from creo_mechdog.crosscad.profile import default_profile_version
from creo_mechdog.crosscad.units import det3, is_finite_number, is_vec3, vec_norm

DEFAULT_SCHEMA_VERSION = "crosscad-ir/1.0"

_CREO_TO_SW_MATE: dict[str, str] = {
    "mate": "coincident",
    "align": "coincident",
    "coincident": "coincident",
    "mate_offset": "distance",
    "align_offset": "distance",
    "distance": "distance",
    "insert": "concentric",
    "concentric": "concentric",
    "parallel": "parallel",
    "perpendicular": "perpendicular",
    "angle": "angle",
    "tangent": "tangent",
}


def _mm_to_m(v: float) -> float:
    return float(v) * 1e-3


def _normalize_vec(v: list[float]) -> list[float] | None:
    n = vec_norm(v)
    if not math.isfinite(n) or n < 1e-12:
        return None
    return [float(v[0]) / n, float(v[1]) / n, float(v[2]) / n]


def _canonicalize_undirected_axis(v: list[float]) -> list[float]:
    """Map an undirected unit axis to the positive half-space without '-0.0'."""
    negate = False
    for c in v:
        if abs(c) > 1e-9:
            negate = c < 0.0
            break
    out: list[float] = []
    for c in v:
        val = -float(c) if negate else float(c)
        out.append(0.0 if abs(val) <= 1e-15 else val)
    return out


def _mate_side_kind(sw_mtype: str, anchor: dict[str, Any]) -> str:
    """Return Layer 1 mate side kind matching CrossCAD-IR assembly conventions."""
    if sw_mtype == "concentric":
        return "axis"
    akind = str(anchor.get("kind") or "")
    if akind in ("plane", "cylinder", "cone", "sphere"):
        return "face"
    if akind in ("line", "circle"):
        return "edge"
    return "face"


def _parse_component_transform_13(
    comp: dict[str, Any],
) -> tuple[list[float] | None, str | None]:
    """Build 13-tuple [r00..r22, tx_m, ty_m, tz_m, 1.0] and validate det=+1."""
    rot = comp.get("rotation_matrix_row_major")
    trans_mm = comp.get("translation_mm")
    if not (
        isinstance(rot, list)
        and len(rot) == 3
        and all(is_vec3(r) for r in rot)
        and is_vec3(trans_mm)
    ):
        # Fallback: convert 4x4 row-vector ProMatrix if present
        raw_m = comp.get("transform_row_vec")
        if (
            isinstance(raw_m, list)
            and len(raw_m) == 4
            and all(isinstance(r, list) and len(r) == 4 for r in raw_m)
        ):
            rot = [
                [float(raw_m[0][0]), float(raw_m[1][0]), float(raw_m[2][0])],
                [float(raw_m[0][1]), float(raw_m[1][1]), float(raw_m[2][1])],
                [float(raw_m[0][2]), float(raw_m[1][2]), float(raw_m[2][2])],
            ]
            trans_mm = [float(raw_m[3][0]), float(raw_m[3][1]), float(raw_m[3][2])]
        else:
            return None, "MISSING_TRANSFORM"

    mat = [[float(rot[r][c]) for c in range(3)] for r in range(3)]
    d = det3(mat)
    if abs(d + 1.0) <= 1e-3:
        return None, "CHIRAL_MIRROR_TRANSFORM"
    if abs(d - 1.0) > 1e-3:
        return None, "INVALID_TRANSFORM"

    flat = [
        mat[0][0],
        mat[0][1],
        mat[0][2],
        mat[1][0],
        mat[1][1],
        mat[1][2],
        mat[2][0],
        mat[2][1],
        mat[2][2],
        _mm_to_m(float(trans_mm[0])),
        _mm_to_m(float(trans_mm[1])),
        _mm_to_m(float(trans_mm[2])),
        1.0,
    ]
    return flat, None


def _build_local_anchor(ref: dict[str, Any] | None) -> tuple[dict[str, Any] | None, str | None]:
    """Convert Creo constraint reference dict (mm) to SW mate anchor dict (m)."""
    if not isinstance(ref, dict):
        return None, "ANCHOR_UNRESOLVED"
    if ref.get("selection_unavailable") is True:
        return None, "ANCHOR_UNRESOLVED"
    stype = str(ref.get("surface_type") or "").upper()
    geom = str(ref.get("geometry") or "").lower()
    item_type = ref.get("item_type")

    near_mm = ref.get("near_mm") or ref.get("origin_mm") or ref.get("end1_mm")
    if not is_vec3(near_mm):
        return None, "ANCHOR_UNRESOLVED"
    near_m = [_mm_to_m(float(c)) for c in near_mm]

    kind = "plane"
    if stype == "CYLINDER" or item_type == 21:  # PRO_AXIS
        kind = "cylinder"
    elif stype == "CONE":
        kind = "cone"
    elif stype == "SPHERE":
        kind = "sphere"
    elif geom == "line":
        kind = "line"
    elif geom in ("arc", "circle"):
        kind = "circle"

    anchor: dict[str, Any] = {"kind": kind, "near": near_m}
    if vec_norm(near_m) <= 1e-12:
        # Shift slightly along tangent/axis if available to avoid fake-zero anchor,
        # otherwise mark origin_anchor_verified when genuinely at origin.
        u = ref.get("u_axis") or ref.get("direction") or ref.get("axis")
        if is_vec3(u):
            un = _normalize_vec([float(c) for c in u])
            if un is not None:
                anchor["near"] = [un[i] * 1e-3 for i in range(3)]
        if vec_norm(anchor["near"]) <= 1e-12:
            anchor["origin_anchor_verified"] = True

    # A cylindrical face normal is radial, perpendicular to the insertion axis.
    dvec = ref.get("axis") if kind == "cylinder" else ref.get("normal")
    if not is_vec3(dvec):
        dvec = ref.get("direction") or ref.get("dir") or ref.get("axis")
    if is_vec3(dvec):
        dn = _normalize_vec([float(c) for c in dvec])
        if dn is not None:
            anchor["dir"] = dn
    if is_finite_number(ref.get("radius_mm")) and float(ref["radius_mm"]) > 0.0:
        anchor["radius"] = _mm_to_m(float(ref["radius_mm"]))
    return anchor, None


def _inverse_d8_alignment(creo_type_name: str, asm_side: str, comp_side: str) -> str:
    """Inverse of M4 D8 calibration truth table."""
    tn = creo_type_name.lower()
    if tn in ("align", "align_offset"):
        return "aligned"
    if tn in ("mate", "mate_offset"):
        return "anti_aligned"
    if asm_side in ("yellow", "red") and comp_side in ("yellow", "red"):
        return "aligned" if asm_side == comp_side else "anti_aligned"
    return "aligned"


def _relative_source_path(model_name: str, model_type: str) -> str:
    """Strictly relative source filename (never an absolute path, no '..')."""
    key = derive_part_key(model_name or "part")
    key = re.sub(r"[^a-z0-9_]", "_", key.lower()).strip("_") or "part"
    ext = ".SLDASM" if model_type == "assembly" else ".SLDPRT"
    return f"{key}{ext}"


def normalize_assembly_level(
    components_raw: list[dict[str, Any]],
    *,
    gaps: list[dict[str, Any]],
    warnings: list[dict[str, Any]],
    omitted: list[dict[str, Any]],
    schema_version: str | None = None,
    component_names: dict[str, str] | None = None,
) -> tuple[list[dict[str, Any]], dict[int, str], list[dict[str, Any]]]:
    """Normalize one assembly level. Returns ``(nodes, feat_id_to_comp_id, pose_records)``."""
    sv = schema_version or DEFAULT_SCHEMA_VERSION
    layer12 = sv == "crosscad-ir/1.2"
    comp_nodes: list[dict[str, Any]] = []
    mate_nodes: list[dict[str, Any]] = []
    feat_to_cid: dict[int, str] = {}
    pose_records: list[dict[str, Any]] = []

    seq = 0

    def next_id() -> str:
        nonlocal seq
        seq += 1
        return f"n{seq}"

    # Pass 1: ALL component nodes first (§2.2 COMPONENT_AFTER_MATE invariant)
    active_comps: list[tuple[str, dict[str, Any]]] = []
    for comp in components_raw:
        if not isinstance(comp, dict):
            continue
        fid = comp.get("feature_id")
        if comp.get("suppressed") is True:
            omitted.append(
                {
                    "feat_id": fid,
                    "feat_name": comp.get("feat_name"),
                    "reason": "suppressed_in_source",
                }
            )
            continue
        if comp.get("missing") is True:
            gaps.append(
                {
                    "feat_id": fid,
                    "node_id": None,
                    "code": "GAP_MISSING_COMPONENT_MODEL",
                    "reason_code": "GAP_MISSING_COMPONENT_MODEL",
                    "message": f"Assembly component feature {fid} could not resolve its child model.",
                    "hint": "Ensure all child part/subassembly models are loaded before export.",
                }
            )
            continue

        cid = next_id()
        mname = str(comp.get("model_name") or f"part_{fid}")
        mtype = str(comp.get("model_type") or "part")
        trf13, trf_err = _parse_component_transform_13(comp)
        if trf_err is not None or trf13 is None:
            gaps.append(
                {
                    "feat_id": fid,
                    "node_id": cid,
                    "code": trf_err or "INVALID_TRANSFORM",
                    "reason_code": trf_err or "INVALID_TRANSFORM",
                    "message": f"Component '{mname}' (feature {fid}) failed rigid transform validation ({trf_err}).",
                    "hint": "Mirror transforms (det=-1) must be exported as separate mirrored parts.",
                }
            )
            continue

        cnode: dict[str, Any] = {
            "id": cid,
            "type": "component",
            "transform": trf13,
            "fixed": bool(comp.get("fixed", False)),
            "source": {"path": _relative_source_path(mname, mtype)},
        }
        if layer12:
            # Managed assembly copies have temporary model names. Bind them to
            # their source model stems without exposing machine paths.
            stem = derive_part_key((component_names or {}).get(mname, mname))
            folder = "assemblies" if mtype == "assembly" else "parts"
            cnode["source"] = {"path": f"{folder}/{stem}.ir.json"}
            cnode["rotation_order"] = "row_major"
        if isinstance(comp.get("subassembly"), dict) and isinstance(
            comp["subassembly"].get("components"), list
        ):
            sub_nodes, _sub_map, _sub_poses = normalize_assembly_level(
                comp["subassembly"]["components"],
                gaps=gaps,
                warnings=warnings,
                omitted=omitted,
                schema_version=sv,
                component_names=component_names,
            )
            cnode["subassembly_graph"] = {
                "schema_version": sv,
                "profile_version": default_profile_version(sv),
                "units": "meters",
                "nodes": sub_nodes,
            }

        comp_nodes.append(cnode)
        if isinstance(fid, int):
            feat_to_cid[fid] = cid
        active_comps.append((cid, comp))
        pose_records.append(
            {
                "node_id": cid,
                "feature_id": fid,
                "model_name": mname,
                "model_type": mtype,
                "fixed": cnode["fixed"],
                "transform": trf13,
            }
        )

    # Pass 2: ALL mate nodes after component nodes
    for cid, comp in active_comps:
        fid = comp.get("feature_id")
        locked = False
        for c_idx, constr in enumerate(comp.get("constraints") or []):
            if not isinstance(constr, dict) or constr.get("inactive") is True:
                continue
            cname = str(constr.get("type_name") or "").lower()
            if cname in ("fix", "default", "def_placement"):
                if layer12 and not locked:
                    mate_nodes.append(
                        {
                            "id": f"mate_lock_{len(mate_nodes) + 1}",
                            "type": "mate",
                            "mate_type": "lock",
                            "sides": [{"component": cid, "kind": "component"}],
                        }
                    )
                    locked = True
                continue
            sw_mtype = _CREO_TO_SW_MATE.get(cname)
            if sw_mtype is None:
                gaps.append(
                    {
                        "feat_id": fid,
                        "node_id": None,
                        "code": "GAP_UNSUPPORTED_CREO_CONSTRAINT",
                        "reason_code": "GAP_UNSUPPORTED_CREO_CONSTRAINT",
                        "message": f"Component {cid} constraint[{c_idx}] type '{cname}' has no v1 SW mate mapping.",
                        "hint": "Keep component fixed at solved pose or approximate with Core mates.",
                    }
                )
                continue

            aref = constr.get("assembly_reference")
            cref = constr.get("component_reference")
            a_anc, a_err = _build_local_anchor(aref)
            c_anc, c_err = _build_local_anchor(cref)
            if a_err or c_err or a_anc is None or c_anc is None:
                gaps.append(
                    {
                        "feat_id": fid,
                        "node_id": None,
                        "code": "ANCHOR_UNRESOLVED",
                        "reason_code": "ANCHOR_UNRESOLVED",
                        "message": f"Component {cid} constraint[{c_idx}] ({cname}) has unresolved reference anchor.",
                        "hint": "Resample local surface/edge geometry or retain fixed pose.",
                    }
                )
                continue

            if layer12 and sw_mtype == "concentric":
                # Geometry selectors expect a point on the axis at the sampled
                # axial station, not the point on the curved wall.
                for anchor, ref in ((a_anc, aref), (c_anc, cref)):
                    axis = anchor.get("dir")
                    origin = ref.get("origin_mm")
                    if anchor["kind"] == "cylinder" and is_vec3(axis) and is_vec3(origin):
                        center = [_mm_to_m(x) for x in origin]
                        t = sum((anchor["near"][i] - center[i]) * axis[i] for i in range(3))
                        point = [center[i] + t * axis[i] for i in range(3)]
                        if vec_norm(point) > 1e-12:
                            anchor["near"] = point
                    if is_vec3(axis):
                        anchor["dir"] = _canonicalize_undirected_axis(axis)

            owner_fid = aref.get("owner_feature_id") if isinstance(aref, dict) else -1
            if owner_fid == -1 or owner_fid is None:
                other_comp = "@assembly"
            elif owner_fid in feat_to_cid:
                other_comp = feat_to_cid[owner_fid]
            else:
                warnings.append(
                    {
                        "feat_id": fid,
                        "code": "WARN_MATE_OWNER_UNMAPPED",
                        "message": f"Constraint[{c_idx}] owner feature {owner_fid} not in top-level components; skipped.",
                    }
                )
                continue

            if other_comp == cid:
                continue

            mid = next_id()
            side0: dict[str, Any] = {"component": other_comp, "anchor": a_anc}
            side1: dict[str, Any] = {"component": cid, "anchor": c_anc}
            if layer12:
                side0 = {
                    "component": other_comp,
                    "kind": _mate_side_kind(sw_mtype, a_anc),
                    "anchor": a_anc,
                }
                side1 = {
                    "component": cid,
                    "kind": _mate_side_kind(sw_mtype, c_anc),
                    "anchor": c_anc,
                }
            mnode: dict[str, Any] = {
                "id": mid,
                "type": "mate",
                "mate_type": sw_mtype,
                "sides": [side0, side1],
            }
            if sw_mtype in ("coincident", "distance", "parallel"):
                mnode["alignment"] = _inverse_d8_alignment(
                    cname,
                    str(constr.get("assembly_side") or "none"),
                    str(constr.get("component_side") or "none"),
                )
            if sw_mtype == "distance":
                off_mm = constr.get("offset_mm", 0.0)
                val_m = _mm_to_m(abs(float(off_mm))) if is_finite_number(off_mm) else 0.0
                if val_m <= 1e-9:
                    mnode["mate_type"] = "coincident"
                else:
                    mnode["value"] = val_m
                    if is_finite_number(off_mm) and float(off_mm) < 0.0:
                        mnode["flip"] = True
            elif sw_mtype == "angle":
                ang_deg = constr.get("angle_deg", 0.0)
                mnode["value"] = math.radians(float(ang_deg)) if is_finite_number(ang_deg) else 0.0
            if layer12:
                mnode["id"] = f"mate_{mnode['mate_type']}_{len(mate_nodes) + 1}"
            mate_nodes.append(mnode)

    return comp_nodes + mate_nodes, feat_to_cid, pose_records
