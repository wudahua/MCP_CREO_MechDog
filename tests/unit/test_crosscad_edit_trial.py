"""Offline unit & upstream-schema tests for Pilot 00 A/B hole plate & crosscad-edit-trial/0."""

from __future__ import annotations

import copy
import io
import json
import os
import subprocess
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path

from creo_mechdog.crosscad import (
    EDIT_TRIAL_SCHEMA_VERSION,
    audit_feature_substitutions,
    audit_pilot00_compilation,
    build_edit_trial_receipt,
    compile_sw_graph,
    guard_ambiguous_instance,
    guard_readback_before_conflict,
    guard_regen_freshness_and_preservation,
    guard_through_hole_integrity,
    recover_stateless_edit_context,
    sha256_lf_bytes,
    validate_edit_trial_receipt,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
LIVE_TESTS_DIR = REPO_ROOT / "tools" / "live_tests"
if str(LIVE_TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(LIVE_TESTS_DIR))

from test_pilot00_ab_hole_plate_live import (  # noqa: E402
    MockPilot00Backend,
    Pilot00Fixtures,
    load_pilot00_fixtures,
    run_pilot00_suite,
)

PLATE_A_SHA256 = "48612a4ea8c9baba65794ab92ddc41656ae0ba2b0be5e1a2fa994988be971e50"
PLATE_B_SHA256 = "277168e301239d847372ac5dc7bb3aabc12f58dd1cc2c1e3c2dd70bd79cc8e98"


def _plate_graph(*, cut_end: str, cut_depth: float | None = None) -> dict:
    cut_node: dict = {
        "id": "cut_hole",
        "type": "extrude",
        "sketch": "sk_hole",
        "operation": "cut",
        "end": cut_end,
    }
    if cut_depth is not None:
        cut_node["depth"] = cut_depth
    return {
        "schema_version": "crosscad-ir/1.3",
        "profile_version": "1.3.0",
        "units": "meters",
        "extrude_direction_basis": "sketch_frame",
        "nodes": [
            {
                "id": "sk_base",
                "type": "sketch",
                "ref": {"datum": "front", "offset": 0.0},
                "frame": {
                    "origin": [0.0, 0.0, 0.0],
                    "xdir": [1.0, 0.0, 0.0],
                    "ydir": [0.0, 1.0, 0.0],
                },
                "profile": [
                    {"kind": "rectangle", "cx": 0.0, "cy": 0.0, "width": 0.08, "height": 0.06}
                ],
            },
            {
                "id": "pad_base",
                "type": "extrude",
                "sketch": "sk_base",
                "operation": "boss",
                "end": "blind",
                "depth": 0.01,
            },
            {
                "id": "sk_hole",
                "type": "sketch",
                "ref": {"datum": "front", "offset": 0.0},
                "frame": {
                    "origin": [0.0, 0.0, 0.0],
                    "xdir": [1.0, 0.0, 0.0],
                    "ydir": [0.0, 1.0, 0.0],
                },
                "profile": [{"kind": "circle", "cx": 0.0, "cy": 0.0, "diameter": 0.01}],
            },
            cut_node,
        ],
    }


def _inline_fixtures() -> Pilot00Fixtures:
    plate_a = _plate_graph(cut_end="through_all")
    plate_b = _plate_graph(cut_end="blind", cut_depth=0.01)
    spec = {
        "pilot_id": "pilot_00_ab_hole_plate",
        "fixtures": {
            "plate_a_through": {"sha256_lf": PLATE_A_SHA256},
            "plate_b_blind_10mm": {"sha256_lf": PLATE_B_SHA256},
        },
        "edit_sequence": [
            {"step_index": 0, "plate_thickness_m": 0.01},
            {
                "step_index": 1,
                "expected_before_m": 0.01,
                "requested_value_m": 0.02,
                "plate_a": {
                    "volume_m3": 9.442920367320509e-05,
                    "through_hole": True,
                    "hole_depth_m": 0.02,
                    "top_wall_m": 0.0,
                },
                "plate_b": {
                    "volume_m3": 9.521460183660254e-05,
                    "through_hole": False,
                    "hole_depth_m": 0.01,
                    "top_wall_m": 0.01,
                },
            },
            {
                "step_index": 2,
                "expected_before_m": 0.02,
                "requested_value_m": 0.015,
                "plate_a": {
                    "volume_m3": 7.082190275490382e-05,
                    "through_hole": True,
                    "hole_depth_m": 0.015,
                    "top_wall_m": 0.0,
                },
                "plate_b": {
                    "volume_m3": 7.121460183660254e-05,
                    "through_hole": False,
                    "hole_depth_m": 0.01,
                    "top_wall_m": 0.005,
                },
            },
        ],
    }
    return Pilot00Fixtures(
        spec=spec,
        plate_a_graph=plate_a,
        plate_a_sha256=PLATE_A_SHA256,
        plate_b_graph=plate_b,
        plate_b_sha256=PLATE_B_SHA256,
    )


def _base_valid_receipt() -> dict:
    return build_edit_trial_receipt(
        trial_id="unit-step1-b",
        case_id="pilot_00_ab_hole_plate:plate_b_blind_10mm",
        trial_kind="main_edit",
        edit_track="in_place_l4",
        source_cad="hand_authored",
        cad_version="MOCK_CREO_10",
        server_label="MockAdapter 0.1.0",
        fixture_path="trials/pilot_00_ab_hole_plate/plate_b_blind_10mm.ir.json",
        fixture_sha256=PLATE_B_SHA256,
        initial_target_file_sha256="a" * 64,
        step_index=1,
        previous_trial_id=None,
        session_cleared=True,
        edit_request={
            "target_node_id": "pad_base",
            "parameter": "depth",
            "expected_before": 0.01,
            "requested_value": 0.02,
            "unit": "meters",
            "allowed_write_scope": ["pad_base.depth"],
            "binding_mode": "literal",
        },
        targeting={
            "anchor_state": "current",
            "candidate_count": 1,
            "match_basis": ["node_id:pad_base", "parameter:depth"],
            "unresolved_reason": None,
            "readback_before": 0.01,
        },
        native_write={
            "write_called": True,
            "write_call_count": 1,
            "regen_status": "current",
            "saved_reloaded": True,
            "post_edit_target_file_sha256": "b" * 64,
            "previous_file_preserved": True,
        },
        dependency_audit={
            "feature_substitutions": [],
            "expected_changes": [
                {
                    "name": "volume_m3",
                    "expected": 9.521460183660254e-05,
                    "actual": 9.521460183660254e-05,
                    "unit": "m3",
                    "tol": 1e-8,
                    "passed": True,
                }
            ],
            "invariants": [
                {
                    "name": "hole_depth_m",
                    "expected": 0.01,
                    "actual": 0.01,
                    "unit": "meters",
                    "tol": 1e-5,
                    "measured_on_state": "post_reload",
                    "passed": True,
                }
            ],
            "lost_relations": [],
            "writable_next": ["pad_base.depth", "cut_hole.depth"],
            "issue_class": None,
        },
        run_at="2026-12-29T04:00:00+00:00",
        operator="unit-test",
    )


def _extract_git_archive_to_dir(repo_dir: Path, git_ref: str, dest: Path) -> None:
    archive_bytes = subprocess.check_output(
        ["git", "-C", str(repo_dir), "archive", "--format=tar", git_ref]
    )
    with tarfile.open(fileobj=io.BytesIO(archive_bytes), mode="r:") as tf:
        tf.extractall(dest)


class CrossCadEditTrialTests(unittest.TestCase):
    def test_pilot00_compilation_preserves_through_all_and_blind(self) -> None:
        audit_a = audit_pilot00_compilation(_plate_graph(cut_end="through_all"))
        self.assertEqual(audit_a["crosscad_ir_errors"], [])
        self.assertTrue(audit_a["profile_ok"])
        self.assertEqual(audit_a["profile_gaps"], [])
        self.assertEqual(audit_a["compiler_warnings"], [])
        self.assertTrue(audit_a["through_all_preserved"])
        self.assertEqual(audit_a["cut_operations"]["cut_hole"]["depth_type"], "through_all")
        self.assertEqual(audit_a["feature_substitutions"], [])

        audit_b = audit_pilot00_compilation(_plate_graph(cut_end="blind", cut_depth=0.01))
        self.assertEqual(audit_b["crosscad_ir_errors"], [])
        self.assertTrue(audit_b["profile_ok"])
        self.assertEqual(audit_b["profile_gaps"], [])
        self.assertEqual(audit_b["compiler_warnings"], [])
        self.assertEqual(audit_b["cut_operations"]["cut_hole"]["depth_type"], "blind")
        self.assertAlmostEqual(audit_b["cut_operations"]["cut_hole"]["depth"], 10.0)
        self.assertEqual(audit_b["feature_substitutions"], [])

    def test_feature_substitution_audit_for_hole_and_box(self) -> None:
        graph = {
            "schema_version": "crosscad-ir/1.3",
            "profile_version": "1.3.0",
            "units": "meters",
            "extrude_direction_basis": "sketch_frame",
            "nodes": [
                {
                    "id": "base_box",
                    "type": "box",
                    "width": 0.08,
                    "depth": 0.06,
                    "height": 0.01,
                    "ref": {"datum": "front", "offset": 0.0},
                },
                {
                    "id": "h_mode_c",
                    "type": "hole",
                    "point": [0.0, 0.0, 0.0],
                    "axis": [0.0, 0.0, 1.0],
                    "diameter": 0.01,
                    "through": True,
                },
            ],
        }
        compiled = compile_sw_graph(graph)
        subs = audit_feature_substitutions(graph, compiled)
        by_id = {s["source_node_id"]: s for s in subs}
        self.assertIn("base_box", by_id)
        self.assertEqual(by_id["base_box"]["source_type"], "box")
        self.assertIn("valid_edit_domain", by_id["base_box"])
        self.assertIn("breaks_on", by_id["base_box"])
        self.assertIn("h_mode_c", by_id)
        self.assertEqual(by_id["h_mode_c"]["source_type"], "hole")
        self.assertEqual(by_id["h_mode_c"]["target_op"], "sketch+extrude(cut)")

    def test_sha256_lf_normalization(self) -> None:
        self.assertEqual(
            sha256_lf_bytes(b'{"a":1}\r\n', normalize_lf=True),
            sha256_lf_bytes(b'{"a":1}\n', normalize_lf=True),
        )

    def test_four_stop_write_guards(self) -> None:
        # Guard 01: ambiguous instances
        g1 = guard_ambiguous_instance(
            [{"instance_path": "asm/p1"}, {"instance_path": "asm/p2"}]
        )
        self.assertFalse(g1["allowed"])
        self.assertEqual(g1["candidate_count"], 2)
        self.assertEqual(g1["unresolved_reason"], "MultipleCandidates")
        self.assertFalse(g1["write_called"])
        self.assertEqual(g1["write_call_count"], 0)
        g1_ok = guard_ambiguous_instance(
            [{"instance_path": "asm/p1"}, {"instance_path": "asm/p2"}],
            instance_path="asm/p2",
        )
        self.assertTrue(g1_ok["allowed"])
        self.assertEqual(g1_ok["candidate_count"], 1)

        # Guard 02: human edit conflict (0.018 m vs 0.020 m)
        g2 = guard_readback_before_conflict(0.02, 0.018)
        self.assertFalse(g2["allowed"])
        self.assertEqual(g2["unresolved_reason"], "ConflictingIdentities")
        self.assertFalse(g2["write_called"])
        self.assertEqual(g2["write_call_count"], 0)
        self.assertTrue(guard_readback_before_conflict(0.02, 0.02)["allowed"])
        self.assertEqual(
            guard_readback_before_conflict(0.02, None)["unresolved_reason"],
            "DifferentEvaluation",
        )

        # Guard 03: failed regen & stale cached measurement
        g3_fail = guard_regen_freshness_and_preservation(
            regen_ok=False,
            measured_on_state="unmeasured",
            volume_before_m3=4.7e-5,
            volume_after_m3=None,
            expected_volume_change_m3=4.8e-5,
            previous_file_preserved=True,
        )
        self.assertFalse(g3_fail["passed"])
        self.assertEqual(g3_fail["regen_status"], "failed")
        self.assertTrue(g3_fail["previous_file_preserved"])
        g3_stale = guard_regen_freshness_and_preservation(
            regen_ok=True,
            measured_on_state="stale_cached",
            volume_before_m3=4.721460183660255e-5,
            volume_after_m3=4.721460183660255e-5,
            expected_volume_change_m3=4.8e-5,
            previous_file_preserved=True,
        )
        self.assertFalse(g3_stale["passed"])
        self.assertEqual(g3_stale["regen_status"], "stale")
        self.assertTrue(g3_stale["quarantined"])

        # Guard 04: through_all silently flattened to blind
        g4 = guard_through_hole_integrity(
            expected_through=True,
            plate_thickness_m=0.02,
            expected_volume_m3=9.442920367320509e-5,
            actual_volume_m3=9.521460183660254e-5,
            measured_through_hole=False,
            measured_hole_depth_m=0.01,
            measured_top_wall_m=0.01,
        )
        self.assertFalse(g4["passed"])
        self.assertTrue(g4["silent_loss_detected"])
        self.assertIn("cut_hole:through_all_flattened_to_blind", g4["lost_relations"])

    def test_receipt_hard_invariants_and_stateless_recovery(self) -> None:
        base = _base_valid_receipt()
        self.assertEqual(base["trial_schema"], EDIT_TRIAL_SCHEMA_VERSION)
        self.assertEqual(validate_edit_trial_receipt(base), [])

        # Silent loss must forbid task_satisfied
        bad_sl = copy.deepcopy(base)
        bad_sl["silent_loss_detected"] = True
        self.assertTrue(
            any("silent_loss_detected" in e for e in validate_edit_trial_receipt(bad_sl))
        )

        # ai_stateless_second_edit requires session_cleared, step_index>=2, previous_trial_id
        for field, bad_val in (
            ("session_cleared", False),
            ("step_index", 1),
            ("previous_trial_id", None),
            ("previous_trial_id", "   "),
        ):
            bad_s2 = copy.deepcopy(base)
            bad_s2["edit_track"] = "ai_stateless_second_edit"
            bad_s2["session_cleared"] = True
            bad_s2["step_index"] = 2
            bad_s2["previous_trial_id"] = "unit-step1-b"
            bad_s2[field] = bad_val
            self.assertTrue(
                validate_edit_trial_receipt(bad_s2),
                f"Expected rejection for {field}={bad_val!r}",
            )

        with self.assertRaises(ValueError):
            recover_stateless_edit_context(
                base,
                reloaded_target_file_sha256="b" * 64,
                session_cleared=False,
            )
        ctx = recover_stateless_edit_context(
            base,
            reloaded_target_file_sha256="b" * 64,
            session_cleared=True,
        )
        self.assertEqual(ctx["step_index"], 2)
        self.assertEqual(ctx["previous_trial_id"], "unit-step1-b")
        self.assertEqual(ctx["expected_before"], 0.02)
        self.assertTrue(ctx["reloaded_sha_matches_previous"])

        # Stale cached invariant cannot claim task_satisfied
        bad_stale = copy.deepcopy(base)
        bad_stale["dependency_audit"]["invariants"][0]["measured_on_state"] = "stale_cached"
        self.assertTrue(validate_edit_trial_receipt(bad_stale))

        # write_called / write_call_count consistency
        bad_wc = copy.deepcopy(base)
        bad_wc["native_write"]["write_called"] = False
        bad_wc["native_write"]["write_call_count"] = 1
        self.assertTrue(validate_edit_trial_receipt(bad_wc))

        # guard_refused_as_expected rejects main_edit
        bad_guard = copy.deepcopy(base)
        bad_guard["verdict"] = "guard_refused_as_expected"
        self.assertTrue(validate_edit_trial_receipt(bad_guard))

    def test_mock_suite_generates_eight_valid_receipts_and_analytical_volumes(self) -> None:
        fixtures = _inline_fixtures()
        for guard03_mode in ("stale", "failed"):
            with self.subTest(guard03_mode=guard03_mode):
                with tempfile.TemporaryDirectory() as tmp:
                    out_dir = Path(tmp) / "trials"
                    summary = run_pilot00_suite(
                        MockPilot00Backend(),
                        fixtures,
                        out_dir,
                        guard03_mode=guard03_mode,
                        run_at="2026-12-29T04:10:00+00:00",
                    )
                    self.assertEqual(summary["files_written"], 8)
                    files = sorted(out_dir.glob("*.json"))
                    self.assertEqual(len(files), 8)
                    for fpath in files:
                        data = json.loads(fpath.read_text(encoding="utf-8"))
                        self.assertEqual(validate_edit_trial_receipt(data), [], fpath.name)

                    self.assertAlmostEqual(summary["step1"]["plate_a_volume_mm3"], 94429.203673, 4)
                    self.assertAlmostEqual(summary["step1"]["plate_b_volume_mm3"], 95214.601837, 4)
                    self.assertAlmostEqual(summary["step1"]["delta_b_minus_a_mm3"], 785.398163, 4)
                    self.assertAlmostEqual(summary["step2"]["plate_a_volume_mm3"], 70821.902755, 4)
                    self.assertAlmostEqual(summary["step2"]["plate_b_volume_mm3"], 71214.601837, 4)
                    self.assertAlmostEqual(summary["step2"]["delta_b_minus_a_mm3"], 392.699082, 4)
                    self.assertEqual(summary["step1"]["plate_a_verdict"], "task_satisfied")
                    self.assertEqual(summary["step1"]["plate_b_verdict"], "task_satisfied")
                    self.assertEqual(summary["step2"]["plate_a_verdict"], "task_satisfied")
                    self.assertEqual(summary["step2"]["plate_b_verdict"], "task_satisfied")
                    for gk in ("guard_01", "guard_02", "guard_03", "guard_04"):
                        self.assertEqual(summary["guards"][gk], "guard_refused_as_expected")

    def test_upstream_crosscad_ir_origin_main_verifier_accepts_all_eight_receipts(self) -> None:
        upstream_repo = Path(os.environ.get("CROSSCAD_IR_REPO", r"D:\my\CrossCAD-IR"))
        if not upstream_repo.is_dir():
            self.skipTest(f"External CrossCAD-IR checkout absent: {upstream_repo}")
        chk = subprocess.run(
            ["git", "-C", str(upstream_repo), "rev-parse", "--verify", "origin/main"],
            capture_output=True,
            text=True,
        )
        if chk.returncode != 0:
            self.skipTest(f"origin/main unavailable in {upstream_repo}")

        with tempfile.TemporaryDirectory() as tmp:
            extracted = Path(tmp) / "crosscad_ir_main"
            extracted.mkdir()
            _extract_git_archive_to_dir(upstream_repo, "origin/main", extracted)

            fixtures = load_pilot00_fixtures(extracted, git_ref="origin/main")
            audit_a = audit_pilot00_compilation(fixtures.plate_a_graph)
            audit_b = audit_pilot00_compilation(fixtures.plate_b_graph)
            self.assertEqual(audit_a["crosscad_ir_errors"], [])
            self.assertEqual(audit_a["profile_gaps"], [])
            self.assertTrue(audit_a["through_all_preserved"])
            self.assertEqual(audit_a["cut_operations"]["cut_hole"]["depth_type"], "through_all")
            self.assertEqual(audit_b["crosscad_ir_errors"], [])
            self.assertEqual(audit_b["profile_gaps"], [])
            self.assertEqual(audit_b["cut_operations"]["cut_hole"]["depth_type"], "blind")
            self.assertAlmostEqual(audit_b["cut_operations"]["cut_hole"]["depth"], 10.0)

            out_dir = Path(tmp) / "trials"
            summary = run_pilot00_suite(
                MockPilot00Backend(),
                fixtures,
                out_dir,
                run_at="2026-12-29T04:15:00+00:00",
            )
            self.assertEqual(summary["files_written"], 8)

            proc = subprocess.run(
                [
                    sys.executable,
                    "-c",
                    (
                        "import sys; sys.path.insert(0, sys.argv[1]); "
                        "from crosscad_ir.cli import main; "
                        "raise SystemExit(main(['edit-trial', 'verify', sys.argv[2]]))"
                    ),
                    str(extracted),
                    str(out_dir),
                ],
                capture_output=True,
                text=True,
                cwd=str(extracted),
            )
            self.assertEqual(
                proc.returncode,
                0,
                f"Upstream verifier failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}",
            )
            self.assertIn("EDIT-TRIAL VERIFY | files=8 errors=0", proc.stdout)


if __name__ == "__main__":
    unittest.main()
