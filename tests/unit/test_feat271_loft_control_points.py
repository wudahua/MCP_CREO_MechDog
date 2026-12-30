"""FEAT-271 control point contract, including refusal before a public job."""

import inspect
import unittest

from creo_mechdog.schema import validate_operations
from creo_mechdog.server import creo_surface_loft
from creo_mechdog.surface_ops import SurfaceLoftOp, validate_loft_control_probe
from tools.live_tests.test_feat271_loft_control_points import LOFT, cases, groups


class LoftControls(unittest.TestCase):
    def reject(self, points, code):
        with self.assertRaisesRegex(ValueError, "LOFT_CP_" + code):
            validate_loft_control_probe(SurfaceLoftOp(**LOFT), points)

    def test_ordered_groups_cover_each_section(self):
        validate_loft_control_probe(SurfaceLoftOp(**LOFT), groups())
        loft = SurfaceLoftOp(**{**LOFT, "sections": ["a", "b", "c"], "interpolation": "smooth"})
        points = groups()
        for group in points:
            group.append({**group[0], "section": 2, "xyz": [group[0]["xyz"][0], 0, 40]})
        validate_loft_control_probe(loft, points)
        self.reject(points, "COUNT")
        self.reject([], "COUNT")
        self.reject([[]], "COUNT")
        self.reject([groups()[0], groups()[1][:1]], "COUNT")

    def test_live_inputs_and_public_refusal(self):
        for code, points in cases():
            with self.subTest(code=code):
                # Actual line length and mapping require the native model.
                if code == "LOFT_CP_COUNT" and not points:
                    code = "LOFT_CP_ROUTE"
                elif code == "LOFT_CP_MAPPING" and points[1][1]["xyz"] == points[1][0]["xyz"]:
                    code = "LOFT_CP_AMBIGUOUS"
                elif code in ("SURFACE_LOFT_EXTRACT_UNSUPPORTED", "LOFT_CP_MAPPING"):
                    code = "LOFT_CP_BINDING_UNVERIFIED"
                with self.assertRaisesRegex(ValueError, code):
                    validate_operations([{**LOFT, "control_points": points}])

    def test_strict_numbers_and_section_order(self):
        for key, value, code in [
            ("t", True, "RANGE"),
            ("t", float("nan"), "RANGE"),
            ("t", -0.1, "RANGE"),
            ("xyz", [0, 0, float("inf")], "RANGE"),
            ("xyz", [0, 0], "RANGE"),
            ("section", False, "SECTION"),
            ("section", -1, "SECTION"),
            ("weight", 1, "FORMAT"),
        ]:
            with self.subTest(key=key, value=value):
                points = groups()
                points[0][0][key] = value
                self.reject(points, code)
        self.reject([groups()[0][::-1]], "SECTION")
        self.reject([[groups()[0][0]] * 2], "SECTION")

    def test_duplicate_coincident_and_twisted(self):
        for i, xyz, code in [
            (0, [10, 0, 0], "DUPLICATE"),
            (1, [10, 0, 20], "DUPLICATE"),
            (1, [30, 0, 0], "AMBIGUOUS"),
            (1, [5, 0, 20], "AMBIGUOUS"),
            (0, [30, 1, 0], "AMBIGUOUS"),
        ]:
            points = groups()
            points[1][i]["xyz"] = xyz
            self.reject(points, code)

    def test_stretch_uses_existing_condition_only(self):
        for stretch in (0.01, 5, 0, 5.1):
            op = {
                **LOFT,
                "sections": [{"kind": "edge", "id": 1}, "cp_b"],
                "boundary_conditions": [
                    {"boundary": "first_section", "condition": "tangent", "stretch": stretch}
                ],
            }
            if 0 < stretch <= 5:
                validate_loft_control_probe(SurfaceLoftOp(**op), groups())
            else:
                with self.assertRaisesRegex(ValueError, "stretch"):
                    SurfaceLoftOp(**op)
        for condition in ("normal", "curvature"):
            with self.assertRaisesRegex(ValueError, condition):
                SurfaceLoftOp(
                    **LOFT,
                    boundary_conditions=[{"boundary": "first_section", "condition": condition}],
                    control_points=groups(),
                )

    def test_restricted_public_schema_and_element_tree_refusal(self):
        self.assertIn("control_points", SurfaceLoftOp.model_json_schema()["properties"])
        self.assertIn("control_points", inspect.signature(creo_surface_loft).parameters)
        with self.assertRaisesRegex(ValueError, "LOFT_CP_BINDING_UNVERIFIED"):
            validate_operations(
                [{**LOFT, "accept_unverified_completion": True, "control_points": groups()}]
            )
        # Public {section, t} payload on element_tree must fail closed with LOFT_CP_ROUTE.
        with self.assertRaisesRegex(ValueError, "LOFT_CP_ROUTE"):
            validate_operations(
                [{**LOFT, "control_points": [[{"section": 0, "t": 0.5}, {"section": 1, "t": 0.5}]]}]
            )
