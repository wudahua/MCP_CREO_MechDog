"""Unit tests for FEAT-299 Phase 2B: native relations & sketch constraint summaries."""

from __future__ import annotations

import unittest

from creo_mechdog import design_intent


def _model_with_relations(*, query_code: int = 0, include_relations: bool = True) -> dict:
    insp: dict = {
        "model_type": "part",
        "has_solid": True,
        "features": [
            {
                "id": 10,
                "name": "SK_BASE",
                "type": 949,
                "type_name": "sketch_or_curve",
                "status": 0,
                "parent_ids": [],
                "child_ids": [20],
                "dimensions": [
                    {
                        "id": 0,
                        "symbol": "d0",
                        "value": 80.0,
                        "type": 9,
                        "editable": True,
                        "relation_driven": False,
                    },
                    {
                        "id": 1,
                        "symbol": "d1",
                        "value": 40.0,
                        "type": 9,
                        "editable": True,
                        "relation_driven": True,
                    },
                ],
                "sketch_constraints_summary": {
                    "query_code": 0,
                    "total_constraints": 4,
                    "enabled_count": 4,
                    "denied_count": 0,
                    "dimension_count": 2,
                    "entity_count": 4,
                    "by_type": {"HORIZONTAL_ENT": 2, "VERTICAL_ENT": 2},
                },
            },
            {
                "id": 20,
                "name": "SK_LOOSE",
                "type": 949,
                "type_name": "sketch_or_curve",
                "status": 0,
                "parent_ids": [10],
                "child_ids": [],
                "dimensions": [],
                "sketch_constraints_summary": {
                    "query_code": 0,
                    "total_constraints": 0,
                    "enabled_count": 0,
                    "denied_count": 0,
                    "dimension_count": 0,
                    "entity_count": 3,
                    "by_type": {},
                },
            },
        ],
        "surfaces": [],
        "parameters": {
            "WIDTH": {"type": 49, "value": 80.0},
            "HALF_W": {"type": 49, "value": 40.0},
        },
    }
    if include_relations:
        insp["relations"] = {
            "query_code": query_code,
            "model_lines": ["d1 = d0 * 0.5", "HALF_W = WIDTH / 2"],
            "feature_relations": [],
            "driven_symbols": ["d1", "HALF_W"],
        }
    return {
        "model_id": "2b" * 16,
        "model_name": "phase2b_rel_part",
        "model_type": "part",
        "status": "ready",
        "revision": 2,
        "verify_mode": "final_reload",
        "part_sha256": "d" * 64,
        "inspection": insp,
    }


class DesignIntentPhase2BTests(unittest.TestCase):
    def test_relations_classify_formula_driven_vs_independent_driving(self) -> None:
        model = _model_with_relations()
        di = design_intent.build_design_intent(model, detail="full")
        rs = di["relations_summary"]
        self.assertTrue(rs["available"])
        self.assertEqual(rs["source"], "native_verified")
        self.assertEqual(rs["model_line_count"], 2)
        self.assertIn("d1", rs["driven_symbols"])

        dl = di["dimension_layers"]
        self.assertTrue(dl["relations_available"])
        self.assertEqual(dl["classification_counts"]["formula_driven"], 1)
        self.assertEqual(dl["classification_counts"]["independent_driving"], 1)

        params = {p["name"]: p["driving_classification"] for p in dl["parameters"]}
        self.assertEqual(params["HALF_W"], "formula_driven")
        self.assertEqual(params["WIDTH"], "independent_driving")

    def test_sketch_constraints_and_under_constrained_risk_isolation(self) -> None:
        model = _model_with_relations()
        di = design_intent.build_design_intent(model, detail="full")
        sc = di["sketch_constraints"]
        self.assertEqual(sc["source"], "native_verified")
        self.assertEqual(sc["sketch_count"], 2)
        self.assertEqual(sc["under_constrained_risk_source"], "inferred")
        self.assertEqual(sc["under_constrained_risk_feature_ids"], [20])

        by_fid = {s["feature_id"]: s for s in sc["sketches"]}
        self.assertFalse(by_fid[10]["under_constrained_risk"])
        self.assertEqual(by_fid[10]["by_type"]["HORIZONTAL_ENT"], 2)
        self.assertTrue(by_fid[20]["under_constrained_risk"])
        self.assertEqual(by_fid[20]["under_constrained_risk_source"], "inferred")
        self.assertGreater(by_fid[20]["under_constrained_risk_confidence"], 0.0)

    def test_missing_or_failed_relations_stay_fail_closed(self) -> None:
        m_absent = _model_with_relations(include_relations=False)
        di_absent = design_intent.build_design_intent(m_absent, detail="compact")
        self.assertFalse(di_absent["relations_summary"]["available"])
        self.assertFalse(di_absent["dimension_layers"]["relations_available"])

        m_err = _model_with_relations(query_code=-1)
        di_err = design_intent.build_design_intent(m_err, detail="compact")
        self.assertFalse(di_err["relations_summary"]["available"])


if __name__ == "__main__":
    unittest.main()
