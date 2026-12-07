"""BUG-242/#6 live acceptance: 38-instance pose paging and lightweight polling.

Two independent requirements from the 2026-12-03 Spider Bot feedback:

1. ``creo_list_components(model_id, fields=["label","source_model_id",
   "feature_id","transform"], limit=40)`` must let a caller read every instance
   pose without the full inspection noise. This driver builds one assembly with
   38 fixed instances, pages the component list to ``complete=true`` and
   compares every returned 3x3 rotation and translation with the submitted
   matrix (rotation element delta <= 1e-12, translation delta <= 1e-6 mm).
   Pages, UTF-8 bytes and unique instance counts are recorded.

2. ``creo_get_job(detail="poll")`` is the explicit lightweight polling view.
   On the same real records (running while the assembly job executes, the
   finished assembly job, and existing failed/unknown-outcome jobs) it is
   compared with ``detail="compact"`` and ``sections=["inspection_summary"]``.
   Poll must be smaller, omit ``runner_identity``, ``budgets.watch_files``,
   ``full_detail_hint`` and ``omitted_sections``, and keep revision, failure
   coordinates, recovery, rollback and saved-reload evidence.

Run only under the AGENTS.md standing authorization for this machine (live Creo
session, built worker). The report is written under ``build/bug242_pose_poll/``
and is never overwritten.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import sys
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "src"))

import bridge  # noqa: E402
from creo_mechdog import generic_bridge as general  # noqa: E402
from tools.test_feedback0358_pattern_scope import (  # noqa: E402
    git_commit_and_dirty,
    sha256_file,
    wait_job,
)

INSTANCE_COUNT = 38
FIELDS = ["label", "source_model_id", "feature_id", "transform"]
PAGE_LIMIT = 40
ROTATION_TOLERANCE = 1e-12
TRANSLATION_TOLERANCE = 1e-6
PART_SIZE = 10.0
PART_DEPTH = 2.0


def part_plan() -> list[dict]:
    half = PART_SIZE / 2.0
    return [
        {
            "op": "sketch",
            "label": "pose_part_profile",
            "plane": "XY",
            "entities": [
                {
                    "type": "rectangle",
                    "name": "outline",
                    "min": [-half, -half],
                    "max": [half, half],
                }
            ],
        },
        {
            "op": "extrude",
            "label": "pose_part",
            "sketch": "pose_part_profile",
            "depth": PART_DEPTH,
        },
    ]


def rotation_z(degrees: float) -> list[list[float]]:
    angle = math.radians(degrees)
    c, s = math.cos(angle), math.sin(angle)
    return [[c, -s, 0.0], [s, c, 0.0], [0.0, 0.0, 1.0]]


def expected_instances(part_id: str) -> dict[str, dict]:
    """38 distinct row-vector poses: unique (x, y) grid plus unique Z rotation."""
    instances = {}
    for index in range(INSTANCE_COUNT):
        label = f"inst_{index:02d}"
        instances[label] = {
            "label": label,
            "source_model_id": part_id,
            "translation": [
                20.0 * (index % 8),
                15.0 * ((index // 8) % 5),
                3.0 * (index % 3),
            ],
            "rotation": rotation_z(index * 9.5),
        }
    return instances


def assembly_plan(instances: dict[str, dict]) -> list[dict]:
    return [
        {
            "op": "assemble_component",
            "label": item["label"],
            "source_model_id": item["source_model_id"],
            "translation": item["translation"],
            "rotation_matrix": item["rotation"],
            "placement": "fixed",
        }
        for item in instances.values()
    ]


def byte_size(value) -> int:
    return len(json.dumps(value, ensure_ascii=False).encode("utf-8"))


def measure_job_views(job_id: str) -> dict:
    """Compare the same record across compact, sections and poll views."""
    compact = bridge.get_job(job_id, detail="compact")
    compact_sections = bridge.get_job(job_id, detail="compact", sections=["inspection_summary"])
    poll = bridge.get_job(job_id, detail="poll")
    poll_sections = bridge.get_job(job_id, detail="poll", sections=["inspection_summary"])
    result = compact.get("result") if isinstance(compact.get("result"), dict) else {}
    poll_result = poll.get("result") if isinstance(poll.get("result"), dict) else {}
    compact_budgets = compact.get("budgets") if isinstance(compact.get("budgets"), dict) else {}
    poll_budgets = poll.get("budgets") if isinstance(poll.get("budgets"), dict) else {}

    def same(key: str) -> bool:
        return compact.get(key) == poll.get(key)

    return {
        "job_id": job_id,
        "status": compact.get("status"),
        "statuses": {
            "compact": compact.get("status"),
            "compact_sections": compact_sections.get("status"),
            "poll": poll.get("status"),
            "poll_sections": poll_sections.get("status"),
        },
        "bytes": {
            "compact": byte_size(compact),
            "compact_sections": byte_size(compact_sections),
            "poll": byte_size(poll),
            "poll_sections": byte_size(poll_sections),
        },
        "omitted_in_poll": {
            "runner_identity": "runner_identity" in compact and "runner_identity" not in poll,
            "watch_files": "watch_files" in compact_budgets and "watch_files" not in poll_budgets,
            "full_detail_hint": "full_detail_hint" in compact and "full_detail_hint" not in poll,
            "omitted_sections": "omitted_sections" in compact_sections
            and "omitted_sections" not in poll_sections,
        },
        "kept_in_poll": {
            "revision": same("revision"),
            "failed_stage": same("failed_stage"),
            "failed_operation_index": same("failed_operation_index"),
            "recovery": same("recovery"),
            "recovery_required": same("recovery_required"),
            "rollback_status": result.get("rollback_status") == poll_result.get("rollback_status"),
            "failed_operation": result.get("failed_operation")
            == poll_result.get("failed_operation"),
            "saved_file_reloaded_and_verified": result.get("saved_file_reloaded_and_verified")
            == poll_result.get("saved_file_reloaded_and_verified"),
        },
        "budgets_kept": {
            key: poll_budgets.get(key)
            for key in (
                "job_timeout_seconds",
                "timeout_source",
                "stall_watchdog_seconds",
                "stall_watchdog_source",
            )
        },
        "sections": {
            "compact_applied": compact_sections.get("sections_applied"),
            "poll_applied": poll_sections.get("sections_applied"),
            "poll_omitted_sections_absent": "omitted_sections" not in poll_sections,
            "poll_keeps_inspection_summary": "inspection_summary"
            in (poll_sections.get("result") or {}),
        },
        "evidence": {
            "revision": compact.get("revision"),
            "failed_stage": compact.get("failed_stage"),
            "failed_operation_index": compact.get("failed_operation_index"),
            "recovery_present": isinstance(compact.get("recovery"), dict),
            "rollback_status": result.get("rollback_status"),
            "saved_file_reloaded_and_verified": result.get("saved_file_reloaded_and_verified"),
        },
    }


def job_checks(record: dict) -> list[tuple[str, bool, object]]:
    sizes = record["bytes"]
    kept = record["kept_in_poll"]
    omitted = record["omitted_in_poll"]
    checks = [
        (
            "poll_smaller_than_compact",
            sizes["poll"] < sizes["compact"],
            sizes,
        ),
        (
            "poll_sections_smaller_than_compact_sections",
            sizes["poll_sections"] < sizes["compact_sections"],
            sizes,
        ),
        (
            "poll_omits_operator_fields",
            all(omitted.values()),
            omitted,
        ),
        (
            "poll_keeps_revision_and_failure_coordinates",
            kept["revision"] and kept["failed_stage"] and kept["failed_operation_index"],
            kept,
        ),
        (
            "poll_keeps_recovery_and_rollback",
            kept["recovery"] and kept["recovery_required"] and kept["rollback_status"],
            kept,
        ),
        (
            "poll_keeps_failed_operation_and_saved_evidence",
            kept["failed_operation"] and kept["saved_file_reloaded_and_verified"],
            kept,
        ),
        (
            "poll_budgets_keep_timeout_and_watchdog",
            record["budgets_kept"].get("job_timeout_seconds") is not None
            and record["budgets_kept"].get("stall_watchdog_seconds") is not None,
            record["budgets_kept"],
        ),
    ]
    return checks


async def list_all_components(model_id: str) -> tuple[list[dict], list[dict]]:
    import server

    records: list[dict] = []
    pages: list[dict] = []
    cursor = None
    while True:
        page = await server.creo_list_components(
            model_id=model_id, fields=FIELDS, limit=PAGE_LIMIT, cursor=cursor
        )
        components = page.get("components") or []
        records.extend(components)
        paged = "total" in page
        pages.append(
            {
                "bytes": byte_size(page),
                "returned_count": page.get("returned_count") if paged else len(components),
                "total": page.get("total") if paged else len(components),
                "complete": page.get("complete") if paged else True,
                "next_cursor": bool(page.get("next_cursor")),
                "component_records": len(components),
                "alias_map_present": "aliases" in page,
            }
        )
        cursor = page.get("next_cursor")
        if not cursor:
            return records, pages


def find_job(status: str, *, require: str | None = None) -> str | None:
    """Newest real job with this status (optionally requiring a field)."""
    paths = sorted(
        (ROOT / "jobs").glob("*/job.json"), key=lambda path: path.stat().st_mtime, reverse=True
    )
    for path in paths[:400]:
        try:
            manifest = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if manifest.get("status") != status or manifest.get("kind") != "generic":
            continue
        if require:
            job_id = path.parent.name
            view = bridge.get_job(job_id, detail="compact")
            if require == "budgets":
                budgets = view.get("budgets")
                if not isinstance(budgets, dict) or "watch_files" not in budgets:
                    continue
            elif require == "recovery":
                if not isinstance(view.get("recovery"), dict):
                    continue
        return path.parent.name
    return None


def run(report_dir: Path) -> int:
    session = bridge.session_status(connect_timeout_seconds=15)
    assert session["connected"], session
    suffix = uuid.uuid4().hex[:6]
    report = {
        "session": session,
        "source": git_commit_and_dirty(),
        "worker_sha256": sha256_file(ROOT / "build/creo_worker.exe"),
        "started_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "jobs": {},
        "pose": {},
        "poll": {},
        "checks": [],
    }
    failures: list[str] = []

    def check(name: str, ok: bool, detail: object) -> None:
        report["checks"].append({"name": name, "passed": bool(ok), "detail": detail})
        if not ok:
            failures.append(name)

    # 1) Source part.
    created = general.submit(part_plan(), model_name=f"b242_pose_part_{suffix}", model_type="part")
    part_job = wait_job(created["job_id"])
    part_id = created["model_id"]
    report["jobs"]["part"] = {
        "job_id": created["job_id"],
        "model_id": part_id,
        "status": part_job["status"],
    }
    check("source_part_succeeded", part_job["status"] == "succeeded", part_job.get("message"))

    # 2) Assembly with 38 fixed instances. Capture the running view before the
    #    job finishes, then verify every pose after completion.
    instances = expected_instances(part_id)
    accepted = general.submit(
        assembly_plan(instances),
        model_name=f"b242_pose_asm_{suffix}",
        model_type="assembly",
    )
    assembly_id = accepted["model_id"]
    assembly_job_id = accepted["job_id"]
    running = None
    deadline = time.time() + 900
    while time.time() < deadline:
        manifest_path = ROOT / "jobs" / assembly_job_id / "job.json"
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            time.sleep(0.1)
            continue
        if manifest.get("status") == "running" and running is None:
            candidate = measure_job_views(assembly_job_id)
            # All four views must describe the same running record; a job that
            # finished between two reads is left to the terminal comparison.
            if set(candidate["statuses"].values()) == {"running"}:
                running = candidate
        if manifest.get("status") in ("succeeded", "failed", "cancelled", "aborted"):
            break
        time.sleep(0.2)
    assembly_job = wait_job(assembly_job_id, timeout=900)
    assembly_changes = assembly_job.get("component_changes") or {}
    change_count = assembly_changes.get("total")
    if change_count is None and isinstance(assembly_changes.get("changes"), list):
        change_count = len(assembly_changes["changes"])
    report["jobs"]["assembly"] = {
        "job_id": assembly_job_id,
        "model_id": assembly_id,
        "status": assembly_job["status"],
        "component_changes_status": assembly_changes.get("status"),
        "component_change_count": change_count,
    }
    check(
        "assembly_38_instances_succeeded",
        assembly_job["status"] == "succeeded"
        and assembly_changes.get("status") == "committed"
        and change_count == INSTANCE_COUNT,
        {
            "status": assembly_job["status"],
            "message": assembly_job.get("message"),
            "component_changes": {
                "status": assembly_changes.get("status"),
                "count": change_count,
            },
        },
    )
    report["poll"]["running"] = running or {"captured": False}
    if running:
        for name, ok, detail in job_checks(running):
            check(f"running_{name}", ok, detail)

    # 3) Page the four-field projection and compare every pose.
    records, pages = asyncio.run(list_all_components(assembly_id))
    report["pose"] = {
        "requested_fields": FIELDS,
        "page_limit": PAGE_LIMIT,
        "page_count": len(pages),
        "pages": pages,
        "record_count": len(records),
        "unique_feature_ids": len({item.get("feature_id") for item in records}),
        "unique_labels": len({item.get("label") for item in records}),
    }
    check(
        "pose_pages_complete_without_duplicates",
        pages[-1].get("complete") is True
        and sum(page["returned_count"] or 0 for page in pages) == len(records)
        and report["pose"]["unique_feature_ids"] == INSTANCE_COUNT
        and report["pose"]["unique_labels"] == INSTANCE_COUNT,
        {
            "pages": pages,
            "record_count": len(records),
            "unique_feature_ids": report["pose"]["unique_feature_ids"],
            "unique_labels": report["pose"]["unique_labels"],
        },
    )
    max_rotation = 0.0
    max_translation = 0.0
    source_mismatches: list[str] = []
    missing: list[str] = []
    for record in records:
        label = record.get("label")
        expected = instances.get(label)
        if expected is None:
            missing.append(str(label))
            continue
        transform = record.get("transform")
        if not isinstance(transform, list) or len(transform) != 4:
            missing.append(f"{label}:transform")
            continue
        if record.get("source_model_id") != part_id:
            source_mismatches.append(label)
        for row in range(3):
            for column in range(3):
                delta = abs(transform[row][column] - expected["rotation"][row][column])
                max_rotation = max(max_rotation, delta)
        for axis in range(3):
            delta = abs(transform[3][axis] - expected["translation"][axis])
            max_translation = max(max_translation, delta)
    report["pose"].update(
        {
            "max_rotation_element_delta": max_rotation,
            "max_translation_delta_mm": max_translation,
            "missing_or_malformed": missing,
            "source_model_id_mismatches": source_mismatches,
        }
    )
    check(
        "pose_38_of_38_match_input_matrix",
        not missing
        and not source_mismatches
        and max_rotation <= ROTATION_TOLERANCE
        and max_translation <= TRANSLATION_TOLERANCE,
        {
            "max_rotation_element_delta": max_rotation,
            "max_translation_delta_mm": max_translation,
            "missing_or_malformed": missing,
            "source_model_id_mismatches": source_mismatches,
        },
    )

    # 4) Polling views on the finished assembly, a real failed job and a real
    #    unknown-outcome job. The same record is measured across all views.
    report["poll"]["succeeded"] = measure_job_views(assembly_job_id)
    failed_id = find_job("failed", require="budgets")
    unknown_id = find_job("unknown_outcome", require="recovery")
    if failed_id:
        report["poll"]["failed"] = measure_job_views(failed_id)
    if unknown_id:
        report["poll"]["unknown_outcome"] = measure_job_views(unknown_id)
    for status, record in report["poll"].items():
        if not isinstance(record, dict) or "bytes" not in record:
            if status in ("running", "succeeded", "failed", "unknown_outcome"):
                check(f"{status}_record_available", False, record)
            continue
        for name, ok, detail in job_checks(record):
            check(f"{status}_{name}", ok, detail)

    report["finished_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    report["passed"] = not failures
    report["failures"] = failures
    report_dir.mkdir(parents=True, exist_ok=True)
    (report_dir / "report.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    print(json.dumps({"passed": not failures, "failures": failures}, ensure_ascii=False))
    return 0 if not failures else 1


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--report-dir", type=Path, default=None)
    arguments = parser.parse_args()
    stamp = time.strftime("%Y%m%dT%H%M%S")
    report_dir = arguments.report_dir or (
        ROOT / "build/bug242_pose_poll" / f"{stamp}_{uuid.uuid4().hex[:8]}"
    )
    return run(report_dir)


if __name__ == "__main__":
    raise SystemExit(main())
