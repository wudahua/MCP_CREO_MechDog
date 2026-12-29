"""FEAT-263. Use the upstream conformance checkout without vendoring its fixtures."""

import json
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from creo_mechdog.crosscad.__main__ import _run_conformance_adapter
from creo_mechdog.crosscad.compiler import CrossCADCompilationError, compile_sw_graph
from creo_mechdog.crosscad.profile import supports_profile, validate_profile

ROOT = (
    Path(os.environ.get("CROSSCAD_IR_ROOT", Path(__file__).resolve().parents[3] / "CrossCAD-IR"))
    / "conformance"
)


class VersionTests(unittest.TestCase):
    def test_missing_contract_fails_closed(self):
        graph = dict(
            schema_version="crosscad-ir/1.3",
            profile_version="1.3.0",
            units="meters",
            extrude_direction_basis="sketch_frame",
            nodes=[dict(type="draft", id="d")],
        )
        with patch("creo_mechdog.crosscad.profile.supports_profile", return_value=False):
            self.assertIn(
                "INVALID_PROFILE_VERSION", {e["code"] for e in validate_profile(graph).errors}
            )
            with self.assertRaises(CrossCADCompilationError):
                compile_sw_graph(graph)


@unittest.skipUnless(
    supports_profile("1.3") and (ROOT / "manifest.json").is_file(),
    "requires Profile 1.3 package and upstream fixtures",
)
class Profile13Tests(unittest.TestCase):
    def graph(self, name):
        return json.loads((ROOT / "valid/core" / (name + ".json")).read_bytes())

    def test_adapter(self):
        items = [
            v
            for v in json.loads((ROOT / "manifest.json").read_bytes())["fixtures"]
            if v["profile"] == "1.3"
        ]
        self.assertGreaterEqual(len(items), 10)
        with TemporaryDirectory() as tmp:
            out = Path(tmp) / "report.json"
            for item in items:
                for level in ("L1", "L2"):
                    with self.subTest(case=item["id"], level=level):
                        _run_conformance_adapter(level, ROOT.parent / item["path"], out)
                        report = json.loads(out.read_bytes())
                        valid = item["expect"]["L0"] == "valid"
                        self.assertFalse(report["native_called"])
                        self.assertEqual(report["accepted"], valid)
                        self.assertEqual(report["compiled"], valid and level == "L2")
                        if not valid:
                            self.assertIn(item["expect"]["L0"].split(":")[1], report["codes"])

    def test_draft_sign_and_faces(self):
        graph = self.graph("draft_neutral_block")
        op = compile_sw_graph(graph).operations[-1]
        self.assertEqual(len(op["surfaces"]), 4)
        self.assertAlmostEqual(op["angle"], -5)
        graph["nodes"][-1]["pull_direction"] = [0, 0, -1]
        self.assertAlmostEqual(compile_sw_graph(graph).operations[-1]["angle"], 5)
        graph["profile_version"] = "1.2.0"
        self.assertTrue(validate_profile(graph).errors)

    def test_rib_world_directions(self):
        op = compile_sw_graph(self.graph("rib_parallel_diagonal")).operations[-1]
        self.assertEqual((op["op"], op["side"], op["flip"]), ("rib", "symmetric", True))
        graph = self.graph("rib_normal_single_side")
        for side in ("side1", "side2"):
            graph["nodes"][-1]["thickness_side"] = side
            op = compile_sw_graph(graph).operations[-1]
            self.assertEqual(
                (op["thin_side"], op["depth_type"], op["direction"]),
                ("side_two", "to_next", "negative"),
            )
        graph["nodes"][-1]["thickness_direction"] = [-1, 0, 0]
        self.assertEqual(compile_sw_graph(graph).operations[-1]["thin_side"], "side_one")

    def test_flange_apex_and_open_sheet(self):
        graph = self.graph("sheet_metal_edge_flange_v13")
        op = compile_sw_graph(graph).operations[-1]
        self.assertEqual(
            (
                op["bend_position"],
                op["bend_position_offset_mm"],
                op["bend_position_offset_follows_thickness"],
            ),
            ("offset_bend_apex", 2, True),
        )
        graph["nodes"][-1]["length_type"] = "tangent_bend"
        with self.assertRaises(CrossCADCompilationError):
            compile_sw_graph(graph)
        compiled_off = compile_sw_graph(self.graph("surface_offset_open_v13"))
        ops = compiled_off.operations
        self.assertEqual(ops[-2]["plane"]["origin"], [0, 0, 5])
        self.assertEqual(ops[-1]["op"], "surface_fill")
        self.assertEqual(ops[-1]["follow_sketch"], ops[0]["label"])
        self.assertEqual(compiled_off.warnings[0]["code"], "RELATION_LINKED_PLANAR_OFFSET")
