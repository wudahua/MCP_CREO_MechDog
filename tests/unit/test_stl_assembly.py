import copy
import json
import unittest
from unittest.mock import patch

from creo_mechdog import generic_bridge
from creo_mechdog.static_preflight import run_static_preflight
from creo_mechdog.stl_assembly import plan_segment_assembly
from creo_mechdog.stl_sections import build_section_loft_plan


def part(i, base, height=2):
    paths = [[(0, 0, z), (5, 0, z), (5, 3, z), (0, 3, z), (0, 0, z)] for z in (0, height)]
    sections = build_section_loft_plan(paths, chord_tolerance_mm=0.01)["loft_args"]["sections"]
    return dict(
        model_id=f"{i:032x}",
        revision=i,
        part_sha256=f"{i:064x}",
        base_z_mm=base,
        sections=sections,
        end_plane_id=100 + i,
    )


class SegmentAssemblyTests(unittest.TestCase):
    def test_chain_and_separate_region(self):
        regions = [[part(1, -3), part(2, -1, 4), part(3, 3)], [part(4, -9)]]
        before = copy.deepcopy(regions)
        with patch.object(generic_bridge, "submit", side_effect=AssertionError):
            p = plan_segment_assembly(regions)
        self.assertEqual(before, regions)
        json.dumps(p, allow_nan=False)
        args = p["assembly_args"]
        self.assertFalse(args["replace_if_exists"])
        self.assertNotIn("model_name", args)
        self.assertEqual(args["model_type"], "assembly")
        self.assertEqual(p["joint_pairs"], [dict(a="seg_1", b="seg_2"), dict(a="seg_2", b="seg_3")])
        ops = args["operations"]
        self.assertEqual(run_static_preflight(ops, check_unresolved=True).errors, [])
        self.assertEqual(
            [o["placement"] for o in ops], ["fixed", "constraints", "constraints", "fixed"]
        )
        for index, op in enumerate(ops, 1):
            self.assertEqual(
                op["rebuild_binding"],
                dict(
                    source_model_id=f"{index:032x}",
                    source_revision=index,
                    source_part_sha256=f"{index:064x}",
                ),
            )
        for i in (1, 2):
            cs = ops[i]["constraints"]
            self.assertEqual([c["type"] for c in cs], ["align"] * 3)
            self.assertTrue(all(c["assembly_component"] == ops[i - 1]["label"] for c in cs))
            self.assertEqual([c["assembly_reference"]["axis"] for c in cs[:2]], list("xy"))
            self.assertEqual(cs[2]["assembly_reference"], dict(kind="datum_plane", id=100 + i))
            self.assertTrue(all(c["component_reference"]["offset"] == 0 for c in cs))
        self.assertEqual(ops[3]["translation"], [0, 0, -9])

    def test_no_fallback_to_ambiguous_height(self):
        for value in (None, True, 0, -1, 2**31, "12"):
            a = part(1, 0)
            a["end_plane_id"] = value
            with self.assertRaisesRegex(ValueError, "end_plane_id"):
                plan_segment_assembly([[a, part(2, 2)]])

    def test_barriers(self):
        a, b = part(1, 0), part(2, 2)
        for bad in [
            [],
            [[]],
            [[a, a]],
            [[a], [b]],
            [[a, part(2, 2.01)]],
            [[a], [part(2, 1)]],
            [[part(j + 1, j * 2) for j in range(33)]],
        ]:
            with self.assertRaises(ValueError):
                plan_segment_assembly(bad)

    def test_seam_and_winding(self):
        for i in range(2):
            b = part(2, 2)
            edges = b["sections"][0]["entities"]
            if i:
                edges.reverse()
                for e in edges:
                    e["start"], e["end"] = e["end"], e["start"]
            else:
                edges.append(edges.pop(0))
            with self.assertRaises(ValueError):
                plan_segment_assembly([[part(1, 0), b]])

    def test_bad_evidence(self):
        for k, v in [
            ("revision", True),
            ("revision", 0),
            ("model_id", "x" * 32),
            ("part_sha256", "ABC"),
            ("base_z_mm", float("nan")),
            ("sections", None),
        ]:
            p = part(1, 0)
            p[k] = v
            with self.assertRaises(ValueError):
                plan_segment_assembly([[p]])

    def test_profile_limits(self):
        for k, v in [("plane", "YZ"), ("offset", 1), ("op", "unknown"), ("entities", [])]:
            p = part(1, 0)
            p["sections"][0][k] = v
            with self.assertRaises(ValueError):
                plan_segment_assembly([[p]])
        for k, v in [
            ("construction", True),
            ("type", "arc"),
            ("start", [0, 1]),
            ("end", [3, 0]),
            ("end", [True, 1]),
        ]:
            p = part(1, 0)
            p["sections"][0]["entities"][0][k] = v
            with self.assertRaises(ValueError):
                plan_segment_assembly([[p]])
