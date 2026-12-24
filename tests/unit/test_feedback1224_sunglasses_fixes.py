"""Regression tests for 2026-12-24 sunglasses MCP 0.104.0 feedback (v0.106.0 fixes).

Covers:
- BUG-341 thicken(new_body=True) honest schema + native body placement + redefine guard
- BUG-342 mirror body refusal guidance, id-only alias handling & failure receipt context
- FEAT-240 periodic b_spline (periodic/closed -> exact clamped knots) and entity keyword lookup
- BUG-343 dense sketch spline area sampling, shift noise floor, open_end_samples self-pair flag
- FEAT-241 surface_trim sketch tool validation & curtain expansion
- FEAT-242 sweep trajectory_start / flip_trajectory verified-or-fail-fast contract + recipe IR fixes
- BUG-345 compact essential area/body fields, conservative bbox labels, JPEG datum axis hide/restore
"""

from __future__ import annotations

import asyncio
import json
import math
import re
import unittest
from pathlib import Path

from pydantic import ValidationError

ROOT = Path(__file__).resolve().parents[2]


def _repo_text(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8")


class TestPeriodicBSplineConversion(unittest.TestCase):
    def test_periodic_clamps_and_roundtrips_without_reconversion(self) -> None:
        from creo_mechdog.schemas.entities import BSpline

        cps = [
            [10.0, 0.0],
            [7.071, 7.071],
            [0.0, 10.0],
            [-7.071, 7.071],
            [-10.0, 0.0],
            [-7.071, -7.071],
            [0.0, -10.0],
        ]
        knots = [i / 7.0 for i in range(8)]
        op = BSpline.model_validate(
            {
                "type": "b_spline",
                "name": "bs",
                "degree": 3,
                "periodic": True,
                "control_points": cps,
                "knots": knots,
            }
        )
        dumped = op.model_dump()
        self.assertNotIn("periodic", dumped)
        self.assertNotIn("closed", dumped)
        self.assertNotIn("_periodic_clamped", dumped)
        # N unique cp + N+1 spans at degree 3 -> 10 clamped cp and 14 extended knots.
        self.assertEqual(len(dumped["control_points"]), 10)
        self.assertEqual(len(dumped["knots"]), 14)
        self.assertAlmostEqual(dumped["knots"][0], 0.0)
        self.assertAlmostEqual(dumped["knots"][-1], 1.0)
        # Clamped knot multiplicity at both ends.
        self.assertEqual(dumped["knots"][:4], [0.0] * 4)
        self.assertEqual(dumped["knots"][-4:], [1.0] * 4)
        # Re-validating the serialized payload is a no-op (idempotent).
        again = BSpline.model_validate(dumped).model_dump()
        self.assertEqual(again, dumped)

    def test_closed_true_alias_and_uniform_default_knots(self) -> None:
        from creo_mechdog.schemas.entities import BSpline

        cps = [[math.cos(t), math.sin(t)] for t in [0.0, 1.2, 2.4, 3.6, 4.8]]
        op = BSpline.model_validate(
            {"type": "b_spline", "name": "bs", "degree": 3, "closed": True, "control_points": cps}
        )
        d = op.model_dump()
        self.assertEqual(len(d["control_points"]), 8)
        self.assertEqual(len(d["knots"]), 12)

    def test_periodic_rejects_conflicting_inputs(self) -> None:
        from creo_mechdog.schemas.entities import BSpline

        cps = [[float(i), 0.0] for i in range(5)]
        for bad in (
            {"type": "b_spline", "periodic": True, "closed": False, "control_points": cps},
            {"type": "b_spline", "periodic": True, "control_points": cps, "knots": [0.0, 0.5, 1.0]},
            {"type": "b_spline", "periodic": True, "through_points": cps},
            {"type": "b_spline", "periodic": True, "control_points": [[0, 0], [1, 0]]},
            {"type": "b_spline", "periodic": True, "control_points": cps, "weights": [1.0] * 4},
            {"type": "b_spline", "periodic": True, "control_points": cps, "weights": [1.0] * 8},
            {
                "type": "b_spline",
                "periodic": True,
                "control_points": cps,
                "weights": [1.0, 0.0, 1.0, 1.0, 1.0],
            },
            {
                "type": "b_spline",
                "periodic": True,
                "control_points": cps,
                "weights": [1.0, -1.0, 1.0, 1.0, 1.0],
            },
            {
                "type": "b_spline",
                "periodic": True,
                "control_points": cps,
                "weights": [1.0, float("nan"), 1.0, 1.0, 1.0],
            },
        ):
            with self.assertRaises(ValidationError, msg=repr(bad)):
                BSpline.model_validate(bad)

    def test_periodic_with_weights_matches_unclamped_rational_curve(self) -> None:
        from creo_mechdog.bspline_periodic import periodic_bspline_to_clamped
        from creo_mechdog.schemas.entities import BSpline

        cps = [
            [10.0, 0.0],
            [7.071, 7.071],
            [0.0, 10.0],
            [-7.071, 7.071],
            [-10.0, 0.0],
            [-7.071, -7.071],
            [0.0, -10.0],
        ]
        weights = [1.0, 1.5, 0.8, 2.0, 1.2, 0.9, 1.4]
        knots = [i / 7.0 for i in range(8)]
        degree = 3

        def _de_boor_homog(
            kv: list[float], cp: list[list[float]], wt: list[float], p: int, u: float
        ) -> list[float]:
            n = len(cp) - 1
            k = max(i for i in range(p, n + 1) if kv[i] <= u)
            d = [[cp[j][0] * wt[j], cp[j][1] * wt[j], wt[j]] for j in range(k - p, k + 1)]
            for r in range(1, p + 1):
                for j in range(p, r - 1, -1):
                    denom = kv[j + 1 + k - r] - kv[j + k - p]
                    alpha = 0.0 if denom == 0.0 else (u - kv[j + k - p]) / denom
                    d[j] = [(1.0 - alpha) * d[j - 1][c] + alpha * d[j][c] for c in range(3)]
            return [d[p][0] / d[p][2], d[p][1] / d[p][2]]

        op = BSpline.model_validate(
            {
                "type": "b_spline",
                "name": "bsw",
                "degree": degree,
                "periodic": True,
                "control_points": cps,
                "knots": knots,
                "weights": weights,
            }
        )
        dumped = op.model_dump()
        self.assertEqual(len(dumped["control_points"]), 10)
        self.assertEqual(len(dumped["weights"]), 10)
        self.assertEqual(len(dumped["knots"]), 14)
        # Idempotent re-validation of dumped clamped curve.
        self.assertEqual(BSpline.model_validate(dumped).model_dump(), dumped)

        # Build the reference extended periodic rational curve on [0, 1].
        ext_knots = (
            [knots[i] - 1.0 for i in range(4, 7)] + knots + [knots[i] + 1.0 for i in range(1, 4)]
        )
        ext_cp = cps + cps[:degree]
        ext_w = weights + weights[:degree]
        c_cp, c_kv, c_w, domain = periodic_bspline_to_clamped(cps, degree, knots, weights)
        assert c_w is not None
        self.assertEqual(domain, [0.0, 1.0])
        max_err = 0.0
        for s in range(51):
            u = s / 50.0
            if u == 1.0:
                u = 1.0 - 1e-12
            p_ref = _de_boor_homog(ext_knots, ext_cp, ext_w, degree, u)
            p_got = _de_boor_homog(c_kv, c_cp, c_w, degree, u)
            max_err = max(max_err, math.dist(p_ref, p_got))
        self.assertLess(max_err, 1e-12)


class TestThickenAndSurfaceTrimAndSweepSchema(unittest.TestCase):
    def test_thicken_new_body_requires_add_and_documents_total_thickness(self) -> None:
        from creo_mechdog.schemas.surface import ThickenOp

        ok = ThickenOp.model_validate(
            {
                "op": "thicken",
                "label": "th",
                "reference": {"kind": "quilt_feature", "label": "q"},
                "thickness": 2.2,
                "side": "symmetric",
                "new_body": True,
            }
        )
        self.assertTrue(ok.new_body)
        self.assertIn("total", (ThickenOp.model_fields["thickness"].description or "").lower())
        with self.assertRaises(ValidationError):
            ThickenOp.model_validate(
                {
                    "op": "thicken",
                    "label": "th",
                    "reference": {"kind": "quilt_feature", "label": "q"},
                    "thickness": 2.2,
                    "mode": "cut",
                    "new_body": True,
                }
            )

    def test_surface_trim_sketch_tool_adapts_to_curtain_extrude(self) -> None:
        from creo_mechdog.plan_mirror import adapt_surface_trim_sketch_tools
        from creo_mechdog.surface_ops import SurfaceTrimOp

        op_dict = {
            "op": "surface_trim",
            "label": "tr1",
            "target": {"kind": "quilt_feature", "label": "qsurf"},
            "tool": {"kind": "sketch", "label": "trsk", "depth": 150.0, "direction": "symmetric"},
            "keep_near_point": [0.0, 5.0, 0.0],
        }
        validated = SurfaceTrimOp.model_validate(op_dict)
        self.assertEqual(validated.tool["kind"], "sketch")

        out, adaptations = adapt_surface_trim_sketch_tools([op_dict])
        self.assertTrue(adaptations)
        self.assertEqual(out[0]["op"], "extrude")
        self.assertEqual(out[0]["mode"], "surface")
        self.assertEqual(out[0]["depth"], 150.0)
        self.assertEqual(out[0]["label"], "tr1_curtain")
        self.assertEqual(out[1]["tool"], {"kind": "quilt_feature", "label": "tr1_curtain"})
        # Input untouched (deep copy on clean trim).
        self.assertEqual(op_dict["tool"]["kind"], "sketch")

        # Invalid cases: offset_mm or bad depth or keep_side with sketch without keep_near_point.
        for bad_tool, extra in (
            (
                {"kind": "sketch", "label": "s"},
                {"keep_side": "one"},
            ),  # sketch requires keep_near_point
            ({"kind": "sketch", "label": "s", "depth": -5}, {"keep_near_point": [0, 1, 0]}),
        ):
            with self.assertRaises(ValidationError):
                SurfaceTrimOp.model_validate(
                    {
                        "op": "surface_trim",
                        "label": "tr_bad",
                        "target": {"kind": "quilt_feature", "label": "qsurf"},
                        "tool": bad_tool,
                        **extra,
                    }
                )
        with self.assertRaises(ValidationError):
            SurfaceTrimOp.model_validate({**op_dict, "offset_mm": 1.0})

    def test_sweep_trajectory_start_fields_and_mirror_body_message(self) -> None:
        from creo_mechdog.schemas.pattern import MirrorOp
        from creo_mechdog.schemas.solid import SweepOp

        sw = SweepOp.model_validate(
            {
                "op": "sweep",
                "label": "sw",
                "trajectory": "tr",
                "profile": [{"type": "circle", "name": "c", "center": [0, 0], "radius": 2}],
                "trajectory_start": "end",
                "flip_trajectory": False,
            }
        )
        self.assertEqual(sw.trajectory_start, "end")
        self.assertIn(
            "verified", (SweepOp.model_fields["trajectory_start"].description or "").lower()
        )
        with self.assertRaises(ValidationError):
            SweepOp.model_validate(
                {
                    "op": "sweep",
                    "label": "sw",
                    "trajectory": "tr",
                    "profile": [{"type": "circle", "name": "c", "center": [0, 0], "radius": 2}],
                    "trajectory_start": "middle",
                }
            )
        with self.assertRaises(ValidationError) as cm:
            MirrorOp.model_validate(
                {
                    "op": "mirror",
                    "label": "m",
                    "plane": {"kind": "datum_plane", "axis": "z"},
                    "references": [{"kind": "body", "id": 1}],
                }
            )
        self.assertIn("body", str(cm.exception).lower())


class TestCapabilitiesEntitySearchAndProjection(unittest.TestCase):
    def test_capabilities_finds_b_spline_entity_by_keyword(self) -> None:
        import creo_mechdog.server as srv

        res = asyncio.run(srv.creo_capabilities(category="sketch", keyword="b_spline"))
        self.assertIn("b_spline", res.get("matching_sketch_entities", {}))
        entry = res["matching_sketch_entities"]["b_spline"]
        self.assertIn("control_points", entry["fields"])
        self.assertIn("periodic", entry["fields"])
        self.assertIn("snake_case", entry.get("guidance", ""))

        # Non-keyword sketch query does not dump all 12 entity schemas.
        res_plain = asyncio.run(srv.creo_capabilities(category="sketch", limit=10))
        self.assertNotIn("matching_sketch_entities", res_plain)

    def test_compact_field_tiers_and_operation_criteria_keep_area_and_body_fields(self) -> None:
        import creo_mechdog.results.field_tiers as ft
        from creo_mechdog.job_projection import compact_operation
        from creo_mechdog.results.field_tiers import FieldRule

        rules = getattr(ft, "FIELD_RULES", None) or getattr(ft, "RULES", None)
        if rules is None:
            rules = [
                v
                for k, v in vars(ft).items()
                if isinstance(v, tuple) and v and isinstance(v[0], FieldRule)
            ]
            rules = rules[0] if rules else []
        by_path = {r.path: r for r in rules}
        for key in (
            "area_before_mm2",
            "area_after_mm2",
            "source_area_mm2",
            "retained_area_mm2",
            "body_label",
            "new_body_verified",
            "trajectory_start_verified",
        ):
            self.assertIn(key, by_path)
            self.assertEqual(by_path[key].tier, "essential")

        op = {
            "op": "surface_trim",
            "label": "tr1",
            "area_before_mm2": 3600.0,
            "area_after_mm2": 1200.0,
            "retained_area_mm2": 1200.0,
        }
        compacted = compact_operation(op)
        self.assertEqual(compacted.get("area_before_mm2"), 3600.0)
        self.assertEqual(compacted.get("area_after_mm2"), 1200.0)


class TestRecipesAndFailureReceiptAndNativeSources(unittest.TestCase):
    def test_recipe_ir_examples_compile_and_validate(self) -> None:
        from creo_mechdog.ir_compiler import compile_ir

        for rel in (
            "src/creo_mechdog/recipes/variable_section_sweep.md",
            "src/creo_mechdog/recipes/surface_trim_merge.md",
        ):
            text = _repo_text(rel)
            blocks = re.findall(r"```json\s*(\{.*?\})\s*```", text, flags=re.S)
            ir_blocks = []
            for b in blocks:
                obj = json.loads(b)
                if obj.get("schema_version") == "creo-ir/1.0":
                    ir_blocks.append(obj)
            self.assertTrue(ir_blocks, f"no IR example found in {rel}")
            for ir in ir_blocks:
                compiled = compile_ir(ir)
                self.assertTrue(compiled.operations)
                for op in compiled.operations:
                    if op["op"] in ("thicken", "solidify"):
                        self.assertIn("reference", op)
                        self.assertNotIn("quilt", op)

    def test_failed_operation_carries_input_echo_and_operations_scope_note(self) -> None:
        from creo_mechdog.failure_context import annotate_failed_operation

        inputs = [
            {"op": "sketch", "label": "s1"},
            {
                "op": "mirror",
                "label": "m1",
                "plane": {"kind": "datum_plane", "axis": "z"},
                "references": [{"kind": "quilt_feature", "label": "q_cut"}],
            },
        ]
        result = {
            "success": False,
            "failed_operation_index": 1,
            "failed_stage": "execute_mirror",
            "message": "ProFeatureWithoptionsCreate failed with code -1 (PRO_TK_GENERAL_ERROR)",
        }
        annotate_failed_operation(result, inputs)
        blk = result["failed_operation"]
        self.assertIn("operations_scope_note", blk)
        self.assertEqual(blk.get("input_echo", {}).get("references"), inputs[1]["references"])

    def test_native_source_guards_present_and_legacy_collection_removed(self) -> None:
        sur = _repo_text("native/surfaces.cpp")
        self.assertIn("THICKEN_NEW_BODY_VERIFY_FAILED", sur)
        self.assertIn("if (!thin)", sur)  # body_options omitted for thicken

        redef = _repo_text("native/generic_redefine_body.cpp")
        self.assertIn("FEAT070_THICKEN_NOT_REDEFINABLE", redef)

        sw = _repo_text("native/mirror_draft_sweep.cpp")
        self.assertIn("SWEEP_TRAJECTORY_START_NOT_ACHIEVED", sw)
        self.assertNotIn("sweep_curve_collection_pointed", sw)
        self.assertNotIn("ProCollectionrefAlloc", sw)

        sk = _repo_text("native/generic_sketch_diagnostics.cpp")
        self.assertIn("bspline->num_c_points * 64", sk)
        self.assertIn("same_entity", sk)

        coords = _repo_text("native/sketch_coordinates.cpp")
        self.assertIn("noise_floor_mm", coords)

        insp = _repo_text("native/generic_inspection.cpp")
        self.assertIn("conservative_bbox_mm", insp)

        prev = _repo_text("native/preview.h")
        self.assertIn("ProModelitemIsHidden", prev)
        self.assertIn("is_hidden == PRO_B_FALSE", prev)
        self.assertIn("ProModelitemHide", prev)
        self.assertIn("ProModelitemUnhide", prev)

        skill = _repo_text(".agents/skills/creo-modeling/references/lessons.md")
        self.assertIn("FEAT-240", skill)
        self.assertIn("BUG-341", skill)


if __name__ == "__main__":
    unittest.main()
