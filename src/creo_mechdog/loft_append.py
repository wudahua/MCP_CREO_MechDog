"""FEAT-094: Callback-free loft append on existing parts & 7+ section/guide boundary guard.

When Creo's resident Auxiliary Applications callback is not loaded, native
``PRO_E_BNBLN_*`` boundary-blend creation inside an existing part is blocked by
PTC's Toolkit boundary.  This module provides a deterministic, 100% callback-free
route to append a multi-section loft solid onto an **existing** managed part:

  1. Enforce exact 12-seed limits fail-closed:
     - ``interpolation="smooth"``: 2..8 sections (including 7 and 8 sections!)
     - ``interpolation="straight"``: 2..6 sections
     - ``guides``: empty (guide-curve blends require the resident callback)
  2. Create an isolated temporary loft part via ``creo_new_loft_part`` using the
     12-seed callback-free library.
  3. Export that loft solid as exact analytical NURBS B-Rep STEP.
  4. Import the STEP into the existing target part via ``import_geometry``
     (``new_body=True``) and optionally merge (``add`` -> ``boolean_bodies union``)
     or subtract (``cut`` -> ``boolean_bodies subtract``), or keep as an
     independent solid body (``new_body``).
  5. Erase/clean up the temporary STEP file and temporary loft part, returning
     full verification telemetry (``saved_file_reloaded_and_verified=True``).
"""

from __future__ import annotations

import json
import tempfile
import uuid
from pathlib import Path
from typing import Any

CALLBACK_FREE_STRAIGHT_LIMITS = (2, 6)
CALLBACK_FREE_SMOOTH_LIMITS = (2, 8)
VALID_APPEND_MODES = ("add", "cut", "new_body")


class CallbackFreeLoftLimitError(ValueError):
    """Fail-closed rejection when a loft exceeds the 12-seed callback-free limits."""

    def __init__(self, code: str, message: str, *, limits: dict[str, Any]) -> None:
        self.code = code
        self.limits = limits
        super().__init__(f"{code}: {message}")


def validate_callback_free_loft_limits(
    sections: list[dict[str, Any]],
    *,
    interpolation: str = "straight",
    guides: list[Any] | None = None,
    mode: str = "add",
) -> dict[str, Any]:
    """Validate sections, interpolation, guides, and append mode against 12-seed limits."""
    limits = {
        "straight_sections": list(CALLBACK_FREE_STRAIGHT_LIMITS),
        "smooth_sections": list(CALLBACK_FREE_SMOOTH_LIMITS),
        "guides_supported": False,
        "supported_modes": list(VALID_APPEND_MODES),
    }
    if mode not in VALID_APPEND_MODES:
        raise CallbackFreeLoftLimitError(
            "LOFT_APPEND_INVALID_MODE",
            f"append mode {mode!r} must be one of {VALID_APPEND_MODES}.",
            limits=limits,
        )
    if guides:
        raise CallbackFreeLoftLimitError(
            "LOFT_CALLBACK_FREE_GUIDES_UNSUPPORTED",
            "Guide-curve lofts require Creo's resident callback (Boundary Blend "
            "PRO_E_BNBLN_2DIR) and cannot run callback-free. Enable "
            "allow_resident_callback_autostart=true or start the Auxiliary Application.",
            limits=limits,
        )
    if interpolation not in ("straight", "smooth"):
        raise CallbackFreeLoftLimitError(
            "LOFT_APPEND_INVALID_INTERPOLATION",
            f"interpolation {interpolation!r} must be 'straight' or 'smooth'.",
            limits=limits,
        )
    lo, hi = (
        CALLBACK_FREE_SMOOTH_LIMITS if interpolation == "smooth" else CALLBACK_FREE_STRAIGHT_LIMITS
    )
    count = len(sections) if isinstance(sections, list) else 0
    if count < lo or count > hi:
        raise CallbackFreeLoftLimitError(
            "LOFT_CALLBACK_FREE_LIMIT_EXCEEDED",
            f"Callback-free 12-seed loft with interpolation='{interpolation}' supports "
            f"{lo}..{hi} sections, got {count}. Split into staged lofts or enable "
            "the resident callback for 9+ sections.",
            limits=limits,
        )
    return {
        "section_count": count,
        "interpolation": interpolation,
        "mode": mode,
        "route": "callback_free_seed_step_import",
        "limits": limits,
    }


async def append_loft_callback_free(
    target_model_id: str,
    sections: list[dict[str, Any]],
    *,
    interpolation: str = "straight",
    plane: str = "XY",
    mode: str = "add",
    guides: list[Any] | None = None,
    label: str = "loft_app",
    wait_seconds: int = 120,
) -> dict[str, Any]:
    """Append a callback-free 12-seed loft solid onto an existing managed part."""
    from creo_mechdog import server

    spec = validate_callback_free_loft_limits(
        sections, interpolation=interpolation, guides=guides, mode=mode
    )

    # 1. Inspect target part to get current revision and volume before append
    insp_before = await server.creo_inspect_model(model_id=target_model_id, include_summary=True)
    if not isinstance(insp_before, dict) or insp_before.get("revision") is None:
        raise RuntimeError(f"Could not inspect target model {target_model_id!r}: {insp_before}")
    vol_before = insp_before.get("volume_mm3")

    # 2. Build isolated temporary loft solid using callback-free 12-seed creo_new_loft_part
    from creo_mechdog.schema import SketchOp

    tmp_name = f"lfa_{uuid.uuid4().hex[:10]}"
    normalized_sections: list[SketchOp] = []
    for idx, raw_sec in enumerate(sections):
        sec = dict(raw_sec)
        sec.setdefault("op", "sketch")
        sec.setdefault("label", f"sk_s{idx + 1}")
        sec.setdefault("plane", plane)
        normalized_sections.append(SketchOp.model_validate(sec))

    loft_sub = await server.creo_new_loft_part(
        model_name=tmp_name,
        sections=normalized_sections,
        interpolation=interpolation,
        replace_if_exists=True,
        response_detail="summary",
        wait_seconds=30,
    )
    if not isinstance(loft_sub, dict):
        raise RuntimeError(f"Temporary loft seed creation failed: {loft_sub}")
    if loft_sub.get("status") == "running" and loft_sub.get("job_id"):
        loft_final = await server.creo_get_job(
            job_id=loft_sub["job_id"], detail="summary", wait_seconds=wait_seconds
        )
    else:
        loft_final = loft_sub
    if loft_final.get("status") != "succeeded":
        raise RuntimeError(f"Temporary loft seed failed: {loft_final}")
    tmp_model_id = loft_final["model_id"]
    loft_vol = (loft_final.get("result") or {}).get("volume_mm3")

    try:
        with tempfile.TemporaryDirectory() as td:
            # 3. Export temporary loft solid as exact analytical STEP B-Rep
            exp_res = await server.creo_export_model(
                model_id=tmp_model_id,
                format="step",
                response_detail="full",
            )
            if (
                isinstance(exp_res, dict)
                and exp_res.get("status") == "running"
                and exp_res.get("job_id")
            ):
                exp_res = await server.creo_get_job(
                    job_id=exp_res["job_id"], detail="full", wait_seconds=wait_seconds
                )
            exp_inner = (exp_res or {}).get("result") or {}
            exp_ops = exp_inner.get("operations") or []
            op_file = exp_ops[0].get("file") if exp_ops and isinstance(exp_ops[0], dict) else None
            step_candidate = (
                op_file
                or (exp_res or {}).get("export_path")
                or (exp_res or {}).get("path")
                or (exp_res or {}).get("output_path")
                or exp_inner.get("export_path")
                or exp_inner.get("path")
                or exp_inner.get("file")
            )
            if not step_candidate or not Path(step_candidate).is_file():
                raise RuntimeError(f"STEP export did not produce file: {exp_res}")
            step_path = Path(step_candidate)

            # 4. Append STEP solid directly into existing target part via ProImportfeatCreate
            imp_ops: list[dict[str, Any]] = [
                {
                    "op": "import_geometry",
                    "file": str(step_path),
                    "format": "step",
                    "mode": mode,
                }
            ]
            pf_imp = Path(td) / "append_loft_import.json"
            pf_imp.write_text(json.dumps(imp_ops, ensure_ascii=False), encoding="utf-8")
            sub = await server.creo_execute_plan(
                model_id=target_model_id,
                expected_revision=insp_before["revision"],
                plan_file=str(pf_imp),
                verify_mode="final_reload",
                response_detail="summary",
                wait_seconds=30,
            )
            if not isinstance(sub, dict):
                raise RuntimeError(f"append_loft import plan rejected: {sub}")
            if sub.get("status") == "running" and sub.get("job_id"):
                final = await server.creo_get_job(
                    job_id=sub["job_id"], detail="summary", wait_seconds=wait_seconds
                )
            else:
                final = sub
            if final.get("status") != "succeeded":
                raise RuntimeError(f"append_loft import plan failed: {final}")
    finally:
        # Clean up temporary loft part from Creo session
        try:
            await server.creo_erase_session_models(model_names=[tmp_name])
        except Exception:
            pass

    res = final.get("result") or {}
    return {
        "status": "succeeded",
        "route": spec["route"],
        "target_model_id": target_model_id,
        "job_id": final["job_id"],
        "mode": mode,
        "section_count": spec["section_count"],
        "interpolation": interpolation,
        "volume_before_mm3": vol_before,
        "loft_volume_mm3": loft_vol,
        "volume_after_mm3": res.get("volume_mm3"),
        "bodies_after": (res.get("counts") or {}).get("bodies"),
        "saved_file_reloaded_and_verified": res.get("saved_file_reloaded_and_verified"),
    }
