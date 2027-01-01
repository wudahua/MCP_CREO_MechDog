"""Offline unit tests for v0.120.0 native gaps:
1. Multi-loop & overlapping region_anchors (including exc_chassis_frame n3/n4 coordinates).
2. Pure-surface baseline.quilts native direct export without source_inspection patch.
3. inspection.inertia fallback for direct async geometry_verified without mass_properties.
"""

from __future__ import annotations

import copy
import math
import unittest

from creo_mechdog.crosscad.analysis_doc import (
    build_creo_analysis_doc,
    validate_creo_analysis_doc,
    verify_embedded_baseline_from_job_result,
)
from creo_mechdog.crosscad.baseline import extract_creo_measurement
from creo_mechdog.crosscad.compiler import CrossCADCompilationError, compile_sw_graph
from creo_mechdog.crosscad.exporter import build_creo_external_baseline, normalize_creo_ir_source
from creo_mechdog.crosscad.regions import profile_has_overlapping_regions, select_regions

# Exact frame & profile of exc_chassis_frame n3/n4 (SI meters).
FRAME_N3 = {
    "origin": [0.0, -0.9, 0.0],
    "xdir": [0.0, 0.0, -1.0],
    "ydir": [1.0, 0.0, 0.0],
}
FRAME_N3_TUPLE = ([0.0, -900.0, 0.0], [0.0, 0.0, -1.0], [1.0, 0.0, 0.0])

PROFILE_N3 = [
    {"kind": "circle", "cx": -0.61, "cy": 0.0, "diameter": 3.938800859, "eid": "e3"},
    {"kind": "line", "x1": 0.0, "y1": -1.45, "x2": 0.0, "y2": 1.45, "eid": "e4"},
    {"kind": "line", "x1": 0.0, "y1": 1.45, "x2": -0.4, "y2": 1.45, "eid": "e5"},
    {"kind": "line", "x1": -0.4, "y1": 1.45, "x2": -0.61, "y2": 0.0, "eid": "e6"},
    {"kind": "line", "x1": -0.61, "y1": 0.0, "x2": -0.4, "y2": -1.45, "eid": "e7"},
    {"kind": "line", "x1": -0.4, "y1": -1.45, "x2": 0.0, "y2": -1.45, "eid": "e8"},
]

XY_FRAME = {"origin": [0.0, 0.0, 0.0], "xdir": [1.0, 0.0, 0.0], "ydir": [0.0, 1.0, 0.0]}
XY_TUPLE = ([0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0])


def _rect_lines(x0: float, y0: float, x1: float, y1: float) -> list[dict]:
    return [
        {"kind": "line", "x1": x0, "y1": y0, "x2": x1, "y2": y0},
        {"kind": "line", "x1": x1, "y1": y0, "x2": x1, "y2": y1},
        {"kind": "line", "x1": x1, "y1": y1, "x2": x0, "y2": y1},
        {"kind": "line", "x1": x0, "y1": y1, "x2": x0, "y2": y0},
    ]


def _p3_from_p2(p2_m: list[float], frame: dict) -> list[float]:
    o, u, v = frame["origin"], frame["xdir"], frame["ydir"]
    return [o[i] + p2_m[0] * u[i] + p2_m[1] * v[i] for i in range(3)]


def _wrap_ir(nodes: list[dict]) -> dict:
    return {
        "schema_version": "crosscad-ir/1.1",
        "source_cad": "creo",
        "units": "meters",
        "nodes": nodes,
    }


class MultiLoopRegionTests(unittest.TestCase):
    def test_chassis_frame_n3_ring_and_pentagon_and_order_invariance(self) -> None:
        # Interior point of annular ring (left of pentagon vertex -0.61, inside circle radius ~1.969)
        ring_p2 = [-1.5, 0.0]
        pent_p2 = [-0.25, 0.0]
        ring_anchor = {
            "point_2d": ring_p2,
            "point_3d": _p3_from_p2(ring_p2, FRAME_N3),
            "sketch_frame": FRAME_N3,
            "excluded_regions": [{"point_2d": pent_p2, "point_3d": _p3_from_p2(pent_p2, FRAME_N3)}],
        }
        ring_a = select_regions(PROFILE_N3, [ring_anchor], FRAME_N3_TUPLE)
        # Reversed entity order (pentagon first, circle last) must yield identical primitives.
        ring_b = select_regions(list(reversed(PROFILE_N3)), [ring_anchor], FRAME_N3_TUPLE)
        self.assertEqual(ring_a, ring_b)
        self.assertEqual(sum(1 for e in ring_a if e["kind"] == "circle"), 1)
        self.assertEqual(sum(1 for e in ring_a if e["kind"] == "line"), 5)

        # Selecting the inner pentagon alone yields only the 5 polygon edges.
        pent_anchor = {"point_2d": pent_p2, "point_3d": _p3_from_p2(pent_p2, FRAME_N3)}
        pent_a = select_regions(PROFILE_N3, [pent_anchor], FRAME_N3_TUPLE)
        pent_b = select_regions(list(reversed(PROFILE_N3)), [pent_anchor], FRAME_N3_TUPLE)
        self.assertEqual(pent_a, pent_b)
        self.assertEqual(len(pent_a), 5)
        self.assertTrue(all(e["kind"] == "line" for e in pent_a))

    def test_overlapping_rectangles_select_left_overlap_union_and_swap(self) -> None:
        prof = _rect_lines(0.0, 0.0, 0.02, 0.01) + _rect_lines(0.01, 0.0, 0.03, 0.01)
        self.assertTrue(profile_has_overlapping_regions(prof))

        left_only = select_regions(prof, [{"point_2d": [0.005, 0.005]}], XY_TUPLE)
        overlap_only = select_regions(prof, [{"point_2d": [0.015, 0.005]}], XY_TUPLE)
        union_all = select_regions(
            prof,
            [
                {"point_2d": [0.005, 0.005]},
                {"point_2d": [0.015, 0.005]},
                {"point_2d": [0.025, 0.005]},
            ],
            XY_TUPLE,
        )
        union_swapped = select_regions(
            list(reversed(prof)),
            [
                {"point_2d": [0.025, 0.005]},
                {"point_2d": [0.005, 0.005]},
                {"point_2d": [0.015, 0.005]},
            ],
            XY_TUPLE,
        )
        self.assertEqual(len(left_only), 4)
        self.assertEqual(len(overlap_only), 4)
        self.assertEqual(union_all, union_swapped)
        # All internal dividing lines at x=0.01 and x=0.02 cancel cleanly.
        self.assertFalse(any(e["x1"] == e["x2"] == 0.01 for e in union_all))
        self.assertFalse(any(e["x1"] == e["x2"] == 0.02 for e in union_all))

    def test_negative_boundary_missing_offplane_duplicate_and_conflict(self) -> None:
        # 1. Boundary vertex (-0.61, 0) on pentagon must be rejected
        with self.assertRaisesRegex(ValueError, "boundary"):
            select_regions(PROFILE_N3, [{"point_2d": [-0.61, 0.0]}], FRAME_N3_TUPLE)

        # 2. Point on outer circle boundary must be rejected
        r = 3.938800859 / 2.0
        with self.assertRaisesRegex(ValueError, "boundary"):
            select_regions(PROFILE_N3, [{"point_2d": [-0.61 - r, 0.0]}], FRAME_N3_TUPLE)

        # 3. Point outside all loops
        with self.assertRaisesRegex(ValueError, "zero or multiple"):
            select_regions(PROFILE_N3, [{"point_2d": [-5.0, 0.0]}], FRAME_N3_TUPLE)

        # 4. Off-plane 3D point
        with self.assertRaisesRegex(ValueError, "off-plane"):
            select_regions(PROFILE_N3, [{"point_3d": [-1.5, -0.85, 0.0]}], FRAME_N3_TUPLE)

        # 5. point_2d and point_3d disagree
        with self.assertRaisesRegex(ValueError, "disagree"):
            select_regions(
                PROFILE_N3,
                [{"point_2d": [-1.5, 0.0], "point_3d": _p3_from_p2([-0.25, 0.0], FRAME_N3)}],
                FRAME_N3_TUPLE,
            )

        # 6. sketch_frame mismatch
        bad_frame = copy.deepcopy(FRAME_N3)
        bad_frame["origin"] = [0.0, 0.0, 0.0]
        with self.assertRaisesRegex(ValueError, "sketch_frame"):
            select_regions(
                PROFILE_N3,
                [{"point_2d": [-1.5, 0.0], "sketch_frame": bad_frame}],
                FRAME_N3_TUPLE,
            )

        # 7. Duplicate interior anchor selecting same cell
        with self.assertRaisesRegex(ValueError, "repeated"):
            select_regions(
                PROFILE_N3,
                [{"point_2d": [-1.5, 0.0]}, {"point_2d": [-1.8, 0.0]}],
                FRAME_N3_TUPLE,
            )

        # 8. Conflicting excluded_regions
        with self.assertRaisesRegex(ValueError, "conflicts"):
            select_regions(
                PROFILE_N3,
                [
                    {
                        "point_2d": [-1.5, 0.0],
                        "excluded_regions": [{"point_2d": [-1.8, 0.0]}],
                    }
                ],
                FRAME_N3_TUPLE,
            )

        # 9. Empty anchors
        with self.assertRaises(ValueError):
            select_regions(PROFILE_N3, [], FRAME_N3_TUPLE)

        # 10. Compiler rejects overlapping sketch lacking region_anchors
        overlap_graph = _wrap_ir(
            [
                {
                    "id": "n1",
                    "type": "sketch",
                    "ref": {"datum": "front", "offset": 0.0},
                    "frame": XY_FRAME,
                    "profile": _rect_lines(0.0, 0.0, 0.02, 0.01)
                    + _rect_lines(0.01, 0.0, 0.03, 0.01),
                },
                {
                    "id": "n2",
                    "type": "extrude",
                    "sketch": "n1",
                    "operation": "boss",
                    "end": "blind",
                    "depth": 0.01,
                },
            ]
        )
        with self.assertRaises(CrossCADCompilationError) as ctx:
            compile_sw_graph(overlap_graph)
        self.assertEqual(ctx.exception.code, "CROSSCAD_GAP_REJECTED")
        self.assertIn("region_anchors", ctx.exception.gaps[0]["message"])

        # 11. Nested/overlapping circles with ambiguous legacy SW anchor -> rejected
        nested_circles_graph = _wrap_ir(
            [
                {
                    "id": "n1",
                    "type": "sketch",
                    "ref": {"datum": "front", "offset": 0.0},
                    "frame": XY_FRAME,
                    "profile": [
                        {"kind": "circle", "cx": 0.0, "cy": 0.0, "radius": 0.02},
                        {"kind": "circle", "cx": 0.0, "cy": 0.0, "radius": 0.01},
                    ],
                },
                {
                    "id": "n2",
                    "type": "extrude",
                    "sketch": "n1",
                    "operation": "boss",
                    "end": "blind",
                    "depth": 0.01,
                    "region_anchors": [
                        {
                            "center": [0.02, 0.0, 0.0],
                            "edge_count": 1,
                            "perimeter": math.tau * 0.02,
                        }
                    ],
                },
            ]
        )
        with self.assertRaises(CrossCADCompilationError):
            compile_sw_graph(nested_circles_graph)

        # 12. Ambiguous multi-solution interior anchor (mocked two overlapping cells -> rejected)
        from unittest import mock

        from creo_mechdog.crosscad import regions as _regions_mod

        orig_analyze = _regions_mod._analyze_components
        cells_one, faces_one, ov_one = orig_analyze(_rect_lines(0.0, 0.0, 0.01, 0.01))
        with mock.patch.object(
            _regions_mod,
            "_analyze_components",
            return_value=(cells_one + cells_one, faces_one + faces_one, ov_one),
        ):
            with self.assertRaisesRegex(ValueError, "zero or multiple"):
                select_regions(
                    _rect_lines(0.0, 0.0, 0.01, 0.01),
                    [{"point_2d": [0.005, 0.005]}],
                    XY_TUPLE,
                )

    def test_overlapping_circle_and_rectangle_with_order_invariance(self) -> None:
        # Circle centered at (0,0) r=10mm sliced cleanly by rectangle [0,-15]..[20,15]mm
        prof = [
            {"kind": "circle", "cx": 0.0, "cy": 0.0, "radius": 0.01},
            *_rect_lines(0.0, -0.015, 0.02, 0.015),
        ]
        self.assertTrue(profile_has_overlapping_regions(prof))
        left_semi = select_regions(prof, [{"point_2d": [-0.005, 0.0]}], XY_TUPLE)
        left_semi_swapped = select_regions(
            list(reversed(prof)), [{"point_2d": [-0.005, 0.0]}], XY_TUPLE
        )
        self.assertEqual(left_semi, left_semi_swapped)
        self.assertEqual(sum(1 for e in left_semi if e["kind"] == "arc"), 1)
        self.assertEqual(sum(1 for e in left_semi if e["kind"] == "line"), 1)

    def test_exporter_converts_native_region_anchors_to_si(self) -> None:
        raw = {
            "exporter": "creo_mechdog.export_ir_source",
            "exporter_version": "1.3.0",
            "source_model_name": "ring_part",
            "creo_release_numeric": 42,
            "baseline": {"volume_mm3": 1000.0, "surface_area_mm2": 600.0},
            "features": [
                {
                    "feat_id": 40,
                    "feat_name": "EXT_RING",
                    "feat_type_name": "PRO_FEAT_PROTRUSION",
                    "suppressed": False,
                    "section": {
                        "frame": {
                            "origin_mm": [0.0, 0.0, 0.0],
                            "xdir": [1.0, 0.0, 0.0],
                            "ydir": [0.0, 1.0, 0.0],
                            "zdir": [0.0, 0.0, 1.0],
                        },
                        "entities": [
                            {
                                "id": 1,
                                "kind": "circle",
                                "center_2d_mm": [0.0, 0.0],
                                "radius_mm": 20.0,
                            },
                            {
                                "id": 2,
                                "kind": "circle",
                                "center_2d_mm": [0.0, 0.0],
                                "radius_mm": 10.0,
                            },
                        ],
                        "region_anchors": [
                            {
                                "point_2d_mm": [15.0, 0.0],
                                "point_3d_mm": [15.0, 0.0, 0.0],
                                "boundary_clearance_mm": 5.0,
                                "outer_edge_count": 1,
                                "outer_perimeter_mm": 2.0 * math.pi * 20.0,
                                "area_mm2": math.pi * 300.0,
                                "excluded_regions": [
                                    {
                                        "point_2d_mm": [0.0, 0.0],
                                        "point_3d_mm": [0.0, 0.0, 0.0],
                                        "boundary_clearance_mm": 10.0,
                                        "edge_count": 1,
                                        "perimeter_mm": 2.0 * math.pi * 10.0,
                                        "area_mm2": math.pi * 100.0,
                                    }
                                ],
                            }
                        ],
                    },
                    "extrude": {
                        "depth_from_type": 0,
                        "depth_to_type": 1,
                        "depth_to_value_mm": 10.0,
                        "is_surface": False,
                        "is_cut": False,
                    },
                }
            ],
        }
        res = normalize_creo_ir_source(raw)
        self.assertTrue(res.ok, res.gaps)
        ext = res.graph["nodes"][-1]
        self.assertEqual(ext["type"], "extrude")
        self.assertEqual(len(ext["region_anchors"]), 1)
        anc = ext["region_anchors"][0]
        self.assertEqual(anc["point_2d"], [0.015, 0.0])
        self.assertEqual(anc["point_3d"], [0.015, 0.0, 0.0])
        self.assertEqual(len(anc["excluded_regions"]), 1)
        self.assertEqual(anc["excluded_regions"][0]["point_2d"], [0.0, 0.0])
        # Region evidence is exportable, but cannot be lowered safely.
        with self.assertRaises(CrossCADCompilationError) as caught:
            compile_sw_graph(res.graph)
        self.assertEqual(caught.exception.code, "CROSSCAD_GAP_REJECTED")
        self.assertFalse(caught.exception.payload["native_called"])


class PureSurfaceQuiltsNativeTests(unittest.TestCase):
    def test_pure_surface_native_quilts_without_source_inspection_patch(self) -> None:
        area_mm2 = 2.0 * math.pi * 10.0 * 30.0  # 600*pi
        raw = {
            "exporter": "creo_mechdog.export_ir_source",
            "exporter_version": "1.3.0",
            "source_model_name": "srf_cyl_native",
            "creo_release_numeric": 42,
            "baseline": {
                "volume_mm3": None,
                "surface_area_mm2": area_mm2,
                "surface_area_source": "creo_quilts",
                "center_of_volume_mm": None,
                "inertia": None,
                "bbox_mm": {
                    "min_mm": [-10.0, -10.0, 0.0],
                    "max_mm": [10.0, 10.0, 30.0],
                    "basis": "creo_quilt_bbox",
                },
                "quilts": [
                    {
                        "quilt_id": 12,
                        "name": "REV_SRF",
                        "face_count": 1,
                        "closed": False,
                        "area_mm2": area_mm2,
                        "bbox_mm": [[-10.0, -10.0, 0.0], [10.0, 10.0, 30.0]],
                    }
                ],
                "quilt_summary": {
                    "quilt_count": 1,
                    "total_face_count": 1,
                    "area_mm2": area_mm2,
                    "all_open": True,
                    "any_closed": False,
                },
                "topology": {
                    "solid_bodies": 0,
                    "faces": 0,
                    "edges": 0,
                    "vertices": 0,
                    "quilts": 1,
                    "quilt_faces": 1,
                    "face_types": {},
                },
            },
            "features": [
                {
                    "feat_id": 40,
                    "feat_name": "REV_SRF",
                    "feat_type_name": "PRO_FEAT_PROTRUSION",
                    "suppressed": False,
                    "section": {
                        "frame": {
                            "origin_mm": [0.0, 0.0, 0.0],
                            "xdir": [1.0, 0.0, 0.0],
                            "ydir": [0.0, 1.0, 0.0],
                            "zdir": [0.0, 0.0, 1.0],
                        },
                        "entities": [
                            {
                                "id": 1,
                                "kind": "line",
                                "end1_2d_mm": [10.0, 0.0],
                                "end2_2d_mm": [10.0, 30.0],
                            },
                            {
                                "id": 2,
                                "kind": "centerline",
                                "is_construction": True,
                                "end1_2d_mm": [0.0, -5.0],
                                "end2_2d_mm": [0.0, 35.0],
                            },
                        ],
                    },
                    "revolve": {
                        "angle_from_type": 0,
                        "angle_to_type": 1,
                        "angle_to_val_deg": 360.0,
                        "is_surface": True,
                        "is_cut": False,
                    },
                }
            ],
        }
        ext_b = build_creo_external_baseline(raw)
        self.assertAlmostEqual(ext_b["surface_area_m2"], area_mm2 * 1e-6, places=12)
        self.assertEqual(ext_b["surface_area_source"], "creo_quilts")
        self.assertEqual(ext_b["topology"]["quilts"], 1)

        # Crucially: source_inspection=None!
        doc = build_creo_analysis_doc(raw, source_inspection=None)
        root_doc = doc["payload"]["documents"][doc["payload"]["root"]]
        self.assertEqual(root_doc["geometry_kind"], "surface")
        self.assertEqual(root_doc["baseline"]["baseline_source"], "native_export_ir_source_quilts")
        vrep = validate_creo_analysis_doc(doc, run_compile_preflight=True)
        self.assertTrue(vrep["ok"], vrep)

        analysis_meta = {
            "analysis_root": doc["payload"]["root"],
            "analysis_root_kind": root_doc["kind"],
            "analysis_geometry_kind": root_doc["geometry_kind"],
            "baseline": root_doc["baseline"],
            "checks": root_doc["checks"],
        }
        job_res = {
            "job_id": "a" * 32,
            "model_id": "b" * 32,
            "revision": 1,
            "status": "succeeded",
            "result": {
                "success": True,
                "saved_file_reloaded_and_verified": True,
                "inspection": {
                    "healthy": True,
                    "has_solid": False,
                    "quilts": [
                        {
                            "quilt_id": 12,
                            "face_count": 1,
                            "closed": False,
                            "area_mm2": area_mm2,
                            "bbox_mm": [[-10.0, -10.0, 0.0], [10.0, 10.0, 30.0]],
                        }
                    ],
                },
            },
        }
        ver = verify_embedded_baseline_from_job_result(analysis_meta, job_res)
        self.assertEqual(ver["status"], "geometry_verified", ver)
        self.assertEqual(ver["metrics_summary"]["volume"], "NOT_APPLICABLE")


class InspectionInertiaFallbackTests(unittest.TestCase):
    def test_extract_creo_measurement_falls_back_to_inspection_inertia(self) -> None:
        tensor_mm5 = [
            [1000.0, 0.0, 0.0],
            [0.0, 2000.0, 0.0],
            [0.0, 0.0, 3000.0],
        ]
        insp = {
            "healthy": True,
            "has_solid": True,
            "volume_mm3": 80000.0,
            "total_surface_area_mm2": 13200.0,
            "center_of_gravity": [0.0, 0.0, 10.0],
            "bounding_box_mm": {"min": [-40.0, -25.0, 0.0], "max": [40.0, 25.0, 20.0]},
            "inertia": {
                "unit": "mm^5",
                "source": "unit_density_geometric",
                "about_cg": {"tensor": tensor_mm5},
                "principal_moments": [1000.0, 2000.0, 3000.0],
                "principal_axes": [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]],
            },
        }
        meas = extract_creo_measurement({}, insp)
        self.assertIsNotNone(meas.principal_moments_m5)
        self.assertAlmostEqual(meas.principal_moments_m5[0], 1000.0 * 1e-15, places=24)

    def test_async_job_receipt_with_inspection_inertia_reaches_geometry_verified(self) -> None:
        tensor_mm5 = [
            [1.66666667e7, 0.0, 0.0],
            [0.0, 4.26666667e7, 0.0],
            [0.0, 0.0, 5.4e7],
        ]
        analysis_meta = {
            "analysis_root": "part",
            "analysis_root_kind": "part",
            "analysis_geometry_kind": "solid",
            "baseline": {
                "volume_m3": 80000.0 * 1e-9,
                "surface_area_m2": 13200.0 * 1e-6,
                "cg_m": [0.0, 0.0, 0.01],
                "bbox": {
                    "min_m": [-0.04, -0.025, 0.0],
                    "max_m": [0.04, 0.025, 0.02],
                    "basis": "tessellated_solid_union",
                },
                "inertia_com_kg_m2": {
                    "Ixx": 1.66666667e7 * 1e-15,
                    "Iyy": 4.26666667e7 * 1e-15,
                    "Izz": 5.4e7 * 1e-15,
                    "Ixy": 0.0,
                    "Ixz": 0.0,
                    "Iyz": 0.0,
                },
            },
            "checks": [],
        }
        job_res = {
            "job_id": "1" * 32,
            "model_id": "2" * 32,
            "revision": 1,
            "status": "succeeded",
            "result": {
                "success": True,
                "saved_file_reloaded_and_verified": True,
                "inspection": {
                    "healthy": True,
                    "has_solid": True,
                    "volume_mm3": 80000.0,
                    "total_surface_area_mm2": 13200.0,
                    "center_of_gravity": [0.0, 0.0, 10.0],
                    "bounding_box_mm": {"min": [-40.0, -25.0, 0.0], "max": [40.0, 25.0, 20.0]},
                    "bounding_box_source": "tessellated_solid_union",
                    "inertia": {
                        "unit": "mm^5",
                        "source": "unit_density_geometric",
                        "about_cg": {"tensor": tensor_mm5},
                        "principal_moments": [1.66666667e7, 4.26666667e7, 5.4e7],
                        "principal_axes": [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]],
                    },
                },
            },
        }
        ver = verify_embedded_baseline_from_job_result(analysis_meta, job_res)
        self.assertEqual(ver["status"], "geometry_verified", ver)
        self.assertEqual(ver["metrics_summary"]["principal_inertia"], "PASS")


class PatternInferenceTests(unittest.TestCase):
    def test_head_axis_ref_circular_handles_trimmed_leader_aabb(self) -> None:
        from creo_mechdog.crosscad.exporter import _infer_pattern_from_centroids

        pat = {
            "head_axis_ref": {
                "feat_id": 284,
                "feat_name": "A_6",
                "origin_mm": [0.0, 0.0, 334.0],
                "direction": [0.0, 0.0, -1.0],
            },
            "member_centroids": [
                {"feat_id": 226, "centroid_mm": [-94.57648359585279, 8.5e-14, 111.5]},
                {"feat_id": 289, "centroid_mm": [116.40659829965796, 201.62214259126853, 119.0]},
                {"feat_id": 290, "centroid_mm": [116.40659829965797, -201.62214259126847, 119.0]},
            ],
        }
        inferred = _infer_pattern_from_centroids(pat)
        self.assertEqual(inferred, ("circular", {"axis": "z", "count": 3, "angle_deg": 360.0}))

    def test_vertex_centroid_preferred_over_drifting_aabb(self) -> None:
        from creo_mechdog.crosscad.exporter import _infer_pattern_from_centroids

        n = 28
        radius = 471.15
        members = []
        for k in range(n):
            theta = 2.0 * math.pi * k / n
            # Exact rotation-invariant vertex centroid on circle.
            vx = radius * math.cos(theta)
            vy = radius * math.sin(theta)
            # Drifting world AABB centroid that would fail radius tolerance.
            drift = 1.5 * math.sin(4.0 * theta)
            members.append(
                {
                    "feat_id": 84 + k,
                    "centroid_mm": [
                        (radius + drift) * math.cos(theta),
                        (radius + drift) * math.sin(theta),
                        0.0,
                    ],
                    "vertex_centroid_mm": [vx, vy, 0.0],
                }
            )
        inferred = _infer_pattern_from_centroids({"member_centroids": members})
        self.assertEqual(inferred, ("circular", {"axis": "z", "count": 28, "angle_deg": 360.0}))

    def test_linear_pattern_tolerates_single_clipped_end_member(self) -> None:
        from creo_mechdog.crosscad.exporter import _infer_pattern_from_centroids

        members = []
        for k in range(10):
            y = 1508.5 - 350.0 * k
            z = -162.5
            if k == 9:
                y += 0.697003919906
                z += 0.174453874338
            members.append({"feat_id": 2452 + k, "centroid_mm": [-1332.0, y, z]})
        inferred = _infer_pattern_from_centroids({"member_centroids": members})
        self.assertIsNotNone(inferred)
        kind, data = inferred
        self.assertEqual(kind, "linear")
        self.assertEqual(data["axis"], "y")
        self.assertEqual(data["count"], 10)
        self.assertTrue(data["flip"])
        self.assertAlmostEqual(data["spacing_m"], 0.35, places=9)

    def test_variable_pitch_and_large_outlier_fail_closed(self) -> None:
        from creo_mechdog.crosscad.exporter import _infer_pattern_from_centroids

        # Two mismatched steps (variable-pitch/table pattern) must not infer linear.
        var_pitch = [
            {"feat_id": i, "centroid_mm": [0.0, y, 0.0]}
            for i, y in enumerate([0.0, 100.0, 200.0, 315.0, 415.0, 535.0])
        ]
        self.assertIsNone(_infer_pattern_from_centroids({"member_centroids": var_pitch}))

        # Single outlier exceeding min(5.0, 0.25*dist) must fail closed.
        big_outlier = [
            {"feat_id": i, "centroid_mm": [0.0, 100.0 * i + (12.0 if i == 5 else 0.0), 0.0]}
            for i in range(6)
        ]
        self.assertIsNone(_infer_pattern_from_centroids({"member_centroids": big_outlier}))


class HoleCylinderCheckGenerationTests(unittest.TestCase):
    def test_region_anchors_cut_skips_hole_cylinder_and_emits_region_selection(self) -> None:
        from creo_mechdog.crosscad.analysis_doc import _build_local_checks

        graph = _wrap_ir(
            [
                {
                    "id": "n1",
                    "type": "sketch",
                    "frame": XY_FRAME,
                    "profile": _rect_lines(-0.05, -0.05, 0.05, 0.05),
                },
                {"id": "n2", "type": "extrude", "sketch": "n1", "operation": "boss", "depth": 0.02},
                {"id": "n3", "type": "sketch", "frame": FRAME_N3, "profile": PROFILE_N3},
                {
                    "id": "n4",
                    "type": "extrude",
                    "sketch": "n3",
                    "operation": "cut",
                    "end": "through_all",
                    "region_anchors": [
                        {
                            "point_2d": [-1.5, 0.0],
                            "point_3d": _p3_from_p2([-1.5, 0.0], FRAME_N3),
                            "excluded_regions": [{"point_2d": [-0.25, 0.0]}],
                            "area_m2": 10.72,
                        }
                    ],
                },
            ]
        )
        baseline = {
            "bbox": {"min_m": [-1.95, -2.667, -0.237], "max_m": [1.95, 2.467, 0.948]},
        }
        checks = _build_local_checks(graph, baseline, [])
        ids = [c["check_id"] for c in checks]
        self.assertIn("n4_region_selection", ids)
        self.assertNotIn("n4_e3_hole", ids)

    def test_min_span_mm_only_for_single_slab_primary_axis(self) -> None:
        from creo_mechdog.crosscad.analysis_doc import _build_local_checks

        hole_sketch = {
            "id": "n5",
            "type": "sketch",
            "frame": XY_FRAME,
            "profile": [{"kind": "circle", "cx": 0.0, "cy": 0.0, "diameter": 0.01, "eid": "e3"}],
        }
        base_nodes = [
            {
                "id": "n1",
                "type": "sketch",
                "frame": XY_FRAME,
                "profile": _rect_lines(-0.04, -0.025, 0.04, 0.025),
            },
            {"id": "n2", "type": "extrude", "sketch": "n1", "operation": "boss", "depth": 0.02},
        ]
        # Single-slab plate -> min_span_mm IS emitted along Z.
        single_checks = _build_local_checks(
            _wrap_ir(
                base_nodes
                + [
                    hole_sketch,
                    {
                        "id": "n6",
                        "type": "extrude",
                        "sketch": "n5",
                        "operation": "cut",
                        "end": "through_all",
                    },
                ]
            ),
            {"bbox": {"min_m": [-0.04, -0.025, 0.0], "max_m": [0.04, 0.025, 0.02]}},
            [],
        )
        single_hole = next(c for c in single_checks if c["check_id"] == "n6_e3_hole")
        self.assertAlmostEqual(single_hole["expected"]["min_span_mm"], 20.0, places=6)

        # Multi-feature framed part -> min_span_mm is NOT emitted (center/radius/axis still checked).
        multi_checks = _build_local_checks(
            _wrap_ir(
                base_nodes
                + [
                    {
                        "id": "n3",
                        "type": "sketch",
                        "frame": XY_FRAME,
                        "profile": _rect_lines(-0.01, -0.01, 0.01, 0.01),
                    },
                    {
                        "id": "n4",
                        "type": "extrude",
                        "sketch": "n3",
                        "operation": "boss",
                        "depth": 0.03,
                    },
                    hole_sketch,
                    {
                        "id": "n6",
                        "type": "extrude",
                        "sketch": "n5",
                        "operation": "cut",
                        "end": "through_all",
                    },
                ]
            ),
            {"bbox": {"min_m": [-0.04, -0.025, 0.0], "max_m": [0.04, 0.025, 0.05]}},
            [],
        )
        multi_hole = next(c for c in multi_checks if c["check_id"] == "n6_e3_hole")
        self.assertNotIn("min_span_mm", multi_hole["expected"])
        self.assertAlmostEqual(multi_hole["expected"]["radius_mm"], 5.0, places=6)


if __name__ == "__main__":
    unittest.main()
