"""Offline unit tests for FEAT-281 material finish presets and JPEG display_style."""

from __future__ import annotations

import copy
import unittest

from creo_mechdog.appearance import prepare_recolor_operations
from creo_mechdog.schemas.export_import import ExportOp, JpegOptions
from creo_mechdog.schemas.recolor import (
    MATERIAL_FINISH_PRESETS,
    RecolorAssemblyOp,
    RecolorPartAssignment,
    resolve_material_spec,
    validate_materials_map,
)


def _fake_model_with_two_components() -> dict:
    comps = [
        {
            "feature_id": 41,
            "label": "white_shell",
            "source_model_id": "1" * 32,
            "appearance": {"state": "absent", "rgb": None, "query_code": -4},
        },
        {
            "feature_id": 42,
            "label": "black_core",
            "source_model_id": "2" * 32,
            "appearance": {"state": "absent", "rgb": None, "query_code": -4},
        },
    ]
    return {
        "model_id": "a" * 32,
        "model_type": "assembly",
        "status": "ready",
        "revision": 2,
        "part_file": "ps5_v5.asm.1",
        "saved_file_reloaded_and_verified": True,
        "inspection_source": "saved_reloaded",
        "inspection": {"components": comps},
        "checkpoint": {"status": "verified", "revision": 2, "components": comps},
        "aliases": {
            "white_shell": {"feature_id": 41, "source_model_id": "1" * 32},
            "black_core": {"feature_id": 42, "source_model_id": "2" * 32},
        },
        "component_bindings": {
            "white_shell": {"source_model_id": "1" * 32},
            "black_core": {"source_model_id": "2" * 32},
        },
    }


class TestMaterialFinishAndDisplayStyle(unittest.TestCase):
    def test_all_material_presets_resolve_within_unit_interval(self) -> None:
        for name in MATERIAL_FINISH_PRESETS:
            spec = resolve_material_spec(name)
            for key in (
                "ambient",
                "diffuse",
                "highlite",
                "shininess",
                "transparency",
                "reflection",
            ):
                self.assertIn(key, spec)
                self.assertGreaterEqual(spec[key], 0.0)
                self.assertLessEqual(spec[key], 1.0)

    def test_material_dict_preset_plus_override_and_rejections(self) -> None:
        spec = resolve_material_spec({"finish": "piano_black", "reflection": 0.42})
        self.assertAlmostEqual(spec["shininess"], 0.92)
        self.assertAlmostEqual(spec["reflection"], 0.42)

        with self.assertRaises(ValueError):
            resolve_material_spec("unknown_finish")
        with self.assertRaises(ValueError):
            resolve_material_spec({"transparency": 1.5})
        with self.assertRaises(ValueError):
            resolve_material_spec({"shininess": True})
        with self.assertRaises(ValueError):
            resolve_material_spec({"highlight_color": [1.0, 0.5]})

    def test_recolor_assembly_op_and_prepare_pass_material_to_assignments(self) -> None:
        op = RecolorAssemblyOp(
            op="recolor_assembly",
            families={"shell": ["white_shell"], "core": ["black_core"]},
            palette={"shell": [0.94, 0.95, 0.97], "core": [0.06, 0.07, 0.09]},
            materials={"shell": "matte", "core": {"finish": "piano_black", "reflection": 0.4}},
        )
        self.assertIn("shell", op.materials or {})
        self.assertIn("core", op.materials or {})

        ops = [copy.deepcopy(op.model_dump())]
        prepared = prepare_recolor_operations(_fake_model_with_two_components(), ops)
        assignments = {a["family"]: a for a in prepared[0]["assignments"]}
        self.assertAlmostEqual(assignments["shell"]["material"]["shininess"], 0.15)
        self.assertAlmostEqual(assignments["core"]["material"]["reflection"], 0.4)

    def test_validate_materials_rejects_unknown_family(self) -> None:
        with self.assertRaises(ValueError):
            validate_materials_map({"ghost": "matte"}, {"shell": ["white_shell"]})

    def test_recolor_part_assignment_accepts_material(self) -> None:
        item = RecolorPartAssignment(
            target={"kind": "part"},
            rgb=[0.8, 0.85, 0.9],
            material="translucent",
        )
        assert isinstance(item.material, dict)
        self.assertAlmostEqual(item.material["transparency"], 0.38)

    def test_jpeg_options_display_style_default_omitted_and_explicit_preserved(self) -> None:
        default_opts = JpegOptions()
        self.assertNotIn("display_style", default_opts.model_dump())

        for style in ("shaded", "shaded_with_edges", "shaded_with_reflection"):
            opts = JpegOptions(display_style=style)
            self.assertEqual(opts.model_dump()["display_style"], style)

        ex = ExportOp(
            op="export",
            format="jpeg",
            jpeg_options={"view": "isometric", "display_style": "shaded"},
        )
        self.assertEqual(ex.jpeg_options.display_style, "shaded")  # type: ignore[union-attr]

        with self.assertRaises(ValueError):
            JpegOptions(display_style="wireframe_invalid")  # type: ignore[arg-type]

    def test_ps5_v5_all_23_parts_validate_with_zero_hardcoded_ids(self) -> None:
        from creo_mechdog.schema import validate_operations
        from examples.ps5_dualsense.v5_parts import all_v5_part_plans

        plans = all_v5_part_plans()
        self.assertEqual(len(plans), 23)
        for name, stages in plans.items():
            for idx, ops in enumerate(stages):
                with self.subTest(part=name, stage=idx):
                    validated = validate_operations(ops)
                    self.assertEqual(len(validated), len(ops))


if __name__ == "__main__":
    unittest.main()
