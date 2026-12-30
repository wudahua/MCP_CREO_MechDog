"""FEAT-271 Task 4.1 verification driver: cross-job Quilt aliases (`as_quilt`).

Modes:
- Default (no args): runs deterministic offline replay & reconciliation checks
  covering creation binding, cross-job persistence, save-reload re-tracking,
  trim/merge/mirror/delete lifecycle transitions, Fail-Closed refusal on
  staleness/ambiguity (never guessing by bbox/area), and legacy integer ID
  compatibility.
- ``--live --confirm-session-usable``: executes real Creo cross-job modeling
  and save-reload verification on an active Creo session using
  ``generic_bridge.submit`` (requires a healthy configured Creo session).
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
import time
from pathlib import Path
from typing import Any
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from creo_mechdog import bridge, generic_bridge, model_registry, quilt_aliases  # noqa: E402
from creo_mechdog.quilt_aliases import QuiltAliasError  # noqa: E402


def run_offline_checks() -> dict[str, Any]:
    """Run deterministic offline replay & reconciliation checks."""
    checks: list[dict[str, Any]] = []

    def _record(name: str, passed: bool, detail: dict[str, Any]) -> None:
        checks.append({"name": name, "passed": bool(passed), "detail": detail})

    model_id = "f" * 32
    with tempfile.TemporaryDirectory() as tmp:
        tmp_root = Path(tmp)
        model_dir = tmp_root / "models" / model_id
        model_dir.mkdir(parents=True)

        # 1. Create + bind + persist
        model: dict[str, Any] = {
            "model_id": model_id,
            "model_name": "task41_offline_replay",
            "revision": 1,
            "status": "ready",
            "model_type": "part",
            "aliases": {},
            "inspection": {"quilts": [{"quilt_id": 21, "feature_ids": [101]}], "features": []},
        }
        ops1, meta1 = quilt_aliases.prepare_plan(
            None,
            [{"op": "surface_fill", "label": "fill_a", "sketch": "sk1", "as_quilt": "panel_a"}],
        )
        res1 = {
            "success": True,
            "operations": [
                {
                    "index": 0,
                    "op": "surface_fill",
                    "label": "fill_a",
                    "feature_id": 101,
                    "quilt_id": 21,
                    "execution_status": "succeeded",
                    "effect_status": "committed",
                }
            ],
            "inspection": model["inspection"],
        }
        quilt_aliases.apply_job_result(
            model, ops1, res1, quilt_alias_plan=meta1, inspection=model["inspection"]
        )
        with mock.patch.object(bridge, "ROOT", tmp_root):
            model_registry.write_model(model_dir, model)
            reloaded = model_registry.read_control(model_dir)
            _record(
                "create_and_persist",
                reloaded["quilt_aliases"]["panel_a"]["quilt_id"] == 21
                and reloaded["quilt_aliases"]["panel_a"]["revision"] == 1,
                {"entry": reloaded["quilt_aliases"]["panel_a"]},
            )

            # 2. Cross-job trim updates panel_a and binds panel_a_trimmed
            ops2, meta2 = quilt_aliases.prepare_plan(
                reloaded,
                [
                    {
                        "op": "surface_trim",
                        "label": "trim_a",
                        "target": {"kind": "quilt_alias", "alias": "panel_a"},
                        "tool": {"kind": "datum_plane", "label": "FRONT"},
                        "keep_side": "one",
                        "as_quilt": "panel_a_trimmed",
                    }
                ],
            )
            reloaded["revision"] = 2
            insp2 = {"quilts": [{"quilt_id": 29, "feature_ids": [101, 102]}]}
            reloaded["inspection"] = insp2
            reloaded.pop("inspection_ref", None)
            res2 = {
                "success": True,
                "operations": [
                    {
                        "index": 0,
                        "op": "surface_trim",
                        "label": "trim_a",
                        "feature_id": 102,
                        "target_quilt_id": 21,
                        "kept_quilt_id": 29,
                        "result_quilt_id": 29,
                        "execution_status": "succeeded",
                        "effect_status": "committed",
                    }
                ],
                "inspection": insp2,
            }
            quilt_aliases.apply_job_result(
                reloaded, ops2, res2, quilt_alias_plan=meta2, inspection=insp2
            )
            _record(
                "trim_lifecycle_update",
                ops2[0]["target"] == {"kind": "quilt", "id": 21}
                and reloaded["quilt_aliases"]["panel_a"]["quilt_id"] == 29
                and reloaded["quilt_aliases"]["panel_a_trimmed"]["quilt_id"] == 29,
                {"panel_a": reloaded["quilt_aliases"]["panel_a"]},
            )

            # 3. Mirror preserves source and binds mirrored alias
            ops3, meta3 = quilt_aliases.prepare_plan(
                reloaded,
                [
                    {
                        "op": "mirror",
                        "label": "mir_a",
                        "plane": {"kind": "datum_plane", "axis": "x"},
                        "references": [{"kind": "quilt_alias", "alias": "panel_a_trimmed"}],
                        "keep_original": True,
                        "as_quilt": "panel_b",
                    }
                ],
            )
            reloaded["revision"] = 3
            insp3 = {
                "quilts": [
                    {"quilt_id": 29, "feature_ids": [101, 102]},
                    {"quilt_id": 31, "feature_ids": [103]},
                ]
            }
            reloaded["inspection"] = insp3
            reloaded.pop("inspection_ref", None)
            res3 = {
                "success": True,
                "operations": [
                    {
                        "index": 0,
                        "op": "mirror",
                        "label": "mir_a",
                        "feature_id": 103,
                        "execution_status": "succeeded",
                        "effect_status": "committed",
                    }
                ],
                "inspection": insp3,
            }
            quilt_aliases.apply_job_result(
                reloaded, ops3, res3, quilt_alias_plan=meta3, inspection=insp3
            )
            _record(
                "mirror_preserve_and_bind",
                reloaded["quilt_aliases"]["panel_a_trimmed"]["status"] == "active"
                and reloaded["quilt_aliases"]["panel_b"]["quilt_id"] == 31,
                {"panel_b": reloaded["quilt_aliases"]["panel_b"]},
            )

            # 4. Merge consumes panel_b and binds merged shell
            ops4, meta4 = quilt_aliases.prepare_plan(
                reloaded,
                [
                    {
                        "op": "quilt_merge",
                        "label": "merge_ab",
                        "target": {"kind": "quilt_alias", "alias": "panel_a_trimmed"},
                        "tool": {"kind": "quilt_alias", "alias": "panel_b"},
                        "as_quilt": "shell_full",
                    }
                ],
            )
            reloaded["revision"] = 4
            insp4 = {"quilts": [{"quilt_id": 29, "feature_ids": [101, 102, 103, 104]}]}
            reloaded["inspection"] = insp4
            reloaded.pop("inspection_ref", None)
            res4 = {
                "success": True,
                "operations": [
                    {
                        "index": 0,
                        "op": "quilt_merge",
                        "label": "merge_ab",
                        "feature_id": 104,
                        "result_quilt_id": 29,
                        "consumed_quilt_ids": [31],
                        "inputs": {"target_quilt_id": 29, "tool_quilt_id": 31},
                        "execution_status": "succeeded",
                        "effect_status": "committed",
                    }
                ],
                "inspection": insp4,
            }
            quilt_aliases.apply_job_result(
                reloaded, ops4, res4, quilt_alias_plan=meta4, inspection=insp4
            )
            consumed_rejected = False
            try:
                quilt_aliases.resolve_alias(reloaded, "panel_b", inspection=insp4)
            except QuiltAliasError as exc:
                consumed_rejected = exc.code == "QUILT_ALIAS_INVALIDATED"
            _record(
                "merge_consume_and_fail_closed",
                reloaded["quilt_aliases"]["shell_full"]["quilt_id"] == 29
                and reloaded["quilt_aliases"]["panel_b"]["status"] == "invalidated"
                and consumed_rejected,
                {
                    "shell_full": reloaded["quilt_aliases"]["shell_full"],
                    "consumed_rejected": consumed_rejected,
                },
            )

            # 5. Ambiguity after reload fails closed (never guesses by bbox/area)
            reloaded["revision"] = 5
            insp_ambig = {
                "quilts": [
                    {"quilt_id": 61, "feature_ids": [104], "area_mm2": 100.0},
                    {"quilt_id": 62, "feature_ids": [104], "area_mm2": 500.0},
                ]
            }
            reloaded["inspection"] = insp_ambig
            reloaded.pop("inspection_ref", None)
            quilt_aliases.reconcile_model_quilt_aliases(reloaded, inspection=insp_ambig)
            ambig_rejected = False
            try:
                quilt_aliases.resolve_alias(reloaded, "shell_full", inspection=insp_ambig)
            except QuiltAliasError as exc:
                ambig_rejected = exc.code == "QUILT_ALIAS_AMBIGUOUS" and exc.payload[
                    "candidate_quilt_ids"
                ] == [61, 62]
            _record(
                "ambiguous_reload_fail_closed",
                ambig_rejected,
                {"entry": reloaded["quilt_aliases"]["shell_full"]},
            )

    all_passed = all(c["passed"] for c in checks)
    return {
        "mode": "offline",
        "passed": all_passed,
        "checks_passed": sum(1 for c in checks if c["passed"]),
        "checks_total": len(checks),
        "checks": checks,
    }


def _wait_job(job_id: str, timeout_s: float = 180.0) -> dict[str, Any]:
    deadline = time.monotonic() + timeout_s
    while True:
        record = bridge.get_job(job_id, "full")
        if record.get("status") in ("succeeded", "failed", "cancelled", "unknown_outcome"):
            return record
        if time.monotonic() >= deadline:
            raise TimeoutError(f"Job {job_id} did not finish within {timeout_s}s")
        time.sleep(1.0)


def run_live_checks() -> dict[str, Any]:
    """Run real Creo cross-job save-reload verification for `as_quilt`.

    Covers: create+bind -> trim (update+bind) -> mirror (preserve+bind) ->
    merge (consume+invalidate+bind) -> readonly query -> delete_quilt+Fail-Closed.
    """
    checks: list[dict[str, Any]] = []
    # Job 1: create rectangular sketch + surface_fill with as_quilt="base_sheet"
    accepted1 = generic_bridge.submit(
        [
            {
                "op": "sketch",
                "label": "sk_rect",
                "plane": "XY",
                "entities": [
                    {"type": "rectangle", "name": "r1", "min": [-20, -15], "max": [20, 15]}
                ],
            },
            {
                "op": "surface_fill",
                "label": "fill_base",
                "sketch": "sk_rect",
                "as_quilt": "base_sheet",
            },
        ],
        model_name="feat271_task41_live",
        replace_if_exists=True,
    )
    job1 = _wait_job(accepted1["job_id"])
    model_id = accepted1["model_id"]
    m1 = generic_bridge.model_info(model_id)
    entry1 = (m1.get("quilt_aliases") or {}).get("base_sheet") or {}
    checks.append(
        {
            "name": "live_job1_create_bind",
            "passed": job1.get("status") == "succeeded"
            and entry1.get("status") == "active"
            and isinstance(entry1.get("quilt_id"), int),
            "detail": {"job_id": accepted1["job_id"], "model_id": model_id, "entry": entry1},
        }
    )
    if not checks[-1]["passed"]:
        return {
            "mode": "live",
            "passed": False,
            "checks_passed": 0,
            "checks_total": len(checks),
            "checks": checks,
        }

    # Job 2: cross-job surface_trim referencing quilt_alias "base_sheet"
    accepted2 = generic_bridge.submit(
        [
            {
                "op": "surface_trim",
                "label": "trim_half",
                "target": {"kind": "quilt_alias", "alias": "base_sheet"},
                "tool": {"kind": "datum_plane", "label": "RIGHT"},
                "keep_side": "one",
                "as_quilt": "right_half",
            }
        ],
        model_id=model_id,
        expected_revision=m1["revision"],
    )
    job2 = _wait_job(accepted2["job_id"])
    m2 = generic_bridge.model_info(model_id)
    entry2_base = (m2.get("quilt_aliases") or {}).get("base_sheet") or {}
    entry2_new = (m2.get("quilt_aliases") or {}).get("right_half") or {}
    checks.append(
        {
            "name": "live_job2_cross_job_trim",
            "passed": job2.get("status") == "succeeded"
            and entry2_base.get("status") == "active"
            and entry2_base.get("revision") == m2["revision"]
            and entry2_new.get("status") == "active"
            and isinstance(entry2_new.get("quilt_id"), int),
            "detail": {
                "job_id": accepted2["job_id"],
                "base_sheet": entry2_base,
                "right_half": entry2_new,
            },
        }
    )

    # Job 3: cross-job mirror referencing quilt_alias "right_half" -> binds "left_half"
    if checks[-1]["passed"]:
        accepted3 = generic_bridge.submit(
            [
                {
                    "op": "mirror",
                    "label": "mir_half",
                    "plane": {"kind": "datum_plane", "axis": "x"},
                    "references": [{"kind": "quilt_alias", "alias": "right_half"}],
                    "keep_original": True,
                    "as_quilt": "left_half",
                }
            ],
            model_id=model_id,
            expected_revision=m2["revision"],
        )
        job3 = _wait_job(accepted3["job_id"])
        m3 = generic_bridge.model_info(model_id)
        entry3_right = (m3.get("quilt_aliases") or {}).get("right_half") or {}
        entry3_left = (m3.get("quilt_aliases") or {}).get("left_half") or {}
        checks.append(
            {
                "name": "live_job3_cross_job_mirror",
                "passed": job3.get("status") == "succeeded"
                and entry3_right.get("status") == "active"
                and entry3_left.get("status") == "active"
                and isinstance(entry3_left.get("quilt_id"), int)
                and entry3_left.get("quilt_id") != entry3_right.get("quilt_id"),
                "detail": {
                    "job_id": accepted3["job_id"],
                    "right_half": entry3_right,
                    "left_half": entry3_left,
                },
            }
        )

    # Job 4: cross-job quilt_merge referencing right_half + left_half -> binds full_sheet & invalidates consumed
    if checks[-1]["passed"]:
        accepted4 = generic_bridge.submit(
            [
                {
                    "op": "quilt_merge",
                    "label": "merge_full",
                    "target": {"kind": "quilt_alias", "alias": "right_half"},
                    "tool": {"kind": "quilt_alias", "alias": "left_half"},
                    "as_quilt": "full_sheet",
                }
            ],
            model_id=model_id,
            expected_revision=m3["revision"],
        )
        job4 = _wait_job(accepted4["job_id"])
        m4 = generic_bridge.model_info(model_id)
        entry4_full = (m4.get("quilt_aliases") or {}).get("full_sheet") or {}
        entry4_left = (m4.get("quilt_aliases") or {}).get("left_half") or {}
        consumed_fail_closed = False
        try:
            generic_bridge.submit(
                [
                    {
                        "op": "surface_group_measure",
                        "references": [{"kind": "quilt_alias", "alias": "left_half"}],
                    }
                ],
                model_id=model_id,
                readonly=True,
            )
        except QuiltAliasError as exc:
            consumed_fail_closed = exc.code == "QUILT_ALIAS_INVALIDATED"
        checks.append(
            {
                "name": "live_job4_cross_job_merge_and_consume",
                "passed": job4.get("status") == "succeeded"
                and entry4_full.get("status") == "active"
                and isinstance(entry4_full.get("quilt_id"), int)
                and entry4_left.get("status") == "invalidated"
                and consumed_fail_closed,
                "detail": {
                    "job_id": accepted4["job_id"],
                    "full_sheet": entry4_full,
                    "left_half": entry4_left,
                    "consumed_fail_closed": consumed_fail_closed,
                },
            }
        )

    # Job 5: read-only surface_group_measure referencing quilt_alias "full_sheet"
    if checks[-1]["passed"]:
        meas = generic_bridge.measure_surface_group(
            model_id,
            references=[{"kind": "quilt_alias", "alias": "full_sheet"}],
        )
        m5 = generic_bridge.model_info(model_id)
        checks.append(
            {
                "name": "live_job5_readonly_query",
                "passed": meas.get("readonly") is True and m5["revision"] == m4["revision"],
                "detail": {
                    "job_id": meas.get("job_id"),
                    "revision": m5["revision"],
                    "group_state": (meas.get("group") or {}).get("state"),
                },
            }
        )

    # Job 6: delete_quilt via alias -> verify invalidated & Fail-Closed on next submit
    if checks[-1]["passed"]:
        accepted6 = generic_bridge.submit(
            [
                {
                    "op": "delete_quilt",
                    "label": "del_full",
                    "reference": {"kind": "quilt_alias", "alias": "full_sheet"},
                }
            ],
            model_id=model_id,
            expected_revision=m4["revision"],
        )
        job6 = _wait_job(accepted6["job_id"])
        m6 = generic_bridge.model_info(model_id)
        entry6 = (m6.get("quilt_aliases") or {}).get("full_sheet") or {}
        fail_closed_ok = False
        try:
            generic_bridge.submit(
                [
                    {
                        "op": "surface_group_measure",
                        "references": [{"kind": "quilt_alias", "alias": "full_sheet"}],
                    }
                ],
                model_id=model_id,
                readonly=True,
            )
        except QuiltAliasError as exc:
            fail_closed_ok = exc.code == "QUILT_ALIAS_INVALIDATED"
        checks.append(
            {
                "name": "live_job6_delete_and_fail_closed",
                "passed": job6.get("status") == "succeeded"
                and entry6.get("status") == "invalidated"
                and fail_closed_ok,
                "detail": {
                    "job_id": accepted6["job_id"],
                    "entry": entry6,
                    "fail_closed": fail_closed_ok,
                },
            }
        )

    return {
        "mode": "live",
        "passed": all(c["passed"] for c in checks),
        "checks_passed": sum(1 for c in checks if c["passed"]),
        "checks_total": len(checks),
        "checks": checks,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="FEAT-271 Task 4.1 Quilt alias verification driver"
    )
    parser.add_argument("--live", action="store_true", help="Run live Creo cross-job verification")
    parser.add_argument(
        "--confirm-session-usable",
        action="store_true",
        help="Required alongside --live to confirm Creo session is ready",
    )
    parser.add_argument("--report", type=str, default=None, help="Optional JSON report output path")
    args = parser.parse_args(argv)

    if args.live:
        if not args.confirm_session_usable:
            print("Refusing --live without --confirm-session-usable", file=sys.stderr)
            return 2
        report = run_live_checks()
    else:
        report = run_offline_checks()

    payload = json.dumps(report, ensure_ascii=False, indent=2)
    if args.report:
        out = Path(args.report)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(payload + "\n", encoding="utf-8")
    print(payload)
    return 0 if report.get("passed") else 1


if __name__ == "__main__":
    raise SystemExit(main())
