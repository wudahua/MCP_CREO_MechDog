"""FEAT-271 Task 2.2 offline tests: VSS schema, trajpar parser, 5-station oracle & Fail-Closed."""

from __future__ import annotations

import asyncio
import io
import math
import unittest
from pathlib import Path
from unittest.mock import patch

from pydantic import ValidationError

from creo_mechdog.capabilities_parts.families_surface import surface_families
from creo_mechdog.schema import OPERATIONS
from creo_mechdog.vss_probe import (
    VSS_PROBE_BRANCHES,
    VSS_STATIONS,
    VssProbeRequest,
    parse_vss_relation,
    refuse_public_vss_execution,
)
from tools.live_tests import test_feat271_task22_vss_probe as probe


class TestVssRelationParserAndOracle(unittest.TestCase):
    def test_five_station_grip_sine_oracle(self):
        law = parse_vss_relation(probe.BASE_RELATION)
        self.assertEqual(law.dimension, "sd3")
        expected = [
            25.0,
            25.0 + 10.0 * math.sin(math.pi * 0.25),
            35.0,
            25.0 + 10.0 * math.sin(math.pi * 0.75),
            25.0,
        ]
        stations_map = law.evaluate_stations()
        self.assertEqual(tuple(stations_map.keys()), VSS_STATIONS)
        for station, target in zip(VSS_STATIONS, expected, strict=True):
            self.assertAlmostEqual(stations_map[station], target, places=10)
            self.assertAlmostEqual(law.evaluate(station), target, places=10)

    def test_edit_law_and_linear_law(self):
        edited = parse_vss_relation(probe.EDIT_RELATION)
        self.assertAlmostEqual(edited.evaluate(0.5), 37.0, places=10)
        self.assertAlmostEqual(edited.evaluate(0.25), 25.0 + 12.0 / math.sqrt(2.0), places=10)

        linear = parse_vss_relation("SD12 = 15 - 4 * TRAJPAR")
        self.assertEqual(linear.dimension, "sd12")
        self.assertAlmostEqual(linear.evaluate(0.0), 15.0, places=10)
        self.assertAlmostEqual(linear.evaluate(0.25), 14.0, places=10)
        self.assertAlmostEqual(linear.evaluate(1.0), 11.0, places=10)

    def test_trajpar_range_rejected(self):
        law = parse_vss_relation(probe.BASE_RELATION)
        for bad in (-0.01, 1.01, math.inf, -math.inf, math.nan, True, False, "0.5"):
            with self.subTest(trajpar=bad), self.assertRaises(ValueError) as ctx:
                law.evaluate(bad)  # type: ignore[arg-type]
            self.assertIn("trajpar", str(ctx.exception))

    def test_invalid_relations_structured_codes(self):
        base = probe.build_grip_probe_request().model_dump()
        cases = [
            ("", "VSS_RELATION_SYNTAX"),
            ("sd3 == 25 + trajpar", "VSS_RELATION_SYNTAX"),
            ("sd3 = 25 + trajpar\nsd4 = 10", "VSS_RELATION_SYNTAX"),
            ("sd3 = 25 + 10 * trajpar / 0", "VSS_RELATION_SYNTAX"),
            ("sd3 = 25 + 10 * trajpar ** 2", "VSS_RELATION_SYNTAX"),
            ("d3 = 25 + 10 * trajpar", "VSS_RELATION_TARGET"),
            ("radius = 25 + 10 * trajpar", "VSS_RELATION_TARGET"),
            ("sd4 = 25 + 10 * trajpar", "VSS_RELATION_OWNER_MISMATCH"),
            ("sd3 = 25 + 10 * t", "VSS_RELATION_VARIABLE"),
            ("sd3 = eval(trajpar)", "VSS_RELATION_VARIABLE"),
            ("sd3 = __import__('os')", "VSS_RELATION_VARIABLE"),
            ("sd3 = 25 + 10", "VSS_RELATION_MISSING_TRAJPAR"),
            ("sd3 = 25 + 0 * trajpar", "VSS_RELATION_CONSTANT"),
            ("sd3 = 25 - 25 * trajpar", "VSS_SECTION_DEGENERATE"),
            ("sd3 = 25 - 30 * sin(trajpar * 180)", "VSS_SECTION_DEGENERATE"),
            ("sd3 = 25 - 26 * sin(trajpar * 180)", "VSS_SECTION_DEGENERATE"),
        ]
        for line, expected_code in cases:
            with self.subTest(relation=line), self.assertRaises(ValidationError) as ctx:
                VssProbeRequest.model_validate({**base, "relation": line})
            self.assertEqual(ctx.exception.errors()[0]["type"], expected_code)


class TestVssTrajectoryValidation(unittest.TestCase):
    def test_multiple_auxiliary_trajectories_accepted(self):
        payload = probe.build_grip_probe_request().model_dump()
        payload["auxiliary_trajectories"].append(
            {"label": "grip_guide_2", "points_mm": [[40.0, 0.0, -5.0], [40.0, 10.0, 125.0]]}
        )
        req = VssProbeRequest.model_validate(payload)
        self.assertEqual(len(req.auxiliary_trajectories), 2)

    def test_trajectory_rejections(self):
        base = probe.build_grip_probe_request().model_dump()
        cases = [
            ([], "VSS_NO_AUXILIARY_TRAJECTORY"),
            ([base["origin_trajectory"]], "VSS_TRAJECTORY_DUPLICATE"),
            (base["auxiliary_trajectories"] * 2, "VSS_TRAJECTORY_DUPLICATE"),
            (
                [{"label": "short_start", "points_mm": [[30.0, 0.0, 5.0], [30.0, 10.0, 120.0]]}],
                "VSS_TRAJECTORIES_DISJOINT",
            ),
            (
                [{"label": "short_end", "points_mm": [[30.0, 0.0, 0.0], [30.0, 10.0, 115.0]]}],
                "VSS_TRAJECTORIES_DISJOINT",
            ),
            (
                [{"label": "flat_z", "points_mm": [[30.0, 0.0, 10.0], [35.0, 0.0, 10.0]]}],
                "VSS_TRAJECTORY_NON_MONOTONIC",
            ),
            (
                [{"label": "zero_seg", "points_mm": [[30.0, 0.0, 0.0], [30.0, 0.0, 0.0]]}],
                "VSS_TRAJECTORY_NON_MONOTONIC",
            ),
            (
                [
                    {
                        "label": "coincident",
                        "points_mm": [[0.0, 0.0, 0.0], [30.0, 10.0, 120.0]],
                    }
                ],
                "VSS_SECTION_DEGENERATE",
            ),
            (
                [{"label": "nan_pt", "points_mm": [[30.0, 0.0, 0.0], [30.0, 0.0, math.nan]]}],
                "finite_number",
            ),
        ]
        for aux, expected_code in cases:
            with self.subTest(aux=aux), self.assertRaises(ValidationError) as ctx:
                VssProbeRequest.model_validate({**base, "auxiliary_trajectories": aux})
            self.assertEqual(ctx.exception.errors()[0]["type"], expected_code)

    def test_normal_to_origin_disjoint_rejected(self):
        base = probe.build_grip_probe_request().model_dump()
        base["section_plane"] = "normal_to_origin"
        base["auxiliary_trajectories"] = [
            {"label": "far_guide", "points_mm": [[30.0, 0.0, 200.0], [30.0, 0.0, 300.0]]}
        ]
        with self.assertRaises(ValidationError) as ctx:
            VssProbeRequest.model_validate(base)
        self.assertEqual(ctx.exception.errors()[0]["type"], "VSS_TRAJECTORIES_DISJOINT")


class TestVssFailClosedPosture(unittest.TestCase):
    def test_public_operations_reject_vss(self):
        valid_sweep = {
            "op": "sweep",
            "label": "const_sweep",
            "trajectory": "spine",
            "profile": [{"type": "circle", "name": "c0", "center": [0.0, 0.0], "radius": 10.0}],
        }
        OPERATIONS.validate_python([valid_sweep])

        probe_payload = probe.build_grip_probe_request().model_dump()
        for rejected in (
            probe_payload,
            {**probe_payload, "op": "vss"},
            {**valid_sweep, "relation": probe.BASE_RELATION},
            {**valid_sweep, "auxiliary_trajectories": ["grip_guide"]},
            {**valid_sweep, "trajpar": True},
        ):
            with self.subTest(op=rejected.get("op")), self.assertRaises(ValidationError):
                OPERATIONS.validate_python([rejected])

    def test_public_creo_sweep_rejects_vss_arguments(self):
        from mcp.server.mcpserver.exceptions import ToolError

        from creo_mechdog import server

        for key in ("origin_trajectory", "auxiliary_trajectories", "relation", "trajpar"):
            with (
                self.subTest(key=key),
                self.assertRaisesRegex(ToolError, f"unknown argument '{key}'"),
            ):
                asyncio.run(server.mcp.call_tool("creo_sweep", {key: probe.BASE_RELATION}))

    def test_capabilities_and_recipe_do_not_claim_native_vss(self):
        families = surface_families()
        self.assertNotIn("variable_section_sweep", families)
        self.assertIn("constant section", families["sweep"]["limits"].lower())

        recipe_path = (
            Path(__file__).resolve().parents[2]
            / "src"
            / "creo_mechdog"
            / "recipes"
            / "variable_section_sweep.md"
        )
        recipe_text = recipe_path.read_text(encoding="utf-8")
        self.assertIn("creo_surface_loft", recipe_text)

    def test_refuse_public_vss_execution_guard(self):
        with self.assertRaisesRegex(RuntimeError, "VSS_NOT_VERIFIED_LIVE"):
            refuse_public_vss_execution()


class TestVssProbeDriverContract(unittest.TestCase):
    def test_cli_offline_and_live_guard(self):
        with (
            patch("sys.stdout", new_callable=io.StringIO) as out,
            patch("sys.stderr", new_callable=io.StringIO) as err,
            patch.object(probe.subprocess, "run") as run_mock,
            patch.object(probe.Path, "is_file", return_value=False),
        ):
            self.assertEqual(probe.main([]), 0)
            self.assertIn('"offline": "passed"', out.getvalue())
            self.assertIn('"live": "not_run"', out.getvalue())

            with self.assertRaises(SystemExit):
                probe.main(["--live"])

            with self.assertRaises(SystemExit):
                probe.main(["--confirm-session-usable"])

            self.assertEqual(probe.main(["--live", "--confirm-session-usable"]), 2)
            self.assertIn("missing_private_adapter", err.getvalue())
            run_mock.assert_not_called()

    def test_verify_live_report_positive_and_negative(self):
        plan = {"run_id": "run-001", "route": "tree"}
        report = {
            "run_id": "run-001",
            "route": "tree",
            "status": "completed",
            "creo_version": "10.0.0.0",
            "checks": dict.fromkeys(VSS_PROBE_BRANCHES, True),
            "minimal_rebuilt": True,
            "regeneration_failed": True,
            "rollback_verified": True,
            "raw_regeneration_error": "ProSolidRegenerate returned -1",
            "saved_file_reloaded_and_verified": True,
        }
        for stage in ("created", "edited", "rolled_back", "reloaded"):
            is_created = stage == "created"
            report[stage] = {
                "revision": 1 if is_created else 2,
                "after_read_revision": 1 if is_created else 2,
                "feature_valid": True,
                "regenerated": True,
                "feature_form": "PRO_SWEEP",
                "section_type": "PRO_SWEEP_VARIABLE_SECTION",
                "trajectories": ["grip_spine", "grip_guide"],
                "normal": "PRO_FRAME_CONST_Z_DIR",
                "orientation": "PRO_FRAME_MIN",
                "relation_owner": "grip_vss.section",
                "target_dimension": "sd3",
                "relation": probe.BASE_RELATION if is_created else probe.EDIT_RELATION,
                "measurement": "surface_plane_intersection",
                "stations": list(VSS_STATIONS),
                "diameters_mm": probe.analytic_grip_diameters_mm(10.0 if is_created else 12.0),
            }

        probe.verify_live_report(report, plan)

        for field, bad_value in (
            ("relation_owner", "part"),
            ("section_type", "PRO_SWEEP_CONST_SECTION"),
            ("diameters_mm", probe.analytic_grip_diameters_mm(10.0)),
            ("after_read_revision", 3),
            ("relation", probe.BASE_RELATION),
        ):
            with (
                self.subTest(reloaded_field=field),
                patch.dict(report["reloaded"], {field: bad_value}),
                self.assertRaises(ValueError),
            ):
                probe.verify_live_report(report, plan)

        seed_plan = {"run_id": "run-001", "route": "seed", "seed_sha256": "a" * 64}
        seed_report = {**report, **seed_plan, "references_rebound": True}
        probe.verify_live_report(seed_report, seed_plan)

        for mutation in (
            {"references_rebound": False},
            {"seed_sha256": "b" * 64},
            {"rollback_verified": False},
            {"saved_file_reloaded_and_verified": False},
        ):
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                probe.verify_live_report({**seed_report, **mutation}, seed_plan)

        report["checks"]["section_relation_binding"] = False
        with self.assertRaises(ValueError):
            probe.verify_live_report(report, plan)


if __name__ == "__main__":
    unittest.main()
