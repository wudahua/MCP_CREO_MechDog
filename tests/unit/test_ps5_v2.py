import copy
import json
import unittest
from pathlib import Path

from examples.ps5_dualsense.v2_checks import complete_v2, validate_v2_chain

PLAN = json.loads(
    (Path(__file__).parents[2] / "examples/ps5_dualsense/v2_frozen_assertions.json").read_text(
        encoding="utf8"
    )
)


class V2Tests(unittest.TestCase):
    def test_chain(self):
        self.assertEqual(validate_v2_chain(PLAN["part_plans"]), 38)
        with self.assertRaises(ValueError):
            validate_v2_chain({})

    def test_bad_refs(self):
        for ref in [
            dict(kind="quilt", id=3),
            dict(kind="quilt_alias", alias="m1_q"),
            dict(edge_id=5),
        ]:
            plans = copy.deepcopy(PLAN["part_plans"])
            plans["ps5_v2_white_shell"][-1][0]["reference"] = ref
            with self.assertRaises(ValueError):
                validate_v2_chain(plans)

    def test_evidence(self):
        part = dict(
            single_material_solid=True,
            saved_file_reloaded_and_verified=True,
            alias_resolved=True,
            cross_reload_continuations=1,
        )
        ev = dict(
            parts=dict.fromkeys(PLAN["part_plans"], part),
            total_write_ops=43,
            hardcoded_topology_ids=0,
            selectors=dict(bbox_slice_edges=4, facing_direction_edges=4),
            round_verified="conic",
            jpeg_reviewed=dict.fromkeys(PLAN["views"], True),
            touchpad={k: v[0] for k, v in PLAN["touchpad"].items()},
            assembly=dict(
                saved_file_reloaded_and_verified=True,
                exact=True,
                two_tone=True,
                unexpected_interferences=0,
                gaps_mm=dict(white_black=0.48, pad_black=0.4, pad_white=2.88),
            ),
        )
        self.assertTrue(complete_v2(PLAN, ev))
        for key in ev:
            self.assertFalse(complete_v2(PLAN, {k: v for k, v in ev.items() if k != key}))
        for obj, k, v in [
            (ev["assembly"], "unexpected_interferences", 1),
            (ev["touchpad"], "angle_deg", float("nan")),
            (ev["assembly"]["gaps_mm"], "pad_black", 0),
            (part, "single_material_solid", False),
        ]:
            old = obj[k]
            obj[k] = v
            self.assertFalse(complete_v2(PLAN, ev))
            obj[k] = old
