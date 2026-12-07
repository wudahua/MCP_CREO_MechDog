"""FEAT-122 live acceptance: archive a superseded part referenced by an assembly.

The isolated registry tests cover idempotence, stale revisions, active jobs and
recovery protection. This driver adds the live evidence the work card still
lists as uncovered:

* two similar saved parts; archive the old one through the public
  ``creo_set_model_archived`` tool and list only the adopted one by default;
* a saved assembly keeps its component's source_model_id, feature_id and
  transform across archive + save/reload;
* selecting the archived part for a *new* occurrence is refused before a job
  exists, with the restore entry point in the message;
* archive/restore leave revision, part path and file SHA256 unchanged and are
  idempotent; restore makes the same model id readable and selectable again.

Run only under the AGENTS.md standing authorization for this machine (live Creo
session, built worker). The report is written under
``build/feat122_archive_live/`` and is never overwritten.
"""

from __future__ import annotations

import argparse
import asyncio
import json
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

HALF = 5.0
DEPTH = 2.0
LEGACY_LABEL = "legacy_inst"
LEGACY_TRANSLATION = [25.0, 0.0, 0.0]


def part_plan() -> list[dict]:
    return [
        {
            "op": "sketch",
            "label": "archive_profile",
            "plane": "XY",
            "entities": [
                {
                    "type": "rectangle",
                    "name": "outline",
                    "min": [-HALF, -HALF],
                    "max": [HALF, HALF],
                }
            ],
        },
        {
            "op": "extrude",
            "label": "archive_body",
            "sketch": "archive_profile",
            "depth": DEPTH,
        },
    ]


def assembly_plan(source_id: str) -> list[dict]:
    return [
        {
            "op": "assemble_component",
            "label": LEGACY_LABEL,
            "source_model_id": source_id,
            "translation": LEGACY_TRANSLATION,
            "placement": "fixed",
        }
    ]


def model_record(model_id: str) -> dict:
    return general.model_info(model_id)


def component_by_label(model_id: str, label: str) -> dict | None:
    """Read the projected component list (the same public entry the caller uses)."""
    import server

    page = asyncio.run(
        server.creo_list_components(
            model_id=model_id,
            fields=[
                "label",
                "label_state",
                "feature_id",
                "source_model_id",
                "source_revision",
                "transform",
                "transform_source",
            ],
            limit=200,
        )
    )
    for record in page.get("components") or []:
        if isinstance(record, dict) and record.get("label") == label:
            return {
                key: record.get(key)
                for key in (
                    "label",
                    "label_state",
                    "feature_id",
                    "source_model_id",
                    "source_revision",
                    "transform",
                    "transform_source",
                )
            }
    return None


def listed_ids(**arguments) -> set[str]:
    view = general.list_models(limit=50, detail="compact", **arguments)
    entries = view.get("models") if isinstance(view, dict) else view
    return {
        entry.get("model_id")
        for entry in entries or []
        if isinstance(entry, dict) and entry.get("model_id")
    }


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
        "archive": {},
        "list": {},
        "references": {},
        "checks": [],
    }
    failures: list[str] = []

    def check(name: str, ok: bool, detail: object) -> None:
        report["checks"].append({"name": name, "passed": bool(ok), "detail": detail})
        if not ok:
            failures.append(name)

    def create_part(tag: str) -> tuple[str, dict]:
        created = general.submit(
            part_plan(), model_name=f"feat122_{tag}_{suffix}", model_type="part"
        )
        job = wait_job(created["job_id"])
        report["jobs"][tag] = {
            "job_id": created["job_id"],
            "model_id": created["model_id"],
            "status": job["status"],
        }
        return created["model_id"], job

    # Two similar saved parts; only the old one is referenced by the assembly.
    old_id, old_job = create_part("old")
    new_id, new_job = create_part("new")
    check(
        "two_parts_saved",
        old_job["status"] == "succeeded" and new_job["status"] == "succeeded",
        report["jobs"],
    )
    old_before = model_record(old_id)
    old_file = Path(old_before["part_file"])
    old_digest = sha256_file(old_file)
    report["archive"]["before"] = {
        key: old_before.get(key)
        for key in ("model_id", "model_name", "status", "revision", "part_file", "part_sha256")
    }
    check(
        "old_part_has_verified_file",
        old_digest is not None and old_digest == old_before.get("part_sha256"),
        {
            "file_sha256": old_digest,
            "record_sha256": old_before.get("part_sha256"),
            "part_file": str(old_file),
        },
    )

    # An assembly that already references the old part.
    accepted = general.submit(
        assembly_plan(old_id),
        model_name=f"feat122_asm_{suffix}",
        model_type="assembly",
    )
    assembly_id = accepted["model_id"]
    assembly_job = wait_job(accepted["job_id"])
    assembly_revision = int(assembly_job.get("revision") or model_record(assembly_id)["revision"])
    before_component = component_by_label(assembly_id, LEGACY_LABEL)
    report["references"]["before_archive"] = {
        "assembly_id": assembly_id,
        "assembly_revision": assembly_revision,
        "component": before_component,
    }
    check(
        "assembly_references_old_part",
        assembly_job["status"] == "succeeded"
        and before_component is not None
        and before_component.get("source_model_id") == old_id,
        report["references"]["before_archive"],
    )

    # Archive through the public tool.
    import server

    archived = asyncio.run(
        server.creo_set_model_archived(
            model_id=old_id,
            archived=True,
            expected_revision=old_before["revision"],
            reason="FEAT-122 live acceptance",
        )
    )
    report["archive"]["archived"] = archived
    old_after_archive = model_record(old_id)
    report["archive"]["after_archive"] = {
        key: old_after_archive.get(key)
        for key in (
            "model_id",
            "model_name",
            "status",
            "revision",
            "part_file",
            "part_sha256",
            "archived",
            "archived_at",
            "archive_reason",
        )
    }
    check(
        "archive_is_annotation_only",
        archived.get("changed") is True
        and archived.get("archived") is True
        and old_after_archive.get("archived") is True
        and old_after_archive.get("status") == old_before.get("status")
        and old_after_archive.get("revision") == old_before.get("revision")
        and old_after_archive.get("part_file") == old_before.get("part_file")
        and old_after_archive.get("part_sha256") == old_before.get("part_sha256")
        and sha256_file(old_file) == old_digest,
        report["archive"]["after_archive"],
    )
    repeated = asyncio.run(
        server.creo_set_model_archived(
            model_id=old_id, archived=True, expected_revision=old_before["revision"]
        )
    )
    check(
        "archive_is_idempotent",
        repeated.get("changed") is False and repeated.get("archived") is True,
        repeated,
    )

    # Default list hides it; explicit archive and include_archived expose it.
    report["list"]["default"] = sorted(listed_ids())
    report["list"]["archived_only"] = sorted(listed_ids(status="archived"))
    report["list"]["include_archived"] = sorted(listed_ids(include_archived=True))
    check(
        "default_list_hides_archived",
        old_id not in report["list"]["default"] and new_id in report["list"]["default"],
        {
            "old_visible": old_id in report["list"]["default"],
            "new_visible": new_id in report["list"]["default"],
        },
    )
    check(
        "explicit_archive_list_returns_old_part",
        set(report["list"]["archived_only"]) == {old_id}
        and old_id in report["list"]["include_archived"],
        report["list"],
    )
    check(
        "archived_model_still_readable_by_id",
        old_after_archive.get("archived") is True
        and old_after_archive.get("revision") == old_before.get("revision"),
        report["archive"]["after_archive"],
    )

    # Save/reload the assembly: the existing occurrence keeps resolving.
    save_revision = int(model_record(assembly_id)["revision"])
    saved = general.submit([{"op": "save"}], model_id=assembly_id, expected_revision=save_revision)
    save_job = wait_job(saved["job_id"])
    saved_reloaded = (save_job.get("result") or {}).get("saved_file_reloaded_and_verified") is True
    after_component = component_by_label(assembly_id, LEGACY_LABEL)
    report["references"]["after_reload"] = {
        "save_job": saved["job_id"],
        "saved_file_reloaded_and_verified": saved_reloaded,
        "revision": save_job.get("revision"),
        "component": after_component,
    }
    check(
        "assembly_reload_keeps_existing_reference",
        save_job["status"] == "succeeded"
        and saved_reloaded
        and after_component == before_component,
        report["references"]["after_reload"],
    )

    # A new occurrence of the archived part is refused before a job exists.
    rejection = None
    try:
        general.submit(
            [
                {
                    "op": "assemble_component",
                    "label": "archived_new",
                    "source_model_id": old_id,
                    "translation": [50.0, 0.0, 0.0],
                    "placement": "fixed",
                }
            ],
            model_id=assembly_id,
            expected_revision=int(model_record(assembly_id)["revision"]),
        )
    except ValueError as error:
        rejection = str(error)
    report["references"]["archived_rejection"] = rejection
    check(
        "new_archived_reference_is_refused_with_restore_entry",
        rejection is not None
        and "archived" in rejection
        and f"creo_set_model_archived(model_id='{old_id}', archived=False)" in rejection,
        rejection,
    )

    # Restore: same id, revision, path and bytes; selectable again.
    restored = asyncio.run(
        server.creo_set_model_archived(
            model_id=old_id, archived=False, expected_revision=old_before["revision"]
        )
    )
    old_after_restore = model_record(old_id)
    report["archive"]["restored"] = restored
    report["archive"]["after_restore"] = {
        key: old_after_restore.get(key)
        for key in (
            "model_id",
            "status",
            "revision",
            "part_file",
            "part_sha256",
            "archived",
            "restored_at",
        )
    }
    check(
        "restore_keeps_identity_revision_and_file",
        restored.get("changed") is True
        and restored.get("archived") is False
        and old_after_restore.get("archived") is False
        and old_after_restore.get("revision") == old_before.get("revision")
        and old_after_restore.get("part_file") == old_before.get("part_file")
        and old_after_restore.get("part_sha256") == old_before.get("part_sha256")
        and sha256_file(old_file) == old_digest,
        report["archive"]["after_restore"],
    )
    repeated_restore = asyncio.run(
        server.creo_set_model_archived(
            model_id=old_id, archived=False, expected_revision=old_before["revision"]
        )
    )
    check(
        "restore_is_idempotent",
        repeated_restore.get("changed") is False and repeated_restore.get("archived") is False,
        repeated_restore,
    )
    check(
        "restored_model_returns_to_default_list",
        old_id in listed_ids(),
        sorted(listed_ids())[:10],
    )

    # The restore entry point is usable: add the part as a new occurrence.
    accepted_restore = general.submit(
        [
            {
                "op": "assemble_component",
                "label": "restored_inst",
                "source_model_id": old_id,
                "translation": [50.0, 0.0, 0.0],
                "placement": "fixed",
            }
        ],
        model_id=assembly_id,
        expected_revision=int(model_record(assembly_id)["revision"]),
    )
    restored_job = wait_job(accepted_restore["job_id"])
    restored_component = component_by_label(assembly_id, "restored_inst")
    report["references"]["after_restore_add"] = {
        "job_id": accepted_restore["job_id"],
        "status": restored_job["status"],
        "component": restored_component,
    }
    check(
        "restored_part_can_be_added_again",
        restored_job["status"] == "succeeded"
        and restored_component is not None
        and restored_component.get("source_model_id") == old_id,
        report["references"]["after_restore_add"],
    )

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
        ROOT / "build/feat122_archive_live" / f"{stamp}_{uuid.uuid4().hex[:8]}"
    )
    return run(report_dir)


if __name__ == "__main__":
    raise SystemExit(main())
