"""Live Creo 10 acceptance for the 2026-12-10 feedback batch.

Covers the five native behaviours of
``docs/validation/2026-12-10-CREO-0.62.2-退化圆角与放样截面匹配能力缺口.md``:

1. BUG-268: a thin rounded-tip plate (2.54 mm thick, the blade-tip analogue)
   refuses a normal constant round of 2 x R1.27 on the two tip rims, and both
   the single-feature and sequential failures report
   ``failure_class=degenerate_full_round`` with the ``surface_type='full_round'``
   re-submission.
2. BUG-267: the same edge pair with ``surface_type='full_round'`` builds an
   active feature, removes the 2.54 mm tip band, drops the volume and reloads
   the saved file; the surface-triplet full round is checked on a second plate.
3. FEAT-132: an interrupted revolved rim refuses ``full_circle=true`` without a
   policy (BUG-232 regression) and succeeds with
   ``circle_policy='largest_arc'``, publishing the selected/total sweep.
4. FEAT-133: a three-decimal three-point arc sketch builds without an explicit
   ``geometry_tolerance_mm`` and reports ``tolerance_source='input_precision'``;
   the same sketch with an explicit 1e-5 mm cap is still refused.
5. BUG-269: a revolved body reports ``outline_vs_tessellation.state='consistent'``
   with the adaptive ``tolerance_basis``.

6. DEV-122: the live job manifest answers ``detail='summary'`` with
   volume/bbox/save-reload and no operations block, and
   ``sections=['component_bounds']`` on compact returns one world box per
   occurrence of a small two-part assembly.

Run after building ``build/creo_worker.exe`` and opening Creo 10:
    .\\.venv\\Scripts\\python.exe tools\\test_feedback1210_live.py
"""

from __future__ import annotations

import json
import math
import subprocess
import sys
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "src"))

from creo_mechdog import bridge  # noqa: E402
from creo_mechdog import generic_bridge as gb

TERMINAL = {"succeeded", "failed", "cancelled", "unknown_outcome", "aborted"}
BUILT = ROOT / "build" / "creo_worker.exe"
EXPLICIT_TOLERANCE_MM = 1e-5
TIP_RADIUS_MM = 10.0
TIP_CENTER_XY = (50.0, 10.0)
BLADE_THICKNESS_MM = 2.54
TIP_ROUND_MM = 1.27
EXPECTED_CASES = 13


def _git(*args: str) -> str:
    result = subprocess.run(
        ["git", *args], cwd=ROOT, capture_output=True, text=True, encoding="utf-8"
    )
    return result.stdout.strip()


def provenance() -> dict:
    import hashlib

    from tools.dev_check import source_hash
    from version import VERSION

    status = _git("status", "--porcelain")
    touched = (
        "version.py",
        "native/generic_round.cpp",
        "native/generic_dispatch.cpp",
        "native/geometry_selectors.cpp",
        "native/sketch_coordinates.cpp",
        "native/solid_bounds.h",
        "src/creo_mechdog/geometry_selectors.py",
        "src/creo_mechdog/geometry_deviation.py",
        "src/creo_mechdog/schemas/solid.py",
        "src/creo_mechdog/schemas/sketch.py",
    )
    digest = hashlib.sha256()
    for name in touched:
        path = ROOT / name
        if path.is_file():
            digest.update(name.encode("utf-8") + b"\0" + source_hash(path).encode("ascii") + b"\n")
    return {
        "version": VERSION,
        "commit": _git("rev-parse", "HEAD"),
        "dirty": bool(status),
        "changed_files": len(status.splitlines()),
        "source_fingerprint": digest.hexdigest(),
        "fingerprint_files": [name for name in touched if (ROOT / name).is_file()],
        "worker": {
            "path": str(BUILT),
            "mtime": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(BUILT.stat().st_mtime))
            if BUILT.is_file()
            else None,
        },
        "auto_start_creo": bool(
            (json.loads((ROOT / "config.json").read_text(encoding="utf-8-sig"))).get(
                "auto_start_creo"
            )
        ),
    }


def wait_job(job_id: str, timeout: float = 420.0) -> dict:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            record = bridge.get_job(job_id, detail="full")
        except (PermissionError, json.JSONDecodeError):
            time.sleep(0.2)
            continue
        if record.get("status") in TERMINAL:
            return record
        time.sleep(0.5)
    raise SystemExit(f"job {job_id} did not reach a terminal state in {timeout}s")


def submit(
    operations, *, model_id=None, model_name=None, expected_revision=None, model_type=None
) -> dict:
    kwargs = {}
    if model_type is not None:
        kwargs["model_type"] = model_type
    created = gb.submit(
        operations,
        model_id=model_id,
        model_name=model_name,
        expected_revision=expected_revision,
        **kwargs,
    )
    return {"created": created, "job": wait_job(created["job_id"])}


def revision(model_id: str) -> int:
    return int(gb.model_info(model_id).get("revision") or 0)


def volume(model_id: str) -> float | None:
    return (gb.inspect_model(model_id, detail="compact").get("inspection") or {}).get("volume_mm3")


def edges(model_id: str) -> list[dict]:
    page = gb.inspect_model(model_id, detail="full", section="edges", limit=200)
    return (page.get("data") or {}).get("edges") or []


def surfaces(model_id: str) -> list[dict]:
    page = gb.inspect_model(model_id, detail="full", section="surfaces", limit=200)
    return (page.get("data") or {}).get("surfaces") or []


def manifest(job: dict) -> dict:
    """The persisted job.json; full views page large results out of `result`."""
    job_id = job.get("job_id")
    return bridge.read_json(bridge.job_path(job_id) / "job.json") if job_id else {}


def ops(job: dict) -> list[dict]:
    result = job.get("result")
    if not isinstance(result, dict):
        result = manifest(job).get("result") or {}
    return result.get("operations") or []


def saved_reload(job: dict) -> bool | None:
    candidates = [job, job.get("result"), manifest(job).get("result")]
    for candidate in candidates:
        if isinstance(candidate, dict):
            value = candidate.get("saved_file_reloaded_and_verified")
            if isinstance(value, bool):
                return value
    return None


def message_text(job: dict) -> str:
    parts = [str(job.get("message") or "")]
    for op in ops(job):
        for key in ("error", "message"):
            if op.get(key):
                parts.append(str(op[key]))
        if isinstance(op.get("round_failure"), dict):
            parts.append(json.dumps(op["round_failure"], ensure_ascii=False))
        if isinstance(op.get("geometry_selector_diagnostic"), dict):
            parts.append(json.dumps(op["geometry_selector_diagnostic"], ensure_ascii=False))
    parts.append(str(job.get("native_log_tail") or "")[-4000:])
    return "\n".join(part for part in parts if part)


def blade_plan() -> list:
    """A 2.54 mm plate whose tip is a half cylinder of radius 10."""
    return [
        {
            "op": "sketch",
            "label": "sk_blade",
            "plane": "XY",
            "entities": [
                {"type": "line", "name": "base", "start": [0.0, 0.0], "end": [50.0, 0.0]},
                {
                    "type": "arc",
                    "name": "tip",
                    "three_points": [[50.0, 0.0], [60.0, 10.0], [50.0, 20.0]],
                },
                {"type": "line", "name": "top", "start": [50.0, 20.0], "end": [0.0, 20.0]},
                {"type": "line", "name": "left", "start": [0.0, 20.0], "end": [0.0, 0.0]},
            ],
        },
        {
            "op": "extrude",
            "label": "blade",
            "sketch": "sk_blade",
            "depth": BLADE_THICKNESS_MM,
            "mode": "add",
            "direction": "positive",
        },
    ]


def tip_rims(model_id: str) -> list[dict]:
    """The two circular rims of the tip band, ordered by z."""
    rims = [
        edge
        for edge in edges(model_id)
        if edge.get("arc")
        and abs(edge["arc"].get("radius", -1.0) - TIP_RADIUS_MM) < 0.05
        and abs(edge["arc"]["origin"][0] - TIP_CENTER_XY[0]) < 0.05
        and abs(edge["arc"]["origin"][1] - TIP_CENTER_XY[1]) < 0.05
    ]
    return sorted(rims, key=lambda edge: edge["arc"]["origin"][2])


def rim_selector(model_id: str) -> tuple[dict, dict]:
    """The interrupted x=10 rim group as a circle selector plus measured facts."""
    groups: dict = {}
    for edge in edges(model_id):
        arc = edge.get("arc")
        if not arc or abs(arc.get("radius", -1.0) - 10.0) > 0.05:
            continue
        key = (
            tuple(round(float(value), 3) for value in arc["origin"]),
            round(float(arc["radius"]), 3),
        )
        groups.setdefault(key, []).append((edge["id"], arc))
    candidates = [
        (key, items)
        for key, items in groups.items()
        if abs(key[0][0] - 10.0) < 0.05 and len(items) >= 1
    ]
    if len(candidates) != 1:
        raise SystemExit(f"expected one x=10 rim group, got {len(candidates)}")
    key, items = candidates[0]
    center = list(key[0])
    radius = key[1]
    arc = items[-1][1]
    v1, v2 = arc["v1"], arc["v2"]
    axis = [
        v1[1] * v2[2] - v1[2] * v2[1],
        v1[2] * v2[0] - v1[0] * v2[2],
        v1[0] * v2[1] - v1[1] * v2[0],
    ]
    length = math.sqrt(sum(component * component for component in axis))
    if length <= 1e-12:
        raise SystemExit("the rim report has no measured axis")
    axis = [component / length for component in axis]
    total_sweep = sum(
        (item["end_angle"] - item["start_angle"]) * 180.0 / math.pi for _, item in items
    )
    selector = {
        "kind": "geometry_selector",
        "target": "edge",
        "center_mm": center,
        "radius_mm": radius,
        "axis": axis,
        "full_circle": True,
        "tolerance_mm": 0.05,
    }
    facts = {
        "center_mm": center,
        "radius_mm": radius,
        "axis": axis,
        "edge_ids": [edge_id for edge_id, _ in items],
        "total_sweep_deg": total_sweep,
    }
    return selector, facts


def disk_with_notch_plan() -> list:
    return [
        {
            "op": "sketch",
            "label": "sk_disk",
            "plane": "XY",
            "entities": [
                {"type": "rectangle", "name": "disk", "min": [0.0, 0.0], "max": [10.0, 10.0]}
            ],
        },
        {
            "op": "datum_axis",
            "label": "x_axis",
            "references": [{"kind": "plane", "id": 4}, {"kind": "plane", "id": 6}],
        },
        {
            "op": "revolve",
            "label": "disk",
            "sketch": "sk_disk",
            "angle": 360.0,
            "mode": "add",
            "direction": "positive",
            "axis": {"kind": "datum_axis_feature", "label": "x_axis"},
        },
        {
            "op": "sketch",
            "label": "sk_notch",
            "plane": "XY",
            "entities": [
                {"type": "rectangle", "name": "notch", "min": [5.0, 9.5], "max": [12.0, 12.0]}
            ],
        },
        {
            "op": "extrude",
            "label": "notch",
            "sketch": "sk_notch",
            "depth": 4.0,
            "mode": "cut",
            "direction": "symmetric",
        },
    ]


def revolved_cylinder_plan() -> list:
    return [
        {
            "op": "sketch",
            "label": "sk_cyl",
            "plane": "XY",
            "entities": [
                {"type": "rectangle", "name": "cyl", "min": [0.0, 0.0], "max": [10.0, 10.0]}
            ],
        },
        {
            "op": "datum_axis",
            "label": "x_axis",
            "references": [{"kind": "plane", "id": 4}, {"kind": "plane", "id": 6}],
        },
        {
            "op": "revolve",
            "label": "cyl",
            "sketch": "sk_cyl",
            "angle": 360.0,
            "mode": "add",
            "direction": "positive",
            "axis": {"kind": "datum_axis_feature", "label": "x_axis"},
        },
    ]


def three_decimal_arc_plan() -> list:
    return [
        {
            "op": "sketch",
            "label": "sk_d",
            "plane": "XY",
            "entities": [
                {"type": "line", "name": "base", "start": [-10.239, 5.08], "end": [10.239, 5.08]},
                {
                    "type": "arc",
                    "name": "cap",
                    "three_points": [[10.239, 5.08], [0.0, 11.43], [-10.239, 5.08]],
                },
            ],
        },
        {
            "op": "extrude",
            "label": "d_body",
            "sketch": "sk_d",
            "depth": 10.0,
            "mode": "add",
            "direction": "positive",
        },
    ]


class Recorder:
    def __init__(self) -> None:
        self.cases: list[dict] = []

    def case(self, name: str, checks: list[dict], evidence: dict) -> dict:
        problems = [check["name"] for check in checks if check["passed"] is not True]
        entry = {
            "case": name,
            "passed": not problems,
            "problems": problems,
            "checks": checks,
            "evidence": evidence,
        }
        self.cases.append(entry)
        print(
            f"[{'PASS' if entry['passed'] else 'FAIL'}] {name}"
            + (f" -> {problems}" if problems else ""),
            flush=True,
        )
        return entry


def check(name: str, condition: bool, detail=None) -> dict:
    return {"name": name, "passed": bool(condition), "detail": detail}


def run_blade(recorder: Recorder, suffix: str) -> None:
    created = submit(blade_plan(), model_name=f"fb1210_blade_{suffix}")
    model_id = created["created"]["model_id"]
    base_status = created["job"].get("status")
    base_volume = volume(model_id)
    rims = tip_rims(model_id)
    recorder.case(
        "blade_base",
        [
            check("base_built", base_status == "succeeded", base_status),
            check("base_saved_reload", saved_reload(created["job"]) is True),
            check("two_tip_rims", len(rims) == 2, [r["id"] for r in rims]),
        ],
        {
            "model_id": model_id,
            "model_name": f"fb1210_blade_{suffix}",
            "status": base_status,
            "volume_mm3": base_volume,
            "tip_rim_ids": [rim["id"] for rim in rims],
        },
    )
    if len(rims) != 2:
        return
    pair = [{"kind": "edge", "id": rims[0]["id"]}, {"kind": "edge", "id": rims[-1]["id"]}]
    pair_ids = [rims[0]["id"], rims[-1]["id"]]

    single = submit(
        [
            {
                "op": "round",
                "label": "r_tip_single",
                "size": TIP_ROUND_MM,
                "references": [{"edge": pair[0]}, {"edge": pair[1]}],
            }
        ],
        model_id=model_id,
        expected_revision=revision(model_id),
    )
    single_text = message_text(single["job"])
    recorder.case(
        "degenerate_single_feature",
        [
            check(
                "job_failed", single["job"].get("status") == "failed", single["job"].get("status")
            ),
            check("degenerate_class", "degenerate_full_round" in single_text),
            check("full_round_recipe", "surface_type='full_round'" in single_text),
            check("pair_distance", "2.54 mm apart" in single_text, "2 x 1.27 = 2.54"),
            check(
                "both_edge_ids_named",
                all(str(edge_id) in single_text for edge_id in pair_ids),
                pair_ids,
            ),
            check(
                "no_sequential_loop",
                "retry with reference_mode='sequential'" not in single_text,
            ),
            check("volume_unchanged", volume(model_id) == base_volume),
            check("no_saved_reload_on_failure", saved_reload(single["job"]) is not True),
        ],
        {
            "model_id": model_id,
            "edge_pair": pair,
            "job_id": single["created"]["job_id"],
            "status": single["job"].get("status"),
            "message": single_text[:2500],
            "round_failure": (ops(single["job"]) or [{}])[0].get("round_failure"),
            "volume_after_mm3": volume(model_id),
        },
    )

    rims = tip_rims(model_id)
    if len(rims) == 2:
        pair = [{"kind": "edge", "id": rims[0]["id"]}, {"kind": "edge", "id": rims[-1]["id"]}]
        pair_ids = [rims[0]["id"], rims[-1]["id"]]
    sequential = submit(
        [
            {
                "op": "round",
                "label": "r_tip_seq",
                "size": TIP_ROUND_MM,
                "reference_mode": "sequential",
                "references": [{"edge": pair[0]}, {"edge": pair[1]}],
            }
        ],
        model_id=model_id,
        expected_revision=revision(model_id),
    )
    sequential_text = message_text(sequential["job"])
    recorder.case(
        "degenerate_sequential",
        [
            check(
                "job_failed",
                sequential["job"].get("status") == "failed",
                sequential["job"].get("status"),
            ),
            check("failure_class", "failure_class=degenerate_full_round" in sequential_text),
            check("full_round_recipe", "surface_type='full_round'" in sequential_text),
            check(
                "both_edge_ids_named",
                all(str(edge_id) in sequential_text for edge_id in pair_ids),
                pair_ids,
            ),
            check("volume_unchanged", volume(model_id) == base_volume),
        ],
        {
            "model_id": model_id,
            "edge_pair": pair,
            "job_id": sequential["created"]["job_id"],
            "status": sequential["job"].get("status"),
            "message": sequential_text[:2500],
            "round_failure": (ops(sequential["job"]) or [{}])[0].get("round_failure"),
            "volume_after_mm3": volume(model_id),
        },
    )

    rims = tip_rims(model_id)
    if len(rims) != 2:
        recorder.case(
            "full_round_tip",
            [check("tip_rims_still_present", False, [rim["id"] for rim in rims])],
            {"model_id": model_id},
        )
        return
    pair = [{"kind": "edge", "id": rims[0]["id"]}, {"kind": "edge", "id": rims[-1]["id"]}]
    full = submit(
        [
            {
                "op": "round",
                "label": "r_tip_full",
                "surface_type": "full_round",
                "references": [{"edges": pair}],
            }
        ],
        model_id=model_id,
        expected_revision=revision(model_id),
    )
    full_op = (ops(full["job"]) or [{}])[0]
    full_volume = volume(model_id)
    band_after = [
        surface
        for surface in surfaces(model_id)
        if surface.get("type") == 36
        and abs(surface.get("area_mm2", 0.0) - math.pi * 10.0 * BLADE_THICKNESS_MM) < 1.0
        and (surface.get("bbox") or [[0, 0, 0]])[1][0] > 59.5
    ]
    recorder.case(
        "full_round_tip",
        [
            check(
                "job_succeeded", full["job"].get("status") == "succeeded", full["job"].get("status")
            ),
            check("surface_type_receipt", full_op.get("surface_type") == "full_round"),
            check("round_kind_receipt", full_op.get("round_kind") == "full"),
            check(
                "volume_dropped",
                isinstance(full_volume, float)
                and isinstance(base_volume, float)
                and full_volume < base_volume - 10.0,
                [base_volume, full_volume],
            ),
            check("tip_band_removed", not band_after, band_after),
            check("saved_reload", saved_reload(full["job"]) is True),
        ],
        {
            "model_id": model_id,
            "edge_pair": pair,
            "job_id": full["created"]["job_id"],
            "status": full["job"].get("status"),
            "operation": full_op,
            "volume_before_mm3": base_volume,
            "volume_after_mm3": full_volume,
            "tip_band_after": band_after,
        },
    )

    summary = bridge.get_job(full["created"]["job_id"], detail="summary")
    summary_result = summary.get("result") or {}
    recorder.case(
        "summary_detail",
        [
            check("detail_label", summary.get("detail") == "summary"),
            check("no_operations", "operations" not in summary_result),
            check(
                "volume_present",
                abs(float(summary_result.get("volume_mm3") or -1.0) - float(full_volume or -2.0))
                < 1e-6,
                summary_result.get("volume_mm3"),
            ),
            check(
                "bounding_box_present",
                isinstance(summary_result.get("bounding_box_mm"), dict),
            ),
            check(
                "saved_reload_present",
                summary_result.get("saved_file_reloaded_and_verified") is True,
            ),
        ],
        {"job_id": full["created"]["job_id"], "summary": summary},
    )


def run_rim(recorder: Recorder, suffix: str) -> None:
    created = submit(disk_with_notch_plan(), model_name=f"fb1210_rim_{suffix}")
    model_id = created["created"]["model_id"]
    base_status = created["job"].get("status")
    base_volume = volume(model_id)
    selector, facts = rim_selector(model_id)
    recorder.case(
        "rim_base",
        [
            check("base_built", base_status == "succeeded", base_status),
            check("base_saved_reload", saved_reload(created["job"]) is True),
            check(
                "rim_interrupted",
                300.0 <= facts["total_sweep_deg"] < 359.0,
                facts["total_sweep_deg"],
            ),
        ],
        {
            "model_id": model_id,
            "model_name": f"fb1210_rim_{suffix}",
            "status": base_status,
            "volume_mm3": base_volume,
            **facts,
        },
    )

    strict = submit(
        [
            {
                "op": "round",
                "label": "r_rim_strict",
                "size": 1.0,
                "references": [{"edge": {**selector, "full_circle": True}}],
            }
        ],
        model_id=model_id,
        expected_revision=revision(model_id),
    )
    strict_text = message_text(strict["job"])
    recorder.case(
        "partial_circle_strict_refusal",
        [
            check(
                "job_failed", strict["job"].get("status") == "failed", strict["job"].get("status")
            ),
            check("partial_named", "found only partial arc(s)" in strict_text),
            check("sweep_reported", "total_sweep_deg" in strict_text),
            check("volume_unchanged", volume(model_id) == base_volume),
        ],
        {
            "model_id": model_id,
            "job_id": strict["created"]["job_id"],
            "status": strict["job"].get("status"),
            "message": strict_text[:2000],
            "diagnostic": (ops(strict["job"]) or [{}])[0].get("geometry_selector_diagnostic"),
        },
    )

    largest = submit(
        [
            {
                "op": "round",
                "label": "r_rim_largest",
                "size": 1.0,
                "references": [{"edge": {**selector, "circle_policy": "largest_arc"}}],
            }
        ],
        model_id=model_id,
        expected_revision=revision(model_id),
    )
    largest_op = (ops(largest["job"]) or [{}])[0]
    resolution = largest_op.get("geometry_selector_resolution") or {}
    largest_volume = volume(model_id)
    recorder.case(
        "largest_arc",
        [
            check(
                "job_succeeded",
                largest["job"].get("status") == "succeeded",
                largest["job"].get("status"),
            ),
            check("policy_receipt", resolution.get("circle_policy") == "largest_arc"),
            check("partial_receipt", resolution.get("partial_circle") == "interrupted"),
            check(
                "selected_is_largest",
                isinstance(resolution.get("selected_sweep_deg"), (int, float))
                and isinstance(resolution.get("total_sweep_deg"), (int, float))
                and resolution["selected_sweep_deg"] * 2.0 >= resolution["total_sweep_deg"] - 1e-6,
                [resolution.get("selected_sweep_deg"), resolution.get("total_sweep_deg")],
            ),
            check(
                "matched_a_measured_arc",
                resolution.get("matched_geometry_id") in facts["edge_ids"],
                [resolution.get("matched_geometry_id"), facts["edge_ids"]],
            ),
            check(
                "volume_dropped",
                isinstance(largest_volume, float) and largest_volume < base_volume - 1.0,
                [base_volume, largest_volume],
            ),
            check("saved_reload", saved_reload(largest["job"]) is True),
        ],
        {
            "model_id": model_id,
            "job_id": largest["created"]["job_id"],
            "status": largest["job"].get("status"),
            "operation": largest_op,
            "volume_before_mm3": base_volume,
            "volume_after_mm3": largest_volume,
        },
    )


def run_arc(recorder: Recorder, suffix: str) -> None:
    created = submit(three_decimal_arc_plan(), model_name=f"fb1210_arc_{suffix}")
    model_id = created["created"]["model_id"]
    sketch_op = (ops(created["job"]) or [{}])[0]
    deviation = sketch_op.get("geometry_deviation") or {}
    recorder.case(
        "input_precision",
        [
            check(
                "job_succeeded",
                created["job"].get("status") == "succeeded",
                created["job"].get("status"),
            ),
            check(
                "tolerance_source",
                deviation.get("tolerance_source") == "input_precision",
                deviation.get("tolerance_source"),
            ),
            check(
                "threshold_is_five_e_minus_four",
                abs(float(deviation.get("warning_threshold_mm") or 0.0) - 5e-4) < 1e-12,
                deviation.get("warning_threshold_mm"),
            ),
            check(
                "deviation_would_fail_default",
                float(deviation.get("max_deviation_mm") or 0.0) > EXPLICIT_TOLERANCE_MM,
                deviation.get("max_deviation_mm"),
            ),
            check(
                "deviation_within_derived",
                float(deviation.get("max_deviation_mm") or 9.0) <= 5e-4,
                deviation.get("max_deviation_mm"),
            ),
            check("saved_reload", saved_reload(created["job"]) is True),
        ],
        {
            "model_id": model_id,
            "job_id": created["created"]["job_id"],
            "status": created["job"].get("status"),
            "geometry_deviation": deviation,
            "volume_mm3": volume(model_id),
        },
    )

    explicit = submit(
        [
            {
                **three_decimal_arc_plan()[0],
                "geometry_tolerance_mm": EXPLICIT_TOLERANCE_MM,
            },
            three_decimal_arc_plan()[1],
        ],
        model_name=f"fb1210_arc_strict_{suffix}",
    )
    explicit_text = message_text(explicit["job"])
    recorder.case(
        "explicit_tolerance_still_refuses",
        [
            check(
                "job_failed",
                explicit["job"].get("status") == "failed",
                explicit["job"].get("status"),
            ),
            check(
                "deviation_reported",
                "maximum deviation" in explicit_text or "deviation" in explicit_text,
            ),
            check(
                "tolerance_named",
                "1e-05" in explicit_text or "1e-5" in explicit_text,
                explicit_text[:1200],
            ),
        ],
        {
            "model_id": explicit["created"]["model_id"],
            "job_id": explicit["created"]["job_id"],
            "status": explicit["job"].get("status"),
            "message": explicit_text[:2000],
        },
    )


def run_outline(recorder: Recorder, suffix: str) -> None:
    created = submit(revolved_cylinder_plan(), model_name=f"fb1210_cyl_{suffix}")
    model_id = created["created"]["model_id"]
    inspection = gb.inspect_model(model_id, detail="full").get("inspection") or {}
    outline = inspection.get("outline_vs_tessellation") or {}
    box = inspection.get("bounding_box_status") or {}
    recorder.case(
        "outline_tolerance",
        [
            check(
                "job_succeeded",
                created["job"].get("status") == "succeeded",
                created["job"].get("status"),
            ),
            check("outline_consistent", outline.get("state") == "consistent", outline.get("state")),
            check(
                "tolerance_basis",
                isinstance(outline.get("tolerance_basis"), str)
                and "target_chord_height_mm" in outline["tolerance_basis"],
                outline.get("tolerance_basis"),
            ),
            check(
                "tolerance_floor",
                isinstance(outline.get("tolerance_mm"), (int, float))
                and outline["tolerance_mm"] >= 0.05 - 1e-12,
                outline.get("tolerance_mm"),
            ),
            check(
                "chord_height_published",
                isinstance(box.get("target_chord_height_mm"), (int, float)),
                box.get("target_chord_height_mm"),
            ),
            check(
                "max_delta_below_tolerance",
                isinstance(outline.get("max_delta_mm"), (int, float))
                and isinstance(outline.get("tolerance_mm"), (int, float))
                and outline["max_delta_mm"] <= outline["tolerance_mm"],
                [outline.get("max_delta_mm"), outline.get("tolerance_mm")],
            ),
        ],
        {"model_id": model_id, "inspection": inspection},
    )


def run_surface_triplet(recorder: Recorder, suffix: str) -> None:
    created = submit(blade_plan(), model_name=f"fb1210_surf_{suffix}")
    model_id = created["created"]["model_id"]
    base_volume = volume(model_id)
    faces = surfaces(model_id)
    bottom = [
        face
        for face in faces
        if face.get("type") == 34
        and face.get("bbox")
        and abs(face["bbox"][0][2]) < 0.01
        and abs(face["bbox"][1][2]) < 0.01
        and face.get("area_mm2", 0.0) > 1000.0
    ]
    top = [
        face
        for face in faces
        if face.get("type") == 34
        and face.get("bbox")
        and abs(face["bbox"][0][2] - BLADE_THICKNESS_MM) < 0.01
        and abs(face["bbox"][1][2] - BLADE_THICKNESS_MM) < 0.01
        and face.get("area_mm2", 0.0) > 1000.0
    ]
    bands = [
        face
        for face in faces
        if face.get("type") == 36
        and abs(face.get("area_mm2", 0.0) - math.pi * TIP_RADIUS_MM * BLADE_THICKNESS_MM) < 0.5
    ]
    checks = [
        check("base_built", created["job"].get("status") == "succeeded"),
        check("two_plate_faces", len(bottom) == 1 and len(top) == 1, [len(bottom), len(top)]),
        check("one_tip_band", len(bands) == 1, [face.get("id") for face in bands]),
    ]
    evidence = {
        "model_id": model_id,
        "model_name": f"fb1210_surf_{suffix}",
        "status": created["job"].get("status"),
        "volume_before_mm3": base_volume,
        "faces": {
            "bottom": bottom[0]["id"] if bottom else None,
            "top": top[0]["id"] if top else None,
            "band": bands[0]["id"] if bands else None,
        },
    }
    if len(bottom) == 1 and len(top) == 1 and len(bands) == 1:
        triplet = [
            {"kind": "surface", "id": bottom[0]["id"]},
            {"kind": "surface", "id": top[0]["id"]},
            {"kind": "surface", "id": bands[0]["id"]},
        ]
        full = submit(
            [
                {
                    "op": "round",
                    "label": "r_surface_full",
                    "surface_type": "full_round",
                    "references": [{"surfaces": triplet}],
                }
            ],
            model_id=model_id,
            expected_revision=revision(model_id),
        )
        full_op = (ops(full["job"]) or [{}])[0]
        after_volume = volume(model_id)
        band_after = [
            face
            for face in surfaces(model_id)
            if face.get("type") == 36
            and abs(face.get("area_mm2", 0.0) - math.pi * TIP_RADIUS_MM * BLADE_THICKNESS_MM) < 0.5
        ]
        checks.extend(
            [
                check(
                    "job_succeeded",
                    full["job"].get("status") == "succeeded",
                    full["job"].get("status"),
                ),
                check("surface_type_receipt", full_op.get("surface_type") == "full_round"),
                check("round_kind_receipt", full_op.get("round_kind") == "full"),
                check("feature_active", (full_op.get("feature_id") or 0) > 0),
                check(
                    "volume_dropped",
                    isinstance(after_volume, float)
                    and isinstance(base_volume, float)
                    and after_volume < base_volume - 10.0,
                    [base_volume, after_volume],
                ),
                check("tip_band_removed", not band_after, band_after),
                check("saved_reload", saved_reload(full["job"]) is True),
            ]
        )
        evidence.update(
            {
                "job_id": full["created"]["job_id"],
                "status": full["job"].get("status"),
                "surfaces": triplet,
                "operation": full_op,
                "volume_after_mm3": after_volume,
                "tip_band_after": band_after,
            }
        )
    recorder.case("full_round_surface_triplet", checks, evidence)


def block_plan(size: list[float], depth: float) -> list:
    return [
        {
            "op": "sketch",
            "label": "sk_block",
            "plane": "XY",
            "entities": [
                {
                    "type": "rectangle",
                    "name": "outline",
                    "min": [-size[0] / 2.0, -size[1] / 2.0],
                    "max": [size[0] / 2.0, size[1] / 2.0],
                }
            ],
        },
        {"op": "extrude", "label": "block", "sketch": "sk_block", "depth": depth},
    ]


def run_component_bounds(recorder: Recorder, suffix: str) -> None:
    part_a = submit(block_plan([40.0, 30.0], 6.0), model_name=f"fb1210_cb_a_{suffix}")
    part_b = submit(block_plan([10.0, 10.0], 20.0), model_name=f"fb1210_cb_b_{suffix}")
    assembly = submit(
        [
            {
                "op": "assemble_component",
                "label": "plate_a",
                "source_model_id": part_a["created"]["model_id"],
                "translation": [0.0, 0.0, 0.0],
                "placement": "fixed",
            },
            {
                "op": "assemble_component",
                "label": "plate_b",
                "source_model_id": part_b["created"]["model_id"],
                "translation": [50.0, 0.0, 0.0],
                "placement": "fixed",
            },
        ],
        model_name=f"fb1210_cb_asm_{suffix}",
        model_type="assembly",
    )
    view = bridge.get_job(
        assembly["created"]["job_id"], detail="compact", sections=["component_bounds"]
    )
    result = view.get("result") or {}
    block = result.get("component_bounds") or {}
    items = block.get("items") or []
    measured = [
        item.get("bounding_box_mm")
        for item in items
        if isinstance(item.get("bounding_box_mm"), dict)
    ]
    full_page = gb.inspect_model(
        assembly["created"]["model_id"], detail="full", section="component_bounds", limit=50
    )
    full_section = (full_page.get("data") or {}).get("component_bounds")
    full_items = full_section.get("items") if isinstance(full_section, dict) else full_section
    full_block = full_section if isinstance(full_section, dict) else {"items": full_items or []}
    full_boxes = [
        item.get("bounding_box_mm")
        for item in (full_items or [])
        if isinstance(item.get("bounding_box_mm"), dict)
    ]

    def box_key(box) -> tuple:
        return tuple(
            round(float(value), 6) for value in (box.get("min") or []) + (box.get("max") or [])
        )

    expected = [
        ([-20.0, -15.0, 0.0], [20.0, 15.0, 6.0]),
        ([45.0, -5.0, 0.0], [55.0, 5.0, 20.0]),
    ]

    def box_matches(wanted, tolerance: float = 0.02) -> bool:
        for box in measured:
            lo, hi = box.get("min") or [], box.get("max") or []
            if len(lo) != 3 or len(hi) != 3:
                continue
            if (
                max(abs(lo[axis] - wanted[0][axis]) for axis in range(3)) <= tolerance
                and max(abs(hi[axis] - wanted[1][axis]) for axis in range(3)) <= tolerance
            ):
                return True
        return False

    recorder.case(
        "component_bounds_compact",
        [
            check(
                "parts_built",
                part_a["job"].get("status") == "succeeded"
                and part_b["job"].get("status") == "succeeded",
                [part_a["job"].get("status"), part_b["job"].get("status")],
            ),
            check(
                "assembly_built",
                assembly["job"].get("status") == "succeeded",
                assembly["job"].get("status"),
            ),
            check(
                "compact_detail_kept",
                view.get("detail") == "compact",
                view.get("detail"),
            ),
            check(
                "component_count", block.get("component_count") == 2, block.get("component_count")
            ),
            check(
                "measured_count",
                block.get("measured_component_count") == 2,
                block.get("measured_component_count"),
            ),
            check("two_boxes", len(measured) == 2, len(measured)),
            check(
                "expected_world_boxes",
                box_matches(expected[0]) and box_matches(expected[1]),
                measured,
            ),
            check(
                "full_matches_compact",
                sorted(box_key(box) for box in measured)
                == sorted(box_key(box) for box in full_boxes),
                {
                    "compact": [box_key(box) for box in measured],
                    "full": [box_key(box) for box in full_boxes],
                },
            ),
            check("saved_reload", saved_reload(view) is True),
        ],
        {
            "model_id": assembly["created"]["model_id"],
            "job_id": assembly["created"]["job_id"],
            "status": assembly["job"].get("status"),
            "component_bounds": block,
            "full_component_bounds": full_block,
            "compact_keys": sorted(result),
        },
    )


def main() -> int:
    if not BUILT.is_file():
        raise SystemExit(f"build the native worker first: {BUILT} is missing")
    run_id = f"{time.strftime('%Y%m%dT%H%M%S')}_{uuid.uuid4().hex[:8]}"
    output = ROOT / "build" / "feedback1210_live" / run_id / "report.json"
    if output.exists():
        raise SystemExit(f"refusing to overwrite {output}")
    suffix = uuid.uuid4().hex[:6]
    recorder = Recorder()
    started = time.time()
    started_at = time.strftime("%Y-%m-%dT%H:%M:%S")
    try:
        run_blade(recorder, suffix)
        run_surface_triplet(recorder, suffix)
        run_rim(recorder, suffix)
        run_arc(recorder, suffix)
        run_outline(recorder, suffix)
        run_component_bounds(recorder, suffix)
    finally:
        report = {
            "task": "2026-12-10 feedback batch live acceptance",
            "mode": "live",
            "run_id": run_id,
            "started_at": started_at,
            "duration_seconds": round(time.time() - started, 1),
            "provenance": provenance(),
            "cases": recorder.cases,
        }
        report["expected_cases"] = EXPECTED_CASES
        report["passed"] = len(recorder.cases) == EXPECTED_CASES and all(
            case["passed"] for case in recorder.cases
        )
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        rows = [
            {key: case.get(key) for key in ("case", "passed", "problems")}
            for case in recorder.cases
        ]
        print(
            json.dumps(
                {"report": str(output), "passed": report["passed"], "cases": rows},
                ensure_ascii=False,
            ),
            flush=True,
        )
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
