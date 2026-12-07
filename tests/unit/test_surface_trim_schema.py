from tools.native_code import read_native, read_server

"""S02 surface_trim contract tests (FEAT-039).

Offline only. The Python contract is exercised directly; the native half is
locked at source level (documented ProTrim.h element tree, no blind quilt
pick, no fabricated measurements). Live geometry belongs to
``tools/test_surface_chain.py --case trim --live``; these tests never claim a
native feature was built.
"""

import unittest
from pathlib import Path

from creo_mechdog.schema import validate_operations

ROOT = Path(__file__).resolve().parents[2]
GENERIC = ROOT / "native" / "generic.cpp"
SURFACE_TRIM = ROOT / "native" / "surface_trim.cpp"
DRIVER = ROOT / "tools" / "test_surface_chain.py"

QUILT_TARGET = {"kind": "quilt", "id": 12}
QUILT_TOOL = {"kind": "quilt_feature", "label": "tool_fill"}
PLANE_TOOL = {"kind": "datum_plane", "label": "FRONT"}


def trim_operation(**overrides):
    operation = {
        "op": "surface_trim",
        "label": "trim_main",
        "target": dict(QUILT_TARGET),
        "tool": dict(QUILT_TOOL),
        "keep_side": "one",
    }
    operation.update(overrides)
    return operation


class SurfaceTrimSchemaTests(unittest.TestCase):
    def test_accepts_quilt_target_and_quilt_tool(self):
        validated = validate_operations([trim_operation()])
        self.assertEqual(validated[0]["op"], "surface_trim")
        self.assertEqual(validated[0]["target"], {"kind": "quilt", "id": 12})
        self.assertEqual(validated[0]["tool"], {"kind": "quilt_feature", "label": "tool_fill"})
        self.assertEqual(validated[0]["keep_side"], "one")

    def test_accepts_explicit_quilt_feature_target(self):
        validated = validate_operations(
            [trim_operation(target={"kind": "quilt_feature", "label": "blade_face"})]
        )
        self.assertEqual(validated[0]["target"], {"kind": "quilt_feature", "label": "blade_face"})

    def test_accepts_datum_plane_tool(self):
        validated = validate_operations([trim_operation(tool=dict(PLANE_TOOL))])
        self.assertEqual(validated[0]["tool"], PLANE_TOOL)

    def test_rejects_body_target(self):
        with self.assertRaisesRegex(ValueError, "target"):
            validate_operations([trim_operation(target={"kind": "body", "id": 3})])

    def test_rejects_body_tool(self):
        with self.assertRaisesRegex(ValueError, "tool"):
            validate_operations([trim_operation(tool={"kind": "body", "id": 3})])

    def test_accepts_curve_tool_use_curve_variant(self):
        # The use-curve tree was measured live on 2026-11-04 (200/600 split of an
        # 800 mm2 fill), so a curve tool is a real trimming tool now.
        validated = validate_operations([trim_operation(tool={"kind": "curve", "id": 41})])
        self.assertEqual(validated[0]["tool"], {"kind": "curve", "id": 41})

    def test_rejects_curve_tool_without_integer_id(self):
        with self.assertRaisesRegex(ValueError, "tool"):
            validate_operations([trim_operation(tool={"kind": "curve", "label": "cut"})])

    def test_rejects_tool_list(self):
        with self.assertRaisesRegex(ValueError, "tool"):
            validate_operations([trim_operation(tool=[dict(QUILT_TOOL), dict(PLANE_TOOL)])])

    def test_rejects_missing_kind(self):
        with self.assertRaisesRegex(ValueError, "target"):
            validate_operations([trim_operation(target={"id": 12})])

    def test_rejects_invalid_keep_side(self):
        with self.assertRaises(ValueError):
            validate_operations([trim_operation(keep_side="both")])

    def test_rejects_missing_keep_side(self):
        # FEAT-102: neither keep_side nor keep_near_point still names no side.
        operation = trim_operation()
        del operation["keep_side"]
        with self.assertRaisesRegex(ValueError, "exactly one of keep_side or keep_near_point"):
            validate_operations([operation])

    def test_accepts_keep_near_point_with_datum_plane_tool(self):
        # FEAT-102 step 1: the point replaces the one/two flag.
        operation = trim_operation(tool=dict(PLANE_TOOL), keep_side=None, keep_near_point=[5, 0, 0])
        del operation["keep_side"]
        validated = validate_operations([operation])
        self.assertNotIn("keep_side", validated[0])
        self.assertEqual(validated[0]["keep_near_point"], [5.0, 0.0, 0.0])

    def test_accepts_keep_near_point_with_quilt_tool(self):
        operation = trim_operation(keep_side=None, keep_near_point=[5, 0, 0])
        del operation["keep_side"]
        validated = validate_operations([operation])
        self.assertEqual(validated[0]["keep_near_point"], [5.0, 0.0, 0.0])

    def test_rejects_keep_near_point_together_with_keep_side(self):
        with self.assertRaisesRegex(ValueError, "exactly one of keep_side or keep_near_point"):
            validate_operations([trim_operation(keep_near_point=[5, 0, 0])])

    def test_rejects_keep_near_point_with_curve_tool(self):
        operation = trim_operation(tool={"kind": "curve", "id": 41}, keep_near_point=[5, 0, 0])
        del operation["keep_side"]
        with self.assertRaisesRegex(ValueError, "curve tool has no normal"):
            validate_operations([operation])

    def test_rejects_keep_near_point_with_offset(self):
        operation = trim_operation(
            tool=dict(PLANE_TOOL),
            keep_near_point=[5, 0, 0],
            offset_mm=2.0,
            offset_side="one",
        )
        del operation["keep_side"]
        with self.assertRaisesRegex(ValueError, "offset_mm"):
            validate_operations([operation])

    def test_rejects_keep_near_point_with_wrong_length(self):
        operation = trim_operation(tool=dict(PLANE_TOOL), keep_near_point=[5, 0])
        del operation["keep_side"]
        with self.assertRaises(ValueError):
            validate_operations([operation])

    def test_rejects_keep_near_point_with_non_numeric_entries(self):
        operation = trim_operation(tool=dict(PLANE_TOOL), keep_near_point=[5, "x", 0])
        del operation["keep_side"]
        with self.assertRaises(ValueError):
            validate_operations([operation])

    def test_rejects_unknown_field(self):
        # Thin trimming is out of the first release; silently ignoring the
        # request would build a different feature than the caller asked for.
        with self.assertRaises(ValueError):
            validate_operations([trim_operation(thickness=2.0)])

    def test_rejects_quilt_id_type(self):
        with self.assertRaisesRegex(ValueError, "target"):
            validate_operations([trim_operation(target={"kind": "quilt", "id": "12"})])

    def test_rejects_negative_quilt_id(self):
        with self.assertRaisesRegex(ValueError, "target"):
            validate_operations([trim_operation(target={"kind": "quilt", "id": -1})])

    def test_rejects_same_quilt_for_target_and_tool(self):
        # A quilt cannot trim itself; the SDK tree would reference one object
        # as both the trimmed and the trimming side.
        with self.assertRaisesRegex(ValueError, "distinct"):
            validate_operations([trim_operation(tool=dict(QUILT_TARGET))])

    def test_rejects_duplicate_label_with_existing_ops(self):
        with self.assertRaisesRegex(ValueError, "unique"):
            validate_operations(
                [
                    trim_operation(),
                    trim_operation(label="trim_main", target={"kind": "quilt", "id": 13}),
                ]
            )

    def test_rejects_all_new_same_plan_fill_trim_thicken_chain(self):
        # BUG-115 (live 2026-11-06, 3/3): when the trim's own target quilt is
        # created in the same plan, thicken fails with
        # ProFeatureGeomitemVisit(PRO_QUILT) -4 before the chain regenerates. The
        # plan is refused before a job exists and names the executable split.
        with self.assertRaisesRegex(ValueError, "BUG-115"):
            validate_operations(
                [
                    {"op": "surface_fill", "label": "base_fill", "sketch": "sk"},
                    trim_operation(target={"kind": "quilt_feature", "label": "base_fill"}),
                    {
                        "op": "thicken",
                        "label": "wall",
                        "reference": {"kind": "quilt_feature", "label": "trim_main"},
                        "thickness": 2.0,
                    },
                ]
            )

    def test_allows_trim_of_an_older_quilt_then_thicken_in_one_plan(self):
        # The proven working projected_dependency route: the trim target already
        # exists, so only the trim and the thicken are new in this plan.
        validated = validate_operations(
            [
                trim_operation(target={"kind": "quilt", "id": 12}),
                {
                    "op": "thicken",
                    "label": "wall",
                    "reference": {"kind": "quilt_feature", "label": "trim_main"},
                    "thickness": 2.0,
                },
            ]
        )
        self.assertEqual([op["op"] for op in validated], ["surface_trim", "thicken"])

    def test_same_plan_trim_guard_does_not_block_other_producers(self):
        # A fill created in the same plan and an explicit quilt id stay accepted.
        validated = validate_operations(
            [
                {
                    "op": "surface_fill",
                    "label": "base_fill",
                    "sketch": "sk",
                },
                {
                    "op": "thicken",
                    "label": "wall",
                    "reference": {"kind": "quilt_feature", "label": "base_fill"},
                    "thickness": 2.0,
                },
                {
                    "op": "thicken",
                    "label": "wall_by_id",
                    "reference": {"kind": "quilt", "id": 12},
                    "thickness": 2.0,
                },
            ]
        )
        self.assertEqual([op["op"] for op in validated], ["surface_fill", "thicken", "thicken"])

    def test_surface_trim_is_published_after_live_evidence(self):
        # 2026-11-04 live (Creo 12.4.0.0): both keep_side values built, saved and
        # reloaded. The retained side is the tool plane's +normal side for "one"
        # (700 mm2 of the 800 mm2 fill cut at x=5) and the -normal side for "two"
        # (100 mm2), with the retained bbox on the matching side. The operation
        # is therefore published instead of gated; the quilt reference on the
        # result still answers ProFeatureGeomitemVisit -4 and is reported as
        # kept_quilt_source="retrimmed_target_quilt_visit_failed".
        from creo_mechdog.capabilities import REGISTERED_OPERATIONS, UNAVAILABLE_OPERATIONS

        self.assertIn("surface_trim", REGISTERED_OPERATIONS)
        self.assertNotIn("surface_trim", UNAVAILABLE_OPERATIONS)
        server = read_server()
        self.assertIn("async def creo_surface_trim(", server)


class SurfaceTrimNativeSourceTests(unittest.TestCase):
    def test_native_entry_point_is_wired_once(self):
        source = SURFACE_TRIM.read_text(encoding="utf-8")
        self.assertIn("void generic_surface_trim(const J &op)", source)
        # Both documented trim type elements are mandatory and must agree.
        self.assertIn("PRO_E_SRF_TRIM_TYPE", source)
        self.assertIn("PRO_E_SURF_TRIM_TYPE", source)
        self.assertIn("PRO_SURF_TRIM_USE_QLT", source)
        # Both documented variants are built; the curve one is selected by the
        # tool kind and takes its geometry from the documented collection.
        self.assertIn("PRO_SURF_TRIM_USE_CRV", source)
        self.assertIn("PRO_E_STD_CURVE_COLLECTION_APPL", source)
        generic = read_native("generic.cpp")
        self.assertEqual(generic.count("generic_surface_trim(op)"), 1)
        self.assertNotIn('#include "surface_trim.cpp"', generic)
        self.assertIn(
            "void generic_surface_trim(const J &op);",
            read_native("generic_api.h"),
        )

    def test_native_reuses_shared_quilt_helpers(self):
        source = SURFACE_TRIM.read_text(encoding="utf-8")
        self.assertIn("resolve_quilt_reference", source)
        self.assertIn("quilt_area_native", source)
        # A second measurement implementation would drift from S01.
        self.assertNotIn("ProContourAreaEval(", source)

    def test_native_never_fabricates_measurements_or_side(self):
        source = SURFACE_TRIM.read_text(encoding="utf-8")
        for field in (
            "area_before_mm2",
            "area_before_status",
            "area_after_mm2",
            "area_after_status",
            "kept_side_basis",
            "kept_quilt_id",
        ):
            self.assertIn(field, source)
        # keep_side one/two is mapped to the SDK side enums, never to a GUI
        # guess. Live 2026-11-04: the primary quilt side alone did not move the
        # retained region, the material side does, so both carry keep_side.
        self.assertIn("PRO_TRIM_PRIM_QLT_SIDE_ONE", source)
        self.assertIn("PRO_TRIM_PRIM_QLT_SIDE_TWO", source)
        self.assertIn("PRO_KEEP_TRIM_SURF_OPT_NO", source)
        self.assertIn("PRO_TRIM_MATL_SIDE_ONE", source)
        self.assertIn("PRO_TRIM_MATL_SIDE_TWO", source)
        self.assertIn("material_side", source)

    def test_driver_declares_trim_case(self):
        driver = DRIVER.read_text(encoding="utf-8")
        self.assertIn('"trim"', driver)
        self.assertRegex(driver, r"(?s)CASES = \([^)]*\"trim\"")

    def test_native_decides_and_verifies_keep_near_point(self):
        # FEAT-102 steps 1+2: the flag is decided from the point's projection,
        # refused near the cut line before any feature is built, and verified
        # against the retained quilt afterwards.
        source = SURFACE_TRIM.read_text(encoding="utf-8")
        self.assertIn('#include "trim_keep_point.h"', source)
        self.assertIn("keep_point_project", source)
        self.assertIn("keep_point_tool_distance", source)
        self.assertIn("ProSurfaceUvpntVerify", source)
        self.assertIn("mechdog::decide_keep_point", source)
        self.assertIn("mechdog::keep_side_for", source)
        self.assertIn("无法判断保留侧", source)
        self.assertIn("projection_kept", source)
        self.assertIn("retained_area_mm2", source)
        self.assertIn("decided_keep_side", source)
        # The post-trim failure is raised after the receipt was staged, so the
        # job-level rollback restores the model and the evidence survives.
        self.assertIn("kept the opposite side", source)
        header = (ROOT / "native" / "trim_keep_point.h").read_text(encoding="utf-8")
        self.assertIn("kTrimSideToleranceMm = 1e-3", header)
        # Projection keys survive the compact job projection.
        from creo_mechdog.job_projection import SURFACE_TRIM_KEYS

        for key in ("keep_near_point", "retained_area_mm2", "retained_area_status"):
            self.assertIn(key, SURFACE_TRIM_KEYS)


if __name__ == "__main__":
    unittest.main()
