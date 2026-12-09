"""BUG-246 / FEAT-125: unit tests for 2026-12-06 0.59.0 monitor-bracket feedback fixes."""

from __future__ import annotations

import unittest

from creo_mechdog import capability_pages, geometry_selectors, profile_diagnostics, schema


class Bug246FeedbackTests(unittest.TestCase):
    def test_rotation_matrix_error_mentions_orthonormalize(self):
        rounded = [
            [0.866, -0.5, 0.0],
            [0.5, 0.866, 0.0],
            [0.0, 0.0, 1.0],
        ]
        with self.assertRaises(ValueError) as ctx:
            schema.validate_operations(
                [
                    {
                        "op": "assemble_component",
                        "label": "c1",
                        "source_model_id": "a" * 32,
                        "translation": [0, 0, 0],
                        "rotation_matrix": rounded,
                    }
                ]
            )
        self.assertIn("rotation_input='orthonormalize'", str(ctx.exception))

    def test_unknown_op_error_suggests_close_match(self):
        with self.assertRaises(Exception) as ctx:
            schema.validate_operations(
                [{"op": "feature_stat", "action": "delete", "targets": ["a"]}]
            )
        msg = str(ctx.exception)
        self.assertIn("Unknown operation", msg)
        self.assertIn("feature_state", msg)

    def test_three_points_near_collinear_warns_and_falls_back_to_line(self):
        # Nearly collinear three_points (chord=20 mm, sagitta=0.0005 mm < 1e-3 mm, R~100,000 mm)
        pts = [[0.0, 0.0], [10.0, 0.0005], [20.0, 0.0]]
        # Without fallback_to_line -> warning receipt + arc_endpoint_normalization
        ops = schema.validate_operations(
            [
                {
                    "op": "sketch",
                    "label": "sk_p05_warn",
                    "plane": "XY",
                    "entities": [{"type": "arc", "name": "a1", "three_points": pts}],
                }
            ]
        )
        self.assertIn("arc_degenerate", ops[0])
        self.assertEqual(ops[0]["arc_degenerate"][0]["entity"], "a1")
        self.assertEqual(ops[0]["arc_degenerate"][0]["suggested"], "line")
        self.assertIn("arc_direction_resolved", ops[0])
        self.assertEqual(ops[0]["arc_direction_resolved"][0]["source"], "auto")

        # With fallback_to_line=True -> converted to line entity
        ops_fb = schema.validate_operations(
            [
                {
                    "op": "sketch",
                    "label": "sk_p05_fb",
                    "plane": "XY",
                    "entities": [
                        {
                            "type": "arc",
                            "name": "a1",
                            "three_points": pts,
                            "fallback_to_line": True,
                        }
                    ],
                }
            ]
        )
        self.assertEqual(ops_fb[0]["entities"][0]["type"], "line")
        self.assertEqual(ops_fb[0]["entities"][0]["start"], [0.0, 0.0])
        self.assertEqual(ops_fb[0]["entities"][0]["end"], [20.0, 0.0])
        self.assertIn("arc_degenerate_fallback", ops_fb[0])
        self.assertEqual(ops_fb[0]["arc_degenerate_fallback"][0]["action"], "converted_to_line")

    def test_create_sketch_payload_keeps_three_points_audit(self):
        # creo_create_sketch dumps validated entities before plan re-validation;
        # the excluded input fields must survive that round trip (BUG-246 live gap).
        from creo_mechdog.schemas.entities import Arc, to_plan_payload

        pts = [[0.0, 0.0], [5.0, 0.0005], [10.0, 0.0]]
        payload = to_plan_payload(Arc(type="arc", name="a1", three_points=pts))
        self.assertEqual(payload["three_points"], pts)
        self.assertNotIn("start_angle", payload)
        ops = schema.validate_operations(
            [{"op": "sketch", "label": "sk_tool_warn", "plane": "XY", "entities": [payload]}]
        )
        self.assertIn("arc_degenerate", ops[0])
        self.assertEqual(ops[0]["arc_degenerate"][0]["entity"], "a1")

        fallback = to_plan_payload(
            Arc(type="arc", name="a2", three_points=pts, fallback_to_line=True)
        )
        self.assertTrue(fallback["fallback_to_line"])
        ops = schema.validate_operations(
            [{"op": "sketch", "label": "sk_tool_fb", "plane": "XY", "entities": [fallback]}]
        )
        self.assertIn("arc_degenerate_fallback", ops[0])
        self.assertEqual(ops[0]["entities"][0]["type"], "line")

    def test_create_sketch_payload_keeps_sweep_and_direction_source(self):
        from creo_mechdog.schemas.entities import Arc, to_plan_payload

        sweep = to_plan_payload(
            Arc(type="arc", name="a1", center=[0, 0], radius=20, start_angle=0, sweep_deg=270)
        )
        self.assertIn("sweep_deg", sweep)
        self.assertNotIn("end_angle", sweep)
        ops = schema.validate_operations(
            [{"op": "sketch", "label": "sk_tool_sweep", "plane": "XY", "entities": [sweep]}]
        )
        self.assertEqual(ops[0]["arc_direction_resolved"][0]["source"], "explicit")
        self.assertEqual(ops[0]["arc_direction_resolved"][0]["sweep_deg"], 270.0)

        default = to_plan_payload(
            Arc(type="arc", name="a2", center=[0, 0], radius=20, start_angle=0, end_angle=270)
        )
        self.assertNotIn("dir", default)
        ops = schema.validate_operations(
            [{"op": "sketch", "label": "sk_tool_default", "plane": "XY", "entities": [default]}]
        )
        self.assertEqual(ops[0]["arc_direction_resolved"][0]["source"], "default")

    def test_open_contour_reports_unmatched_endpoints_and_arc_dir_hint(self):
        entities = [
            {"type": "line", "name": "l1", "start": [0.0, 0.0], "end": [10.0, 0.0]},
            {
                "type": "arc",
                "name": "a1",
                "center": [10.0, -2.0],
                "radius": 2.0,
                "start_angle": 90.0,
                "end_angle": 0.0,
                "dir": 1,
            },
            {"type": "line", "name": "l2", "start": [12.0, -2.5], "end": [0.0, 0.0]},
        ]
        with self.assertRaises(ValueError) as ctx:
            profile_diagnostics.validate_solid_profile(entities, operation="extrude")
        msg = str(ctx.exception)
        self.assertIn("Open endpoints:", msg)
        self.assertIn("delta_mm=", msg)
        self.assertIn("dir=-1", msg)

    def test_capability_pages_tracks_verified_in_session_families(self):
        capability_pages.record_session_verified_ops(["sketch", "extrude", "sheetmetal_flange"])
        self.assertIn("sketch", capability_pages.session_verified_ops())
        self.assertIn("sheetmetal_flange", capability_pages.session_verified_ops())

    def test_capability_pages_reads_persisted_ops_from_separate_runner(self):
        import tempfile
        from pathlib import Path
        from unittest import mock

        with tempfile.TemporaryDirectory() as tmp:
            state_file = Path(tmp) / "session_verified_ops.json"
            session_start = 1_700_000_000.0
            # Stale op from an earlier server session must not be counted.
            capability_pages.record_session_verified_ops(
                ["revolve"],
                persist=True,
                state_file=state_file,
                recorded_at=session_start - 10.0,
            )
            # Current-session ops persisted by a detached runner subprocess.
            capability_pages.record_session_verified_ops(
                ["sketch", "sheetmetal_flange"],
                persist=True,
                state_file=state_file,
                recorded_at=session_start + 5.0,
            )

            # Simulate the MCP server process with empty in-memory set.
            payload = {
                "server": "MCP_CREO_MechDog",
                "families": {
                    "sketch": {
                        "enabled": True,
                        "runtime_ready": True,
                        "tool": "creo_create_sketch",
                        "operations": ["sketch"],
                    },
                    "sheetmetal": {
                        "enabled": True,
                        "runtime_ready": True,
                        "tool": "creo_sheetmetal_flange",
                        "operations": ["sheetmetal_wall", "sheetmetal_flange"],
                    },
                    "revolve": {
                        "enabled": True,
                        "runtime_ready": True,
                        "tool": "creo_revolve",
                        "operations": ["revolve"],
                    },
                },
            }
            with (
                mock.patch.object(capability_pages, "_SESSION_VERIFIED_OPS", set()),
                mock.patch.object(capability_pages, "_SESSION_STARTED_AT", session_start),
                mock.patch.object(
                    capability_pages, "_session_verified_path", return_value=state_file
                ),
                mock.patch.object(capability_pages, "_snapshot", None),
            ):
                compact = capability_pages.capabilities_response(lambda: payload, detail="compact")
            summary = compact["runtime_callable_summary"]
            # "sheetmetal" matches via raw family's operations=["sheetmetal_flange"],
            # "sketch" matches directly, and stale "revolve" is excluded.
            self.assertEqual(summary["verified_in_session_families"], ["sheetmetal", "sketch"])
            self.assertEqual(summary["verified_in_session_count"], 2)
            self.assertEqual(summary["verification_coverage"]["verified_in_session"], 2)

    def test_capability_pages_ignores_corrupt_persisted_state(self):
        import tempfile
        from pathlib import Path
        from unittest import mock

        with tempfile.TemporaryDirectory() as tmp:
            state_file = Path(tmp) / "session_verified_ops.json"
            state_file.write_text("{not valid json", encoding="utf-8")
            with mock.patch.object(capability_pages, "_SESSION_VERIFIED_OPS", set()):
                self.assertEqual(
                    capability_pages.session_verified_ops(since=0.0, state_file=state_file), []
                )
                capability_pages.record_session_verified_ops(
                    ["extrude"], persist=True, state_file=state_file, recorded_at=100.0
                )
                self.assertEqual(
                    capability_pages.session_verified_ops(since=50.0, state_file=state_file),
                    ["extrude"],
                )


class Feat125SheetmetalAndEdgeFilterTests(unittest.TestCase):
    def test_flange_bend_position_validation(self):
        edge = {"kind": "edge", "id": 12}
        # bend_outside admitted without offset
        ops = schema.validate_operations(
            [
                {
                    "op": "sheetmetal_flange",
                    "label": "fl_out",
                    "edge": edge,
                    "height": 6.0,
                    "radius": 1.905,
                    "bend_position": "bend_outside",
                }
            ]
        )
        self.assertEqual(ops[0]["bend_position"], "bend_outside")

        # offset_bend_apex requires bend_position_offset_mm
        with self.assertRaises(Exception):
            schema.validate_operations(
                [
                    {
                        "op": "sheetmetal_flange",
                        "label": "fl_bad",
                        "edge": edge,
                        "height": 6.0,
                        "bend_position": "offset_bend_apex",
                    }
                ]
            )

        # profile_on_edge forbids bend_position_offset_mm
        with self.assertRaises(Exception):
            schema.validate_operations(
                [
                    {
                        "op": "sheetmetal_flange",
                        "label": "fl_bad2",
                        "edge": edge,
                        "height": 6.0,
                        "bend_position": "profile_on_edge",
                        "bend_position_offset_mm": 1.5,
                    }
                ]
            )

    def test_sheetmetal_bend_dry_run_field(self):
        ops = schema.validate_operations(
            [
                {
                    "op": "sheetmetal_bend",
                    "label": "b1",
                    "sketch": "sk_bend",
                    "angle_deg": 90.0,
                    "radius": 1.0,
                    "dry_run": True,
                }
            ]
        )
        self.assertTrue(ops[0]["dry_run"])

    def test_attached_wall_accepts_closed_polygon_profile(self):
        poly = [[0.0, 0.0], [20.0, 0.0], [16.0, 25.0], [4.0, 25.0]]
        ops = schema.validate_operations(
            [
                {
                    "op": "sheetmetal_attached_wall",
                    "label": "ear_pad",
                    "profile": poly,
                    "thickness": 2.0,
                    "plane": "XY",
                }
            ]
        )
        self.assertEqual(ops[0]["profile"], poly)

        # Reject both profile and length/width
        with self.assertRaises(Exception):
            schema.validate_operations(
                [
                    {
                        "op": "sheetmetal_attached_wall",
                        "label": "ear_bad",
                        "profile": poly,
                        "length": 20.0,
                        "width": 25.0,
                        "thickness": 2.0,
                    }
                ]
            )

    def test_edge_filter_validation_and_round_admission(self):
        ef = {
            "kind": "edge_filter",
            "curve_type": "arc",
            "circle_radius_mm": [95.276, 6.35],
            "z_range_mm": [-2.0, 0.0],
            "expected_count": 12,
            "tolerance_mm": 0.05,
        }
        normalized = geometry_selectors.validate_edge_filter(ef)
        self.assertEqual(normalized["curve_type"], "arc")
        self.assertEqual(normalized["circle_radius_mm"], [95.276, 6.35])
        self.assertEqual(normalized["expected_count"], 12)

        ops = schema.validate_operations(
            [
                {
                    "op": "round",
                    "label": "rnd_p04",
                    "radius": 6.35,
                    "references": [{"edge": ef}],
                }
            ]
        )
        self.assertEqual(ops[0]["references"][0]["edge"]["kind"], "edge_filter")

        # Empty filter without any criterion is refused
        with self.assertRaises(ValueError):
            geometry_selectors.validate_edge_filter({"kind": "edge_filter"})

    def test_edge_filter_count_modes_bug263(self):
        base = {"kind": "edge_filter", "curve_type": "line", "length_range_mm": [2.5, 2.6]}

        # closest mode requires expected_count and near_point_mm
        with self.assertRaises(ValueError):
            geometry_selectors.validate_edge_filter(
                {**base, "expected_count_mode": "closest", "expected_count": 4}
            )
        with self.assertRaises(ValueError):
            geometry_selectors.validate_edge_filter(
                {**base, "expected_count_mode": "closest", "near_point_mm": [1.0, 2.0, 3.0]}
            )
        # near_point_mm is only meaningful with closest
        with self.assertRaises(ValueError):
            geometry_selectors.validate_edge_filter({**base, "near_point_mm": [1.0, 2.0, 3.0]})
        # unknown mode is refused
        with self.assertRaises(ValueError):
            geometry_selectors.validate_edge_filter({**base, "expected_count_mode": "batch"})
        # malformed near_point_mm is refused
        with self.assertRaises(ValueError):
            geometry_selectors.validate_edge_filter(
                {
                    **base,
                    "expected_count_mode": "closest",
                    "expected_count": 4,
                    "near_point_mm": [1.0, 2.0],
                }
            )

        closest = geometry_selectors.validate_edge_filter(
            {
                **base,
                "expected_count_mode": "closest",
                "expected_count": 4,
                "near_point_mm": [1.0, 2.0, 3.0],
            }
        )
        self.assertEqual(closest["expected_count_mode"], "closest")
        self.assertEqual(closest["expected_count"], 4)
        self.assertEqual(closest["near_point_mm"], [1.0, 2.0, 3.0])

        at_least = geometry_selectors.validate_edge_filter(
            {**base, "expected_count_mode": "at_least", "expected_count": 4}
        )
        self.assertEqual(at_least["expected_count_mode"], "at_least")

        # default stays exact for backward compatibility
        exact = geometry_selectors.validate_edge_filter({**base, "expected_count": 8})
        self.assertEqual(exact["expected_count_mode"], "exact")

        # plan admission path accepts the closest-mode filter inside a round op
        ops = schema.validate_operations(
            [
                {
                    "op": "round",
                    "label": "rnd_closest",
                    "radius": 3.81,
                    "references": [{"edge": closest}],
                }
            ]
        )
        self.assertEqual(ops[0]["references"][0]["edge"]["expected_count_mode"], "closest")

    def test_round_reference_mode_batch_alias_and_skip_failed_bug265_feat130(self):
        # BUG-265: reference_mode='batch' is normalized to 'single_feature' instead of
        # being refused as an invalid literal.
        ops = schema.validate_operations(
            [
                {
                    "op": "round",
                    "label": "r_batch",
                    "radius": 3.81,
                    "references": [{"edge": {"kind": "edge", "id": 134}}],
                    "reference_mode": "batch",
                }
            ]
        )
        self.assertEqual(ops[0]["reference_mode"], "single_feature")

        # An unknown reference_mode value still refuses with a branch-scoped message.
        with self.assertRaises(ValueError) as ctx:
            schema.validate_operations(
                [
                    {
                        "op": "round",
                        "label": "r_bad",
                        "radius": 3.81,
                        "references": [{"edge": {"kind": "edge", "id": 134}}],
                        "reference_mode": "per_edge",
                    }
                ]
            )
        self.assertIn("single_feature", str(ctx.exception))

        # FEAT-130: on_reference_failure is accepted for round and chamfer ops.
        for op_name, size_field in (("round", "radius"), ("chamfer", "size")):
            ops = schema.validate_operations(
                [
                    {
                        "op": op_name,
                        "label": f"{op_name}_skip",
                        size_field: 2.0,
                        "references": [{"edge": {"kind": "edge", "id": 134}}],
                        "on_reference_failure": "skip_failed",
                    }
                ]
            )
            self.assertEqual(ops[0]["on_reference_failure"], "skip_failed")
        with self.assertRaises(ValueError):
            schema.validate_operations(
                [
                    {
                        "op": "round",
                        "label": "r_bad_mode",
                        "radius": 2.0,
                        "references": [{"edge": {"kind": "edge", "id": 134}}],
                        "on_reference_failure": "retry",
                    }
                ]
            )


class Feat131RoundChamferInventoryTests(unittest.TestCase):
    @staticmethod
    def _feature(feature_id, kind, name, status=0, dims=(), geometry_items=(), incomplete=False):
        return {
            "id": feature_id,
            "type": 79 if kind == "round" else 76,
            "type_name": kind,
            "status": status,
            "incomplete": incomplete,
            "name": name,
            "dimensions": [
                {"id": 1000 + index, "value": value, "symbol": f"D{index}", "type": dim_type}
                for index, (dim_type, value) in enumerate(dims)
            ],
            "geometry_items": [{"id": index, "type": 65} for index in geometry_items],
        }

    def test_inventory_sizes_mm_and_aggregates(self):
        from creo_mechdog.model_queries import inspection_summary

        state = {
            "model_type": "part",
            "length_unit": {"name": "inch", "scale_to_mm": 25.4},
            "features": [
                # R5.08 (0.2 inch) on 4 edges -> one feature, 4 owned faces
                self._feature(
                    401, "round", "R_outer", dims=[(3, 0.2)], geometry_items=(1, 2, 3, 4)
                ),
                self._feature(402, "round", "R_outer2", dims=[(3, 0.2)], geometry_items=(5, 6)),
                # Suppressed round: listed but never counted in aggregates.
                self._feature(
                    403, "round", "R_missing", status=5, dims=[(3, 0.5)], geometry_items=(7,)
                ),
                # Chamfer 0.1 x 45 deg
                self._feature(
                    404, "chamfer", "C_edge", dims=[(9, 0.1), (21, 45.0)], geometry_items=(8, 9)
                ),
                # Unrelated feature must be ignored.
                self._feature(405, "cut", "pocket", dims=[(9, 1.0)], geometry_items=(10,)),
            ],
        }
        summary = inspection_summary(state)
        inventory = summary["round_chamfer_inventory"]
        self.assertEqual(inventory["applicability"], "part_only")
        self.assertEqual(inventory["feature_count"], 4)
        self.assertFalse(inventory["truncated"])
        self.assertAlmostEqual(inventory["unit_scale_to_mm"], 25.4)
        by_id = {item["feature_id"]: item for item in inventory["items"]}
        self.assertEqual(by_id[401]["radius_mm"], [5.08])
        self.assertEqual(by_id[401]["owned_geometry_count"], 4)
        self.assertEqual(by_id[403]["status"], "suppressed")
        self.assertNotIn(405, by_id)
        chamfer = by_id[404]
        self.assertEqual(chamfer["distance_mm"], [2.54])
        self.assertEqual(chamfer["angle_deg"], [45.0])
        self.assertIsNone(chamfer.get("radius_mm"))
        aggregates = inventory["aggregate_by_size_mm"]
        round_entries = [entry for entry in aggregates if entry["kind"] == "round"]
        # Two active R5.08 features -> feature_count 2; the suppressed one is out.
        r508 = [entry for entry in round_entries if entry["size_mm"] == 5.08]
        self.assertEqual(len(r508), 1)
        self.assertEqual(r508[0]["feature_count"], 2)
        self.assertEqual(r508[0]["feature_ids"], [401, 402])
        # The suppressed 0.5 inch round must not appear in any aggregate.
        self.assertFalse([entry for entry in round_entries if entry["size_mm"] == 12.7])
        chamfer_entries = [entry for entry in aggregates if entry["kind"] == "chamfer"]
        self.assertEqual(len(chamfer_entries), 1)
        self.assertEqual(chamfer_entries[0]["size_mm"], 2.54)
        self.assertEqual(chamfer_entries[0]["angle_deg"], 45.0)
        self.assertEqual(chamfer_entries[0]["feature_count"], 1)

    def test_inventory_chamfer_multi_set_angle_aggregated(self):
        from creo_mechdog.model_queries import inspection_summary

        # A two-edge chamfer carries one linear + one angle dim per set.
        state = {
            "model_type": "part",
            "length_unit": {"name": "mm", "scale_to_mm": 1.0},
            "features": [
                self._feature(
                    410,
                    "chamfer",
                    "C_two_edges",
                    dims=[(9, 2.54), (21, 45.0), (9, 2.54), (21, 45.0)],
                    geometry_items=(1, 2),
                )
            ],
        }
        inventory = inspection_summary(state)["round_chamfer_inventory"]
        aggregates = inventory["aggregate_by_size_mm"]
        self.assertEqual(len(aggregates), 1)
        self.assertEqual(aggregates[0]["kind"], "chamfer")
        self.assertEqual(aggregates[0]["size_mm"], 2.54)
        self.assertEqual(aggregates[0]["angle_deg"], 45.0)
        self.assertEqual(aggregates[0]["feature_count"], 1)
        # Disagreeing angles per set must drop the angle from the aggregate.
        state["features"][0]["dimensions"][3]["value"] = 30.0
        inventory = inspection_summary(state)["round_chamfer_inventory"]
        self.assertIsNone(inventory["aggregate_by_size_mm"][0]["angle_deg"])

    def test_inventory_assembly_and_missing_features(self):
        from creo_mechdog.model_queries import inspection_summary

        assembly = inspection_summary({"model_type": "assembly"})
        inventory = assembly["round_chamfer_inventory"]
        self.assertEqual(inventory["applicability"], "not_applicable_for_assembly")
        self.assertNotIn("items", inventory)

        # An old stored inspection without a features section stays summary-only.
        legacy = inspection_summary({"model_type": "part", "counts": {}})
        self.assertNotIn("round_chamfer_inventory", legacy)

        # A part without any round/chamfer feature reports an explicit zero.
        plain = inspection_summary(
            {
                "model_type": "part",
                "length_unit": {"name": "mm", "scale_to_mm": 1.0},
                "features": [self._feature(1, "protrusion", "base")],
            }
        )
        inventory = plain["round_chamfer_inventory"]
        self.assertEqual(inventory["feature_count"], 0)
        self.assertEqual(inventory["items"], [])
        self.assertEqual(inventory["aggregate_by_size_mm"], [])

    def test_inventory_unknown_unit_scale_keeps_model_units(self):
        from creo_mechdog.model_queries import inspection_summary

        state = {
            "model_type": "part",
            "length_unit": {"name": None, "scale_to_mm": None},
            "features": [self._feature(9, "round", "R1", dims=[(3, 0.2)])],
        }
        inventory = inspection_summary(state)["round_chamfer_inventory"]
        self.assertEqual(inventory["sizes_state"], "model_units_only")
        self.assertIsNone(inventory["unit_scale_to_mm"])
        self.assertIsNone(inventory["aggregate_by_size_mm"])
        item = inventory["items"][0]
        self.assertIsNone(item["radius_mm"])
        self.assertEqual(item["radius_model_units"], [0.2])
        self.assertIn("hint", inventory)


if __name__ == "__main__":
    unittest.main()
