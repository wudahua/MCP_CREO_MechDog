"""P3 cross-CAD SolidWorks-side serial worker (runs in SW .venv python -B).

Reads a JSON batch of commands from stdin and prints ONE JSON result after the
unique marker ``___P3_SW_JSON___``. Exit code is 0 when the batch executed; per-item
failures are recorded inside items and never silently dropped.

Safety invariants:
- Never imports ``server``/``execution_client`` at module import time.
- Redirects ``adapter_log.LOG_PATH`` outside the SW repository before any tool call.
- Expects ``PYTHONDONTWRITEBYTECODE=1`` / ``-B`` and also sets ``sys.dont_write_bytecode``.
- Restricts every file-writing output (saved models, reports, packages, save_analysis
  inputs) to caller-approved output roots outside the SW repository, so user files
  are never overwritten.
- ``--self-check-imports`` imports ``server`` and ``crosscad_package`` offline and
  prints ``{"imports_ok": true}`` without calling ensure_ready or any CAD tool.
"""

from __future__ import annotations

import argparse
import contextlib
import copy
import hashlib
import json
import os
import re
import shutil
import sys
import time
import traceback
from pathlib import Path
from typing import Any

sys.dont_write_bytecode = True
os.environ["PYTHONDONTWRITEBYTECODE"] = "1"

MARKER = "___P3_SW_JSON___"
DEFAULT_SW_REPO = Path(r"D:\my\MCP_Solidworks_Mechdog")
DEFAULT_BASE_URL = "http://localhost:5001"
DEFAULT_EXE_PATH = r"D:\crosscad_p3_runtime\sw_exec_0_17_4\MCP_Solidworks_Mechdog.exe"
SW_DENSITY_KG_M3 = 1000.0

# Populated lazily by _import_sw_modules(); never imported at module load time.
_SERVER: Any = None
_EXEC: Any = None
_PKG: Any = None
_COM_READY_DONE = False


# ---------------------------------------------------------------------------
# Pure helpers (no SW imports; safe to import from tests or orchestrator)
# ---------------------------------------------------------------------------


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha256_file(path: str | Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _load_json_file(path: str | Path) -> Any:
    with open(path, "r", encoding="utf-8-sig") as fh:
        return json.load(fh)


def extract_graph_from_envelope(doc: Any) -> tuple[dict[str, Any] | None, str]:
    """Extract a Feature Graph dict from bare graph, MechDog .ir.json, or SW artifact.

    Supported shapes:
      - bare ``{"nodes": [...], ...}``
      - ``{"ir": {"graph": {...}}}`` (MechDog / SW artifact)
      - ``{"ir": {...graph...}}`` (``ir`` holds nodes directly)
      - ``{"graph": {...}}``
      - ``{"artifact": {"ir": {"graph": {...}}}}``
    Returns ``(graph_or_none, source_kind_label)``. Never raises on bad types.
    """
    if not isinstance(doc, dict):
        return None, "not_a_dict"
    ir = doc.get("ir")
    if isinstance(ir, dict):
        g = ir.get("graph")
        if isinstance(g, dict) and isinstance(g.get("nodes"), list):
            return g, "ir.graph"
        if isinstance(ir.get("nodes"), list):
            return ir, "ir_inline"
    art = doc.get("artifact")
    if isinstance(art, dict):
        g, kind = extract_graph_from_envelope(art)
        if g is not None:
            return g, f"artifact.{kind}"
    if isinstance(doc.get("nodes"), list):
        return doc, "bare_graph"
    g2 = doc.get("graph")
    if isinstance(g2, dict) and isinstance(g2.get("nodes"), list):
        return g2, "graph_key"
    return None, "missing_graph"


def sanitize_package_part_key(
    raw_name: Any, fallback: str = "part", used_keys: set[str] | None = None
) -> str:
    """Mirror SW crosscad_package.sanitize_part_key + unique allocator."""
    stem = os.path.splitext(os.path.basename(str(raw_name or "")))[0].lower()
    cleaned = re.sub(r"[^a-z0-9_]+", "_", stem).strip("_") or fallback
    if not cleaned[0].isalpha():
        cleaned = "p_" + cleaned
    base = cleaned[:31]
    if used_keys is None:
        return base
    key = base
    idx = 2
    while key in used_keys:
        suffix = f"_{idx}"
        key = base[: 31 - len(suffix)] + suffix
        idx += 1
    used_keys.add(key)
    return key


def _is_relative_to(path: Path, root: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
        return True
    except ValueError:
        return False


def _check_output_path(path: str | Path, allowed_roots: list[str], sw_repo: str | Path) -> str:
    """Ensure an output path resolves inside allowed_roots and never inside sw_repo."""
    if not path or not str(path).strip():
        raise ValueError("Output path must be a non-empty string.")
    p = Path(str(path)).resolve()
    sw_root = Path(sw_repo).resolve()
    if _is_relative_to(p, sw_root):
        raise ValueError(f"Refusing to write inside SW repository: {p}")
    roots = [Path(r).resolve() for r in allowed_roots if str(r or "").strip()]
    if not any(_is_relative_to(p, r) for r in roots):
        raise ValueError(f"Output path outside allowed_output_roots: {p} (allowed={allowed_roots})")
    return str(p)


def _bbox_basis_from_geo(server: Any, geo: dict[str, Any]) -> str:
    """Resolve SW bbox basis label compatibly with creo_mechdog.crosscad.baseline."""
    resolver = getattr(server, "_resolve_bbox_basis", None)
    if callable(resolver):
        try:
            val = resolver(geo)
            if isinstance(val, str) and val.strip():
                return val.strip()
        except Exception:
            pass
    method = str(geo.get("bbox_method") or "").strip().lower()
    cons = str(geo.get("bbox_is_conservative") or "").strip().lower()
    if method in ("body_box", "body_box_conservative") or cons == "true":
        return "body_box_conservative"
    if method == "extreme_point_tight":
        return "extreme_point_tight"
    return str(geo.get("bbox_basis") or method or "unknown")


def _parse_artifact_path_from_summary(summary: Any, sldprt_path: str) -> str:
    """Locate the .analysis.json path written by SW save_analysis."""
    if isinstance(summary, str):
        for token in summary.split("|"):
            tok = token.strip()
            if tok.startswith("artifact="):
                cand = tok.split("=", 1)[1].strip()
                if cand and os.path.isfile(cand):
                    return os.path.abspath(cand)
    folder = os.path.dirname(os.path.abspath(sldprt_path))
    expected = os.path.join(folder, ".solidpilot", os.path.basename(sldprt_path) + ".analysis.json")
    if os.path.isfile(expected):
        return expected
    sp_dir = os.path.join(folder, ".solidpilot")
    if os.path.isdir(sp_dir):
        stem_low = os.path.splitext(os.path.basename(sldprt_path))[0].lower()
        for fn in os.listdir(sp_dir):
            if fn.lower().endswith(".analysis.json"):
                if os.path.splitext(fn[: -len(".analysis.json")])[0].lower() == stem_low:
                    return os.path.join(sp_dir, fn)
    return expected


# ---------------------------------------------------------------------------
# Environment + lazy SW imports
# ---------------------------------------------------------------------------


def _prepare_sw_env(
    sw_repo: str | Path, base_url: str, exe_path: str, work_dir: str | Path
) -> None:
    """Set env/sys.path and redirect adapter_log before importing server/config."""
    sw_root = Path(sw_repo).resolve()
    wdir = Path(work_dir).resolve()
    wdir.mkdir(parents=True, exist_ok=True)
    os.environ["EXECUTION_BASE_URL"] = (base_url or DEFAULT_BASE_URL).rstrip("/")
    if exe_path:
        os.environ["EXECUTION_EXE_PATH"] = str(exe_path)
    os.environ["PYTHONDONTWRITEBYTECODE"] = "1"
    existing_no_proxy = os.environ.get("NO_PROXY") or os.environ.get("no_proxy") or ""
    if "localhost" not in existing_no_proxy.lower():
        merged = ("localhost,127.0.0.1," + existing_no_proxy).strip(",")
        os.environ["NO_PROXY"] = merged
        os.environ["no_proxy"] = merged

    for sub in (
        sw_root / "adapters" / "claude",
        sw_root / "compiler" / "solidworks",
        sw_root / "cad-planner",
    ):
        s = str(sub)
        if s not in sys.path:
            sys.path.insert(0, s)

    import adapter_log  # noqa: E402  (pure stdlib module in SW adapters/claude)

    # adapter_log.write reads module-global LOG_PATH on every call -> redirect outside SW repo.
    adapter_log.LOG_PATH = str(wdir / "adapter.log")


def _import_sw_modules(need_server: bool = True) -> None:
    global _SERVER, _EXEC, _PKG
    if _PKG is None:
        with contextlib.redirect_stdout(sys.stderr):
            import crosscad_package

        _PKG = crosscad_package
    if need_server and _SERVER is None:
        with contextlib.redirect_stdout(sys.stderr):
            import execution_client

            import server

        _SERVER = server
        _EXEC = execution_client


def _ensure_com_ready_once() -> dict[str, Any]:
    """Attach to SW execution layer once per worker process, never fake readiness."""
    global _COM_READY_DONE
    if _EXEC is None:
        _import_sw_modules(True)
    if _COM_READY_DONE:
        return {"comAttached": True, "cached": True}
    ready = _EXEC.ensure_ready()
    if not isinstance(ready, dict) or not ready.get("comAttached"):
        raise RuntimeError(
            f"SW COM not attached after ensure_ready: {json.dumps(ready, ensure_ascii=False)[:600]}"
        )
    sv = ready.get("stateVersion")
    if sv is not None:
        _SERVER._state_version = int(sv)
    _COM_READY_DONE = True
    return ready


# ---------------------------------------------------------------------------
# Low-level SW wrappers (strictly serial, single STA COM)
# ---------------------------------------------------------------------------


def _raw(tool: str, params: dict[str, Any]) -> dict[str, Any]:
    r = _SERVER._call_raw(tool, params)
    if not isinstance(r, dict) or r.get("status") != "COMPLETED":
        err = r.get("error") if isinstance(r, dict) else None
        raise RuntimeError(f"{tool} failed: {json.dumps(err or r, ensure_ascii=False)[:800]}")
    return r


def _tool(fn: Any, **kwargs: Any) -> Any:
    res = fn(**kwargs)
    if isinstance(res, str) and res.startswith("FAILED"):
        raise RuntimeError(res)
    return res


def _open_documents(call: Any) -> list[dict[str, Any]]:
    """Inventory includes hidden components. Never assume a failed query means empty."""
    state = call("list_documents", {}).get("cadState") or {}
    features = state.get("features") or []
    if len(features) != 1:
        raise RuntimeError("SW document inventory unavailable")
    entry = json.loads(features[0]) if isinstance(features[0], str) else features[0]
    docs = entry.get("documents")
    if not isinstance(docs, list) or entry.get("count") != len(docs):
        raise RuntimeError("SW document inventory incomplete")
    return docs


def require_empty_session(call: Any) -> None:
    if _open_documents(call):
        raise RuntimeError("SW session already has open documents. Preserved all documents.")


def same_document(actual: str, expected: str) -> bool:
    return bool(
        actual
        and os.path.isabs(actual)
        and os.path.normcase(os.path.realpath(actual))
        == os.path.normcase(os.path.realpath(expected))
    )


def close_saved_document(call: Any, path: str) -> None:
    """Close only the clean file just saved/opened by this job, by full path."""
    docs = _open_documents(call)
    matches = [d for d in docs if same_document(d.get("path"), path)]
    if len(matches) != 1 or matches[0].get("dirty") is not False:
        raise RuntimeError(f"SW file missing, ambiguous or modified. Refusing to close: {path}")
    call("close_document", {"save": False, "document": os.path.abspath(path)})
    require_empty_session(call)


# The worker is serial. Never close a document by title, active status or wildcard.
_owned_path: str | None = None


def _finish_document() -> None:
    global _owned_path
    if _owned_path:
        path, _owned_path = _owned_path, None
        close_saved_document(_raw, path)


def _exit_sketch_if_active() -> None:
    try:
        vs = _raw("verify_state", {})
        if (vs.get("cadState") or {}).get("activeSketch"):
            _raw("exit_sketch", {})
    except Exception:
        pass


def _verify_active_doc_matches(expected_path: str) -> tuple[dict[str, Any], dict[str, Any]]:
    vs = _raw("verify_state", {})
    st = vs.get("cadState") or {}
    active_path = str(st.get("activeDocumentPath") or "")
    if not active_path:
        raise RuntimeError(f"verify_state activeDocumentPath empty; expected {expected_path}")
    if not same_document(active_path, expected_path):
        raise RuntimeError(
            f"Reopened activeDocumentPath mismatch: {active_path!r} != {expected_path!r}"
        )
    return vs, st


def _measure_sw_part(
    label: str, sldprt_path: str, sw_sha: str | None, precision: int = 9
) -> tuple[str | None, dict[str, Any]]:
    """Read geometry + mass_properties (precision=9) on active reloaded SW part."""
    _exit_sketch_if_active()
    vs = _raw("verify_state", {})
    vs_state = vs.get("cadState") or {}
    sw_version = vs_state.get("solidworks_version")

    geo_resp = _raw(
        "analyze_model", {"analysis_type": "geometry", "name": "", "precision": precision}
    )
    geo = _SERVER._kv_dict(_SERVER._analysis_items(geo_resp))
    mp_resp = _raw(
        "analyze_model", {"analysis_type": "mass_properties", "name": "", "precision": precision}
    )
    mp_kv = _SERVER._kv_dict(_SERVER._analysis_items(mp_resp))

    bbox_keys = ("min_x", "min_y", "min_z", "max_x", "max_y", "max_z", "dx", "dy", "dz")
    bbox_dict: dict[str, Any] | None = None
    if all(isinstance(geo.get(f"bbox_{k}"), (int, float)) for k in bbox_keys):
        bbox_dict = {k: geo[f"bbox_{k}"] for k in bbox_keys}
        basis = _bbox_basis_from_geo(_SERVER, geo)
        bmin = [float(geo["bbox_min_x"]), float(geo["bbox_min_y"]), float(geo["bbox_min_z"])]
        bmax = [float(geo["bbox_max_x"]), float(geo["bbox_max_y"]), float(geo["bbox_max_z"])]
        bbox_dict.update(
            {
                "min": bmin,
                "max": bmax,
                "basis": basis,
                "bbox_method": geo.get("bbox_method"),
                "bbox_is_conservative": geo.get("bbox_is_conservative"),
            }
        )
        geo["bounding_box"] = bbox_dict
        geo["bbox_basis"] = basis

    census = geo.get("face_type_census")
    if isinstance(census, str) and census.strip().startswith(("{", "[")):
        try:
            geo["face_type_census"] = json.loads(census)
        except json.JSONDecodeError:
            pass

    cx, cy, cz = mp_kv.get("cx"), mp_kv.get("cy"), mp_kv.get("cz")
    density = mp_kv.get("density")
    mass: dict[str, Any] = {
        "volume_m3": mp_kv.get("volume"),
        "surface_area_m2": mp_kv.get("surface_area"),
        "center_of_mass_m": [cx, cy, cz]
        if cx is not None and cy is not None and cz is not None
        else None,
        "cg": {"x": cx, "y": cy, "z": cz},
        "mass_kg": mp_kv.get("mass"),
        "density_kg_m3": density,
        "density": density,
    }
    if all(mp_kv.get(k) is not None for k in ("Ixx", "Iyy", "Izz", "Ixy", "Ixz", "Iyz")):
        sign_mode = mp_kv.get("inertia_product_sign") or "solidworks_engineering"
        inertia = {k: mp_kv.get(k) for k in ("Ixx", "Iyy", "Izz", "Ixy", "Ixz", "Iyz")}
        inertia["inertia_product_sign"] = sign_mode
        mass["inertia_com_kg_m2"] = inertia
        mass["inertia_product_sign"] = sign_mode

    identity: dict[str, Any] = {
        "source_path": sldprt_path,
        "source_filename": os.path.basename(label or sldprt_path),
    }
    if sw_sha:
        identity["source_hash"] = "sha256:" + sw_sha

    doc = {
        "identity": identity,
        "document_type": "part",
        "recipe": {
            "mass_properties": mass,
            "geometry": geo,
            "bbox": bbox_dict,
            "material": {"name": None, "density_kg_m3": density},
        },
        "evidence": {
            "solidworks_version": sw_version,
            "precision": precision,
            "measured_on_reloaded_active_doc": True,
            "active_document_path": vs_state.get("activeDocumentPath"),
        },
        "ir": None,
    }
    return sw_version, doc


def _parse_json_items(items: list[Any]) -> list[Any]:
    out: list[Any] = []
    for it in items or []:
        if isinstance(it, (dict, list)):
            out.append(it)
        elif isinstance(it, str):
            try:
                out.append(json.loads(it))
            except json.JSONDecodeError:
                out.append({"_raw": it})
    return out


def _measure_sw_assembly() -> dict[str, Any]:
    """Read assembly component counts, transforms summary, bbox and mass properties."""
    vs = _raw("verify_state", {})
    vs_state = vs.get("cadState") or {}
    out: dict[str, Any] = {
        "sw_version": vs_state.get("solidworks_version"),
        "verify_state": {
            "activeDocument": vs_state.get("activeDocument"),
            "activeDocumentPath": vs_state.get("activeDocumentPath"),
            "is_dirty": vs_state.get("is_dirty"),
            "solidworks_version": vs_state.get("solidworks_version"),
        },
    }
    try:
        comp_resp = _raw("analyze_assembly", {"analysis_type": "components", "limit": 0})
        comp_docs = _parse_json_items(_SERVER._analysis_items(comp_resp))
        comp_doc = comp_docs[0] if comp_docs and isinstance(comp_docs[0], dict) else {}
        comps = comp_doc.get("components") if isinstance(comp_doc.get("components"), list) else []
        tc = comp_doc.get("component_count")
        out["top_level_component_count"] = tc if isinstance(tc, int) else len(comps)
        out["top_level_components"] = [
            {
                "name": c.get("name"),
                "path": c.get("path"),
                "fixed": c.get("fixed"),
                "transform": c.get("transform"),
                "children": c.get("children"),
            }
            for c in comps
            if isinstance(c, dict)
        ]
    except Exception as ex:
        out["components_error"] = f"{type(ex).__name__}: {ex}"
        out["top_level_component_count"] = None

    try:
        flat_resp = _raw("analyze_assembly", {"analysis_type": "components_flat", "limit": 0})
        flat_docs = _parse_json_items(_SERVER._analysis_items(flat_resp))
        flat_doc = flat_docs[0] if flat_docs and isinstance(flat_docs[0], dict) else {}
        fcomps = flat_doc.get("components") if isinstance(flat_doc.get("components"), list) else []
        out["leaf_components"] = fcomps
        lc = flat_doc.get("component_count")
        out["leaf_component_count"] = lc if isinstance(lc, int) else len(fcomps)
    except Exception as ex:
        out["components_flat_error"] = f"{type(ex).__name__}: {ex}"
        out["leaf_component_count"] = None

    try:
        geo_resp = _raw("analyze_assembly", {"analysis_type": "geometry"})
        geo_docs = _parse_json_items(_SERVER._analysis_items(geo_resp))
        geo_obj = geo_docs[0] if geo_docs and isinstance(geo_docs[0], dict) else {}
        out["assembly_geometry"] = geo_obj
        bkeys = ("min_x", "min_y", "min_z", "max_x", "max_y", "max_z")
        if all(isinstance(geo_obj.get(f"bbox_{k}"), (int, float)) for k in bkeys):
            out["bbox_m"] = {
                "min": [geo_obj[f"bbox_min_{a}"] for a in "xyz"],
                "max": [geo_obj[f"bbox_max_{a}"] for a in "xyz"],
            }
    except Exception as ex:
        out["assembly_geometry_error"] = f"{type(ex).__name__}: {ex}"

    try:
        mp_resp = _raw(
            "analyze_model", {"analysis_type": "mass_properties", "name": "", "precision": 9}
        )
        mp_kv = _SERVER._kv_dict(_SERVER._analysis_items(mp_resp))
        out["mass_properties_kv"] = mp_kv
        out["mass_properties"] = {
            "volume_m3": mp_kv.get("volume"),
            "surface_area_m2": mp_kv.get("surface_area"),
            "center_of_mass_m": [mp_kv.get("cx"), mp_kv.get("cy"), mp_kv.get("cz")],
            "density_kg_m3": mp_kv.get("density"),
        }
    except Exception as ex:
        out["mass_properties_error"] = f"{type(ex).__name__}: {ex}"
    return out


# ---------------------------------------------------------------------------
# Shared native build -> density -> save -> close/reopen -> verify flow
# ---------------------------------------------------------------------------


def _submit_graph_kwargs(
    graph: dict[str, Any] | None,
    graph_path: str | None,
    sketch_mode: str,
    is_assembly: bool,
    base_dir: str | None = None,
    defer_mate_rebuild: bool | None = None,
) -> dict[str, Any]:
    kwargs: dict[str, Any] = {
        "fresh_document": True,
        "sketch_mode": sketch_mode or "frozen",
        "discard_on_failure": True,
        "close_previous": False,
    }
    if graph is not None:
        kwargs["graph"] = json.dumps(graph, ensure_ascii=False)
    elif graph_path:
        kwargs["graph_file"] = str(Path(graph_path).resolve())
    else:
        raise ValueError("Either graph or graph_path must be provided.")
    if base_dir:
        kwargs["base_dir"] = str(base_dir)
    dmr = defer_mate_rebuild if defer_mate_rebuild is not None else is_assembly
    if dmr:
        kwargs["defer_mate_rebuild"] = True
    return kwargs


_SW_CANONICAL_DATUM_NORMALS: dict[str, list[float]] = {
    "front": [0.0, 0.0, 1.0],
    "top": [0.0, 1.0, 0.0],
    "right": [1.0, 0.0, 0.0],
}


def normalize_sketch_datum_for_frame(graph: Any) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Align ref.datum with explicit frame normal before SW submit_feature_graph.

    Creo-authored fixtures sometimes label an XZ sketch as datum='front' (Creo front=XZ)
    while giving frame ydir=[0,0,1] (SW front is XY). SW's sketch frame transform
    projects onto the canonical datum plane and degenerates off-plane lines into
    zero-length segments. Remap ref.datum/offset to the SW canonical plane containing
    the frame origin and parallel to frame normal (cross(xdir, ydir)); keep `frame`
    untouched so both SW and Creo use the exact same 3D plane and 2D->3D mapping.
    Pure function: returns (deep-copied graph, list of changes).
    """
    out = copy.deepcopy(graph) if isinstance(graph, dict) else {}
    changes: list[dict[str, Any]] = []
    nodes = out.get("nodes")
    if not isinstance(nodes, list):
        return out, changes
    for node in nodes:
        if not isinstance(node, dict) or node.get("type") != "sketch":
            continue
        ref = node.get("ref")
        if not isinstance(ref, dict):
            continue
        datum = ref.get("datum")
        if datum not in _SW_CANONICAL_DATUM_NORMALS or ref.get("face") is not None:
            continue
        frame = node.get("frame") or ref.get("frame")
        if not isinstance(frame, dict):
            continue
        xdir, ydir, origin = frame.get("xdir"), frame.get("ydir"), frame.get("origin")
        if not (
            isinstance(xdir, (list, tuple))
            and isinstance(ydir, (list, tuple))
            and isinstance(origin, (list, tuple))
            and len(xdir) == 3
            and len(ydir) == 3
            and len(origin) == 3
        ):
            continue
        try:
            xd = [float(v) for v in xdir]
            yd = [float(v) for v in ydir]
            org = [float(v) for v in origin]
        except (TypeError, ValueError):
            continue
        fn = [
            xd[1] * yd[2] - xd[2] * yd[1],
            xd[2] * yd[0] - xd[0] * yd[2],
            xd[0] * yd[1] - xd[1] * yd[0],
        ]
        fnorm = (fn[0] ** 2 + fn[1] ** 2 + fn[2] ** 2) ** 0.5
        if fnorm < 1e-12:
            continue
        fn = [c / fnorm for c in fn]
        dn = _SW_CANONICAL_DATUM_NORMALS[datum]
        if abs(sum(fn[i] * dn[i] for i in range(3))) >= 0.99:
            continue
        axis_idx = max(range(3), key=lambda i: abs(fn[i]))
        new_datum = {0: "right", 1: "top", 2: "front"}[axis_idx]
        new_normal = _SW_CANONICAL_DATUM_NORMALS[new_datum]
        new_offset = sum(org[i] * new_normal[i] for i in range(3))
        old_ref = copy.deepcopy(ref)
        new_ref = dict(ref)
        new_ref["datum"] = new_datum
        new_ref["offset"] = new_offset
        node["ref"] = new_ref
        changes.append(
            {
                "sketch_id": node.get("id"),
                "reason": "ref.datum_normal_mismatches_frame_normal",
                "old_ref": old_ref,
                "new_ref": new_ref,
                "frame_normal": fn,
            }
        )
    return out, changes


def _run_native_flow(
    *,
    state: dict[str, Any],
    graph: dict[str, Any] | None,
    graph_path: str | None,
    saved_path: str,
    sketch_mode: str,
    density_kg_m3: float,
    is_assembly: bool = False,
    base_dir: str | None = None,
    defer_mate_rebuild: bool | None = None,
    set_material: bool = True,
) -> tuple[str, str | None]:
    """Run submit -> material -> save -> close -> reopen -> verify. Updates state flags."""
    global _owned_path
    state["stage"] = "session_preflight"
    _finish_document()
    require_empty_session(_raw)
    if os.path.exists(saved_path):
        raise FileExistsError(f"SW output already exists. Use a fresh run directory: {saved_path}")

    src_graph = graph
    if src_graph is None and graph_path:
        raw_doc = _load_json_file(graph_path)
        src_graph, _kind = extract_graph_from_envelope(raw_doc)
        if src_graph is None and isinstance(raw_doc, dict) and raw_doc.get("nodes"):
            src_graph = raw_doc
    if isinstance(src_graph, dict) and not is_assembly:
        src_graph, datum_fixes = normalize_sketch_datum_for_frame(src_graph)
        state["sketch_frame_datum_fixes"] = datum_fixes
    else:
        state["sketch_frame_datum_fixes"] = []

    state["stage"] = "submit_feature_graph"
    kw = _submit_graph_kwargs(
        src_graph if src_graph is not None else graph,
        None if src_graph is not None else graph_path,
        sketch_mode,
        is_assembly,
        base_dir,
        defer_mate_rebuild,
    )
    build_summary = _tool(_SERVER.submit_feature_graph, **kw)
    state["native_executed"] = True

    if set_material and not is_assembly:
        state["stage"] = "set_part_material"
        _tool(_SERVER.set_part_material, density_override=float(density_kg_m3))

    state["stage"] = "save_document"
    os.makedirs(os.path.dirname(os.path.abspath(saved_path)), exist_ok=True)
    _tool(_SERVER.save_document, file_path=saved_path)
    if not os.path.isfile(saved_path) or os.path.getsize(saved_path) <= 0:
        raise RuntimeError(f"save_document completed but file missing/empty: {saved_path}")

    state["stage"] = "close_after_save"
    close_saved_document(_raw, saved_path)

    state["stage"] = "reopen_document"
    _tool(_SERVER.open_document, file_path=saved_path, as_assembly=bool(is_assembly))

    state["stage"] = "verify_reopen"
    _vs, st = _verify_active_doc_matches(saved_path)
    _owned_path = saved_path
    state["saved_reloaded"] = True
    return build_summary, st.get("solidworks_version")


def _compact_meas_summary(analysis_doc: dict[str, Any] | None) -> dict[str, Any]:
    if not isinstance(analysis_doc, dict):
        return {}
    rec = analysis_doc.get("recipe") or {}
    mp = rec.get("mass_properties") or {}
    geo = rec.get("geometry") or {}
    bb = rec.get("bbox") or {}
    return {
        "volume_m3": mp.get("volume_m3"),
        "surface_area_m2": mp.get("surface_area_m2"),
        "density_kg_m3": mp.get("density_kg_m3"),
        "center_of_mass_m": mp.get("center_of_mass_m"),
        "bbox_min_m": bb.get("min"),
        "bbox_max_m": bb.get("max"),
        "bbox_basis": bb.get("basis"),
        "bbox_method": geo.get("bbox_method"),
        "topology": {k: geo.get(k) for k in ("bodies", "faces", "edges", "vertices")},
    }


def _baseline_from_doc_fallback(analysis_doc: dict[str, Any]) -> dict[str, Any]:
    return _PKG.extract_baseline_from_artifact(analysis_doc)


def _explicit_boss_directions(graph: dict) -> tuple[dict, list[str]]:
    """SW ReadExtrude omits false after normalizing boss direction to the datum."""
    result = copy.deepcopy(graph)
    restored = []
    for node in result["nodes"]:
        if (
            node.get("type") == "extrude"
            and node.get("operation") == "boss"
            and node.get("end") == "blind"
            and "reversed" not in node
        ):
            node["reversed"] = False
            restored.append(node["id"])
    return result, restored


def _read_midplane_depths(graph: dict, artifact: dict, doc: Any, path: str) -> tuple[dict, list]:
    """Recover SI values only from the same reloaded SW document, never the input IR."""
    import math

    if not same_document(doc.GetPathName, path):
        raise ValueError("SW precision readback document mismatch")
    nodes = [n for n in graph["nodes"] if n["type"] == "extrude"]
    features = [f for f in artifact["recipe"]["features"]["features"] if f.get("extrude")]
    if len(nodes) != len(features):
        raise ValueError("SW export has ambiguous feature correspondence")
    result = copy.deepcopy(graph)
    changes = []
    for node, feature in zip((n for n in result["nodes"] if n["type"] == "extrude"), features):
        spec = feature["extrude"]
        if node.get("end") != "mid_plane":
            continue
        if any(node.get(k) != spec.get(k) for k in ("operation", "depth", "end")):
            raise ValueError("SW recipe/IR extrusion mismatch")
        dims = feature.get("dimensions", [])
        if len(dims) != 1 or dims[0].get("value_si") != node["depth"]:
            continue
        name = dims[0]["name"].split("@")
        if len(name) != 3 or name[1] != feature["name"]:
            continue
        dim = doc.Parameter("@".join(name[:2]))
        depth = float(dim.SystemValue)
        delta = abs(depth - node["depth"])
        if not math.isfinite(depth) or depth <= 0 or delta > 5.00001e-7:
            raise ValueError("SW native depth outside the six-decimal rounding interval")
        if delta > 1e-14:
            changes.append(
                {
                    "node": node["id"],
                    "dimension": dims[0]["name"],
                    "rounded_m": node["depth"],
                    "native_m": depth,
                }
            )
            node["depth"] = depth
    return result, changes


def _pick_source_ir_and_baseline(
    input_graph: dict[str, Any],
    artifact: dict[str, Any] | None,
    analysis_doc: dict[str, Any] | None,
    save_analysis_error: str | None,
) -> tuple[dict[str, Any], str, dict[str, Any], str]:
    """Choose package IR + SW native measured baseline and honest ir_source_kind label."""
    art_ir = (artifact or {}).get("ir") if isinstance(artifact, dict) else None
    art_graph = art_ir.get("graph") if isinstance(art_ir, dict) else None
    if isinstance(art_graph, dict) and art_graph.get("nodes"):
        baseline = _PKG.extract_baseline_from_artifact(artifact)
        return art_graph, "save_analysis_artifact_ir", baseline, "sw_artifact_recipe"

    if artifact is not None:
        baseline = _PKG.extract_baseline_from_artifact(artifact)
        kind = (
            "submitted_ir_with_sw_measured_baseline"
            if not save_analysis_error
            else ("input_ir_with_sw_reloaded_measured_baseline")
        )
        return copy.deepcopy(input_graph), kind, baseline, "sw_artifact_recipe"

    baseline = _baseline_from_doc_fallback(analysis_doc or {})
    return (
        copy.deepcopy(input_graph),
        "input_ir_with_sw_reloaded_measured_baseline",
        baseline,
        "sw_reloaded_analyze_model_precision9",
    )


def _export_parts_packages(
    staged: list[dict[str, Any]],
    *,
    allowed_roots: list[str],
    sw_repo: str | Path,
    source_version: str,
) -> dict[str, Any]:
    """Group staged items by package_dir; ONE export call per dir so manifest isn't clobbered."""
    groups: dict[str, list[dict[str, Any]]] = {}
    for entry in staged:
        groups.setdefault(entry["package_dir"], []).append(entry)

    summary: dict[str, Any] = {}
    for pkg_dir, entries in groups.items():
        checked_dir = _check_output_path(pkg_dir, allowed_roots, sw_repo)
        used_keys: set[str] = set()
        parts_arg: list[dict[str, Any]] = []
        for entry in entries:
            req_key = entry.get("part_key") or entry.get("key") or entry.get("source_name")
            pkey = sanitize_package_part_key(req_key, fallback="part", used_keys=used_keys)
            entry["_requested_part_key"] = pkey
            parts_arg.append(
                {
                    "source_name": entry["source_name"],
                    "part_key": pkey,
                    "ir": entry["ir"],
                    "baseline": entry["baseline"],
                }
            )
        pkg_rec: dict[str, Any] = {"package_dir": checked_dir, "part_count": len(parts_arg)}
        try:
            pkg_rec["export_result"] = _PKG.export_crosscad_package(
                checked_dir, parts=parts_arg, source_version=source_version
            )
        except Exception as ex:
            pkg_rec["export_error"] = f"{type(ex).__name__}: {ex}"
        try:
            pkg_rec["verify_errors"] = _PKG.verify_crosscad_package(checked_dir)
        except Exception as ex:
            pkg_rec["verify_errors"] = [f"verify raised {type(ex).__name__}: {ex}"]

        manifest_path = os.path.join(checked_dir, "manifest.json")
        manifest = _load_json_file(manifest_path) if os.path.isfile(manifest_path) else {}
        m_parts = manifest.get("parts") if isinstance(manifest, dict) else []
        by_key = {
            p.get("part_key"): p
            for p in (m_parts or [])
            if isinstance(p, dict) and p.get("part_key")
        }
        pkg_rec["manifest_part_keys"] = sorted(by_key.keys())

        for entry in entries:
            res = entry["result"]
            req = entry["_requested_part_key"]
            m_item = by_key.get(req) or {}
            actual_key = m_item.get("part_key") or req
            ir_rel = m_item.get("ir_path") or m_item.get("file") or f"parts/{actual_key}.ir.json"
            bl_rel = m_item.get("baseline_path") or f"parts/{actual_key}.baseline.json"
            ir_full = os.path.join(checked_dir, ir_rel)
            bl_full = os.path.join(checked_dir, bl_rel)
            res["package_dir"] = checked_dir
            res["package_part_key"] = actual_key
            res["part_ir_path"] = ir_full if os.path.isfile(ir_full) else None
            res["part_ir_rel"] = ir_rel if os.path.isfile(ir_full) else None
            res["part_baseline_path"] = bl_full if os.path.isfile(bl_full) else None
            res["package_baseline"] = entry["baseline"]
            res["package_verify_errors"] = pkg_rec.get("verify_errors") or []
            pkg_ok = (
                not pkg_rec.get("export_error")
                and not res["package_verify_errors"]
                and res["part_ir_path"] is not None
            )
            res["package_export_status"] = "ok" if pkg_ok else "error"
            if not pkg_ok and res.get("status") == "ok":
                res["status"] = "package_error"
                res["package_error"] = (
                    pkg_rec.get("export_error") or "package integrity/paths check failed"
                )
        summary[checked_dir] = pkg_rec
    return summary


# ---------------------------------------------------------------------------
# Actions
# ---------------------------------------------------------------------------


def action_ensure_ready(cmd: dict[str, Any], **_: Any) -> dict[str, Any]:
    global _COM_READY_DONE
    _import_sw_modules(True)
    ready = _EXEC.ensure_ready()
    if isinstance(ready, dict) and ready.get("comAttached"):
        _COM_READY_DONE = True
        sv = ready.get("stateVersion")
        if sv is not None:
            _SERVER._state_version = int(sv)
    health_error = None
    health: dict[str, Any] = {}
    try:
        health = _EXEC.get_health()
    except Exception as ex:
        health_error = f"{type(ex).__name__}: {ex}"

    vs_state: dict[str, Any] = {}
    server_instance = health.get("server_instance") if isinstance(health, dict) else None
    try:
        vs = _SERVER._call_raw("verify_state", {"allow_empty": True})
        vs_state = (vs or {}).get("cadState") or {}
        server_instance = server_instance or (vs or {}).get("server_instance")
    except Exception as ex:
        vs_state = {"verify_state_error": f"{type(ex).__name__}: {ex}"}

    com_attached = bool(isinstance(ready, dict) and ready.get("comAttached"))
    sw_version = (
        vs_state.get("solidworks_version")
        or (ready or {}).get("swVersion")
        or (health or {}).get("swVersion")
        or (health or {}).get("solidworks_version")
    )
    ok = com_attached and health_error is None
    return {
        "action": "ensure_ready",
        "status": "ok" if ok else "error",
        "com_attached": com_attached,
        "comAttached": com_attached,
        "health_com_attached": (health or {}).get("comAttached"),
        "health_ok": health_error is None,
        "health_error": health_error,
        "sw_version": sw_version,
        "sw_launched": (ready or {}).get("swLaunched"),
        "execution_exe_path": os.environ.get("EXECUTION_EXE_PATH"),
        "execution_base_url": os.environ.get("EXECUTION_BASE_URL"),
        "server_instance": server_instance,
        "mechdog_adapter_version": getattr(_SERVER, "MECHDOG_VERSION", None),
        "active_document": vs_state.get("activeDocument"),
        "active_document_path": vs_state.get("activeDocumentPath"),
        "error": None
        if ok
        else (
            (ready or {}).get("launchError")
            or (ready or {}).get("ensureError")
            or health_error
            or "com_not_attached"
        ),
    }


def _build_source_item(
    item: dict[str, Any],
    *,
    cmd: dict[str, Any],
    allowed_roots: list[str],
    sw_repo: str | Path,
) -> dict[str, Any]:
    """Shared per-item native build/save/reload/measure/save_analysis flow."""
    t0 = time.monotonic()
    key = str(item.get("key") or item.get("case_name") or "")
    res: dict[str, Any] = {
        "key": key,
        "part_key": item.get("part_key") or key,
        "status": "error",
        "native_executed": False,
        "saved_reloaded": False,
        "failed_stage": None,
        "error": None,
    }
    state = {"native_executed": False, "saved_reloaded": False, "stage": "validate_input"}
    try:
        _ensure_com_ready_once()
        graph = item.get("ir_graph") or (
            item.get("ir") if isinstance(item.get("ir"), dict) else None
        )
        graph_path = item.get("graph_path")
        if graph is None and graph_path:
            raw_doc = _load_json_file(graph_path)
            graph, _kind = extract_graph_from_envelope(raw_doc)
            if graph is None and isinstance(raw_doc, dict) and raw_doc.get("nodes"):
                graph = raw_doc
        if graph is None:
            raise ValueError("Item requires ir_graph, ir, or a readable graph_path.")
        input_sha = _sha256_bytes(
            json.dumps(graph, sort_keys=True, ensure_ascii=False).encode("utf-8")
        )
        res["input_graph_sha256"] = input_sha
        file_sha_before = (
            _sha256_file(graph_path) if graph_path and os.path.isfile(graph_path) else None
        )
        res["input_file_sha256_before"] = file_sha_before

        saved_path = _check_output_path(
            item.get("saved_sldprt_path") or item.get("saved_path"),
            allowed_roots,
            sw_repo,
        )
        sketch_mode = str(item.get("sketch_mode") or cmd.get("sketch_mode") or "frozen")
        density = float(item.get("density_kg_m3") or cmd.get("density_kg_m3") or SW_DENSITY_KG_M3)
        run_sa = item.get("run_save_analysis", cmd.get("run_save_analysis", True))
        run_sa = bool(run_sa)

        build_summary, sw_v = _run_native_flow(
            state=state,
            graph=graph,
            graph_path=None,
            saved_path=saved_path,
            sketch_mode=sketch_mode,
            density_kg_m3=density,
            is_assembly=False,
            set_material=True,
        )
        res["build_summary"] = build_summary
        res["sw_version"] = sw_v
        res["native_executed"] = state["native_executed"]
        res["saved_reloaded"] = state["saved_reloaded"]
        res["sketch_frame_datum_fixes"] = state.get("sketch_frame_datum_fixes") or []
        res["saved_sldprt_path"] = saved_path

        state["stage"] = "measure_reloaded"
        sld_sha = _sha256_file(saved_path)
        sw_v2, analysis_doc = _measure_sw_part(os.path.basename(saved_path), saved_path, sld_sha, 9)
        sw_version = sw_v2 or sw_v
        res["sw_version"] = sw_version
        res["source_sldprt_sha256"] = sld_sha
        res["saved_part_sha256"] = sld_sha
        res["analysis_doc"] = analysis_doc
        res["sw_reloaded_summary"] = _compact_meas_summary(analysis_doc)

        artifact = None
        artifact_path = None
        save_analysis_error = None
        if run_sa:
            state["stage"] = "save_analysis"
            try:
                sa_summary = _tool(_SERVER.save_analysis, file_path=saved_path)
                res["save_analysis_summary"] = sa_summary
                artifact_path = _parse_artifact_path_from_summary(sa_summary, saved_path)
                if os.path.isfile(artifact_path):
                    artifact = _load_json_file(artifact_path)
                    res["artifact_path"] = artifact_path
                else:
                    save_analysis_error = (
                        f"save_analysis artifact not found on disk: {artifact_path}"
                    )
                    res["artifact_path"] = artifact_path
            except Exception as sa_ex:
                save_analysis_error = f"{type(sa_ex).__name__}: {sa_ex}"
                res["save_analysis_error"] = save_analysis_error
            res["save_analysis_error"] = save_analysis_error
            sha_after_sa = _sha256_file(saved_path)
            res["sldprt_sha256_after_save_analysis"] = sha_after_sa
            res["sldprt_unchanged_by_save_analysis"] = sha_after_sa == sld_sha

        if (
            res.get("artifact_path")
            and os.path.isfile(res["artifact_path"])
            and item.get("save_analysis_dir")
        ):
            copy_dir = _check_output_path(item["save_analysis_dir"], allowed_roots, sw_repo)
            os.makedirs(copy_dir, exist_ok=True)
            copied_to = os.path.join(copy_dir, os.path.basename(res["artifact_path"]))
            shutil.copy2(res["artifact_path"], copied_to)
            res["artifact_copy_path"] = copied_to

        res["input_file_sha256_after"] = (
            _sha256_file(graph_path) if graph_path and os.path.isfile(graph_path) else None
        )
        res["input_fixture_sha256_unchanged"] = (
            file_sha_before == res["input_file_sha256_after"]
            if file_sha_before is not None
            else True
        )

        state["stage"] = "select_ir_and_baseline"
        ir_export, ir_kind, pkg_baseline, bl_src = _pick_source_ir_and_baseline(
            graph, artifact, analysis_doc, save_analysis_error
        )
        if ir_kind == "save_analysis_artifact_ir":
            ir_export, res["explicit_boss_defaults"] = _explicit_boss_directions(ir_export)
        if ir_kind == "save_analysis_artifact_ir" and any(
            n.get("end") == "mid_plane" and n["type"] == "extrude" for n in ir_export["nodes"]
        ):
            try:
                import win32com.client

                app = win32com.client.GetActiveObject("SldWorks.Application")
                ir_export, res["native_depths"] = _read_midplane_depths(
                    ir_export, artifact, app.ActiveDoc, saved_path
                )
            except Exception as exc:
                res["depth_readback_error"] = str(exc)[:300]
        res["ir_source_kind"] = ir_kind
        res["baseline_source_kind"] = bl_src
        res["artifact_ir_verification"] = (
            ((artifact or {}).get("ir") or {}).get("verification")
            if isinstance((artifact or {}).get("ir"), dict)
            else None
        )
        res["export_ir"] = ir_export
        res["native_executed"] = state["native_executed"]
        res["saved_reloaded"] = state["saved_reloaded"]
        res["status"] = "ok"
        return {
            "result": res,
            "staged_meta": {
                "key": key,
                "part_key": item.get("part_key") or key,
                "source_name": item.get("source_name")
                or (os.path.splitext(os.path.basename(saved_path))[0] + ".SLDPRT"),
                "ir": ir_export,
                "baseline": pkg_baseline,
                "package_dir": item.get("package_dir") or cmd.get("package_dir"),
                "result": res,
            },
            "skip_package": bool(item.get("skip_package", cmd.get("skip_package", False))),
        }
    except Exception as ex:
        res["status"] = "error"
        res["native_executed"] = state["native_executed"]
        res["saved_reloaded"] = state["saved_reloaded"]
        res["failed_stage"] = state["stage"]
        res["error"] = f"{type(ex).__name__}: {ex}"
        res["error_traceback_tail"] = traceback.format_exc()[-1200:]
        res["elapsed_s"] = round(time.monotonic() - t0, 3)
        if res.get("saved_sldprt_path") is None:
            sp = item.get("saved_sldprt_path") or item.get("saved_path")
            if sp and os.path.isfile(str(sp)):
                res["saved_sldprt_path"] = str(sp)
        if res.get("saved_sldprt_path") and os.path.isfile(res["saved_sldprt_path"]):
            try:
                res["saved_part_sha256"] = _sha256_file(res["saved_sldprt_path"])
            except Exception:
                pass
        _finish_document()
        return {"result": res, "staged_meta": None, "skip_package": True}


def _finalize_source_action(
    cmd: dict[str, Any],
    raw_results: list[dict[str, Any]],
    allowed_roots: list[str],
    sw_repo: str | Path,
) -> dict[str, Any]:
    staged = []
    items_out = []
    sw_version = None
    for rr in raw_results:
        res = rr["result"]
        items_out.append(res)
        if res.get("sw_version") and not sw_version:
            sw_version = res["sw_version"]
        meta = rr.get("staged_meta")
        if meta and not rr.get("skip_package") and res.get("status") == "ok":
            if not meta.get("package_dir"):
                # Default: sibling package dir under the item's saved model folder (inside work root).
                meta["package_dir"] = os.path.join(
                    os.path.dirname(res["saved_sldprt_path"]), "crosscad_package"
                )
            staged.append(meta)
        elif meta and not rr.get("skip_package"):
            res["package_export_status"] = "skipped_build_or_reload_failed"

    default_pkg_dir = cmd.get("package_dir")
    if default_pkg_dir and not any(s.get("package_dir") for s in staged):
        for s in staged:
            s["package_dir"] = default_pkg_dir

    pkg_summary = {}
    if staged:
        pkg_summary = _export_parts_packages(
            staged,
            allowed_roots=allowed_roots,
            sw_repo=sw_repo,
            source_version=str(cmd.get("source_version") or sw_version or ""),
        )
    _finish_document()
    return {
        "status": "completed",
        "sw_version": sw_version,
        "items": items_out,
        "package_exports": pkg_summary,
    }


def action_build_and_export_sources(
    cmd: dict[str, Any], allowed_roots: list[str], sw_repo: str | Path
) -> dict[str, Any]:
    _import_sw_modules(True)
    items = cmd.get("items") or []
    t0_all = time.monotonic()
    raw_results: list[dict[str, Any]] = []
    for item in items:
        t_item = time.monotonic()
        out = _build_source_item(item, cmd=cmd, allowed_roots=allowed_roots, sw_repo=sw_repo)
        out["result"]["elapsed_s"] = round(time.monotonic() - t_item, 3)
        raw_results.append(out)
    out = _finalize_source_action(cmd, raw_results, allowed_roots, sw_repo)
    out["elapsed_s"] = round(time.monotonic() - t0_all, 3)
    out["action"] = "build_and_export_sources"
    return out


def action_analyze_real_ir_part(
    cmd: dict[str, Any], allowed_roots: list[str], sw_repo: str | Path
) -> dict[str, Any]:
    _import_sw_modules(True)
    items = cmd.get("items") or []
    raw_results: list[dict[str, Any]] = []
    for item in items:
        key = str(item.get("key") or item.get("source_name") or "")
        ir_json_path = item.get("ir_json_path") or item.get("ir_path")
        sha_before = None
        sha_after = None
        source_name = item.get("source_name")
        part_key = item.get("part_key") or key
        enriched_item = dict(item)
        try:
            if ir_json_path:
                raw_bytes = Path(ir_json_path).read_bytes()  # strictly read-only
                sha_before = _sha256_bytes(raw_bytes)
                env_doc = json.loads(raw_bytes.decode("utf-8-sig"))
                graph, env_kind = extract_graph_from_envelope(env_doc)
                sha_after_read = _sha256_file(ir_json_path)
                enriched_item["ir_graph"] = graph
                if not source_name and isinstance(env_doc, dict):
                    source_name = env_doc.get("source_name")
                if not source_name:
                    base = os.path.basename(str(ir_json_path))
                    source_name = base[: -len(".ir.json")] if base.endswith(".ir.json") else base
            else:
                graph = item.get("ir_graph") or item.get("ir")
                env_kind = "inline_ir_graph"
        except Exception as ex:
            rr_res = {
                "key": key,
                "status": "error",
                "native_executed": False,
                "saved_reloaded": False,
                "error": f"Failed reading .ir.json envelope: {type(ex).__name__}: {ex}",
            }
            raw_results.append({"result": rr_res, "staged_meta": None, "skip_package": True})
            continue

        if not source_name:
            source_name = f"{key}.SLDPRT"
        enriched_item["source_name"] = source_name
        enriched_item["part_key"] = part_key
        enriched_item.pop("_pre", None)
        if sha_after is None and ir_json_path:
            sha_after = sha_after_read
        out = _build_source_item(
            enriched_item, cmd=cmd, allowed_roots=allowed_roots, sw_repo=sw_repo
        )
        res = out["result"]
        res["part_key"] = part_key
        res["source_name"] = source_name
        res["source_ir_json_path"] = str(ir_json_path) if ir_json_path else None
        res["source_ir_json_sha256_before"] = sha_before
        res["source_ir_json_sha256_after"] = sha_after
        res["envelope_kind"] = env_kind
        if ir_json_path and os.path.isfile(str(ir_json_path)):
            sha_end = _sha256_file(ir_json_path)
            res["source_ir_json_sha256_end"] = sha_end
            res["source_sha256_unchanged"] = bool(
                sha_before == sha_after == sha_end and sha_before is not None
            )
        else:
            res["source_sha256_unchanged"] = True
        raw_results.append(out)

    out = _finalize_source_action(cmd, raw_results, allowed_roots, sw_repo)
    for res in out["items"]:
        res.pop("_finalized", None)
    out["action"] = "analyze_real_ir_part"
    out["all_source_ir_json_sha256_unchanged"] = all(
        bool(r.get("source_sha256_unchanged")) for r in out["items"]
    )
    return out


def action_build_graph_and_mode_b(
    cmd: dict[str, Any], allowed_roots: list[str], sw_repo: str | Path
) -> dict[str, Any]:
    _import_sw_modules(True)
    items = cmd.get("items") or []
    results: list[dict[str, Any]] = []
    sw_version_any = None

    for item in items:
        t0 = time.monotonic()
        case_id = str(item.get("case_name") or item.get("key") or "")
        res: dict[str, Any] = {
            "case_name": case_id,
            "key": item.get("key") or case_id,
            "status": "error",
            "native_executed": False,
            "saved_reloaded": False,
            "sw_version": None,
            "build_summary": None,
            "mode_b_summary": None,
            "mode_b_report": None,
            "reloaded_analysis_doc": None,
            "saved_part_sha256": None,
            "elapsed_s": None,
        }
        state = {"native_executed": False, "saved_reloaded": False, "stage": "init"}
        t0_wall = time.time()
        saved_path = item.get("saved_sldprt_path") or item.get("saved_path")
        try:
            _ensure_com_ready_once()
            state["stage"] = "load_graph"
            graph = item.get("graph")
            graph_path = item.get("graph_path")
            if graph is None and graph_path:
                doc = _load_json_file(graph_path)
                graph, _ = extract_graph_from_envelope(doc)
                if graph is None and isinstance(doc, dict) and doc.get("nodes"):
                    graph = doc
            if not isinstance(graph, dict):
                raise ValueError("Case requires graph dict or graph_path.")

            nodes = graph.get("nodes") or []
            is_assembly = (
                graph.get("document_type") == "assembly"
                or item.get("document_type") == "assembly"
                or any(
                    isinstance(n, dict) and n.get("type") in ("component", "mate") for n in nodes
                )
            )
            if not saved_path:
                raise ValueError("Case requires saved_sldprt_path (or saved_path).")
            saved_path = _check_output_path(saved_path, allowed_roots, sw_repo)
            res["saved_path"] = saved_path
            res["is_assembly"] = is_assembly

            mb_path = item.get("mode_b_baseline_path")
            report_path = item.get("report_path")
            if report_path:
                report_path = _check_output_path(report_path, allowed_roots, sw_repo)
                res["report_path"] = report_path

            sketch_mode = str(item.get("sketch_mode") or cmd.get("sketch_mode") or "frozen")
            density = float(
                item.get("density_kg_m3") or cmd.get("density_kg_m3") or SW_DENSITY_KG_M3
            )
            base_dir = item.get("base_dir") or cmd.get("base_dir")
            dmr = item.get("defer_mate_rebuild")

            state["stage"] = "submit_and_save_reopen"
            build_summary, sw_v = _run_native_flow(
                state=state,
                graph=graph,
                graph_path=None,
                saved_path=saved_path,
                sketch_mode=sketch_mode,
                density_kg_m3=density,
                is_assembly=is_assembly,
                base_dir=base_dir,
                defer_mate_rebuild=dmr,
                set_material=True,
            )
            res["build_summary"] = build_summary
            res["sw_version"] = sw_v
            res["native_executed"] = state["native_executed"]
            res["saved_reloaded"] = state["saved_reloaded"]
            res["sketch_frame_datum_fixes"] = state.get("sketch_frame_datum_fixes") or []
            if os.path.isfile(saved_path):
                res["saved_part_sha256"] = _sha256_file(saved_path)

            _vs_re, st_re = _verify_active_doc_matches(saved_path)
            res["active_document_path"] = st_re.get("activeDocumentPath")
            res["is_dirty_after_reopen"] = st_re.get("is_dirty")

            if is_assembly:
                state["stage"] = "measure_assembly"
                asm_meas = _measure_sw_assembly()
                res["assembly_measurement"] = asm_meas
                res["sw_version"] = asm_meas.get("sw_version") or res["sw_version"]
                res["mode_b_skipped_reason"] = "assembly_mode_b_part_validation_skipped"
                res["mode_b_report_written"] = False
                res["status"] = "ok"
            else:
                state["stage"] = "measure_reloaded_part"
                sld_sha = res.get("saved_part_sha256") or _sha256_file(saved_path)
                sw_v2, analysis_doc = _measure_sw_part(
                    os.path.basename(saved_path), saved_path, sld_sha, 9
                )
                res["sw_version"] = sw_v2 or res["sw_version"]
                res["reloaded_analysis_doc"] = analysis_doc
                res["reloaded_summary"] = _compact_meas_summary(analysis_doc)

                if mb_path:
                    state["stage"] = "validate_part_reconstruction"
                    mb_summary = _tool(
                        _SERVER.validate_part_reconstruction,
                        baseline_path=str(mb_path),
                        report_path=report_path or "",
                    )
                    res["mode_b_summary"] = mb_summary
                    mb_written = bool(report_path and os.path.isfile(report_path))
                    res["mode_b_report_written"] = mb_written
                    if mb_written:
                        try:
                            res["mode_b_report"] = _load_json_file(report_path)
                        except Exception as rp_ex:
                            res["mode_b_report_read_error"] = f"{type(rp_ex).__name__}: {rp_ex}"
                    res["status"] = "ok"
                else:
                    res["mode_b_skipped_reason"] = "no_mode_b_baseline_path_provided"
                    res["mode_b_report_written"] = False
                    res["status"] = "ok"
        except Exception as ex:
            res["status"] = "error"
            res["failed_stage"] = state["stage"]
            res["error"] = f"{type(ex).__name__}: {ex}"
            res["error_traceback_tail"] = traceback.format_exc()[-1500:]
            if report_path_safe(item.get("report_path"), allowed_roots, sw_repo):
                rp = str(Path(item["report_path"]).resolve())
                if os.path.isfile(rp) and os.path.getmtime(rp) >= t0_wall - 2:
                    try:
                        res["mode_b_report"] = _load_json_file(rp)
                    except Exception:
                        pass
        finally:
            res["native_executed"] = bool(state["native_executed"])
            res["saved_reloaded"] = bool(state["saved_reloaded"])
            if saved_path:
                try:
                    sp_abs = str(Path(saved_path).resolve())
                    if os.path.isfile(sp_abs) and not res.get("saved_part_sha256"):
                        res["saved_part_sha256"] = _sha256_file(sp_abs)
                except Exception:
                    pass
            if not res.get("sw_version"):
                try:
                    vs_q = _SERVER._call_raw("verify_state", {"allow_empty": True})
                    res["sw_version"] = ((vs_q or {}).get("cadState") or {}).get(
                        "solidworks_version"
                    )
                except Exception:
                    pass
            res["elapsed_s"] = round(time.monotonic() - t0, 3)
            _finish_document()
            if res.get("sw_version") and not sw_version_any:
                sw_version_any = res["sw_version"]
        results.append(res)

    return {
        "action": "build_graph_and_mode_b",
        "status": "completed",
        "sw_version": sw_version_any,
        "items": results,
    }


def report_path_safe(path: Any, allowed_roots: list[str], sw_repo: str | Path) -> bool:
    if not path:
        return False
    try:
        _check_output_path(str(path), allowed_roots, sw_repo)
        return True
    except Exception:
        return False


def action_export_analysis_ir_only(
    cmd: dict[str, Any], allowed_roots: list[str], sw_repo: str | Path
) -> dict[str, Any]:
    """Extract IR from an existing SW-built .SLDPRT via save_analysis (never input IR)."""
    _import_sw_modules(True)
    items = cmd.get("items") or []
    results: list[dict[str, Any]] = []
    staged: list[dict[str, Any]] = []
    sw_version_any = None

    for item in items:
        t0 = time.monotonic()
        key = str(item.get("key") or "")
        res: dict[str, Any] = {
            "key": key,
            "status": "error",
            "ir_graph": None,
            "part_ir_path": None,
            "part_baseline_path": None,
            "native_executed": False,
            "saved_reloaded": False,
            "elapsed_s": None,
        }
        try:
            sldprt_path = _check_output_path(item["sldprt_path"], allowed_roots, sw_repo)
            if not os.path.isfile(sldprt_path):
                raise FileNotFoundError(f"sldprt_path not found: {sldprt_path}")
            pkg_out_dir = item.get("pkg_out_dir") or item.get("package_dir")
            if not pkg_out_dir:
                raise ValueError("pkg_out_dir is required for export_analysis_ir_only.")
            pkg_out_dir = _check_output_path(pkg_out_dir, allowed_roots, sw_repo)
            res["sldprt_path"] = sldprt_path
            res["package_dir"] = pkg_out_dir
            source_name = item.get("source_name") or os.path.basename(sldprt_path)
            part_key = item.get("part_key") or key or os.path.splitext(source_name)[0]

            _ensure_com_ready_once()
            sha_before = _sha256_file(sldprt_path)
            res["source_sldprt_sha256_before"] = sha_before

            # Ensure file opened from disk (reloaded native SW state) and verify active doc.
            _finish_document()
            require_empty_session(_raw)
            _tool(_SERVER.open_document, file_path=sldprt_path, as_assembly=False)
            global _owned_path
            _vs0, st0 = _verify_active_doc_matches(sldprt_path)
            _owned_path = sldprt_path
            res["saved_reloaded"] = True
            sw_v = st0.get("solidworks_version")

            artifact = None
            artifact_path = None
            sa_error = None
            try:
                sa_summary = _tool(_SERVER.save_analysis, file_path=sldprt_path)
                res["save_analysis_summary"] = sa_summary
                artifact_path = _parse_artifact_path_from_summary(sa_summary, sldprt_path)
                if os.path.isfile(artifact_path):
                    artifact = _load_json_file(artifact_path)
                else:
                    sa_error = f"artifact missing on disk after save_analysis: {artifact_path}"
            except Exception as sa_ex:
                sa_error = f"{type(sa_ex).__name__}: {sa_ex}"
            res["artifact_path"] = artifact_path
            res["save_analysis_error"] = sa_error

            # Re-activate saved file and measure native SW baseline independently (precision=9).
            _tool(_SERVER.open_document, file_path=sldprt_path, as_assembly=False)
            _vs1, st1 = _verify_active_doc_matches(sldprt_path)
            sld_sha = _sha256_file(sldprt_path)
            sw_v2, analysis_doc = _measure_sw_part(
                os.path.basename(sldprt_path), sldprt_path, sld_sha, 9
            )
            sw_version_any = sw_version_any or sw_v2 or sw_v
            res["sw_version"] = sw_v2 or sw_v
            res["analysis_doc"] = analysis_doc
            res["sw_reloaded_summary"] = _compact_meas_summary(analysis_doc)
            res["native_executed"] = True  # save_analysis + measurement executed natively on SW

            baseline = (
                _PKG.extract_baseline_from_artifact(artifact)
                if artifact is not None
                else _baseline_from_doc_fallback(analysis_doc)
            )
            res["baseline"] = baseline
            res["baseline_source_kind"] = (
                "sw_artifact_recipe"
                if artifact is not None
                else "sw_reloaded_analyze_model_precision9"
            )

            ir_block = (artifact or {}).get("ir") if isinstance(artifact, dict) else None
            cand_graph = ir_block.get("graph") if isinstance(ir_block, dict) else None
            has_ir = isinstance(cand_graph, dict) and bool(cand_graph.get("nodes"))
            if has_ir:
                res["ir_graph"] = cand_graph
                res["ir_source_kind"] = "sw_save_analysis_ir_graph"
                res["ir_verification"] = (
                    ir_block.get("verification") if isinstance(ir_block, dict) else None
                )
                staged.append(
                    {
                        "result": res,
                        "source_name": source_name,
                        "part_key": part_key,
                        "ir": cand_graph,
                        "baseline": baseline,
                        "package_dir": pkg_out_dir,
                    }
                )
            else:
                res["ir_block_summary"] = (
                    {
                        "verification_status": (ir_block.get("verification") or {}).get("status"),
                        "verification_detail": (ir_block.get("verification") or {}).get("detail"),
                    }
                    if isinstance(ir_block, dict)
                    else {"ir_block": None}
                )
                if item.get("allow_decompose_fallback", False):
                    try:
                        _tool(_SERVER.open_document, file_path=sldprt_path, as_assembly=False)
                        _verify_active_doc_matches(sldprt_path)
                        dec_raw = _tool(
                            _SERVER.analyze_model,
                            analysis_type="decompose_25d",
                            name="",
                            precision=9,
                        )
                        dec_obj = json.loads(dec_raw) if isinstance(dec_raw, str) else dec_raw
                        draft = dec_obj.get("ir_draft") if isinstance(dec_obj, dict) else None
                        if isinstance(draft, dict) and draft.get("nodes"):
                            res["ir_graph"] = draft
                            res["ir_source_kind"] = "sw_decompose_25d_ir_draft"
                            res["decompose_meta"] = {
                                k: dec_obj.get(k)
                                for k in (
                                    "status",
                                    "warnings",
                                    "validation_errors",
                                    "body_count",
                                    "multibody",
                                    "source_face_count",
                                    "axis_coverage_ratio",
                                )
                                if k in dec_obj
                            }
                            staged.append(
                                {
                                    "result": res,
                                    "source_name": source_name,
                                    "part_key": part_key,
                                    "ir": draft,
                                    "baseline": baseline,
                                    "package_dir": pkg_out_dir,
                                }
                            )
                    except Exception as dec_ex:
                        res["decompose_25d_error"] = f"{type(dec_ex).__name__}: {dec_ex}"

            sha_end = _sha256_file(sldprt_path)
            res["source_sldprt_sha256_after"] = sha_end
            res["source_sha256_unchanged"] = sha_before == sha_end
            if not res.get("ir_graph"):
                res["status"] = "no_ir_graph"
            else:
                res["status"] = "ok"
        except Exception as ex:
            res["status"] = "error"
            res["error"] = f"{type(ex).__name__}: {ex}"
            res["error_traceback_tail"] = traceback.format_exc()[-1200:]
        finally:
            res["elapsed_s"] = round(time.monotonic() - t0, 3)
            _finish_document()
            results.append(res)

    exportable = [
        s
        for s in staged
        if s["result"].get("ir_graph") and s["result"].get("source_sha256_unchanged", True)
    ]
    exportable_ids = {id(s) for s in exportable}
    skipped_sha_bad = [s for s in staged if id(s) not in exportable_ids]
    for s in skipped_sha_bad:
        s["result"]["status"] = "source_sha256_changed"
        s["result"]["package_export_status"] = "skipped_source_sha_changed"
    pkg_summary = {}
    if exportable:
        pkg_summary = _export_parts_packages(
            exportable,
            allowed_roots=allowed_roots,
            sw_repo=sw_repo,
            source_version=str(cmd.get("source_version") or sw_version_any or ""),
        )
    for r in results:
        if r.get("ir_graph") and r.get("status") not in (
            "no_ir_graph",
            "error",
            "source_sha256_changed",
        ):
            r["status"] = "ok" if r.get("package_export_status") == "ok" else "package_error"

    return {
        "action": "export_analysis_ir_only",
        "status": "completed",
        "sw_version": sw_version_any,
        "items": results,
        "package_exports": pkg_summary,
    }


def _resolve_pkg_part_entry(item: dict[str, Any]) -> dict[str, Any]:
    entry: dict[str, Any] = {}
    if item.get("source_name"):
        entry["source_name"] = item["source_name"]
    if item.get("part_key"):
        entry["part_key"] = item["part_key"]
    ir = item.get("ir")
    if ir is None and item.get("ir_path"):
        doc = _load_json_file(item["ir_path"])
        g, _ = extract_graph_from_envelope(doc)
        ir = g if g is not None else doc
    if isinstance(ir, dict):
        entry["ir"] = ir
    if isinstance(item.get("baseline"), dict):
        entry["baseline"] = item["baseline"]
    elif item.get("baseline_path"):
        entry["baseline"] = _load_json_file(item["baseline_path"])
    if item.get("artifact_path"):
        entry["artifact_path"] = item["artifact_path"]
    return entry


def action_export_assembly_package(cmd: dict[str, Any], **kwargs: Any) -> dict[str, Any]:
    """Pure crosscad_package export (no SW COM calls needed)."""
    _import_sw_modules(False)
    allowed_roots = kwargs.get("allowed_roots") or [str(Path(os.getcwd()).resolve())]
    sw_repo = kwargs.get("sw_repo") or str(DEFAULT_SW_REPO)
    pkg_dir = _check_output_path(cmd["package_dir"], allowed_roots, sw_repo)

    out: dict[str, Any] = {"action": "export_assembly_package", "package_dir": pkg_dir}
    try:
        parts_arg = [_resolve_pkg_part_entry(p) for p in (cmd.get("parts") or [])]
        asm_arg = []
        for a in cmd.get("assemblies") or []:
            ea = _resolve_pkg_part_entry(a)
            if "part_key" in ea:
                ea["asm_key"] = ea.get("asm_key") or ea["part_key"]
            asm_arg.append(ea)
        kw: dict[str, Any] = {}
        if cmd.get("source_version"):
            kw["source_version"] = str(cmd["source_version"])
        if cmd.get("generator_version"):
            kw["generator_version"] = str(cmd["generator_version"])
        out["export_result"] = _PKG.export_crosscad_package(
            pkg_dir, parts=parts_arg, assemblies=asm_arg, **kw
        )
    except Exception as ex:
        out["status"] = "error"
        out["error"] = f"{type(ex).__name__}: {ex}"
        out["error_traceback_tail"] = traceback.format_exc()[-1200:]
        return out

    try:
        out["verify_errors"] = _PKG.verify_crosscad_package(pkg_dir)
    except Exception as ex:
        out["verify_errors"] = [f"verify raised {type(ex).__name__}: {ex}"]
    manifest_path = os.path.join(pkg_dir, "manifest.json")
    hashes_path = os.path.join(pkg_dir, "hashes.json")
    out["manifest"] = _load_json_file(manifest_path) if os.path.isfile(manifest_path) else None
    out["hashes"] = _load_json_file(hashes_path) if os.path.isfile(hashes_path) else {}
    out["status"] = "ok" if not out["verify_errors"] else "verify_failed"
    return out


ACTION_HANDLERS = {
    "ensure_ready": action_ensure_ready,
    "build_and_export_sources": action_build_and_export_sources,
    "analyze_real_ir_part": action_analyze_real_ir_part,
    "build_graph_and_mode_b": action_build_graph_and_mode_b,
    "export_analysis_ir_only": action_export_analysis_ir_only,
    "export_assembly_package": action_export_assembly_package,
}


def _normalize_batch(payload: Any) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    if isinstance(payload, dict) and isinstance(payload.get("commands"), list):
        return payload["commands"], payload
    if isinstance(payload, dict) and payload.get("action"):
        return [payload], payload
    if isinstance(payload, list):
        return payload, {}
    raise ValueError(
        "stdin JSON must be {'commands': [...]}, a single action dict, or a list of actions."
    )


def _batch_sw_version(results: list[dict[str, Any]]) -> str | None:
    for r in results:
        v = r.get("sw_version")
        if isinstance(v, str) and v.strip():
            return v
        for item in r.get("items") or []:
            if isinstance(item, dict) and isinstance(item.get("sw_version"), str):
                return item["sw_version"]
    return None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="P3 SW cross-CAD serial worker")
    parser.add_argument("--sw-repo", default=os.environ.get("P3_SW_REPO", str(DEFAULT_SW_REPO)))
    parser.add_argument(
        "--base-url", default=os.environ.get("EXECUTION_BASE_URL", DEFAULT_BASE_URL)
    )
    parser.add_argument("--exe", default=os.environ.get("EXECUTION_EXE_PATH", DEFAULT_EXE_PATH))
    parser.add_argument("--work-dir", default=os.environ.get("P3_SW_WORK_DIR") or os.getcwd())
    parser.add_argument("--self-check-imports", action="store_true")
    args = parser.parse_args(argv)

    sw_repo = Path(args.sw_repo).resolve()
    work_dir = Path(args.work_dir).resolve()
    work_dir.mkdir(parents=True, exist_ok=True)
    _prepare_sw_env(sw_repo, args.base_url, args.exe, work_dir)

    if args.self_check_imports:
        try:
            _import_sw_modules(True)
        except Exception as ex:
            print(json.dumps({"imports_ok": False, "error": f"{type(ex).__name__}: {ex}"}))
            return 1
        sys.__stdout__.write(json.dumps({"imports_ok": True}) + "\n")
        sys.__stdout__.flush()
        return 0

    raw_stdin = sys.stdin.read()
    try:
        payload = json.loads(raw_stdin)
        commands, batch_opts = _normalize_batch(payload)
    except Exception as ex:
        sys.__stdout__.write(
            MARKER + "\n" + json.dumps({"batch_status": "invalid_stdin", "error": str(ex)}) + "\n"
        )
        sys.__stdout__.flush()
        print(f"Invalid P3 SW worker stdin: {ex}", file=sys.stderr, flush=True)
        return 2

    try:
        need_server = any(
            isinstance(c, dict) and c.get("action") != "export_assembly_package" for c in commands
        )
        with contextlib.redirect_stdout(sys.stderr):
            _import_sw_modules(need_server)
    except Exception as ex:
        sys.__stdout__.write(
            MARKER
            + "\n"
            + json.dumps({"batch_status": "import_failed", "error": f"{type(ex).__name__}: {ex}"})
            + "\n"
        )
        sys.__stdout__.flush()
        return 2

    default_roots = [str(work_dir), str(Path(os.getcwd()).resolve())]
    req_roots = batch_opts.get("allowed_output_roots")
    allowed_roots = list(req_roots) if isinstance(req_roots, list) and req_roots else default_roots
    for r in default_roots:
        if r not in allowed_roots:
            allowed_roots.append(r)

    results: list[dict[str, Any]] = []
    t_batch = time.monotonic()
    with contextlib.redirect_stdout(sys.stderr):
        for idx, cmd in enumerate(commands):
            action = cmd.get("action") if isinstance(cmd, dict) else None
            handler = ACTION_HANDLERS.get(str(action))
            if handler is None:
                results.append(
                    {
                        "index": idx,
                        "action": action,
                        "status": "error",
                        "error": f"Unknown action: {action!r}; supported={sorted(ACTION_HANDLERS)}",
                    }
                )
                continue
            try:
                if action in (
                    "build_and_export_sources",
                    "analyze_real_ir_part",
                    "build_graph_and_mode_b",
                    "export_analysis_ir_only",
                ):
                    out = handler(cmd, allowed_roots=allowed_roots, sw_repo=sw_repo)
                elif action == "export_assembly_package":
                    out = handler(cmd, allowed_roots=allowed_roots, sw_repo=sw_repo)
                else:
                    out = handler(cmd)
                if isinstance(out, dict):
                    out.setdefault("index", idx)
                    out.setdefault("action", action)
                    results.append(out)
                else:
                    results.append({"index": idx, "action": action, "status": "ok", "value": out})
            except Exception as ex:
                _finish_document()
                results.append(
                    {
                        "index": idx,
                        "action": action,
                        "status": "error",
                        "error": f"{type(ex).__name__}: {ex}",
                        "traceback_tail": traceback.format_exc()[-1500:],
                    }
                )
        _finish_document()

    batch_out = {
        "batch_status": "completed",
        "sw_version": _batch_sw_version(results),
        "elapsed_s": round(time.monotonic() - t_batch, 3),
        "command_count": len(commands),
        "results": results,
    }
    sys.__stdout__.write(
        MARKER + "\n" + json.dumps(batch_out, ensure_ascii=False, default=str) + "\n"
    )
    sys.__stdout__.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
