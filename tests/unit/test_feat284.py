"""FEAT-284 single-face projection, finish and V6.1 generator contracts."""

import unittest

from creo_mechdog.schema import validate_operations
from creo_mechdog.surface_targets import resolve_surface_targets
from examples.ps5_dualsense.v61_parts import (
    all_v61_part_plans,
    assembly_stages,
    icon_finish,
    shell_finish_stages,
    v61_focused_views,
    v61_recolor_op,
)


def projection():
    return {
        "op": "project_curve",
        "label": "mark",
        "target": {
            "kind": "surface",
            "surface_selector": {"feature": "cap", "surface_filter": {"type": 44}},
        },
        "source": {"kind": "sketch", "label": "stripe"},
        "direction_ref": {"kind": "datum_feature", "label": "direction"},
        "side": "negative",
    }


class SurfaceTargetTests(unittest.TestCase):
    def setUp(self):
        self.aliases = {"cap": {"feature_id": 17}, "sym_cut": {"feature_id": 18}}
        self.model = {
            "model_id": "a" * 32,
            "revision": 7,
            "inspection": {
                "healthy": True,
                "inspection_available": True,
                "inspection_source": "saved_reloaded",
                "features": [
                    {"id": 17, "geometry_items": [{"id": 12}]},
                    {"id": 18, "geometry_items": [{"id": 15}, {"id": 16}]},
                ],
                "surfaces": [
                    {"id": 12, "type": 44},
                    {"id": 15, "normal": [0, 0, 1]},
                    {"id": 16, "normal": [0, 1, 0]},
                ],
            },
        }

    def test_both_slots_audit_and_preserve_optics(self):
        ops = validate_operations([icon_finish(), projection()])
        material = ops[0]["assignments"][1]["material"]
        audit = resolve_surface_targets(ops, self.model, self.aliases)
        self.assertEqual([r["surface_ids"] for r in audit], [[15], [12]])
        self.assertEqual(audit[0]["revision"], 7)
        self.assertEqual(ops[0]["assignments"][1]["target"], {"kind": "surface", "id": 15})
        self.assertEqual(ops[1]["target"], {"kind": "surface", "id": 12})
        self.assertEqual(ops[0]["assignments"][1]["material"], material)
        self.assertIn("reflection", material)

    def test_no_guess_on_zero_or_multiple(self):
        for criteria, count in [({"type": "plane"}, 2), ({"type": "cylinder"}, 0)]:
            for op in [projection(), icon_finish()]:
                target = (op if "source" in op else op["assignments"][1])["target"]
                target["surface_selector"] = {"surface_filter": criteria}
                with self.assertRaisesRegex(ValueError, f"matched {count}"):
                    resolve_surface_targets(validate_operations([op]), self.model, self.aliases)

    def test_invalid_refs(self):
        for target in [
            {"kind": "surface", "id": 1},
            {"kind": "surface", "ids": [1, 2]},
            {"kind": "surface", "surface_selector": {"surface_filter": {"normal": [0, 0, 0]}}},
            {"kind": "surface", "surface_selector": {"surface_filter": {"typo": 42}}},
        ]:
            with self.assertRaises(ValueError):
                validate_operations([dict(projection(), target=target)])
        with self.assertRaises(ValueError):
            validate_operations(
                [dict(projection(), source={"kind": "sketch", "label": "a", "id": 4})]
            )
        for extra in [{"kind": "body"}, {"id": 3}, {"label": "bad"}]:
            op = icon_finish()
            op["assignments"][1]["target"].update(extra)
            with self.assertRaises(ValueError):
                validate_operations([op])

    def test_requires_existing_unchanged_geometry(self):
        with self.assertRaisesRegex(ValueError, "snapshot"):
            resolve_surface_targets(validate_operations([projection()]), None, {})
        for field, value in [
            ("healthy", False),
            ("inspection_available", False),
            ("inspection_source", "unverified"),
        ]:
            model = dict(self.model, inspection={**self.model["inspection"], field: value})
            with self.assertRaisesRegex(ValueError, "snapshot"):
                resolve_surface_targets(validate_operations([projection()]), model, self.aliases)
        with self.assertRaisesRegex(ValueError, "separate plan"):
            resolve_surface_targets(
                validate_operations([projection(), icon_finish()]), self.model, self.aliases
            )

    def test_v61_stages_and_assembly_finish_exclusions(self):
        plans = all_v61_part_plans()
        self.assertEqual(len(plans), 23)
        for stages in plans.values():
            for stage in stages:
                validate_operations(stage)
        colors = v61_recolor_op()
        validate_operations([colors])
        covered = {n for names in colors["families"].values() for n in names}
        self.assertEqual(set(plans) - covered, {"btn_tri", "btn_cir", "btn_crs", "btn_sqr"})
        frames = [
            {
                "hit": True,
                "tangent_u": [1, 0, 0],
                "tangent_v": [0, 1, 0],
                "normal": [0, 0, 1],
                "point_mm": [0, 0, 0],
            }
        ] * 10
        pockets, returns = shell_finish_stages(frames)
        self.assertEqual(len(validate_operations(pockets)), 20)
        edge = validate_operations(returns)[0]["references"][0]["edge"]
        self.assertTrue(edge["propagate_tangent_chain"])
        self.assertEqual(edge["expected_count"], 6)
        stages = assembly_stages({n: f"{i:032x}" for i, n in enumerate(plans)}, frames)
        self.assertEqual([len(validate_operations(s)) for s in stages], [19, 1, 4])
        self.assertEqual({op["label"] for op in stages[0]}, covered)
        self.assertEqual(len(v61_focused_views()), 5)
        for opts in v61_focused_views().values():
            validate_operations([{"op": "export", "format": "jpeg", "jpeg_options": opts}])

    def test_v62_refinements_preserve_v61_and_validate(self):
        from examples.ps5_dualsense.v62_parts import (
            V62_CIRCLE_SEGMENTS,
            all_v62_part_plans,
            v62_focused_views,
            v62_white_shell_post_a1_stages,
            v62_white_shell_pre_carve_stages,
        )

        v61_plans = all_v61_part_plans()
        v62_plans = all_v62_part_plans()
        self.assertEqual(len(v62_plans), 23)
        for stages in v62_plans.values():
            for stage in stages:
                validate_operations(stage)

        # V6.1 btn_cir remains intact (2 circle entities); V6.2 uses 2 * 48-gon line loops.
        self.assertEqual(len(v61_plans["btn_cir"][0][-2]["entities"]), 2)
        v62_cir_ents = v62_plans["btn_cir"][0][-2]["entities"]
        self.assertEqual(len(v62_cir_ents), 2 * V62_CIRCLE_SEGMENTS)
        self.assertTrue(all(e["type"] == "line" for e in v62_cir_ents))

        # Pre-carve stages apply reverse-order R=8.0 shoulder_blend then R=8.0 grip_blend.
        pre = v62_white_shell_pre_carve_stages()
        self.assertEqual(len(pre), 3)
        for stage in pre:
            validate_operations(stage)
        self.assertEqual(pre[0][0]["label"], "shoulder_blend")
        self.assertEqual(pre[0][0]["size"], 8.0)
        self.assertTrue(pre[0][0]["references"][0]["edge"]["propagate_tangent_chain"])
        self.assertEqual(pre[1][0]["label"], "grip_blend")
        self.assertEqual(pre[1][0]["size"], 8.0)
        self.assertTrue(pre[1][0]["references"][0]["edge"]["propagate_tangent_chain"])

        frames = [
            {
                "hit": True,
                "tangent_u": [1, 0, 0],
                "tangent_v": [0, 1, 0],
                "normal": [0, 0, 1],
                "point_mm": [0, 0, 0],
            }
        ] * 10
        post = v62_white_shell_post_a1_stages(frames)
        self.assertEqual(len(post), 1)
        self.assertEqual(len(validate_operations(post[0])), 20)
        self.assertEqual(len(v62_focused_views()), 5)
