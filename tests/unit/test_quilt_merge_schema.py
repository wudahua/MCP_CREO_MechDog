from tools.native_code import read_native, read_server

"""S03 quilt_merge contract tests (FEAT-039).

Offline only. The schema, the published state and the native wiring are locked
here. The documented ProMerge.h tree relies on ``result_quilt_source``: the
2026-11-08 live run showed the join owns surfaces and grows the target quilt in
place, so the result is resolved from the feature items and then from the
target's measured growth. No test in this file claims a native merge ran.
"""

import unittest
from pathlib import Path

from creo_mechdog.schema import validate_operations

ROOT = Path(__file__).resolve().parents[2]
GENERIC = ROOT / "native" / "generic.cpp"
QUILT_MERGE = ROOT / "native" / "quilt_merge.cpp"
DRIVER = ROOT / "tools" / "test_surface_chain.py"

TARGET = {"kind": "quilt", "id": 12}
TOOL = {"kind": "quilt_feature", "label": "tool_fill"}


def merge_operation(**overrides):
    operation = {
        "op": "quilt_merge",
        "label": "merge_main",
        "target": dict(TARGET),
        "tool": dict(TOOL),
    }
    operation.update(overrides)
    return operation


class QuiltMergeSchemaTests(unittest.TestCase):
    def test_accepts_two_distinct_quilts(self):
        validated = validate_operations([merge_operation()])
        self.assertEqual(validated[0]["op"], "quilt_merge")
        self.assertEqual(validated[0]["target"], TARGET)
        self.assertEqual(validated[0]["tool"], TOOL)

    def test_accepts_explicit_quilt_features_on_both_sides(self):
        validated = validate_operations(
            [
                merge_operation(
                    target={"kind": "quilt_feature", "label": "face_a"},
                    tool={"kind": "quilt_feature", "label": "face_b"},
                )
            ]
        )
        self.assertEqual(validated[0]["target"]["label"], "face_a")
        self.assertEqual(validated[0]["tool"]["label"], "face_b")

    def test_merge_requires_two_distinct_quilts(self):
        with self.assertRaisesRegex(ValueError, "distinct"):
            validate_operations([merge_operation(tool=dict(TARGET))])

    def test_merge_rejects_body(self):
        with self.assertRaisesRegex(ValueError, "target"):
            validate_operations([merge_operation(target={"kind": "body", "id": 3})])
        with self.assertRaisesRegex(ValueError, "tool"):
            validate_operations([merge_operation(tool={"kind": "body", "id": 3})])

    def test_merge_rejects_datum_plane_tool(self):
        # The first release joins two quilts only; a datum plane is a trim
        # tool, not a merge participant.
        with self.assertRaisesRegex(ValueError, "tool"):
            validate_operations([merge_operation(tool={"kind": "datum_plane", "label": "FRONT"})])

    def test_merge_rejects_missing_kind(self):
        with self.assertRaisesRegex(ValueError, "target"):
            validate_operations([merge_operation(target={"id": 12})])

    def test_merge_rejects_unknown_field(self):
        # A tolerance would have to be proved to take effect; until then the
        # request is refused instead of being silently ignored.
        with self.assertRaises(ValueError):
            validate_operations([merge_operation(tolerance_mm=0.01)])

    def test_merge_rejects_same_label_as_surface_trim(self):
        with self.assertRaisesRegex(ValueError, "unique"):
            validate_operations(
                [
                    merge_operation(),
                    merge_operation(label="merge_main", target={"kind": "quilt", "id": 13}),
                ]
            )

    def test_quilt_merge_is_published_after_live_evidence(self):
        from creo_mechdog.capabilities import REGISTERED_OPERATIONS, UNAVAILABLE_OPERATIONS

        self.assertIn("quilt_merge", REGISTERED_OPERATIONS)
        self.assertNotIn("quilt_merge", UNAVAILABLE_OPERATIONS)
        server = read_server()
        self.assertIn("async def creo_quilt_merge(", server)


class QuiltMergeIntersectSchemaTests(unittest.TestCase):
    """FEAT-102 step 3b: intersect mode names each quilt's kept part by point."""

    def test_join_is_the_default_and_takes_no_points(self):
        validated = validate_operations([merge_operation()])
        self.assertEqual(validated[0].get("mode", "join"), "join")
        self.assertNotIn("target_keep_near_point", validated[0])
        self.assertNotIn("tool_keep_near_point", validated[0])

    def test_join_refuses_keep_points(self):
        with self.assertRaisesRegex(ValueError, "intersect"):
            validate_operations([merge_operation(target_keep_near_point=[10, 5, 0])])

    def test_intersect_needs_both_points(self):
        with self.assertRaisesRegex(ValueError, "both"):
            validate_operations([merge_operation(mode="intersect")])
        with self.assertRaisesRegex(ValueError, "both"):
            validate_operations(
                [merge_operation(mode="intersect", target_keep_near_point=[20, 5, 0])]
            )

    def test_intersect_accepts_both_points(self):
        validated = validate_operations(
            [
                merge_operation(
                    mode="intersect",
                    target_keep_near_point=[20, 5, 0],
                    tool_keep_near_point=[20, 0, -5],
                )
            ]
        )
        self.assertEqual(validated[0]["mode"], "intersect")
        self.assertEqual(validated[0]["target_keep_near_point"], [20, 5, 0])
        self.assertEqual(validated[0]["tool_keep_near_point"], [20, 0, -5])

    def test_intersect_rejects_unknown_mode(self):
        with self.assertRaises(ValueError):
            validate_operations(
                [
                    merge_operation(
                        mode="trim",
                        target_keep_near_point=[20, 5, 0],
                        tool_keep_near_point=[20, 0, -5],
                    )
                ]
            )

    def test_intersect_refuses_datum_plane_and_body(self):
        with self.assertRaisesRegex(ValueError, "tool"):
            validate_operations(
                [
                    merge_operation(
                        mode="intersect",
                        tool={"kind": "datum_plane", "label": "FRONT"},
                        target_keep_near_point=[20, 5, 0],
                        tool_keep_near_point=[20, 0, -5],
                    )
                ]
            )

    def test_native_refuses_intersect_with_the_measured_reason(self):
        source = QUILT_MERGE.read_text(encoding="utf-8")
        for token in (
            "intersect_blocked",
            "kernel_intersect_result_unverifiable",
            "mode='intersect' is not available",
            "stage_operation_result(details)",
        ):
            self.assertIn(token, source)
        # The join tree must never be built with the INTERSECT type: the mode is
        # refused before any feature is created.
        self.assertNotIn("PRO_SRF_MRG_INTSCT", source)

    def test_retrimmed_fallback_still_guards_the_join(self):
        source = QUILT_MERGE.read_text(encoding="utf-8")
        self.assertIn("retrimmed_target_quilt", source)

    def test_server_exposes_the_mode_and_both_points(self):
        server = read_server()
        self.assertIn('mode: Literal["join", "intersect"] = "join"', server)
        self.assertIn("target_keep_near_point: list[float] | None = None", server)
        self.assertIn("tool_keep_near_point: list[float] | None = None", server)


class QuiltMergeNativeSourceTests(unittest.TestCase):
    def test_native_entry_point_is_wired_once(self):
        source = QUILT_MERGE.read_text(encoding="utf-8")
        self.assertIn("void generic_quilt_merge(const J &op)", source)
        generic = read_native("generic.cpp")
        self.assertEqual(generic.count("generic_quilt_merge(op)"), 1)
        self.assertNotIn('#include "quilt_merge.cpp"', generic)
        self.assertIn(
            "void generic_quilt_merge(const J &op);",
            read_native("generic_api.h"),
        )

    def test_native_uses_the_documented_merge_tree(self):
        source = QUILT_MERGE.read_text(encoding="utf-8")
        for element in (
            "PRO_E_SRF_MRG_QUILT_ARR",
            "PRO_E_SRF_MRG_QUILT_CMPD",
            "PRO_E_SRF_MRG_QUILT_REF",
            "PRO_E_SRF_MRG_TYPE",
            "PRO_FEAT_DATUM_QUILT",
            "ProElementArraySet",
        ):
            self.assertIn(element, source)
        # ProMerge.h documents INTERSECT as the default, so JOIN is always
        # written explicitly. FEAT-102 step 3b keeps the intersect mode in the
        # schema but refuses it natively (see the test below): the kernel result
        # could not be measured or verified on Creo 10.
        self.assertIn("PRO_SRF_MRG_JOIN", source)
        self.assertNotIn("PRO_SRF_MRG_INTSCT", source)

    def test_native_reuses_shared_helpers(self):
        source = QUILT_MERGE.read_text(encoding="utf-8")
        self.assertIn("resolve_quilt_reference", source)
        self.assertIn("quilt_area_native", source)
        self.assertIn("quilt_closed_native", source)
        self.assertNotIn("ProContourAreaEval(", source)

    def test_native_never_fabricates_closure_or_gap(self):
        source = QUILT_MERGE.read_text(encoding="utf-8")
        for field in ("result_quilt_id", "area_mm2", "area_status", "closed", "closed_status"):
            self.assertIn(field, source)
        # No merge tolerance parameter and no gap field in this release; the
        # source comment may talk about them, the tree must not build them. The
        # FEAT-102 side tolerance belongs to surface_trim, not to this file.
        self.assertNotIn("PRO_E_STD_MERGE_TOLERANCE", source)
        self.assertNotIn("gap_mm", source)

    def test_merge_closed_uses_the_shared_helper(self):
        # Same live lesson as S01: never compare the reason char* to a literal.
        source = QUILT_MERGE.read_text(encoding="utf-8")
        self.assertIn("quilt_closed_is_open", source)
        self.assertNotIn("closed.reason ==", source)

    def test_merge_does_not_claim_unknown_closed(self):
        # closed is true only for a measured closed quilt, false only when the
        # probe says open, and null when the probe failed. The bool/nullptr
        # ternary is forbidden: MSVC folds it into the null pointer constant.
        source = QUILT_MERGE.read_text(encoding="utf-8")
        self.assertNotIn("is_open ? false : nullptr", source)
        self.assertIn('details["closed"] = closed_json;', source)
        self.assertIn("closed_json = false;", source)

    def test_native_resolves_the_result_quilt_by_source(self):
        # Live 2026-11-08: the join owns PRO_SURFACE items and modifies the
        # target quilt in place. Every result id must name where it came from.
        source = QUILT_MERGE.read_text(encoding="utf-8")
        for token in (
            "result_quilt_source",
            "feature_quilt_geomitem",
            "member_surface_quilt",
            "retrimmed_target_quilt",
            "feature_member_surface_quilt",
        ):
            self.assertIn(token, source)
        query = (ROOT / "native" / "quilt_query.h").read_text(encoding="utf-8")
        self.assertIn("ProSurfaceQuiltGet", query)
        self.assertIn("ProQuiltIdGet", query)

    def test_native_growth_check_prevents_a_silent_noop_success(self):
        # The target area must strictly grow; an unchanged area stays a failure.
        source = QUILT_MERGE.read_text(encoding="utf-8")
        self.assertIn("target_before", source)
        self.assertIn("after.value > target_before.value + 1e-6", source)

    def test_driver_declares_merge_case(self):
        driver = DRIVER.read_text(encoding="utf-8")
        self.assertIn('"merge"', driver)
        self.assertRegex(driver, r"(?s)CASES = \([^)]*\"merge\"")


if __name__ == "__main__":
    unittest.main()
