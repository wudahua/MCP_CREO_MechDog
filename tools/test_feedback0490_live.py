"""Creo 10 live acceptance for the 0.49.0 feedback closeout.

Developer evidence through the public stdio MCP tools only. It never edits
``src/``; it writes its own reports under
``docs/validation/feedback-0.49.0-2026-11-28/live`` and temporary callback
files under ``build/creo_session``.

Phases are independent PASS/FAIL/BLOCKED:

* ``a`` BUG-014/BUG-196: assembly counts are null (not fake zero), a real
  zero-count part stays 0, and a read-only snapshot backfill preserves
  revision/file bytes while moving ``measured_at``.
* ``b`` BUG-204: callback not loaded does not block ordinary modeling; after a
  real disconnect the submission is refused before a job with explicit
  ``retry=true`` + ``force_new_session=true`` recovery.
* ``c`` BUG-203/205/206/FEAT-094: element_tree refusal on Creo 10, callback
  load, positive loft/surface-loft/seed checks, weld fixture and capability
  page.

Run:
    .\\.venv\\Scripts\\python.exe tools\\test_feedback0490_live.py --phase a
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import math
import platform
import subprocess
import sys
import tempfile
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

if __name__ == "__main__" and not __package__:
    raise SystemExit(
        subprocess.call(
            [sys.executable, "-m", "tools.test_feedback0490_live", *sys.argv[1:]], cwd=ROOT
        )
    )

from creo_mechdog import creo_startup  # noqa: E402
from tools import feedback0490_runner as runner  # noqa: E402
from tools.dev_check import git_state, source_hash  # noqa: E402
from version import VERSION  # noqa: E402

OUT_DIR = ROOT / "build/evidence_0490"
JOB_BUDGET_SECONDS = 420.0
STARTUP_BUDGET_SECONDS = 420.0
# DEV-115 / 0.51.0 review P1-3: evidence must fingerprint the modules the
# acceptance actually exercises, not just the startup path. bridge.py carries
# the compact job summaries, model_queries.py the read-back/snapshot verdict,
# capability_pages.py the compact runtime statistics, and the runner owns the
# exit/evidence/session contract being tested.
SOURCE_FILES = (
    ROOT / "server.py",
    ROOT / "bridge.py",
    ROOT / "src/creo_mechdog/bridge.py",
    ROOT / "src/creo_mechdog/model_queries.py",
    ROOT / "src/creo_mechdog/capability_pages.py",
    ROOT / "src/creo_mechdog/creo_startup.py",
    ROOT / "tools/feedback0490_runner.py",
    ROOT / "version.py",
    Path(__file__),
)

# The active run context. Set once by main_async(); all evidence paths and all
# session operations go through it so two runs can never overwrite each other.
RUN: runner.RunContext | None = None


def current_context() -> runner.RunContext:
    if RUN is None:
        raise RuntimeError("No live-acceptance run context; start through main_async()")
    return RUN


def evidence_path(phase: str, *, previous: bool = False) -> Path:
    if RUN is None:
        return OUT_DIR / f"{phase}.json"
    return RUN.previous_path(phase) if previous else RUN.path(phase)


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def unique(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:10]}"[:28]


def box_sketch(label: str, low, high, plane: str = "XY", offset: float = 0.0) -> dict:
    entity: dict = {"type": "rectangle", "name": f"{label}_rect", "min": low, "max": high}
    return {"op": "sketch", "label": label, "plane": plane, "offset": offset, "entities": [entity]}


def box_extrude(label: str, sketch: str, depth: float = 10.0, **overrides) -> dict:
    operation = {
        "op": "extrude",
        "label": label,
        "sketch": sketch,
        "depth": depth,
        "mode": "add",
        "direction": "positive",
        "depth_type": "blind",
    }
    operation.update(overrides)
    return operation


def circle_sections(pairs=None) -> list[dict]:
    pairs = pairs or [(0.0, 10.0), (25.0, 6.0)]
    return [
        {
            "op": "sketch",
            "label": f"sk_{chr(97 + index)}",
            "plane": "XY",
            "offset": z,
            "entities": [{"type": "circle", "name": f"c_{index}", "center": [0, 0], "radius": r}],
        }
        for index, (z, r) in enumerate(pairs)
    ]


def line_sections(length: float = 10.0, gap: float = 10.0) -> list[dict]:
    return [
        {
            "op": "sketch",
            "label": "sl_a",
            "plane": "XY",
            "entities": [
                {"type": "line", "name": "line_a", "start": [0.0, 0.0], "end": [length, 0.0]}
            ],
        },
        {
            "op": "sketch",
            "label": "sl_b",
            "plane": "XY",
            "offset": gap,
            "entities": [
                {"type": "line", "name": "line_b", "start": [0.0, 0.0], "end": [length, 0.0]}
            ],
        },
    ]


PLAN_A = [box_sketch("a_sk", [0.0, 0.0], [50.0, 40.0]), box_extrude("a_ext", "a_sk", 10.0)]
PLAN_B = [box_sketch("b_sk", [0.0, 0.0], [20.0, 20.0]), box_extrude("b_ext", "b_sk", 10.0)]
PLAN_SMALL = [box_sketch("s_sk", [0.0, 0.0], [10.0, 10.0]), box_extrude("s_ext", "s_sk", 10.0)]
PLAN_Z = [box_sketch("z_sk", [0.0, 0.0], [30.0, 20.0])]


class Probe:
    """Record every public MCP call and poll accepted jobs without resubmission."""

    def __init__(self, client, report: dict, output: Path) -> None:
        self.client = client
        self.report = report
        self.output = output
        self.uncertain = False

    def save(self) -> None:
        self.output.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(self.report, ensure_ascii=False, indent=2) + "\n"
        staged = self.output.with_name(self.output.name + ".tmp")
        staged.write_text(payload, encoding="utf-8")
        last_error: OSError | None = None
        for _ in range(5):
            try:
                staged.replace(self.output)
                return
            except OSError as exc:
                last_error = exc
                time.sleep(0.2)
        if last_error is not None:
            raise last_error

    async def call(self, tool: str, inputs: dict) -> dict:
        entry = {
            "tool": tool,
            "input": inputs,
            "at": utc_now(),
        }
        self.report.setdefault("calls", []).append(entry)
        started = time.monotonic()
        response = await self.client.call_tool(tool, inputs)
        entry["elapsed_seconds"] = round(time.monotonic() - started, 3)
        entry["is_error"] = bool(response.is_error)
        entry["result"] = response.structured_content
        if response.is_error:
            entry["error_text"] = " ".join(
                getattr(block, "text", "") for block in (response.content or [])
            )[:4000]
        self.save()
        return entry

    async def ok(self, tool: str, inputs: dict) -> dict:
        entry = await self.call(tool, inputs)
        if entry["is_error"]:
            raise RuntimeError(f"{tool} failed: {entry.get('error_text') or entry['result']}")
        return entry["result"] or {}

    async def wait_startup(self, retry: bool = True, force_new_session: bool = False) -> dict:
        inputs: dict = {"retry": retry}
        if force_new_session:
            inputs["force_new_session"] = True
        state = await self.ok("creo_startup_status", inputs)
        deadline = time.monotonic() + STARTUP_BUDGET_SECONDS
        while state.get("state") in creo_startup.ACTIVE and time.monotonic() < deadline:
            await asyncio.sleep(2)
            state = await self.ok("creo_startup_status", {})
        return state

    async def job(
        self,
        tool: str,
        inputs: dict,
        case: str,
        *,
        expect_failure: bool = False,
        allow_failure: bool = False,
    ) -> dict:
        entry = {"case": case, "tool": tool, "input": inputs, "job_id": None, "terminal": None}
        self.report.setdefault("jobs", []).append(entry)
        queued = await self.call(tool, inputs)
        if queued["is_error"]:
            entry["rejected_before_job"] = True
            entry["error_text"] = queued.get("error_text")
            self.save()
            if not (expect_failure or allow_failure):
                raise RuntimeError(f"{case} rejected before a job: {queued.get('error_text')}")
            return entry
        payload = queued["result"] or {}
        job_id = payload.get("job_id")
        entry["job_id"] = job_id
        entry["model_id"] = payload.get("model_id")
        entry["revision"] = payload.get("revision")
        self.save()
        if not job_id:
            raise RuntimeError(f"{case} returned no job_id: {payload}")
        deadline = time.monotonic() + JOB_BUDGET_SECONDS
        terminal = None
        while time.monotonic() < deadline:
            state = await self.ok("creo_get_job", {"job_id": job_id, "detail": "compact"})
            if state.get("status") not in ("queued", "running"):
                terminal = state
                break
            await asyncio.sleep(0.5)
        if terminal is None:
            self.uncertain = True
            entry["uncertain_reason"] = "job did not reach a terminal state inside the budget"
            self.save()
            raise RuntimeError(f"{case}: job {job_id} did not settle")
        entry["terminal"] = terminal
        entry["status"] = terminal.get("status")
        entry["model_id"] = terminal.get("model_id") or entry.get("model_id")
        entry["revision"] = terminal.get("revision")
        self.save()
        if terminal.get("status") == "unknown_outcome":
            self.uncertain = True
            raise RuntimeError(f"{case}: unknown_outcome for {job_id}; writes stopped")
        permitted = (
            {"succeeded", "failed"}
            if allow_failure
            else {"failed" if expect_failure else "succeeded"}
        )
        if terminal.get("status") not in permitted:
            raise RuntimeError(f"{case}: status {terminal.get('status')!r} not in {permitted}")
        return entry


class Checks:
    def __init__(self, report: dict | None = None) -> None:
        self.items: list[dict] = []
        self.report = report

    def add(self, name: str, ok: bool, detail=None) -> bool:
        item = {"check": name, "ok": bool(ok)}
        if detail is not None:
            item["detail"] = detail
        self.items.append(item)
        # DEV-115: write checks through to the shared report as they are made,
        # so an exception or BLOCKED ending still preserves the assertions that
        # had already been collected (they used to live only in this object).
        if self.report is not None:
            self.report.setdefault("checks", []).append(item)
        return bool(ok)

    def passed(self) -> bool:
        return bool(self.items) and all(item["ok"] for item in self.items)


def phase_report(name: str, title: str, work_items: list[str]) -> dict:
    return {
        "phase": name,
        "title": title,
        "work_items": work_items,
        "run_id": RUN.run_id if RUN else None,
        "resume_from": RUN.resume_from if RUN else None,
        "version": VERSION,
        "started_at": utc_now(),
        "source": {
            **git_state(ROOT),
            "fingerprints": {
                path.relative_to(ROOT).as_posix(): source_hash(path) for path in SOURCE_FILES
            },
        },
        "environment": {
            "os": platform.platform(),
            "python": platform.python_version(),
            "session": 1,
            "creo_root": "D:\\Program Files\\PTC\\Creo 10.0.0.0",
        },
        "calls": [],
        "jobs": [],
        "checks": [],
        "status": "BLOCKED",
        "unverified": [],
    }


def write_report(name: str, report: dict, checks: Checks) -> dict:
    report["checks"] = checks.items
    report["status"] = "PASS" if checks.passed() else "FAIL"
    report["finished_at"] = utc_now()
    path = evidence_path(name)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return report


def write_blocked(name: str, report: dict, reason: str | None = None) -> dict:
    """Terminal BLOCKED evidence; keeps calls, jobs, checks and the reason."""
    report["status"] = "BLOCKED"
    report["finished_at"] = utc_now()
    if reason:
        report["blocked_reason"] = reason
    path = evidence_path(name)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return report


# ---------------------------------------------------------------------------
# Phase A - BUG-014 / BUG-196
# ---------------------------------------------------------------------------


def inspection_of(view: dict) -> dict:
    inspection = view.get("inspection")
    return inspection if isinstance(inspection, dict) else {}


async def phase_a(probe: Probe) -> dict:
    # DEV-115: reuse the report owned by the runner so calls/jobs/checks stay
    # attached to one object even when this phase ends with an exception.
    report = probe.report
    report["title"] = "assembly counts null / real zero / snapshot backfill"
    report["work_items"] = ["BUG-014", "BUG-196"]
    checks = Checks(report)
    startup = await probe.wait_startup()
    report["startup"] = startup
    checks.add(
        "startup_ready",
        startup.get("state") == "ready" and bool(startup.get("connected")),
        startup.get("state"),
    )
    if startup.get("state") != "ready":
        return write_blocked("phase_a", report, "startup did not reach ready")
    session = await probe.ok("creo_session_status", {})
    report["session"] = {
        key: session.get(key)
        for key in ("connected", "toolkit_code", "release_numeric", "server_version", "param_file")
        if key in session
    }

    # 1) Ordinary parts A and B, and a "real zero" sketch-only part Z.
    made_a = await probe.job(
        "creo_execute_plan",
        {"model_name": unique("f0490_a"), "operations": PLAN_A},
        "part_a_create",
    )
    part_a = {
        "model_id": made_a["model_id"],
        "revision": made_a["revision"],
        "job_id": made_a["job_id"],
    }
    result_a = made_a["terminal"].get("result") or {}
    a_inspect = inspection_of(
        await probe.ok("creo_inspect_model", {"model_id": part_a["model_id"], "detail": "compact"})
    )
    a_volume = a_inspect.get("volume_mm3")
    checks.add(
        "part_a_saved_verified",
        result_a.get("saved_file_reloaded_and_verified") is True,
        result_a.get("saved_file_reloaded_and_verified"),
    )
    checks.add(
        "part_a_volume_20000",
        isinstance(a_volume, (int, float)) and abs(a_volume - 20000.0) <= 0.01,
        a_volume,
    )
    checks.add(
        "part_a_surfaces_positive",
        isinstance((a_inspect.get("counts") or {}).get("surfaces"), int)
        and a_inspect["counts"]["surfaces"] > 0,
        (a_inspect.get("counts") or {}).get("surfaces"),
    )
    checks.add(
        "part_a_bodies_1",
        (a_inspect.get("counts") or {}).get("bodies") == 1,
        (a_inspect.get("counts") or {}).get("bodies"),
    )

    made_b = await probe.job(
        "creo_execute_plan",
        {"model_name": unique("f0490_b"), "operations": PLAN_B},
        "part_b_create",
    )
    part_b = {
        "model_id": made_b["model_id"],
        "revision": made_b["revision"],
        "job_id": made_b["job_id"],
    }
    result_b = made_b["terminal"].get("result") or {}
    b_inspect = inspection_of(
        await probe.ok("creo_inspect_model", {"model_id": part_b["model_id"], "detail": "compact"})
    )
    checks.add(
        "part_b_saved_verified",
        result_b.get("saved_file_reloaded_and_verified") is True,
        result_b.get("saved_file_reloaded_and_verified"),
    )
    checks.add(
        "part_b_volume_4000",
        isinstance(b_inspect.get("volume_mm3"), (int, float))
        and abs(b_inspect["volume_mm3"] - 4000.0) <= 0.01,
        b_inspect.get("volume_mm3"),
    )

    made_z = await probe.job(
        "creo_execute_plan",
        {"model_name": unique("f0490_z"), "operations": PLAN_Z},
        "part_z_create",
        allow_failure=True,
    )
    part_z = {
        "model_id": made_z.get("model_id"),
        "revision": made_z.get("revision"),
        "job_id": made_z.get("job_id"),
    }
    z_report = {"job_status": made_z.get("status")}
    if made_z.get("status") == "succeeded" and part_z["model_id"]:
        z_inspect = inspection_of(
            await probe.ok(
                "creo_inspect_model", {"model_id": part_z["model_id"], "detail": "compact"}
            )
        )
        z_report.update(
            counts=z_inspect.get("counts"),
            has_solid=z_inspect.get("has_solid"),
            inspection_available=z_inspect.get("inspection_available"),
        )
        checks.add(
            "part_z_real_zero_surfaces",
            (z_inspect.get("counts") or {}).get("surfaces") == 0,
            (z_inspect.get("counts") or {}).get("surfaces"),
        )
        checks.add(
            "part_z_no_solid", z_inspect.get("has_solid") is False, z_inspect.get("has_solid")
        )
    else:
        checks.add("part_z_create_succeeded", False, made_z.get("status"))
    report["parts"] = {"a": part_a, "b": part_b, "z": {**part_z, **z_report}}

    # 2) Assembly with two fixed components.
    operations = [
        {
            "op": "assemble_component",
            "label": f"component_{name}",
            "source_model_id": source["model_id"],
            "placement": "fixed",
        }
        for name, source in (("a", part_a), ("b", part_b))
    ]
    made_asm = await probe.job(
        "creo_execute_plan",
        {"model_name": unique("f0490_asm"), "model_type": "assembly", "operations": operations},
        "assembly_create",
    )
    asm_id = made_asm["model_id"]
    result_asm = made_asm["terminal"].get("result") or {}
    checks.add(
        "assembly_saved_verified",
        result_asm.get("saved_file_reloaded_and_verified") is True,
        result_asm.get("saved_file_reloaded_and_verified"),
    )
    report["assembly"] = {
        "model_id": asm_id,
        "job_id": made_asm["job_id"],
        "revision": made_asm["revision"],
    }

    # 3) Read-only refresh with snapshot backfill.
    refreshed = await probe.job(
        "creo_refresh_model",
        {"model_id": asm_id, "write_back_snapshot": True},
        "assembly_refresh_backfill",
    )
    asm_refresh_result = refreshed["terminal"].get("result") or {}
    report["assembly"]["refresh_job_id"] = refreshed["job_id"]
    report["assembly"]["snapshot_write_back"] = asm_refresh_result.get("snapshot_write_back")

    # a) compact job inspection_summary after write-back
    job_page = await probe.ok(
        "creo_get_job",
        {"job_id": refreshed["job_id"], "detail": "compact", "sections": ["inspection_summary"]},
    )
    job_result = job_page.get("result") or {}
    job_summary = job_result.get("inspection_summary")
    asm_compact = inspection_of(
        await probe.ok("creo_inspect_model", {"model_id": asm_id, "detail": "compact"})
    )
    components_page = await probe.ok(
        "creo_inspect_model",
        {"model_id": asm_id, "detail": "full", "section": "components", "limit": 200},
    )
    components = (components_page.get("data") or {}).get("components") or []

    def assembly_checks(label: str, summary: dict) -> None:
        counts = summary.get("counts") or {}
        for key in ("surfaces", "edges", "bodies"):
            checks.add(f"{label}_counts_{key}_null", counts.get(key) is None, counts.get(key))
        checks.add(
            f"{label}_counts_components_2", counts.get("components") == 2, counts.get("components")
        )
        checks.add(
            f"{label}_counts_applicability",
            summary.get("counts_applicability") == "not_applicable_for_assembly",
            summary.get("counts_applicability"),
        )
        checks.add(
            f"{label}_merged_counts_null",
            summary.get("merged_counts") is None,
            summary.get("merged_counts"),
        )
        checks.add(
            f"{label}_body_counts_null",
            summary.get("body_counts") is None,
            summary.get("body_counts"),
        )
        checks.add(
            f"{label}_surface_areas_state",
            summary.get("surface_areas_state") == "not_applicable",
            summary.get("surface_areas_state"),
        )
        volume = summary.get("volume_mm3")
        area = summary.get("total_surface_area_mm2")
        checks.add(
            f"{label}_volume_positive", isinstance(volume, (int, float)) and volume > 0, volume
        )
        checks.add(f"{label}_area_positive", isinstance(area, (int, float)) and area > 0, area)

    asm_summary = asm_compact
    assembly_checks("asm_inspect_compact", asm_summary)
    if isinstance(job_summary, dict):
        assembly_checks("asm_job_compact_summary", job_summary)
    else:
        checks.add("asm_job_compact_summary_present", False, job_summary)
    checks.add("asm_components_len_2", len(components) == 2, len(components))
    component_text = json.dumps(components, ensure_ascii=False)
    labels_ok = all(f"component_{name}" in component_text for name in ("a", "b"))
    checks.add(
        "asm_components_labels",
        labels_ok,
        [record.get("label") for record in components if isinstance(record, dict)],
    )
    report["assembly"]["inspect_compact"] = asm_summary
    report["assembly"]["job_inspection_summary"] = job_summary
    report["assembly"]["components"] = [
        {
            key: record.get(key)
            for key in ("label", "labels", "identity", "name")
            if isinstance(record, dict) and key in record
        }
        for record in components
    ]

    # 4) Part A snapshot backfill: revision/file bytes unchanged, measured_at moves.
    before_view = await probe.ok(
        "creo_inspect_model", {"model_id": part_a["model_id"], "detail": "compact"}
    )
    before_snapshot = before_view.get("snapshot") or {}
    part_file = Path(before_view.get("part_file"))
    before_sha = sha256_file(part_file)
    report["snapshot_backfill"] = {
        "model_id": part_a["model_id"],
        "part_file": str(part_file),
        "before_sha256": before_sha,
        "before_snapshot": before_snapshot,
    }
    part_refreshed = await probe.job(
        "creo_refresh_model",
        {"model_id": part_a["model_id"], "write_back_snapshot": True},
        "part_a_refresh_backfill",
    )
    after_view = await probe.ok(
        "creo_inspect_model", {"model_id": part_a["model_id"], "detail": "compact"}
    )
    after_snapshot = after_view.get("snapshot") or {}
    after_sha = sha256_file(Path(after_view.get("part_file")))
    surfaces_page = await probe.ok(
        "creo_inspect_model",
        {"model_id": part_a["model_id"], "detail": "full", "section": "surfaces", "limit": 200},
    )
    surfaces = (surfaces_page.get("data") or {}).get("surfaces") or []
    after_summary = inspection_of(after_view)
    surfaces_all_areas = bool(surfaces) and all(
        isinstance(record, dict) and isinstance(record.get("area_mm2"), (int, float))
        for record in surfaces
    )
    part_refresh_result = part_refreshed["terminal"].get("result") or {}
    part_job_page = await probe.ok(
        "creo_get_job",
        {
            "job_id": part_refreshed["job_id"],
            "detail": "compact",
            "sections": ["inspection_summary"],
        },
    )
    part_job_summary = (part_job_page.get("result") or {}).get("inspection_summary") or {}

    def surface_flag(summary: dict) -> bool:
        return (
            summary.get("surface_areas_available") is True
            and summary.get("surface_areas_state") == "complete"
        )

    checks.add(
        "part_a_compact_surface_areas_complete",
        surface_flag(after_summary),
        {
            "available": after_summary.get("surface_areas_available"),
            "state": after_summary.get("surface_areas_state"),
        },
    )
    checks.add(
        "part_a_job_surface_areas_complete",
        surface_flag(part_job_summary),
        {
            "available": part_job_summary.get("surface_areas_available"),
            "state": part_job_summary.get("surface_areas_state"),
        },
    )
    checks.add(
        "part_a_full_surfaces_all_areas",
        surfaces_all_areas,
        {
            "count": len(surfaces),
            "areas": [record.get("area_mm2") for record in surfaces if isinstance(record, dict)][
                :10
            ],
        },
    )
    checks.add(
        "part_a_backfill_applied",
        part_refresh_result.get("snapshot_write_back", {}).get("applied") is True,
        part_refresh_result.get("snapshot_write_back"),
    )
    checks.add(
        "part_a_revision_unchanged",
        after_view.get("revision") == before_view.get("revision"),
        {"before": before_view.get("revision"), "after": after_view.get("revision")},
    )
    checks.add(
        "part_a_part_file_unchanged",
        str(after_view.get("part_file")) == str(part_file),
        {"before": str(part_file), "after": after_view.get("part_file")},
    )
    checks.add(
        "part_a_sha256_unchanged",
        after_sha == before_sha,
        {"before": before_sha, "after": after_sha},
    )
    checks.add(
        "part_a_snapshot_at_preserved",
        after_snapshot.get("at") == before_snapshot.get("at"),
        {"before": before_snapshot.get("at"), "after": after_snapshot.get("at")},
    )
    checks.add(
        "part_a_saved_at_preserved",
        after_snapshot.get("saved_at") == before_snapshot.get("saved_at"),
        {"before": before_snapshot.get("saved_at"), "after": after_snapshot.get("saved_at")},
    )
    refreshed_at = after_snapshot.get("refreshed_at")
    checks.add(
        "part_a_measured_at_is_refreshed_at",
        bool(refreshed_at) and after_snapshot.get("measured_at") == refreshed_at,
        {"measured_at": after_snapshot.get("measured_at"), "refreshed_at": refreshed_at},
    )
    checks.add(
        "part_a_measured_at_moved_forward",
        isinstance(after_snapshot.get("measured_at"), str)
        and after_snapshot.get("measured_at") > (before_snapshot.get("measured_at") or ""),
        {"before": before_snapshot.get("measured_at"), "after": after_snapshot.get("measured_at")},
    )
    checks.add(
        "part_a_measured_at_source_refresh",
        after_snapshot.get("measured_at_source") == "refresh",
        after_snapshot.get("measured_at_source"),
    )
    report["snapshot_backfill"].update(
        {
            "after_sha256": after_sha,
            "after_snapshot": after_snapshot,
            "after_inspection": {
                key: after_summary.get(key)
                for key in (
                    "counts",
                    "surface_areas_available",
                    "surface_areas_state",
                    "merged_counts",
                    "total_surface_area_mm2",
                    "volume_mm3",
                )
            },
            "refresh_job_id": part_refreshed["job_id"],
            "refresh_snapshot_write_back": part_refresh_result.get("snapshot_write_back"),
            "job_inspection_summary": part_job_summary,
            "full_surfaces": [
                {"id": record.get("id"), "area_mm2": record.get("area_mm2")}
                for record in surfaces
                if isinstance(record, dict)
            ],
        }
    )
    return write_report("phase_a", report, checks)


# ---------------------------------------------------------------------------
# Phase B - BUG-204 (callback not loaded vs a real disconnect)
# ---------------------------------------------------------------------------


def kill_creo() -> dict:
    """DEV-115: terminate only Creo processes attributable to THIS run.

    The old implementation ran `taskkill /F /IM xtop.exe` / `nmsd.exe`, which
    killed every Creo session on the machine. Now the run-scoped marker (or a
    PID registered by this run) decides ownership; any unattributable session
    raises SessionBlocked so the phase finishes BLOCKED without killing.
    """
    return current_context().session.guard_and_kill()


def callback_fields(status: dict) -> dict:
    session = status.get("session") if isinstance(status.get("session"), dict) else {}
    return {
        "readiness": status.get("readiness"),
        "reason": status.get("reason"),
        "connected": status.get("connected", session.get("connected")),
        "session_connected": session.get("connected"),
        "connection_state": session.get("connection_state"),
        "toolkit_code": session.get("toolkit_code"),
        "next_action": status.get("next_action"),
        "instruction": str(status.get("instruction") or "")[:400],
    }


async def phase_b(probe: Probe) -> dict:
    report = probe.report
    report["title"] = "callback not loaded vs real disconnect"
    report["work_items"] = ["BUG-204"]
    checks = Checks(report)
    startup = await probe.wait_startup()
    report["startup"] = {"state": startup.get("state"), "connected": startup.get("connected")}
    checks.add("startup_ready", startup.get("state") == "ready", startup.get("state"))
    if startup.get("state") != "ready":
        return write_blocked("phase_b", report, "startup did not reach ready")

    status = await probe.ok("creo_callback_status", {})
    report["cold_callback"] = callback_fields(status)
    cold_not_loaded = status.get("readiness") == "not_loaded"
    checks.add("cold_callback_not_loaded", cold_not_loaded, report["cold_callback"])
    if not cold_not_loaded:
        report["note"] = (
            "callback was already ready; the cold not_loaded branch could not be observed"
        )
        return write_report("phase_b", report, checks)

    # Ordinary modeling must still work with the callback not loaded.
    small = await probe.job(
        "creo_execute_plan",
        {"model_name": unique("f0490_b6"), "operations": PLAN_SMALL},
        "b6_ordinary_extrude_cold",
    )
    small_result = small["terminal"].get("result") or {}
    checks.add(
        "b6_ordinary_saved_verified",
        small_result.get("saved_file_reloaded_and_verified") is True,
        small_result.get("saved_file_reloaded_and_verified"),
    )
    small_inspection = inspection_of(
        await probe.ok("creo_inspect_model", {"model_id": small["model_id"], "detail": "compact"})
    )
    checks.add(
        "b6_volume_1000",
        isinstance(small_inspection.get("volume_mm3"), (int, float))
        and abs(small_inspection["volume_mm3"] - 1000.0) <= 0.01,
        small_inspection.get("volume_mm3"),
    )
    after_small = await probe.ok("creo_startup_status", {})
    report["b6_after_small_startup"] = {
        "state": after_small.get("state"),
        "connected": after_small.get("connected"),
    }
    checks.add(
        "b6_startup_still_ready", after_small.get("state") == "ready", after_small.get("state")
    )

    # Real disconnect.
    report["kill"] = kill_creo()
    await asyncio.sleep(5)
    broken = await probe.call("creo_callback_status", {})
    broken_payload = broken["result"] if isinstance(broken["result"], dict) else {}
    report["disconnected_callback"] = {
        **callback_fields(broken_payload),
        "is_error": broken["is_error"],
        "error_text": broken.get("error_text"),
    }
    disconnected = (
        report["disconnected_callback"].get("session_connected") is False
        or report["disconnected_callback"].get("connected") is False
    )
    checks.add("b7_callback_reports_disconnected", disconnected, report["disconnected_callback"])
    reason = str(report["disconnected_callback"].get("reason") or "")
    checks.add(
        "b7_callback_reason_connection_failure",
        any(
            token in reason
            for token in ("connection_failed", "not_found", "no_session", "unreadable", "probe")
        ),
        reason,
    )

    refused = await probe.call(
        "creo_execute_plan", {"model_name": unique("f0490_b7"), "operations": PLAN_SMALL}
    )
    refused_payload = refused["result"] if isinstance(refused["result"], dict) else {}
    message = refused.get("error_text") or str(refused_payload.get("message") or "")
    report["b7_refusal"] = {
        "is_error": refused["is_error"],
        "job_id": refused_payload.get("job_id"),
        "message": message[:1200],
    }
    checks.add(
        "b7_refused_before_job",
        refused["is_error"] and not refused_payload.get("job_id"),
        report["b7_refusal"],
    )
    checks.add(
        "b7_recovery_retry_hint", "creo_startup_status(retry=true)" in message, message[:400]
    )
    checks.add(
        "b7_recovery_force_new_session_hint", "force_new_session=true" in message, message[:400]
    )

    recovered = await probe.wait_startup(retry=True, force_new_session=True)
    report["b7_recovered_startup"] = {
        "state": recovered.get("state"),
        "connected": recovered.get("connected"),
    }
    checks.add("b7_recovered_ready", recovered.get("state") == "ready", recovered.get("state"))
    if recovered.get("state") != "ready":
        return write_report("phase_b", report, checks)

    liveness = await probe.ok("creo_session_status", {})
    report["b7_liveness"] = {
        "connected": liveness.get("connected"),
        "toolkit_code": liveness.get("toolkit_code"),
    }
    checks.add("b7_liveness_connected", liveness.get("connected") is True, report["b7_liveness"])

    again = await probe.job(
        "creo_execute_plan",
        {"model_name": unique("f0490_b7b"), "operations": PLAN_SMALL},
        "b7_ordinary_after_recovery",
    )
    again_result = again["terminal"].get("result") or {}
    checks.add(
        "b7_ordinary_after_recovery_verified",
        again_result.get("saved_file_reloaded_and_verified") is True,
        again_result.get("saved_file_reloaded_and_verified"),
    )
    again_inspection = inspection_of(
        await probe.ok("creo_inspect_model", {"model_id": again["model_id"], "detail": "compact"})
    )
    checks.add(
        "b7_volume_1000_after_recovery",
        isinstance(again_inspection.get("volume_mm3"), (int, float))
        and abs(again_inspection["volume_mm3"] - 1000.0) <= 0.01,
        again_inspection.get("volume_mm3"),
    )
    return write_report("phase_b", report, checks)


# ---------------------------------------------------------------------------
# Phase C - BUG-203/205/206, FEAT-094
# ---------------------------------------------------------------------------

# Real-mode session files. DEV-115 keeps these locations for Creo startup, but
# all writes now go through SessionIsolation (snapshot + verified restore) and
# use a run-scoped directory in stand-in mode.
TEMP_CONFIG = ROOT / "build/creo_session/config.pro"
TEMP_PROTK = ROOT / "build/creo_session/blend_callback_test_protk.dat"


def write_callback_bootstrap() -> dict:
    """DEV-115: snapshot the shared config.pro before touching it."""
    ctx = current_context()
    source = ROOT / "build/blend_callback_protk.dat"
    if ctx.stand_in:
        text = (
            f"! stand-in callback bootstrap for {ctx.run_id}\n"
            "name stand_in_callback\n"
            "delay_start false\n"
        )
    elif source.is_file():
        text = source.read_text(encoding="utf-8")
        if "delay_start true" not in text:
            raise RuntimeError("build/blend_callback_protk.dat no longer has delay_start true")
        text = text.replace("delay_start true", "delay_start false")
    else:
        raise RuntimeError("build/blend_callback_protk.dat is missing")
    return ctx.session.write_bootstrap(text)


def remove_callback_bootstrap() -> None:
    """DEV-115: restore the exact pre-run bytes, also on the exception path."""
    current_context().session.restore()


def gear10_like_entities(gap_mm: float = 8.215e-7) -> list[dict]:
    """The repository's 0.50.0 fixture: 10 closed 4-arc contours (40 arcs)."""
    from tests.unit.test_arc_endpoint_welding import _gear10_like_entities

    return _gear10_like_entities(gap_mm=gap_mm)


def weld_sketch(gap_mm: float = 8.215e-7, **overrides) -> dict:
    operation = {
        "op": "sketch",
        "label": "weld_profile",
        "plane": "XY",
        "entities": gear10_like_entities(gap_mm=gap_mm),
    }
    operation.update(overrides)
    return operation


def weld_plan(gap_mm: float = 8.215e-7, depth: float = 0.353352, **overrides) -> list[dict]:
    return [weld_sketch(gap_mm=gap_mm, **overrides), box_extrude("weld_ext", "weld_profile", depth)]


async def alias_feature_id(probe: Probe, model_id: str, label: str) -> int | None:
    page = await probe.ok(
        "creo_inspect_model",
        {"model_id": model_id, "detail": "full", "section": "aliases", "limit": 200},
    )
    for record in (page.get("data") or {}).get("aliases") or []:
        if isinstance(record, dict) and record.get("name") == label:
            value = record.get("value") or {}
            feature_id = value.get("feature_id")
            return feature_id if isinstance(feature_id, int) else None
    return None


async def feature_ids(probe: Probe, model_id: str) -> list[int]:
    page = await probe.ok(
        "creo_inspect_model",
        {"model_id": model_id, "detail": "full", "section": "features", "limit": 200},
    )
    return [
        record.get("id")
        for record in (page.get("data") or {}).get("features") or []
        if isinstance(record.get("id"), int)
    ]


def operation_result(terminal: dict, op_name: str) -> dict:
    result = terminal.get("result") or {}
    for operation in result.get("operations") or []:
        if isinstance(operation, dict) and operation.get("op") == op_name:
            return operation
    return {}


async def wait_callback(probe: Probe, budget: float = 120.0) -> dict:
    deadline = time.monotonic() + budget
    status: dict = {}
    while time.monotonic() < deadline:
        status = await probe.ok("creo_callback_status", {})
        if status.get("readiness") == "ready":
            return status
        await asyncio.sleep(3)
    return status


async def phase_c(probe: Probe) -> dict:
    report = probe.report
    report["title"] = "Creo 10 gating, callback load, loft/seed/weld"
    report["work_items"] = ["BUG-203", "BUG-205", "BUG-206", "FEAT-094"]
    checks = Checks(report)
    startup = await probe.wait_startup()
    report["startup"] = {"state": startup.get("state"), "connected": startup.get("connected")}
    if startup.get("state") != "ready":
        return write_blocked("phase_c", report, "startup did not reach ready")

    # Force a cold, callback-free session for step 8.
    remove_callback_bootstrap()
    initial = await probe.ok("creo_callback_status", {})
    if initial.get("readiness") != "not_loaded":
        report["forced_cold_kill"] = kill_creo()
        await asyncio.sleep(5)
        startup = await probe.wait_startup(retry=True, force_new_session=True)
        report["startup"] = {"state": startup.get("state"), "connected": startup.get("connected")}
        initial = await probe.ok("creo_callback_status", {})
    report["cold_callback"] = callback_fields(initial)
    checks.add(
        "c8_cold_callback_not_loaded",
        initial.get("readiness") == "not_loaded",
        report["cold_callback"],
    )

    # Step 8a: element_tree surface_loft must be refused before a job on Creo 10.
    line_ckpt = await probe.job(
        "creo_execute_plan",
        {"model_name": unique("f0490_c8a"), "operations": line_sections()},
        "c8a_line_checkpoint",
    )
    surface_rejected = await probe.call(
        "creo_surface_loft",
        {
            "model_id": line_ckpt["model_id"],
            "expected_revision": line_ckpt["revision"],
            "label": "sl_element_tree",
            "sections": ["sl_a", "sl_b"],
            "interpolation": "straight",
            "creation_route": "element_tree",
            "accept_unverified_completion": True,
        },
    )
    surface_payload = (
        surface_rejected["result"] if isinstance(surface_rejected["result"], dict) else {}
    )
    surface_message = surface_rejected.get("error_text") or str(
        surface_payload.get("message") or ""
    )
    report["c8a_surface_loft_element_tree"] = {
        "is_error": surface_rejected["is_error"],
        "job_id": surface_payload.get("job_id"),
        "message": surface_message[:1200],
    }
    checks.add(
        "c8a_element_tree_refused_before_job",
        surface_rejected["is_error"] and not surface_payload.get("job_id"),
        report["c8a_surface_loft_element_tree"],
    )
    checks.add(
        "c8a_message_names_creo10",
        "Creo 10" in surface_message or "release_numeric=42" in surface_message,
        surface_message[:400],
    )
    checks.add(
        "c8a_message_names_element_tree", "element_tree" in surface_message, surface_message[:400]
    )
    checks.add(
        "c8a_message_offers_resident_panel",
        "resident_panel" in surface_message,
        surface_message[:400],
    )

    # Step 8b: creo_loft must be refused with BLEND_CALLBACK_SETUP_REQUIRED.
    circle_ckpt = await probe.job(
        "creo_execute_plan",
        {"model_name": unique("f0490_c8b"), "operations": circle_sections()},
        "c8b_circle_checkpoint",
    )
    before_view = await probe.ok(
        "creo_inspect_model", {"model_id": circle_ckpt["model_id"], "detail": "compact"}
    )
    before_sha = sha256_file(Path(before_view["part_file"]))
    loft_rejected = await probe.call(
        "creo_loft",
        {
            "model_id": circle_ckpt["model_id"],
            "expected_revision": circle_ckpt["revision"],
            "label": "blend_c8b",
            "sections": ["sk_a", "sk_b"],
            "interpolation": "straight",
        },
    )
    loft_payload = loft_rejected["result"] if isinstance(loft_rejected["result"], dict) else {}
    loft_message = loft_rejected.get("error_text") or str(loft_payload.get("message") or "")
    after_view = await probe.ok(
        "creo_inspect_model", {"model_id": circle_ckpt["model_id"], "detail": "compact"}
    )
    after_sha = sha256_file(Path(after_view["part_file"]))
    report["c8b_loft_preflight"] = {
        "is_error": loft_rejected["is_error"],
        "job_id": loft_payload.get("job_id"),
        "message": loft_message[:1200],
        "model_unchanged": before_view.get("revision") == after_view.get("revision")
        and before_sha == after_sha,
    }
    checks.add(
        "c8b_loft_refused_before_job",
        loft_rejected["is_error"] and not loft_payload.get("job_id"),
        report["c8b_loft_preflight"],
    )
    checks.add(
        "c8b_blend_callback_setup_required",
        "BLEND_CALLBACK_SETUP_REQUIRED" in loft_message,
        loft_message[:400],
    )
    checks.add("c8b_model_unchanged", report["c8b_loft_preflight"]["model_unchanged"])

    # Step 9: load the callback from a temporary config.pro/protk.dat in creo_session.
    report["callback_bootstrap"] = write_callback_bootstrap()
    report["kill_for_callback"] = kill_creo()
    await asyncio.sleep(5)
    started = await probe.wait_startup(retry=True, force_new_session=True)
    report["callback_startup"] = {
        "state": started.get("state"),
        "connected": started.get("connected"),
    }
    checks.add(
        "c9_startup_ready_after_restart", started.get("state") == "ready", started.get("state")
    )
    callback = await wait_callback(probe)
    report["callback_after_load"] = callback_fields(callback)
    callback_ready = callback.get("readiness") == "ready"
    checks.add("c9_callback_ready", callback_ready, report["callback_after_load"])
    if not callback_ready:
        report["unverified"].append(
            "callback did not reach ready from the temporary config.pro/protk.dat; positive loft checks not run"
        )
        return write_report("phase_c", report, checks)

    # Step 10-1: minimal two-circle creo_loft.
    loft_ckpt = await probe.job(
        "creo_execute_plan",
        {"model_name": unique("f0490_c10"), "operations": circle_sections()},
        "c10_loft_checkpoint",
    )
    first = await probe.job(
        "creo_loft",
        {
            "model_id": loft_ckpt["model_id"],
            "expected_revision": loft_ckpt["revision"],
            "label": "blend_probe",
            "sections": ["sk_a", "sk_b"],
            "interpolation": "straight",
        },
        "c10_loft_minimal",
    )
    first_result = first["terminal"].get("result") or {}
    first_feature = await alias_feature_id(probe, loft_ckpt["model_id"], "blend_probe")
    first_inspection = inspection_of(
        await probe.ok(
            "creo_inspect_model", {"model_id": loft_ckpt["model_id"], "detail": "compact"}
        )
    )
    report["c10_loft"] = {
        "model_id": loft_ckpt["model_id"],
        "job_id": first["job_id"],
        "feature_id": first_feature,
        "saved_file_reloaded_and_verified": first_result.get("saved_file_reloaded_and_verified"),
        "volume_mm3": first_inspection.get("volume_mm3"),
    }
    checks.add(
        "c10_loft_saved_verified",
        first_result.get("saved_file_reloaded_and_verified") is True,
        first_result.get("saved_file_reloaded_and_verified"),
    )
    checks.add(
        "c10_loft_feature_present",
        first_feature in await feature_ids(probe, loft_ckpt["model_id"]),
        first_feature,
    )
    checks.add(
        "c10_loft_volume_5131",
        isinstance(first_inspection.get("volume_mm3"), (int, float))
        and abs(first_inspection["volume_mm3"] - 4900 * math.pi / 3) <= 0.5,
        first_inspection.get("volume_mm3"),
    )

    # Step 10-2: resident_panel surface loft, two 10 mm lines 10 mm apart -> 100 mm2.
    surface_ckpt = await probe.job(
        "creo_execute_plan",
        {"model_name": unique("f0490_c10s"), "operations": line_sections(10.0, 10.0)},
        "c10s_surface_checkpoint",
    )
    panel = await probe.job(
        "creo_surface_loft",
        {
            "model_id": surface_ckpt["model_id"],
            "expected_revision": surface_ckpt["revision"],
            "label": "panel_surface",
            "sections": [
                {"label": "sl_a", "open_confirmed": True},
                {"label": "sl_b", "open_confirmed": True},
            ],
            "interpolation": "straight",
            "creation_route": "resident_panel",
        },
        "c10_surface_loft_panel",
        allow_failure=True,
    )
    panel_result = (panel.get("terminal") or {}).get("result") or {}
    panel_op = operation_result(panel.get("terminal") or {}, "surface_loft")
    quilts_page = await probe.ok(
        "creo_inspect_model",
        {"model_id": surface_ckpt["model_id"], "detail": "full", "section": "quilts", "limit": 50},
    )
    quilts = (quilts_page.get("data") or {}).get("quilts") or []
    panel_area = panel_op.get("surface_area_mm2") if isinstance(panel_op, dict) else None
    if not isinstance(panel_area, (int, float)) and quilts:
        panel_area = quilts[0].get("area_mm2")
    panel_view = await probe.ok(
        "creo_inspect_model", {"model_id": surface_ckpt["model_id"], "detail": "compact"}
    )
    panel_inspection = inspection_of(panel_view)
    report["c10_surface_loft"] = {
        "model_id": surface_ckpt["model_id"],
        "job_id": panel["job_id"],
        "status": panel.get("status"),
        "message": str((panel["terminal"].get("message") if panel.get("terminal") else "") or "")[
            :600
        ],
        "surface_area_mm2": panel_area,
        "quilts": [
            {"quilt_id": q.get("quilt_id"), "area_mm2": q.get("area_mm2")}
            for q in quilts
            if isinstance(q, dict)
        ],
        "has_solid": panel_inspection.get("has_solid"),
        "saved_file_reloaded_and_verified": panel_result.get("saved_file_reloaded_and_verified"),
    }
    if panel.get("status") == "succeeded":
        checks.add(
            "c10_surface_panel_saved_verified",
            panel_result.get("saved_file_reloaded_and_verified") is True,
            panel_result.get("saved_file_reloaded_and_verified"),
        )
        checks.add(
            "c10_surface_area_100",
            isinstance(panel_area, (int, float)) and abs(panel_area - 100.0) <= 0.5,
            panel_area,
        )
        checks.add(
            "c10_surface_no_solid",
            panel_inspection.get("has_solid") is False,
            panel_inspection.get("has_solid"),
        )
    else:
        checks.add(
            "c10_surface_panel_succeeded",
            False,
            {"status": panel.get("status"), "message": report["c10_surface_loft"]["message"]},
        )

    # Step 10-3: append a second loft to the same model.
    append_sketch = await probe.job(
        "creo_execute_plan",
        {
            "model_id": loft_ckpt["model_id"],
            "expected_revision": first["revision"],
            "operations": [
                {
                    "op": "sketch",
                    "label": "sk_c",
                    "plane": "XY",
                    "offset": 40.0,
                    "entities": [
                        {"type": "circle", "name": "c_c", "center": [0, 0], "radius": 8.0}
                    ],
                },
                {
                    "op": "sketch",
                    "label": "sk_d",
                    "plane": "XY",
                    "offset": 55.0,
                    "entities": [
                        {"type": "circle", "name": "c_d", "center": [0, 0], "radius": 4.0}
                    ],
                },
            ],
        },
        "c10_append_sketches",
    )
    second = await probe.job(
        "creo_loft",
        {
            "model_id": loft_ckpt["model_id"],
            "expected_revision": append_sketch["revision"],
            "label": "blend_second",
            "sections": ["sk_c", "sk_d"],
            "interpolation": "straight",
        },
        "c10_loft_append",
    )
    second_result = second["terminal"].get("result") or {}
    second_feature = await alias_feature_id(probe, loft_ckpt["model_id"], "blend_second")
    ids = await feature_ids(probe, loft_ckpt["model_id"])
    report["c10_append"] = {
        "model_id": loft_ckpt["model_id"],
        "job_id": second["job_id"],
        "revision_before": first["revision"],
        "revision_after": second["revision"],
        "feature_id": second_feature,
        "both_features_present": first_feature in ids and second_feature in ids,
        "saved_file_reloaded_and_verified": second_result.get("saved_file_reloaded_and_verified"),
    }
    checks.add(
        "c10_append_revision_incremented",
        isinstance(second["revision"], int) and second["revision"] > first["revision"],
        report["c10_append"],
    )
    checks.add("c10_append_both_features", report["c10_append"]["both_features_present"], ids)
    checks.add(
        "c10_append_saved_verified",
        second_result.get("saved_file_reloaded_and_verified") is True,
        second_result.get("saved_file_reloaded_and_verified"),
    )

    # Step 11: seed matrix.
    seeds = await probe.ok("creo_list_seeds", {})
    matrix = seeds.get("seeds") or []
    report["seed_matrix"] = {
        "target_scope": seeds.get("target_scope"),
        "explicit_seed_section_range": seeds.get("explicit_seed_section_range"),
        "available_combinations": seeds.get("available_combinations"),
        "missing_bundled_combinations": seeds.get("missing_bundled_combinations"),
        "statuses": {
            f"{row.get('section_count')}/{row.get('interpolation')}": row.get("available")
            for row in matrix
            if isinstance(row, dict) and row.get("section_count") in (2, 5, 7)
        },
    }

    def seed_available(count: int) -> bool:
        return any(
            isinstance(row, dict)
            and row.get("section_count") == count
            and row.get("interpolation") == "straight"
            and row.get("available") is True
            for row in matrix
        )

    checks.add(
        "c11_seed_2_straight_available", seed_available(2), report["seed_matrix"]["statuses"]
    )
    checks.add(
        "c11_seed_5_straight_absent", not seed_available(5), report["seed_matrix"]["statuses"]
    )
    checks.add(
        "c11_seed_7_straight_absent", not seed_available(7), report["seed_matrix"]["statuses"]
    )
    checks.add(
        "c11_target_scope_new_part_only",
        seeds.get("target_scope") == "new_part_only",
        seeds.get("target_scope"),
    )
    checks.add(
        "c11_explicit_range_2_20",
        seeds.get("explicit_seed_section_range") == [2, 20],
        seeds.get("explicit_seed_section_range"),
    )

    seeded = await probe.job(
        "creo_new_loft_part",
        {"sections": circle_sections(), "label": "seed_probe", "interpolation": "straight"},
        "c11_default_seed_2",
    )
    seeded_result = seeded["terminal"].get("result") or {}
    seeded_inspection = inspection_of(
        await probe.ok("creo_inspect_model", {"model_id": seeded["model_id"], "detail": "compact"})
    )
    report["default_seed"] = {
        "model_id": seeded["model_id"],
        "job_id": seeded["job_id"],
        "saved_file_reloaded_and_verified": seeded_result.get("saved_file_reloaded_and_verified"),
        "volume_mm3": seeded_inspection.get("volume_mm3"),
    }
    checks.add(
        "c11_default_seed_saved_verified",
        seeded_result.get("saved_file_reloaded_and_verified") is True,
        seeded_result.get("saved_file_reloaded_and_verified"),
    )
    checks.add(
        "c11_default_seed_volume_5131",
        isinstance(seeded_inspection.get("volume_mm3"), (int, float))
        and abs(seeded_inspection["volume_mm3"] - 4900 * math.pi / 3) <= 0.5,
        seeded_inspection.get("volume_mm3"),
    )
    gaps = {}
    for count in (5, 7):
        rejection = await probe.call(
            "creo_new_loft_part",
            {
                "sections": circle_sections(
                    [
                        (0.0, 10.0),
                        (12.5, 9.0),
                        (25.0, 8.0),
                        (37.5, 7.0),
                        (50.0, 6.0),
                        (62.5, 5.0),
                        (75.0, 4.0),
                    ][:count]
                ),
                "label": f"seed_gap_{count}",
                "interpolation": "straight",
            },
        )
        payload = rejection["result"] if isinstance(rejection["result"], dict) else {}
        message = rejection.get("error_text") or str(payload.get("message") or "")
        gaps[count] = {
            "is_error": rejection["is_error"],
            "job_id": payload.get("job_id"),
            "message": message[:900],
        }
        checks.add(
            f"c11_missing_{count}_refused_before_job",
            rejection["is_error"] and not payload.get("job_id"),
            gaps[count],
        )
        checks.add(
            f"c11_missing_{count}_lists_installed",
            "Installed choices" in message or "No verified local seed matches" in message,
            message[:300],
        )
    report["seed_gaps"] = gaps

    # Step 12: 40-arc weld fixture, ~8.2e-7 mm seam.
    gap_mm = 8.2e-7
    default_weld = await probe.job(
        "creo_execute_plan",
        {
            "model_name": unique("f0490_c12a"),
            "operations": weld_plan(gap_mm=gap_mm, endpoint_policy="weld"),
        },
        "c12a_weld_policy_default",
        allow_failure=True,
    )
    default_op = operation_result(default_weld.get("terminal") or {}, "sketch")
    receipt = default_op.get("endpoint_weld") if isinstance(default_op, dict) else None
    default_message = str(((default_weld.get("terminal") or {}).get("message")) or "")
    max_gap = None
    if isinstance(receipt, dict):
        pairs = receipt.get("pairs") or []
        gaps_seen = [
            p.get("gap_mm")
            for p in pairs
            if isinstance(p, dict) and isinstance(p.get("gap_mm"), (int, float))
        ]
        if gaps_seen:
            max_gap = max(gaps_seen)
        elif isinstance(receipt.get("max_move_mm"), (int, float)):
            max_gap = receipt["max_move_mm"] * 2.0
    recovery_hint = "snap_endpoints" in default_message or any(
        "snap_endpoints" in str(step) for step in ((receipt or {}).get("recovery_steps") or [])
    )
    diagnostic_ok = isinstance(receipt, dict) and (
        max_gap is not None or receipt.get("candidate_pairs") == 0 or recovery_hint
    )
    report["c12a_weld_default"] = {
        "job_id": default_weld["job_id"],
        "status": default_weld.get("status"),
        "message": default_message[:900],
        "constructed_seam_gap_mm": gap_mm,
        "endpoint_weld": receipt,
        "max_gap_mm": max_gap,
        "recovery_hint_mentions_snap": recovery_hint,
    }
    checks.add("c12a_diagnostic_executable", diagnostic_ok, report["c12a_weld_default"])

    entity_names = [entity["name"] for entity in gear10_like_entities(gap_mm=gap_mm)]
    explicit_pairs = [
        {
            "a": {"entity": entity_names[index], "point": "end"},
            "b": {"entity": entity_names[(index + 1) % len(entity_names)], "point": "start"},
            "gap_mm": gap_mm,
            "required_move_mm": gap_mm / 2.0,
        }
        for index in range(20)
    ]
    pair_rejection = await probe.call(
        "creo_execute_plan",
        {
            "model_name": unique("f0490_c12b"),
            "operations": weld_plan(
                gap_mm=gap_mm, endpoint_policy="weld", weld_pairs=explicit_pairs
            ),
        },
    )
    pair_payload = pair_rejection["result"] if isinstance(pair_rejection["result"], dict) else {}
    pair_message = pair_rejection.get("error_text") or str(pair_payload.get("message") or "")
    report["c12b_explicit_weld_pairs"] = {
        "is_error": pair_rejection["is_error"],
        "job_id": pair_payload.get("job_id"),
        "message": pair_message[:900],
    }
    checks.add(
        "c12b_weld_pairs_refused_before_job",
        pair_rejection["is_error"] and not pair_payload.get("job_id"),
        report["c12b_explicit_weld_pairs"],
    )
    checks.add(
        "c12b_message_internal_generation",
        "generated internally" in pair_message,
        pair_message[:300],
    )
    checks.add(
        "c12b_message_names_alternative",
        "endpoint_policy" in pair_message or "snap_endpoints" in pair_message,
        pair_message[:300],
    )

    snapped = await probe.job(
        "creo_execute_plan",
        {
            "model_name": unique("f0490_c12c"),
            "operations": weld_plan(gap_mm=gap_mm, snap_endpoints=True, max_endpoint_move_mm=0.01),
        },
        "c12c_snap_endpoints",
        allow_failure=True,
    )
    snapped_result = (snapped.get("terminal") or {}).get("result") or {}
    snapped_op = operation_result(snapped.get("terminal") or {}, "sketch")
    snapped_receipt = snapped_op.get("endpoint_weld") if isinstance(snapped_op, dict) else None
    snapped_inspection = (
        inspection_of(
            await probe.ok(
                "creo_inspect_model", {"model_id": snapped["model_id"], "detail": "compact"}
            )
        )
        if snapped.get("model_id")
        else {}
    )
    report["c12c_snap"] = {
        "job_id": snapped["job_id"],
        "status": snapped.get("status"),
        "message": str(((snapped.get("terminal") or {}).get("message")) or "")[:900],
        "saved_file_reloaded_and_verified": snapped_result.get("saved_file_reloaded_and_verified"),
        "snap_applied_pairs": (snapped_receipt or {}).get("snap_applied_pairs"),
        "welded_pairs": (snapped_receipt or {}).get("welded_pairs"),
        "volume_mm3": snapped_inspection.get("volume_mm3"),
        "fixture_note": "equivalent fixture passed; the external gear10.json original was not verified",
    }
    checks.add("c12c_snap_succeeded", snapped.get("status") == "succeeded", report["c12c_snap"])
    checks.add(
        "c12c_snap_saved_verified",
        snapped_result.get("saved_file_reloaded_and_verified") is True,
        snapped_result.get("saved_file_reloaded_and_verified"),
    )
    if snapped.get("status") == "succeeded" and isinstance(snapped_receipt, dict):
        checks.add(
            "c12c_snap_applied_pairs_40",
            snapped_receipt.get("snap_applied_pairs") == 40,
            snapped_receipt.get("snap_applied_pairs"),
        )
        checks.add(
            "c12c_volume_184_9802",
            isinstance(snapped_inspection.get("volume_mm3"), (int, float))
            and abs(snapped_inspection["volume_mm3"] - 184.98029560513092) <= 0.02,
            snapped_inspection.get("volume_mm3"),
        )
        checks.add(
            "c12c_welded_pairs_reported",
            "welded_pairs" in snapped_receipt,
            snapped_receipt.get("welded_pairs"),
        )
    else:
        checks.add("c12c_snap_receipt_present", False, snapped_receipt)

    # Step 13: capability snapshot (record facts only).
    compact = await probe.ok("creo_capabilities", {"detail": "compact"})
    families = compact.get("families") if isinstance(compact.get("families"), dict) else {}
    runtime_block = compact.get("runtime_status") or {}
    report["capabilities"] = {
        "version": compact.get("version"),
        "server_version": compact.get("server_version"),
        "tool_count": compact.get("tool_count"),
        "enabled_tool_count": compact.get("enabled_tool_count"),
        "update": compact.get("update"),
        "runtime_status": runtime_block,
        "enabled_but_not_callable": compact.get("enabled_but_not_callable"),
        "registered_but_unavailable_operations": compact.get(
            "registered_but_unavailable_operations"
        ),
        "families": {
            name: families.get(name)
            for name in ("loft", "surface_loft", "loft_seed")
            if name in families
        },
    }
    return write_report("phase_c", report, checks)


async def seeds_block(probe: Probe, checks: Checks, report: dict) -> None:
    seeds = await probe.ok("creo_list_seeds", {})
    matrix = seeds.get("seeds") or []
    report["seed_matrix"] = {
        "target_scope": seeds.get("target_scope"),
        "explicit_seed_section_range": seeds.get("explicit_seed_section_range"),
        "available_combinations": seeds.get("available_combinations"),
        "missing_bundled_combinations": seeds.get("missing_bundled_combinations"),
        "statuses": {
            f"{row.get('section_count')}/{row.get('interpolation')}": row.get("available")
            for row in matrix
            if isinstance(row, dict) and row.get("section_count") in (2, 5, 7)
        },
    }

    def available(count: int) -> bool:
        return any(
            isinstance(row, dict)
            and row.get("section_count") == count
            and row.get("interpolation") == "straight"
            and row.get("available") is True
            for row in matrix
        )

    checks.add("c11_seed_2_straight_available", available(2), report["seed_matrix"]["statuses"])
    checks.add("c11_seed_5_straight_absent", not available(5), report["seed_matrix"]["statuses"])
    checks.add("c11_seed_7_straight_absent", not available(7), report["seed_matrix"]["statuses"])
    checks.add(
        "c11_target_scope_new_part_only",
        seeds.get("target_scope") == "new_part_only",
        seeds.get("target_scope"),
    )
    checks.add(
        "c11_explicit_range_2_20",
        seeds.get("explicit_seed_section_range") == [2, 20],
        seeds.get("explicit_seed_section_range"),
    )

    seeded = await probe.job(
        "creo_new_loft_part",
        {"sections": circle_sections(), "label": "seed_probe", "interpolation": "straight"},
        "c11_default_seed_2",
    )
    seeded_result = (seeded.get("terminal") or {}).get("result") or {}
    seeded_inspection = inspection_of(
        await probe.ok("creo_inspect_model", {"model_id": seeded["model_id"], "detail": "compact"})
    )
    report["default_seed"] = {
        "model_id": seeded["model_id"],
        "job_id": seeded["job_id"],
        "saved_file_reloaded_and_verified": seeded_result.get("saved_file_reloaded_and_verified"),
        "volume_mm3": seeded_inspection.get("volume_mm3"),
    }
    checks.add(
        "c11_default_seed_saved_verified",
        seeded_result.get("saved_file_reloaded_and_verified") is True,
        seeded_result.get("saved_file_reloaded_and_verified"),
    )
    checks.add(
        "c11_default_seed_volume_5131",
        isinstance(seeded_inspection.get("volume_mm3"), (int, float))
        and abs(seeded_inspection["volume_mm3"] - 4900 * math.pi / 3) <= 0.5,
        seeded_inspection.get("volume_mm3"),
    )
    offsets = [
        (0.0, 10.0),
        (12.5, 9.0),
        (25.0, 8.0),
        (37.5, 7.0),
        (50.0, 6.0),
        (62.5, 5.0),
        (75.0, 4.0),
    ]
    gaps = {}
    for count in (5, 7):
        rejection = await probe.call(
            "creo_new_loft_part",
            {
                "sections": circle_sections(offsets[:count]),
                "label": f"seed_gap_{count}",
                "interpolation": "straight",
            },
        )
        payload = rejection["result"] if isinstance(rejection["result"], dict) else {}
        message = rejection.get("error_text") or str(payload.get("message") or "")
        gaps[count] = {
            "is_error": rejection["is_error"],
            "job_id": payload.get("job_id"),
            "message": message[:900],
        }
        checks.add(
            f"c11_missing_{count}_refused_before_job",
            rejection["is_error"] and not payload.get("job_id"),
            gaps[count],
        )
        checks.add(
            f"c11_missing_{count}_lists_installed",
            "No verified local seed matches" in message or "Installed choices" in message,
            message[:300],
        )
    report["seed_gaps"] = gaps


async def weld_block(probe: Probe, checks: Checks, report: dict) -> None:
    gap_mm = 8.215e-7
    default_weld = await probe.job(
        "creo_execute_plan",
        {
            "model_name": unique("f0490_c12a"),
            "operations": weld_plan(
                gap_mm=gap_mm,
                endpoint_policy="weld",
                max_endpoint_move_mm=0.01,
            ),
        },
        "c12a_weld_policy_default",
        allow_failure=True,
    )
    default_terminal = default_weld.get("terminal") or {}
    default_op = operation_result(default_terminal, "sketch")
    receipt = default_op.get("endpoint_weld") if isinstance(default_op, dict) else None
    default_message = default_weld.get("error_text") or str(default_terminal.get("message") or "")
    rejected_before_job = bool(default_weld.get("rejected_before_job")) or not default_weld.get(
        "job_id"
    )
    # BUG-203: a preflight refusal whose message names max_endpoint_move_mm or
    # snap_endpoints is itself the executable seam diagnosis; a job is not needed.
    diagnostic_ok = rejected_before_job and (
        "max_endpoint_move_mm" in default_message or "snap_endpoints" in default_message
    )
    report["c12a_weld_default"] = {
        "job_id": default_weld.get("job_id"),
        "status": default_weld.get("status"),
        "rejected_before_job": rejected_before_job,
        "message": default_message[:1200],
        "constructed_seam_gap_mm": gap_mm,
        "endpoint_weld": receipt,
        "diagnostic_mentions_max_or_snap": bool(
            "max_endpoint_move_mm" in default_message or "snap_endpoints" in default_message
        ),
    }
    checks.add("c12a_diagnostic_executable", diagnostic_ok, report["c12a_weld_default"])

    entity_names = [entity["name"] for entity in gear10_like_entities(gap_mm=gap_mm)]
    explicit_pairs = [
        {
            "a": {"entity": entity_names[index], "point": "end"},
            "b": {"entity": entity_names[(index + 1) % len(entity_names)], "point": "start"},
            "gap_mm": gap_mm,
            "required_move_mm": gap_mm / 2.0,
        }
        for index in range(20)
    ]
    pair_rejection = await probe.call(
        "creo_execute_plan",
        {
            "model_name": unique("f0490_c12b"),
            "operations": weld_plan(
                gap_mm=gap_mm, endpoint_policy="weld", weld_pairs=explicit_pairs
            ),
        },
    )
    pair_payload = pair_rejection["result"] if isinstance(pair_rejection["result"], dict) else {}
    pair_message = pair_rejection.get("error_text") or str(pair_payload.get("message") or "")
    report["c12b_explicit_weld_pairs"] = {
        "is_error": pair_rejection["is_error"],
        "job_id": pair_payload.get("job_id"),
        "message": pair_message[:900],
    }
    checks.add(
        "c12b_weld_pairs_refused_before_job",
        pair_rejection["is_error"] and not pair_payload.get("job_id"),
        report["c12b_explicit_weld_pairs"],
    )
    checks.add(
        "c12b_message_internal_generation",
        "generated internally" in pair_message,
        pair_message[:300],
    )
    checks.add(
        "c12b_message_names_alternative",
        "endpoint_policy" in pair_message or "snap_endpoints" in pair_message,
        pair_message[:300],
    )

    snapped = await probe.job(
        "creo_execute_plan",
        {
            "model_name": unique("f0490_c12c"),
            "operations": weld_plan(gap_mm=gap_mm, snap_endpoints=True, max_endpoint_move_mm=0.01),
        },
        "c12c_snap_endpoints",
        allow_failure=True,
    )
    snapped_terminal = snapped.get("terminal") or {}
    snapped_result = snapped_terminal.get("result") or {}
    snapped_op = operation_result(snapped_terminal, "sketch")
    snapped_receipt = snapped_op.get("endpoint_weld") if isinstance(snapped_op, dict) else None
    snapped_inspection = (
        inspection_of(
            await probe.ok(
                "creo_inspect_model", {"model_id": snapped["model_id"], "detail": "compact"}
            )
        )
        if snapped.get("model_id")
        else {}
    )
    report["c12c_snap"] = {
        "job_id": snapped["job_id"],
        "status": snapped.get("status"),
        "message": str(snapped_terminal.get("message") or "")[:900],
        "saved_file_reloaded_and_verified": snapped_result.get("saved_file_reloaded_and_verified"),
        "snap_applied_pairs": (snapped_receipt or {}).get("snap_applied_pairs"),
        "welded_pairs": (snapped_receipt or {}).get("welded_pairs"),
        "volume_mm3": snapped_inspection.get("volume_mm3"),
        "fixture_note": "equivalent fixture passed; the external gear10.json original was not verified",
    }
    checks.add("c12c_snap_succeeded", snapped.get("status") == "succeeded", report["c12c_snap"])
    checks.add(
        "c12c_snap_saved_verified",
        snapped_result.get("saved_file_reloaded_and_verified") is True,
        snapped_result.get("saved_file_reloaded_and_verified"),
    )
    if snapped.get("status") == "succeeded" and isinstance(snapped_receipt, dict):
        checks.add(
            "c12c_snap_applied_pairs_40",
            snapped_receipt.get("snap_applied_pairs") == 40,
            snapped_receipt.get("snap_applied_pairs"),
        )
        checks.add(
            "c12c_volume_184_9802",
            isinstance(snapped_inspection.get("volume_mm3"), (int, float))
            and abs(snapped_inspection["volume_mm3"] - 184.98029560513092) <= 0.02,
            snapped_inspection.get("volume_mm3"),
        )
        checks.add(
            "c12c_welded_pairs_reported",
            "welded_pairs" in snapped_receipt,
            snapped_receipt.get("welded_pairs"),
        )
    else:
        checks.add("c12c_snap_receipt_present", False, snapped_receipt)


async def capabilities_block(probe: Probe, report: dict) -> None:
    compact = await probe.ok("creo_capabilities", {"detail": "compact"})
    families = compact.get("families") if isinstance(compact.get("families"), dict) else {}
    report["capabilities"] = {
        "version": compact.get("version"),
        "server_version": compact.get("server_version"),
        "tool_count": compact.get("tool_count"),
        "enabled_tool_count": compact.get("enabled_tool_count"),
        "update": compact.get("update"),
        "runtime_status": compact.get("runtime_status"),
        "enabled_but_not_callable": compact.get("enabled_but_not_callable"),
        "registered_but_unavailable_operations": compact.get(
            "registered_but_unavailable_operations"
        ),
        "families": {
            name: families.get(name)
            for name in ("loft", "surface_loft", "loft_seed")
            if name in families
        },
    }


async def phase_c2(probe: Probe) -> dict:
    """Continue phase C after the callback is loaded, on the same models."""
    report = probe.report
    report["title"] = "append loft, seeds, weld fixture, capabilities"
    report["work_items"] = ["BUG-203", "BUG-205", "BUG-206", "FEAT-094"]
    checks = Checks(report)
    startup = await probe.wait_startup()
    checks.add("ready", startup.get("state") == "ready", startup.get("state"))
    if startup.get("state") != "ready":
        return write_blocked("phase_c_continue", report, "startup did not reach ready")
    callback = await probe.ok("creo_callback_status", {})
    report["callback"] = callback_fields(callback)
    checks.add("callback_ready", callback.get("readiness") == "ready", report["callback"])
    if callback.get("readiness") != "ready":
        return write_report("phase_c_continue", report, checks)

    # DEV-115: a continuation must read the phase C evidence of the run it
    # explicitly resumes, not whatever the last invocation happened to leave
    # at a shared top-level path.
    old = json.loads(evidence_path("phase_c", previous=True).read_text(encoding="utf-8"))
    jobs = {entry.get("case"): entry for entry in old.get("jobs") or [] if isinstance(entry, dict)}
    loft_ckpt = jobs.get("c10_loft_checkpoint") or {}
    first_job = jobs.get("c10_loft_minimal") or {}
    append_sketch = jobs.get("c10_append_sketches") or {}
    model_id = loft_ckpt.get("model_id") or first_job.get("model_id")
    if not (
        model_id
        and isinstance(first_job.get("revision"), int)
        and isinstance(append_sketch.get("revision"), int)
    ):
        checks.add(
            "carried_model_identity",
            False,
            {"loft_checkpoint": loft_ckpt, "first": first_job, "append": append_sketch},
        )
        return write_report("phase_c_continue", report, checks)
    checks.add(
        "carried_model_identity",
        True,
        {
            "model_id": model_id,
            "first_revision": first_job.get("revision"),
            "append_revision": append_sketch.get("revision"),
        },
    )

    first_feature = (old.get("c10_loft") or {}).get("feature_id")
    if not isinstance(first_feature, int):
        first_feature = await alias_feature_id(probe, model_id, "blend_probe")

    # Carried positive panel-surface evidence from the interrupted run.
    old_panel = old.get("c10_surface_loft") or {}
    report["c10_surface_loft_carried"] = old_panel
    checks.add(
        "c10_surface_panel_succeeded_carried",
        old_panel.get("status") == "succeeded",
        old_panel.get("status"),
    )
    checks.add(
        "c10_surface_area_100_carried",
        isinstance(old_panel.get("surface_area_mm2"), (int, float))
        and abs(old_panel["surface_area_mm2"] - 100.0) <= 0.5,
        old_panel.get("surface_area_mm2"),
    )
    checks.add(
        "c10_surface_no_solid_carried",
        old_panel.get("has_solid") is False,
        old_panel.get("has_solid"),
    )

    # Append the second loft to the same model_id. The interrupted run may have
    # already submitted it before its report write failed; adopt that job
    # instead of submitting a duplicate.
    current_view = await probe.ok("creo_inspect_model", {"model_id": model_id, "detail": "compact"})
    current_revision = current_view.get("revision")
    if current_revision == append_sketch["revision"] + 1 and current_view.get("last_job"):
        adopted_id = current_view["last_job"]
        terminal = await probe.ok("creo_get_job", {"job_id": adopted_id, "detail": "compact"})
        second = {
            "case": "c10_loft_append_adopted",
            "tool": "creo_loft",
            "input": {"adopted_from_interrupted_run": adopted_id},
            "job_id": adopted_id,
            "terminal": terminal,
            "status": terminal.get("status"),
            "model_id": model_id,
            "revision": terminal.get("revision"),
        }
        report["jobs"].append(second)
    else:
        second = await probe.job(
            "creo_loft",
            {
                "model_id": model_id,
                "expected_revision": append_sketch["revision"],
                "label": "blend_second",
                "sections": ["sk_c", "sk_d"],
                "interpolation": "straight",
            },
            "c10_loft_append",
        )
    second_result = (second.get("terminal") or {}).get("result") or {}
    second_feature = await alias_feature_id(probe, model_id, "blend_second")
    ids = await feature_ids(probe, model_id)
    report["c10_append"] = {
        "model_id": model_id,
        "job_id": second["job_id"],
        "revision_before": append_sketch["revision"],
        "revision_after": second["revision"],
        "feature_id": second_feature,
        "first_feature_id": first_feature,
        "both_features_present": first_feature in ids and second_feature in ids,
        "saved_file_reloaded_and_verified": second_result.get("saved_file_reloaded_and_verified"),
    }
    checks.add(
        "c10_append_revision_incremented",
        isinstance(second["revision"], int) and second["revision"] == append_sketch["revision"] + 1,
        report["c10_append"],
    )
    checks.add("c10_append_both_features", report["c10_append"]["both_features_present"], ids)
    checks.add(
        "c10_append_saved_verified",
        second_result.get("saved_file_reloaded_and_verified") is True,
        second_result.get("saved_file_reloaded_and_verified"),
    )

    await seeds_block(probe, checks, report)
    await weld_block(probe, checks, report)
    await capabilities_block(probe, report)
    return write_report("phase_c_continue", report, checks)


STAND_IN_SCENARIOS = ("pass", "fail", "error", "blocked", "mixed", "foreign")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--phase", choices=["a", "b", "c", "c2", "all"], default="a")
    parser.add_argument(
        "--stand-in",
        choices=list(STAND_IN_SCENARIOS),
        default=None,
        help="DEV-115 fault injection: drive the runner with doubles, no Creo session",
    )
    parser.add_argument(
        "--evidence-dir",
        default=None,
        help="run-scoped evidence root (defaults to a fresh temporary directory in stand-in mode)",
    )
    parser.add_argument(
        "--resume-from",
        default=None,
        help="run_id of the earlier run this continuation must reference",
    )
    return parser.parse_args()


async def _stand_in_phase(probe: Probe, name: str, scenario: str) -> dict:
    """Reproduce one runner outcome after recording a call and a job ID.

    Every scenario (including the exception and BLOCKED ones) first writes one
    public call and one accepted job ID into the evidence, so the post-mortem
    can prove what had already happened when the run stopped.
    """
    report = probe.report
    checks = Checks(report)
    report["stand_in_scenario"] = scenario
    await probe.call("creo_session_status", {})
    job_id = "s" * 32
    report.setdefault("jobs", []).append(
        {
            "case": f"stand_in_{scenario}",
            "tool": "creo_execute_plan",
            "input": {"stand_in": True},
            "job_id": job_id,
            "status": "succeeded",
            "terminal": {"status": "succeeded", "job_id": job_id},
        }
    )
    probe.save()
    checks.add("stand_in_call_recorded", True, 1)
    checks.add("stand_in_job_id_recorded", True, job_id)
    report["callback_bootstrap"] = write_callback_bootstrap()
    try:
        if scenario == "blocked":
            return write_blocked(name, report, "stand-in forced BLOCKED")
        if scenario == "foreign":
            # A Creo session exists on the machine whose command line does not
            # carry this run's marker: ownership cannot be confirmed.
            current_context().session.process_ops.entries.append(
                {
                    "pid": 9101,
                    "image": "xtop.exe",
                    "command_line": "C:\\Creo10\\xtop.exe -someone_elses_session",
                }
            )
        if scenario in ("pass", "fail", "error", "foreign"):
            report["kill"] = kill_creo()
        if scenario == "error":
            raise RuntimeError("stand-in injected exception after one call and one job")
        checks.add("stand_in_assertion", scenario != "fail", scenario)
        return write_report(name, report, checks)
    finally:
        remove_callback_bootstrap()


def stand_in_phases(scenario: str) -> list[tuple[str, object]]:
    def make(name: str, outcome: str):
        async def run(probe: Probe) -> dict:
            return await _stand_in_phase(probe, name, outcome)

        return run

    if scenario == "mixed":
        # A later PASS must not erase the earlier FAIL exit status.
        return [
            ("stand_in_first", make("stand_in_first", "fail")),
            ("stand_in_second", make("stand_in_second", "pass")),
        ]
    name = f"stand_in_{scenario}"
    return [(name, make(name, scenario))]


def real_phases(phase: str) -> list[tuple[str, object]]:
    phases: list[tuple[str, object]] = []
    if phase in ("a", "all"):
        phases.append(("phase_a", phase_a))
    if phase in ("b", "all"):
        phases.append(("phase_b", phase_b))
    if phase in ("c", "all"):
        phases.append(("phase_c", phase_c))
    if phase in ("c2", "all"):
        phases.append(("phase_c_continue", phase_c2))
    return phases


async def run_phases(client, phases: list[tuple[str, object]], ctx: runner.RunContext) -> list[str]:
    """Run each requested phase and return its terminal status.

    DEV-115: exceptions are converted into ERROR evidence rather than a
    printed `FAIL` followed by `return 0`. The statuses are aggregated by the
    caller, so `--phase all` can never finish green after an early failure.
    """
    statuses: list[str] = []
    for name, phase_runner in phases:
        report = phase_report(name, "", [])
        probe = Probe(client, report, ctx.path(name))
        try:
            await phase_runner(probe)
            report = probe.report
            status = report.get("status") or "BLOCKED"
        except runner.SessionBlocked as exc:
            report = probe.report
            status = "BLOCKED"
            report["failure"] = repr(exc)
            report["blocked_reason"] = str(exc)
        except BaseException as exc:  # keep partial evidence on ANY failure
            report = probe.report
            status = "ERROR"
            report["failure"] = repr(exc)
            report["failure_type"] = type(exc).__name__
        report["status"] = status
        report["finished_at"] = utc_now()
        # calls/jobs/checks were appended live by Probe / Checks(report).
        report.setdefault("calls", [])
        report.setdefault("jobs", [])
        report.setdefault("checks", [])
        report["source_fingerprints_present"] = bool(
            (report.get("source") or {}).get("fingerprints")
        )
        probe.report = report
        probe.output.parent.mkdir(parents=True, exist_ok=True)
        probe.save()
        ctx.statuses[name] = status
        statuses.append(status)
        print(
            json.dumps(
                {"phase": name, "status": status, "report": str(ctx.path(name))},
                ensure_ascii=False,
            ),
            flush=True,
        )
    return statuses


async def main_async(args: argparse.Namespace) -> int:
    global RUN
    stand_in = args.stand_in is not None
    if args.evidence_dir:
        out_dir = Path(args.evidence_dir).resolve()
    elif stand_in:
        out_dir = Path(tempfile.mkdtemp(prefix="feedback0490_standin_")).resolve()
    else:
        out_dir = OUT_DIR
    config_dir = (
        out_dir / "creo_session" if args.evidence_dir or stand_in else ROOT / "build/creo_session"
    )
    process_ops = runner.FakeProcessOps() if stand_in else None
    RUN = runner.RunContext(
        out_dir,
        resume_from=args.resume_from,
        config_dir=config_dir,
        process_ops=process_ops,
        stand_in=stand_in,
    )
    ctx = RUN

    if stand_in:
        # One Creo process attributable to this run (marker in command line).
        ctx.session.process_ops.entries.append(
            {
                "pid": 9001,
                "image": "xtop.exe",
                "command_line": f"C:\\Creo10\\xtop.exe {ctx.session.marker}",
            }
        )
        client = runner.StandInClient()
        phases = stand_in_phases(args.stand_in)
        statuses = await run_phases(client, phases, ctx)
    else:
        from mcp import Client
        from mcp.client.stdio import StdioServerParameters

        params = StdioServerParameters(
            command=sys.executable, args=[str(ROOT / "server.py")], cwd=ROOT
        )
        async with Client(params, read_timeout_seconds=180) as client:
            statuses = await run_phases(client, real_phases(args.phase), ctx)

    # Restore shared session files even when a phase ended with an exception.
    # An unverifiable restore turns the whole run non-green.
    try:
        ctx.restore_result = ctx.session.restore()
    except runner.SessionBlocked as exc:
        ctx.restore_result = {"config_sha256_unchanged": False, "failure": repr(exc)}
        statuses.append("BLOCKED")
    code = runner.exit_code_for(statuses)
    ctx.write_summary(code)
    print(
        json.dumps(
            {
                "run_id": ctx.run_id,
                "exit_code": code,
                "statuses": list(ctx.statuses.values()),
                "run": str(ctx.dir / "run.json"),
                "restore": ctx.restore_result,
            },
            ensure_ascii=False,
        ),
        flush=True,
    )
    return code


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main_async(parse_args())))
