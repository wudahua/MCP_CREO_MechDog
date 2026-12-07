"""BUG-240 / gap 5.7 live acceptance: safe erase of a managed empty leftover.

A failed first wall can leave an empty model open in the Creo session and block
recreating the same name. ``creo_erase_session_models(..., allow_empty_managed=
true)`` may erase a model under this service's managed output that has no
geometry features and no unsaved changes; the default inspect still refuses it
as managed. This driver proves both halves:

* create a new sheetmetal model with no operations (the leftover shape);
* inspect without the flag must block it as managed;
* inspect with the flag must qualify it with ``geometry_feature_count == 0``;
* apply must erase it, confirm absence, and the session list must no longer
  contain the name.

Run only under the AGENTS.md standing authorization for this machine (live Creo
session, built worker). The report is written under
``build/bug240_empty_managed_erase/`` and is never overwritten.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import bridge  # noqa: E402
from creo_mechdog import generic_bridge as general  # noqa: E402
from creo_mechdog import session_erase, session_models  # noqa: E402
from tools.test_feedback0358_pattern_scope import (  # noqa: E402
    git_commit_and_dirty,
    sha256_file,
    wait_job,
)


def run(report_dir: Path) -> int:
    session = bridge.session_status(connect_timeout_seconds=15)
    assert session["connected"], session
    suffix = uuid.uuid4().hex[:6]
    name = f"b240_empty_{suffix}"
    report = {
        "session": session,
        "source": git_commit_and_dirty(),
        "worker_sha256": sha256_file(ROOT / "build/creo_worker.exe"),
        "started_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "checks": [],
    }
    failures: list[str] = []

    def check(label: str, ok: bool, detail: object) -> None:
        report["checks"].append({"name": label, "passed": bool(ok), "detail": detail})
        if not ok:
            failures.append(label)

    created = general.submit([], model_name=name, model_type="sheetmetal")
    result = wait_job(created["job_id"])
    report["create_job"] = {
        "job_id": created["job_id"],
        "model_id": created["model_id"],
        "status": result["status"],
        "message": result["message"],
    }
    if result["status"] != "succeeded":
        report["failures"] = failures + ["create_failed"]
        report_dir.mkdir(parents=True, exist_ok=True)
        (report_dir / "report.json").write_text(
            json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        print(json.dumps(report["failures"], ensure_ascii=False))
        return 1

    target = [{"name": name, "model_type": "sheetmetal"}]
    refused = session_erase.erase_session_models("inspect", target)
    report["inspect_without_flag"] = refused["session_erase"]
    check(
        "default_inspect_blocks_managed",
        refused["session_erase"]["available"] is False
        and refused["session_erase"]["targets"][0].get("blocked", {}).get("reason") == "managed",
        refused["session_erase"]["targets"][0],
    )
    check("no_token_without_flag", refused["evidence_token"] is None, refused["evidence_token"])

    allowed = session_erase.erase_session_models("inspect", target, allow_empty_managed=True)
    report["inspect_with_flag"] = allowed["session_erase"]
    entry = allowed["session_erase"]["targets"][0]
    check("empty_managed_qualifies", allowed["session_erase"]["available"] is True, entry)
    check("no_geometry_features", entry.get("geometry_feature_count") == 0, entry)
    check("empty_managed_marked", entry.get("empty_managed") is True, entry)
    check(
        "token_issued",
        isinstance(allowed.get("evidence_token"), str),
        allowed.get("evidence_token"),
    )

    applied = session_erase.erase_session_models(
        "apply",
        evidence_token=allowed["evidence_token"],
        idempotency_key=f"empty_managed_{suffix}",
    )
    apply_result = wait_job(applied["job_id"])
    report["apply_job"] = {
        "job_id": applied["job_id"],
        "status": apply_result["status"],
        "message": apply_result.get("message"),
        "session_erase": (apply_result.get("result") or {}).get("session_erase"),
    }
    erased = (apply_result.get("result") or {}).get("session_erase", {}).get("erased") or []
    check(
        "apply_erased_the_model",
        apply_result["status"] == "succeeded" and any(item.get("name") == name for item in erased),
        erased,
    )
    listing = session_models.list_session_models(limit=50)
    present = [item for item in listing.get("models", []) if item.get("name") == name]
    check("name_absent_after_erase", not present, present)

    # Reuse: the whole point of the erase is that the caller can retry the same
    # name. Build the empty sheetmetal model again, then erase it through the
    # same flag so this driver does not leave a new leftover behind.
    recreated = general.submit([], model_name=name, model_type="sheetmetal")
    recreate_result = wait_job(recreated["job_id"])
    report["recreate_job"] = {
        "job_id": recreated["job_id"],
        "status": recreate_result["status"],
        "message": recreate_result.get("message"),
    }
    check(
        "same_name_recreated",
        recreate_result["status"] == "succeeded",
        recreate_result.get("message"),
    )
    if recreate_result["status"] == "succeeded":
        again = session_erase.erase_session_models("inspect", target, allow_empty_managed=True)
        check(
            "recreated_leftover_qualifies",
            again["session_erase"]["available"] is True
            and again["session_erase"]["targets"][0].get("empty_managed") is True,
            again["session_erase"]["targets"][0],
        )
        cleaned = session_erase.erase_session_models(
            "apply",
            evidence_token=again["evidence_token"],
            idempotency_key=f"empty_managed_again_{suffix}",
        )
        cleaned_result = wait_job(cleaned["job_id"])
        check(
            "recreated_leftover_erased",
            cleaned_result["status"] == "succeeded",
            cleaned_result.get("message"),
        )

    report["failures"] = failures
    report["passed"] = not failures
    report["finished_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    report_dir.mkdir(parents=True, exist_ok=True)
    (report_dir / "report.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    print(json.dumps({"passed": not failures, "failures": failures}, ensure_ascii=False))
    return 0 if not failures else 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    run_id = f"{time.strftime('%Y%m%dT%H%M%S')}_{uuid.uuid4().hex[:8]}"
    parser.add_argument(
        "--report-dir",
        type=Path,
        default=ROOT / "build" / "bug240_empty_managed_erase" / run_id,
    )
    return run(parser.parse_args().report_dir)


if __name__ == "__main__":
    raise SystemExit(main())
