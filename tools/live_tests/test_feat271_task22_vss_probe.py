"""FEAT-271 Task 2.2: Native VSS (`trajpar`) offline validator & live Creo 10 probe driver.

Default mode (no arguments) runs completely offline:
- Validates the 3D grip spine + auxiliary guide ``VssProbeRequest`` schema;
- Parses and checks ``sd3 = 25 + 10 * sin(trajpar * 180)`` (base) and
  ``sd3 = 25 + 12 * sin(trajpar * 180)`` (edited) at the 5 canonical stations
  ``0 / 0.25 / 0.5 / 0.75 / 1`` against independent analytic values;
- Confirms public ``OPERATIONS`` remains Fail-Closed for VSS operations/fields.

``--live --confirm-session-usable`` (optionally ``--seed <path>``) reserves the
reproducible live Creo 10 probe workflow (minimal Element Tree vs minimal Seed
probe, 3D grip modeling, relation readback & edit-regeneration, failed-edit
rollback, and save/reload verification) via a private host adapter at
``build/feat271_vss_adapter.py``.

Usage (PowerShell, repo root):
  .venv\\Scripts\\python.exe tools\\live_tests\\test_feat271_task22_vss_probe.py
  .venv\\Scripts\\python.exe tools\\live_tests\\test_feat271_task22_vss_probe.py --live --confirm-session-usable
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import subprocess
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Any
from uuid import uuid4

REPO_ROOT = Path(__file__).resolve().parents[2]
for _entry in (str(REPO_ROOT / "src"), str(REPO_ROOT)):
    if _entry not in sys.path:
        sys.path.insert(0, _entry)

from pydantic import ValidationError  # noqa: E402

from creo_mechdog.schema import OPERATIONS  # noqa: E402
from creo_mechdog.vss_probe import (  # noqa: E402
    VSS_PROBE_BRANCHES,
    VSS_STATIONS,
    VssProbeRequest,
    parse_vss_relation,
)

BASE_RELATION = "sd3 = 25 + 10 * sin(trajpar * 180)"
EDIT_RELATION = "sd3 = 25 + 12 * sin(trajpar * 180)"
FAIL_RELATION = "sd3 = 25 - 30 * sin(trajpar * 180)"
GEOMETRY_TOL_MM = 0.01


def analytic_grip_diameters_mm(amplitude_mm: float, base_mm: float = 25.0) -> list[float]:
    """Independent closed-form oracle for ``base + amplitude * sin(trajpar * 180 deg)``."""
    return [base_mm + amplitude_mm * math.sin(math.pi * t) for t in VSS_STATIONS]


def build_grip_probe_request() -> VssProbeRequest:
    """Canonical 3D ergonomic grip spine + auxiliary guide probe request."""
    spine = [
        [0.0, 0.0, 0.0],
        [3.0, 1.0, 30.0],
        [6.0, 4.0, 60.0],
        [4.0, 8.0, 90.0],
        [0.0, 10.0, 120.0],
    ]
    guide = [[x + 30.0, y, z] for x, y, z in spine]
    return VssProbeRequest(
        op="variable_section_sweep",
        label="grip_vss",
        origin_trajectory={"label": "grip_spine", "points_mm": spine},
        auxiliary_trajectories=[{"label": "grip_guide", "points_mm": guide}],
        section_plane="constant_z",
        section_orientation="automatic",
        mode="surface",
        profile_kind="circle",
        target_dimension="sd3",
        relation=BASE_RELATION,
    )


def _require(condition: bool, stage: str) -> None:
    if not condition:
        raise ValueError(f"VSS probe assertion failed at '{stage}'")


def run_offline_checks() -> dict[str, Any]:
    """Run all offline schema, 5-station analytic oracle, and Fail-Closed checks."""
    request = build_grip_probe_request()
    base_law = parse_vss_relation(BASE_RELATION)
    edit_law = parse_vss_relation(EDIT_RELATION)

    _require(base_law.dimension == request.target_dimension, "base_dimension")
    _require(edit_law.dimension == request.target_dimension, "edit_dimension")

    base_expected = analytic_grip_diameters_mm(10.0)
    edit_expected = analytic_grip_diameters_mm(12.0)

    for station, expected in zip(VSS_STATIONS, base_expected, strict=True):
        _require(abs(base_law.evaluate(station) - expected) < 1e-10, f"base_oracle@{station}")
    for station, expected in zip(VSS_STATIONS, edit_expected, strict=True):
        _require(abs(edit_law.evaluate(station) - expected) < 1e-10, f"edit_oracle@{station}")

    # Verify public OPERATIONS strictly rejects VSS op and VSS fields on sweep.
    public_refused = False
    try:
        OPERATIONS.validate_python([request.model_dump()])
    except ValidationError:
        public_refused = True
    _require(public_refused, "public_operations_fail_closed")

    return {
        "offline": "passed",
        "live": "not_run",
        "public_fail_closed": True,
        "stations": list(VSS_STATIONS),
        "base_relation": BASE_RELATION,
        "base_expected_mm": base_expected,
        "edit_relation": EDIT_RELATION,
        "edit_expected_mm": edit_expected,
        "sdk_pending_branches": list(VSS_PROBE_BRANCHES),
        "request": request.model_dump(),
    }


def verify_live_report(report: Mapping[str, Any], plan: Mapping[str, Any]) -> None:
    """Verify live Creo 10 probe receipt using independent geometric measurements."""
    _require(
        report.get("status") == "completed" and report.get("run_id") == plan["run_id"],
        "run_header",
    )
    creo_version = str(report.get("creo_version", ""))
    _require(creo_version.split(".")[0] == "10", "creo_version_10")
    _require(report.get("route") == plan["route"], "route_match")

    if plan["route"] == "seed":
        _require(
            report.get("seed_sha256") == plan.get("seed_sha256")
            and report.get("references_rebound") is True,
            "seed_rebind",
        )

    checks = report.get("checks")
    _require(isinstance(checks, Mapping), "checks_map")
    for branch in VSS_PROBE_BRANCHES:
        _require(checks.get(branch) is True, f"branch:{branch}")

    _require(report.get("minimal_rebuilt") is True, "minimal_rebuild")

    previous_rev: int | None = None
    for stage in ("created", "edited", "rolled_back", "reloaded"):
        row = report.get(stage)
        _require(isinstance(row, Mapping), f"stage:{stage}")
        rev = row.get("revision")
        _require(
            type(rev) is int and rev >= 0 and row.get("after_read_revision") == rev,
            f"{stage}:revision_readonly",
        )
        if previous_rev is not None:
            expected_rev = previous_rev + (1 if stage == "edited" else 0)
            _require(rev == expected_rev, f"{stage}:revision_step")
        previous_rev = rev

        _require(
            row.get("feature_valid") is True and row.get("regenerated") is True,
            f"{stage}:feature_health",
        )
        _require(
            row.get("feature_form") == "PRO_SWEEP"
            and row.get("section_type") == "PRO_SWEEP_VARIABLE_SECTION",
            f"{stage}:native_vss_type",
        )
        _require(
            row.get("trajectories") == ["grip_spine", "grip_guide"]
            and row.get("normal") == "PRO_FRAME_CONST_Z_DIR"
            and row.get("orientation") == "PRO_FRAME_MIN",
            f"{stage}:frame_and_trajectories",
        )
        _require(
            row.get("relation_owner") == "grip_vss.section"
            and row.get("target_dimension") == "sd3",
            f"{stage}:relation_owner",
        )

        expected_rel = BASE_RELATION if stage == "created" else EDIT_RELATION
        actual_rel = row.get("relation")
        _require(isinstance(actual_rel, str), f"{stage}:relation_str")
        actual_law = parse_vss_relation(actual_rel)
        expected_law = parse_vss_relation(expected_rel)
        _require(
            actual_law.dimension == expected_law.dimension
            and all(
                abs(actual_law.evaluate(t) - expected_law.evaluate(t)) < 1e-9 for t in VSS_STATIONS
            ),
            f"{stage}:relation_equivalence",
        )

        _require(
            row.get("measurement") == "surface_plane_intersection"
            and row.get("stations") == list(VSS_STATIONS),
            f"{stage}:measurement_method",
        )
        diameters = row.get("diameters_mm")
        _require(
            isinstance(diameters, list) and len(diameters) == len(VSS_STATIONS),
            f"{stage}:diameters_len",
        )
        expected_diams = analytic_grip_diameters_mm(10.0 if stage == "created" else 12.0)
        for actual_d, expected_d in zip(diameters, expected_diams, strict=True):
            _require(
                not isinstance(actual_d, bool)
                and isinstance(actual_d, (int, float))
                and math.isfinite(float(actual_d))
                and abs(float(actual_d) - expected_d) <= GEOMETRY_TOL_MM,
                f"{stage}:geometry_tol",
            )

    raw_err = report.get("raw_regeneration_error")
    _require(
        report.get("regeneration_failed") is True
        and report.get("rollback_verified") is True
        and isinstance(raw_err, str)
        and bool(raw_err.strip()),
        "failed_edit_rollback",
    )
    _require(report.get("saved_file_reloaded_and_verified") is True, "save_reload")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--live", action="store_true", help="Run live Creo 10 probe via adapter")
    parser.add_argument(
        "--confirm-session-usable",
        action="store_true",
        help="Explicitly confirm active Creo 10 session may be used for live probing",
    )
    parser.add_argument(
        "--seed",
        type=Path,
        default=None,
        help="Read-only minimal Creo 10 VSS reference part for Seed route probing",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=None,
        help="Optional path to write JSON summary",
    )
    args = parser.parse_args(argv)

    summary = run_offline_checks()
    if not args.live:
        if args.confirm_session_usable or args.seed is not None:
            parser.error("--confirm-session-usable and --seed require --live")
        output = {k: v for k, v in summary.items() if k != "request"}
        if args.out is not None:
            args.out.parent.mkdir(parents=True, exist_ok=True)
            args.out.write_text(json.dumps(output, indent=2), encoding="utf-8")
        print(json.dumps(output))
        return 0

    if not args.confirm_session_usable:
        parser.error("--live requires --confirm-session-usable")

    adapter = REPO_ROOT / "build" / "feat271_vss_adapter.py"
    if not adapter.is_file():
        blocked = {
            "status": "blocked",
            "stage": "missing_private_adapter",
            "adapter_path": str(adapter),
            "pending_branches": list(VSS_PROBE_BRANCHES),
        }
        print(json.dumps(blocked), file=sys.stderr)
        return 2

    plan: dict[str, Any] = {
        "run_id": uuid4().hex,
        "route": "seed" if args.seed is not None else "tree",
        "request": summary["request"],
        "base_relation": BASE_RELATION,
        "edit_relation": EDIT_RELATION,
        "fail_relation": FAIL_RELATION,
        "stations": list(VSS_STATIONS),
        "checks": list(VSS_PROBE_BRANCHES),
        "stages": ["minimal", "created", "edited", "rolled_back", "reloaded"],
    }
    if args.seed is not None:
        seed_path = args.seed.resolve()
        if not seed_path.is_file():
            print(
                json.dumps({"status": "failed", "stage": "missing_seed", "seed": str(seed_path)}),
                file=sys.stderr,
            )
            return 2
        plan["seed"] = str(seed_path)
        plan["seed_sha256"] = hashlib.sha256(seed_path.read_bytes()).hexdigest()

    evidence_dir = REPO_ROOT / "build" / "vss" / plan["run_id"]
    evidence_dir.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(plan, indent=2).encode("utf-8")
    (evidence_dir / "plan.json").write_bytes(payload)

    proc = subprocess.run(
        [sys.executable, str(adapter)],
        input=payload,
        capture_output=True,
        cwd=REPO_ROOT,
        check=False,
    )
    (evidence_dir / "stdout.json").write_bytes(proc.stdout)
    (evidence_dir / "stderr.log").write_bytes(proc.stderr)
    if proc.returncode != 0:
        return proc.returncode

    try:
        report = json.loads(proc.stdout.decode("utf-8"))
        if isinstance(report, dict) and report.get("status") in (
            "busy",
            "unknown",
            "blocked",
            "failed",
        ):
            print(json.dumps(report), file=sys.stderr)
            return 2
        verify_live_report(report, plan)
    except (AttributeError, KeyError, TypeError, ValueError, OverflowError) as exc:
        print(
            json.dumps({"status": "failed", "stage": "evidence_verification", "error": str(exc)}),
            file=sys.stderr,
        )
        return 1

    result = {"live": "passed", "route": plan["route"], "evidence": str(evidence_dir)}
    if args.out is not None:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
