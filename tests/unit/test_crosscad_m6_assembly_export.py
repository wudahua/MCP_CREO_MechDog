"""Offline unit & cross-repo subprocess contract tests for M6 Creo assembly export (MIT)."""

from __future__ import annotations

import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from creo_mechdog.crosscad import normalize_creo_ir_source, validate_profile

SW_REPO = Path(r"D:\my\MCP_Solidworks_Mechdog")
SW_PYTHON = SW_REPO / ".venv" / "Scripts" / "python.exe"


def _sample_assembly_ir_source() -> dict:
    eye = [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]]
    return {
        "exporter": "creo_mechdog.export_ir_source",
        "exporter_version": "1.1.0",
        "model_type": "assembly",
        "source_model_name": "m6_test_asm",
        "creo_release_numeric": 42,
        "baseline": {
            "bbox_mm": {
                "min_mm": [-40.0, -30.0, 0.0],
                "max_mm": [40.0, 30.0, 45.0],
                "basis": "tessellated_solid_union",
            },
            "component_count": 3,
        },
        "components": [
            {
                "feature_id": 10,
                "feat_name": "BASE_PLATE",
                "suppressed": False,
                "model_name": "base_plate",
                "model_type": "part",
                "fixed": True,
                "packaged": False,
                "rotation_matrix_row_major": eye,
                "translation_mm": [0.0, 0.0, 0.0],
                "constraints": [{"type": 0, "type_name": "fix", "inactive": False}],
            },
            {
                "feature_id": 20,
                "feat_name": "PIN_SUBASM",
                "suppressed": False,
                "model_name": "pin_subasm",
                "model_type": "assembly",
                "fixed": False,
                "packaged": False,
                "rotation_matrix_row_major": eye,
                "translation_mm": [20.0, 0.0, 10.0],
                "constraints": [
                    {
                        "type": 2,
                        "type_name": "insert",
                        "inactive": False,
                        "assembly_side": "none",
                        "component_side": "none",
                        "assembly_reference": {
                            "owner_feature_id": 10,
                            "surface_type": "CYLINDER",
                            "near_mm": [20.0, 5.0, 5.0],
                            "axis": [0.0, 0.0, 1.0],
                            "radius_mm": 5.0,
                        },
                        "component_reference": {
                            "owner_feature_id": 20,
                            "surface_type": "CYLINDER",
                            "near_mm": [0.0, 5.0, 10.0],
                            "axis": [0.0, 0.0, 1.0],
                            "radius_mm": 5.0,
                        },
                    },
                    {
                        "type": 1,
                        "type_name": "mate",
                        "inactive": False,
                        "offset_mm": 0.0,
                        "assembly_side": "yellow",
                        "component_side": "red",
                        "assembly_reference": {
                            "owner_feature_id": 10,
                            "surface_type": "PLANE",
                            "near_mm": [20.0, 0.0, 10.0],
                            "normal": [0.0, 0.0, 1.0],
                        },
                        "component_reference": {
                            "owner_feature_id": 20,
                            "surface_type": "PLANE",
                            "near_mm": [1.0, 0.0, 0.0],
                            "normal": [0.0, 0.0, -1.0],
                        },
                    },
                ],
                "subassembly": {
                    "model_name": "pin_subasm",
                    "components": [
                        {
                            "feature_id": 101,
                            "feat_name": "PIN_A",
                            "suppressed": False,
                            "model_name": "pin_part",
                            "model_type": "part",
                            "fixed": True,
                            "rotation_matrix_row_major": eye,
                            "translation_mm": [0.0, 0.0, 0.0],
                            "constraints": [],
                        },
                        {
                            "feature_id": 102,
                            "feat_name": "COLLAR_B",
                            "suppressed": False,
                            "model_name": "collar_part",
                            "model_type": "part",
                            "fixed": True,
                            "rotation_matrix_row_major": eye,
                            "translation_mm": [0.0, 0.0, 15.0],
                            "constraints": [],
                        },
                    ],
                },
            },
            {
                "feature_id": 30,
                "feat_name": "CAP_PART",
                "suppressed": False,
                "model_name": "cap_part",
                "model_type": "part",
                "fixed": False,
                "rotation_matrix_row_major": eye,
                "translation_mm": [0.0, 0.0, 35.0],
                "constraints": [
                    {
                        "type": 3,
                        "type_name": "align_offset",
                        "inactive": False,
                        "offset_mm": 25.0,
                        "assembly_side": "yellow",
                        "component_side": "yellow",
                        "assembly_reference": {
                            "owner_feature_id": 10,
                            "surface_type": "PLANE",
                            "near_mm": [0.0, 0.0, 10.0],
                            "normal": [0.0, 0.0, 1.0],
                        },
                        "component_reference": {
                            "owner_feature_id": 30,
                            "surface_type": "PLANE",
                            "near_mm": [5.0, 0.0, 0.0],
                            "normal": [0.0, 0.0, 1.0],
                        },
                    }
                ],
            },
        ],
    }


class TestM6AssemblyExport(unittest.TestCase):
    def test_nested_assembly_export_passes_profile_and_sw_ir_schema(self) -> None:
        raw = _sample_assembly_ir_source()
        exp = normalize_creo_ir_source(raw, source_sha256="c" * 64)
        self.assertTrue(exp.ok, msg=exp.gaps)
        nodes = exp.graph["nodes"]
        comp_nodes = [n for n in nodes if n["type"] == "component"]
        mate_nodes = [n for n in nodes if n["type"] == "mate"]
        self.assertEqual(len(comp_nodes), 3)
        self.assertEqual(len(mate_nodes), 3)
        # All components precede all mates
        last_comp = max(i for i, n in enumerate(nodes) if n["type"] == "component")
        first_mate = min(i for i, n in enumerate(nodes) if n["type"] == "mate")
        self.assertLess(last_comp, first_mate)
        # Relative paths only (zero absolute paths or '..')
        for cn in comp_nodes:
            if "source" in cn:
                p = cn["source"]["path"]
                self.assertFalse(Path(p).is_absolute())
                self.assertNotIn("..", p)
        # Mate types & D8 alignments
        mtypes = [m["mate_type"] for m in mate_nodes]
        self.assertEqual(mtypes, ["concentric", "coincident", "distance"])
        self.assertEqual(mate_nodes[1]["alignment"], "anti_aligned")
        self.assertEqual(mate_nodes[2]["alignment"], "aligned")
        self.assertAlmostEqual(mate_nodes[2]["value"], 0.025, places=9)

        # Passes Creo profile validator
        prof = validate_profile(exp.graph)
        self.assertEqual(prof.errors, [], msg=prof.errors)

        # Passes isolated SW venv ir_schema.validate(require_sketch_frame=True)
        if SW_PYTHON.is_file():
            with tempfile.TemporaryDirectory() as td:
                gpath = Path(td) / "asm.graph.json"
                gpath.write_text(json.dumps(exp.graph), encoding="utf-8")
                script = (
                    "import json, sys; "
                    f"sys.path.insert(0, r'{SW_REPO / 'compiler/solidworks'}'); "
                    "from pycompiler import ir_schema; "
                    f"g = json.load(open(r'{gpath}', encoding='utf-8')); "
                    "print(json.dumps(ir_schema.validate(g, require_sketch_frame=True)))"
                )
                proc = subprocess.run([str(SW_PYTHON), "-c", script], capture_output=True, text=True, timeout=30)
                self.assertEqual(proc.returncode, 0, msg=proc.stderr or proc.stdout)
                self.assertEqual(json.loads(proc.stdout.strip()), [])

    def test_chiral_mirror_transform_emits_gap_never_flips(self) -> None:
        raw = _sample_assembly_ir_source()
        raw["components"][0]["rotation_matrix_row_major"] = [
            [-1.0, 0.0, 0.0],
            [0.0, 1.0, 0.0],
            [0.0, 0.0, 1.0],
        ]
        exp = normalize_creo_ir_source(raw)
        self.assertFalse(exp.ok)
        self.assertTrue(any(g["code"] == "CHIRAL_MIRROR_TRANSFORM" for g in exp.gaps))


if __name__ == "__main__":
    unittest.main()
