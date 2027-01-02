"""Unit tests for FEAT-299 Phase 2A: Intent Card & engineering invariants."""

from __future__ import annotations

import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from creo_mechdog import design_intent, intent_card, model_registry


def _flange_model(*, part_file: str | None = None, sha: str | None = None) -> dict:
    return {
        "model_id": "f2" * 16,
        "model_name": "phase2a_flange",
        "model_type": "part",
        "status": "ready",
        "revision": 2,
        "verify_mode": "final_reload",
        "part_file": part_file,
        "part_sha256": sha or "c" * 64,
        "inspection": {
            "model_type": "part",
            "has_solid": True,
            "body_counts": {
                "with_material": 1,
                "connected_lumps": 1,
                "disconnected_lump_detected": False,
            },
            "bounding_box_mm": {"min": [-40.0, -40.0, 0.0], "max": [40.0, 40.0, 12.0]},
            "center_of_gravity": [0.0, 0.0, 6.0],
            "features": [],
            "surfaces": [
                {
                    "id": 10,
                    "type": 36,
                    "radius": 10.0,
                    "axis": [0.0, 0.0, 1.0],
                    "origin": [0.0, 0.0, 0.0],
                    "axis_start_mm": [0.0, 0.0, 0.0],
                    "axis_end_mm": [0.0, 0.0, 12.0],
                    "axis_midpoint_mm": [0.0, 0.0, 6.0],
                },
                {
                    "id": 11,
                    "type": 36,
                    "radius": 40.0,
                    "axis": [0.0, 0.0, 1.0],
                    "origin": [0.0, 0.0, 0.0],
                    "axis_start_mm": [0.0, 0.0, 0.0],
                    "axis_end_mm": [0.0, 0.0, 12.0],
                    "axis_midpoint_mm": [0.0, 0.0, 6.0],
                },
                {
                    "id": 20,
                    "type": 36,
                    "radius": 3.5,
                    "axis": [0.0, 0.0, 1.0],
                    "axis_start_mm": [28.0, 0.0, 0.0],
                    "axis_end_mm": [28.0, 0.0, 12.0],
                    "axis_midpoint_mm": [28.0, 0.0, 6.0],
                },
                {
                    "id": 21,
                    "type": 36,
                    "radius": 3.5,
                    "axis": [0.0, 0.0, 1.0],
                    "axis_start_mm": [-28.0, 0.0, 0.0],
                    "axis_end_mm": [-28.0, 0.0, 12.0],
                    "axis_midpoint_mm": [-28.0, 0.0, 6.0],
                },
            ],
            "parameters": {},
        },
    }


class IntentCardPhase2ATests(unittest.TestCase):
    def test_all_six_invariants_pass_and_fail(self) -> None:
        model = _flange_model()
        card = intent_card.validate_intent_card(
            {
                "schema_version": 1,
                "semantic_roles": {"center_bore": {"target_kind": "surface", "radius_mm": 10.0}},
                "invariants": [
                    {"id": "inv_solid", "kind": "single_material_solid"},
                    {"id": "inv_coax", "kind": "coaxial", "params": {"surface_ids": [10, 11]}},
                    {
                        "id": "inv_sym",
                        "kind": "symmetric_about_plane",
                        "params": {"plane": "YZ", "tol_mm": 0.05, "pair_cylinder_radius_mm": 3.5},
                    },
                    {
                        "id": "inv_hole",
                        "kind": "through_hole_clear",
                        "params": {"xy_mm": [0.0, 0.0], "radius_mm": 10.0},
                    },
                    {
                        "id": "inv_clr",
                        "kind": "clearance_range",
                        "params": {"comp_a": "a", "comp_b": "b", "min_mm": 0.1, "max_mm": 1.0},
                    },
                    {
                        "id": "inv_g1",
                        "kind": "seam_g1_max_deg",
                        "params": {"threshold_deg": 0.5},
                    },
                ],
            }
        )
        extra_pass = {
            "pairwise_clearances": [
                {"comp_a": "a", "comp_b": "b", "distance_mm": 0.4, "source": "native_verified"}
            ],
            "surface_quality": {"revision": 2, "max_angle_deg": 0.08, "g1_status": "passed"},
        }
        rep_pass = intent_card.evaluate_intent_invariants(
            model, model["inspection"], intent_card=card, extra_evidence=extra_pass
        )
        self.assertEqual(rep_pass["overall_status"], "passed")
        self.assertEqual(rep_pass["counts"], {"passed": 6, "failed": 0, "incomplete": 0})

        # Fail cases for each invariant
        bad_model = _flange_model()
        bad_model["inspection"]["body_counts"]["disconnected_lump_detected"] = True
        bad_model["inspection"]["center_of_gravity"] = [3.0, 0.0, 6.0]
        bad_model["inspection"]["surfaces"][0]["axis_midpoint_mm"] = [2.0, 0.0, 6.0]
        bad_model["inspection"]["surfaces"][0]["origin"] = [2.0, 0.0, 0.0]
        bad_model["inspection"]["surfaces"][0]["axis_end_mm"] = [0.0, 0.0, 6.0]  # blind hole
        extra_fail = {
            "pairwise_clearances": [
                {"comp_a": "a", "comp_b": "b", "distance_mm": 0.0, "source": "native_verified"}
            ],
            "surface_quality": {"revision": 2, "max_angle_deg": 1.2, "g1_status": "failed"},
        }
        rep_fail = intent_card.evaluate_intent_invariants(
            bad_model, bad_model["inspection"], intent_card=card, extra_evidence=extra_fail
        )
        self.assertEqual(rep_fail["overall_status"], "failed")
        by_id = {r["id"]: r["status"] for r in rep_fail["results"]}
        self.assertEqual(by_id["inv_solid"], "failed")
        self.assertEqual(by_id["inv_coax"], "failed")
        self.assertEqual(by_id["inv_sym"], "failed")
        self.assertEqual(by_id["inv_hole"], "failed")
        self.assertEqual(by_id["inv_clr"], "failed")
        self.assertEqual(by_id["inv_g1"], "failed")

    def test_missing_evidence_is_incomplete_fail_closed(self) -> None:
        model = _flange_model()
        card = intent_card.validate_intent_card(
            {
                "invariants": [
                    {
                        "id": "inv_clr",
                        "kind": "clearance_range",
                        "params": {"comp_a": "a", "comp_b": "b", "min_mm": 0.1, "max_mm": 1.0},
                    },
                    {"id": "inv_g1", "kind": "seam_g1_max_deg", "params": {"threshold_deg": 0.5}},
                ]
            }
        )
        rep = intent_card.evaluate_intent_invariants(model, model["inspection"], intent_card=card)
        self.assertEqual(rep["overall_status"], "incomplete")
        self.assertEqual(rep["counts"], {"passed": 0, "failed": 0, "incomplete": 2})

    def test_unverified_snapshot_fail_closed(self) -> None:
        model = _flange_model()
        model["verify_mode"] = "memory"
        card = intent_card.validate_intent_card(
            {"invariants": [{"id": "s", "kind": "single_material_solid"}]}
        )
        rep = intent_card.evaluate_intent_invariants(model, model["inspection"], intent_card=card)
        self.assertEqual(rep["overall_status"], "unverified_snapshot")
        self.assertEqual(rep["counts"]["incomplete"], 1)

    def test_through_hole_clear_uses_axial_check_probe(self) -> None:
        model = _flange_model()
        card = intent_card.validate_intent_card(
            {
                "invariants": [
                    {
                        "id": "h",
                        "kind": "through_hole_clear",
                        "params": {
                            "xy_mm": [0.0, 0.0],
                            "offset_mm": 2.0,
                            "base_z_mm": 0.0,
                            "top_z_mm": 12.0,
                        },
                    }
                ]
            }
        )
        pts = [(0.0, 0.0), (2.0, 0.0), (-2.0, 0.0), (0.0, 2.0), (0.0, -2.0)]
        rows = []
        for x, y in pts:
            blocked = (x, y) == (0.0, 0.0)
            hits = [4.0, 6.0] if blocked else []
            offsets = [[4.0, 6.0]] if blocked else []
            world = [{"start_mm": [x, y, 4.0], "end_mm": [x, y, 6.0]}] if blocked else []
            rows.append(
                {
                    "point_mm": [x, y, 0.0],
                    "interval_origin_mm": [x, y, 0.0],
                    "on_boundary": False,
                    "direction_query_code": 0,
                    "ray_query_code": 0,
                    "ray_hits_mm": hits,
                    "material_intervals_mm": offsets,
                    "material_intervals_world_mm": world,
                    "inside_solid": False,
                }
            )
        blocked_probe = {
            "model_id": model["model_id"],
            "revision": model["revision"],
            "status": "measured",
            "query_code": 0,
            "units": "mm",
            "scale_to_mm": 1.0,
            "direction": [0, 0, 1],
            "active_solid_surface_count": 10,
            "results": rows,
        }
        rep = intent_card.evaluate_intent_invariants(
            model,
            model["inspection"],
            intent_card=card,
            extra_evidence={"point_probe": blocked_probe},
        )
        self.assertEqual(rep["results"][0]["status"], "failed")
        self.assertEqual(rep["results"][0]["measured"]["method"], "point_probe_z")

    def test_set_intent_card_preserves_prt_bytes_and_surfaces_in_design_intent(self) -> None:
        from creo_mechdog import bridge

        (bridge.ROOT / "build").mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=bridge.ROOT / "build") as tmp:
            tdir = Path(tmp)
            prt = tdir / "part.prt.1"
            prt.write_bytes(b"FAKE-CREO-PRT-BYTES-UNCHANGED")
            sha = hashlib.sha256(prt.read_bytes()).hexdigest()
            model = _flange_model(part_file=str(prt), sha=sha)
            (tdir / "model.json").write_text(json.dumps(model), encoding="utf-8")

            with mock.patch("creo_mechdog.intent_card._model_dir", return_value=tdir):
                res = intent_card.set_intent_card(
                    model["model_id"],
                    {
                        "semantic_roles": {
                            "outer_rim": {"target_kind": "surface", "radius_mm": 40.0}
                        },
                        "invariants": [{"id": "solid_ok", "kind": "single_material_solid"}],
                    },
                )
            self.assertEqual(res["part_sha256"], sha)
            self.assertEqual(hashlib.sha256(prt.read_bytes()).hexdigest(), sha)
            self.assertEqual(res["intent_invariant_report"]["overall_status"], "passed")

            loaded = model_registry.read_control(tdir, model_id=model["model_id"])
            di = design_intent.build_design_intent(loaded, detail="compact")
            self.assertIn("intent_card", di)
            self.assertEqual(di["intent_card"]["semantic_role_names"], ["outer_rim"])
            self.assertEqual(di["intent_invariant_report"]["overall_status"], "passed")

    def test_validation_rejects_unknown_kind_and_duplicate_ids(self) -> None:
        with self.assertRaises(ValueError):
            intent_card.validate_intent_card({"invariants": [{"id": "x", "kind": "magic"}]})
        with self.assertRaises(ValueError):
            intent_card.validate_intent_card(
                {
                    "invariants": [
                        {"id": "dup", "kind": "single_material_solid"},
                        {"id": "dup", "kind": "single_material_solid"},
                    ]
                }
            )


if __name__ == "__main__":
    unittest.main()
