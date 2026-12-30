"""Small synthetic Creo readbacks. No live files, service or CAD dependency."""

import math
import unittest
from copy import deepcopy

from creo_mechdog.flange_evidence import check_flange_holes

DESIGN = dict(
    expected_xy_mm=[(10, 0)],
    origin_mm=(0, 0),
    diameter_mm=4,
    search_radius_mm=1.5,
    position_tol_mm=0.01,
    diameter_tol_mm=0.01,
    angle_tol_deg=0.01,
    radial_band_mm=(8, 12),
    z_limits_mm=(0, 5),
    clearance_offset_mm=1,
    witness_offsets_mm=[(3, 0), (-3, 0), (0, 3), (0, -3)],
)


def line(x, y, solid):
    return dict(
        point_mm=[x, y, -1],
        interval_origin_mm=[x, y, -1],
        on_boundary=False,
        ray_hits_mm=[1, 6] if solid else [],
        material_intervals_mm=[[1, 6]] if solid else [],
        material_intervals_world_mm=[dict(start_mm=[x, y, 0], end_mm=[x, y, 5])] if solid else [],
    )


def geometry(square):
    faces = []
    edges = []
    for z, cap in ((0, 1), (5, 2)):
        faces.append(
            dict(type=34, id=cap, origin=[0, 0, z], normal=[0, 0, 1], area_mm2=100, body_id=1)
        )
    vertices = [(8, -2), (12, -2), (12, 2), (8, 2)] if square else [(10, -2), (10, 2)]

    def edge(a, b, p, q, **extra):
        arc = bool(extra)
        mid = [(u + v) / 2 for u, v in zip(p, q)]
        if arc:
            mid[0] = 12 if b == 3 else 8
        edges.append(
            dict(
                id=20 + len(edges),
                type_name="arc" if arc else "line",
                type=3 if arc else 2,
                endpoints_mm=[p, q],
                midpoint_mm=mid,
                length_mm=2 * math.pi if arc else math.dist(p, q),
                adjacent_surfaces=[a, b],
                **extra,
            )
        )

    for i, p in enumerate(vertices):
        side = i + 3
        q = vertices[(i + 1) % len(vertices)]
        f = dict(body_id=1, id=side)
        if square:
            f.update(
                type=34,
                area_mm2=20,
                origin=[*p, 0],
                normal=[(q[1] - p[1]) / 4, (p[0] - q[0]) / 4, 0],
            )
        else:
            f.update(
                type=36,
                area_mm2=10 * math.pi,
                axis_start_mm=[10, 0, 0],
                axis_end_mm=[10, 0, 5],
                axis_span_mm=5,
                axis=[0, 0, 1],
                radius_mm=2,
            )
        faces.append(f)
        for z, cap in ((0, 1), (5, 2)):
            arc = dict(radius=2, origin=[10, 0, z], start_angle=0, end_angle=math.pi)
            extra = {} if square else dict(arc=arc, curve_radius_mm=2)
            edge(cap, side, [*p, z], [*q, z], **extra)
        edge(side, 3 + (i - 1) % len(vertices), [*p, 0], [*p, 5])
    return faces, edges


def evidence(square=False):
    faces, edges = geometry(square)
    key = dict(model_id="fixture", revision=1)
    digest = "1" * 64

    def page(section, items, start, end):
        total = len(items)
        info = dict(
            units="mm",
            units_query_code=0,
            healthy=True,
            has_solid=True,
            inspection_source="saved_reloaded",
            surface_areas_state="complete",
            counts=dict(surfaces=len(faces), edges=len(edges), bodies=1),
            length_unit=dict(query_code=0, scale_to_mm_known=True, scale_to_mm=1),
        )
        return dict(
            **key,
            part_sha256=digest,
            section=section,
            model_type="part",
            detail="full",
            status="ready",
            pending_job=None,
            last_job="build",
            inspection=info,
            snapshot=dict(source="saved_verified", revision=1, mutation_pending=False),
            offset=start,
            total_count=total,
            page_count=end - start,
            returned_count=end - start,
            complete=end == total,
            next_cursor=None if end == total else "next",
            data={section: items[start:end]},
        )

    rows = [line(10 + x, y, False) for x, y in [(0, 0), (1, 0), (-1, 0), (0, 1), (0, -1)]]
    rows.extend(line(10 + x, y, True) for x, y in DESIGN["witness_offsets_mm"])
    return dict(
        surface_pages=[page("surfaces", faces, 0, len(faces))],
        edge_pages=[page("edges", edges, 0, 3), page("edges", edges, 3, len(edges))],
        job=dict(
            **key,
            job_id="build",
            verify_mode="final_reload",
            status="succeeded",
            result=dict(
                sha256=digest,
                success=True,
                toolkit_code=0,
                delivery_complete=True,
                verify_mode="final_reload",
                saved_file_reloaded_and_verified=True,
            ),
        ),
        verified=dict(
            **key,
            sha256=digest,
            after_reload=True,
            probe_job_id="probe",
            lines=9,
            unchanged_after_queries=True,
        ),
        probe=dict(
            **key,
            job_id="probe",
            readonly=True,
            status="measured",
            query_code=0,
            units="mm",
            scale_to_mm=1,
            active_solid_surface_count=len(faces),
            direction=[0, 0, 1],
            results=rows,
        ),
    )


def check(data, **kwargs):
    return check_flange_holes(**data, **(DESIGN | kwargs))


class EvidenceTests(unittest.TestCase):
    def test_split_wall_and_unordered_pages(self):
        data = evidence()
        before = deepcopy(data)
        result = check(data)
        self.assertEqual(data, before)
        self.assertEqual(result["status"], "PASS")
        row = result["rows"][0]
        self.assertEqual(row["wall_ids"], [3, 4])
        self.assertEqual(row["rim_ids"], [[20, 23], [21, 24]])
        self.assertEqual(row["witnesses"], {"empty": 5, "solid": 4})
        data["edge_pages"].reverse()
        data["probe"]["results"].reverse()
        data["surface_pages"][0]["data"]["surfaces"].reverse()
        self.assertEqual(check(data), result)

    def test_square_is_a_positive_identification(self):
        data = evidence(True)
        r = check(data)
        self.assertEqual(r["status"], "FAIL")
        self.assertEqual(r["rows"][0]["issues"], ["WRONG_SHAPE"])
        self.assertEqual(r["rows"][0]["side_mm"], 4)
        data["edge_pages"][0]["data"]["edges"][0]["length_mm"] = 5
        self.assertEqual(check(data)["status"], "UNKNOWN")

    def test_missing_or_repeated_pages(self):
        data = evidence()
        page = data["edge_pages"].pop()
        self.assertEqual(check(data)["status"], "UNKNOWN")
        data["edge_pages"] += [page, page]
        self.assertEqual(check(data)["status"], "UNKNOWN")

    def test_snapshot_pagination_and_units(self):
        for field, bad in (
            ("offset", 4),
            ("model_id", "other"),
            ("part_sha256", "2" * 64),
            ("revision", True),
            ("last_job", "other"),
            ("complete", False),
            ("pending_job", "busy"),
            ("returned_count", 0),
        ):
            with self.subTest(field=field):
                data = evidence()
                data["edge_pages"][1][field] = bad
                self.assertEqual(check(data)["status"], "UNKNOWN")
        data = evidence()
        data["surface_pages"][0]["inspection"]["length_unit"]["scale_to_mm_known"] = False
        self.assertEqual(check(data)["reason"], "UNVERIFIED_UNITS")

    def test_duplicate_edge_id(self):
        data = evidence()
        data["edge_pages"][1]["data"]["edges"][0]["id"] = 20
        self.assertEqual(check(data)["reason"], "DUPLICATE_OR_INVALID_ID")

    def test_reject_mixed_saved_snapshots_and_mixed_bodies(self):
        data = evidence()
        for page in data["edge_pages"]:
            page["snapshot"]["saved_at"] = "2026-12-01T10:00:00Z"
        self.assertEqual(check(data)["reason"], "SNAPSHOT_MISMATCH")
        data = evidence()
        data["surface_pages"][0]["data"]["surfaces"][2]["body_id"] = 2
        self.assertEqual(check(data)["reason"], "MIXED_BODIES")

    def test_requires_successful_final_reload(self):
        for key, value in (
            ("verify_mode", "memory"),
            ("delivery_complete", False),
            ("saved_file_reloaded_and_verified", False),
            ("toolkit_code", False),
            ("sha256", "not-a-digest"),
        ):
            with self.subTest(key=key):
                data = evidence()
                data["job"]["result"][key] = value
                self.assertEqual(check(data)["reason"], "UNVERIFIED_SNAPSHOT")

    def test_insufficient_exterior_coverage(self):
        data = evidence()
        data["probe"]["results"].pop()
        data["verified"]["lines"] -= 1
        r = check(data, witness_offsets_mm=DESIGN["witness_offsets_mm"][:-1])
        self.assertEqual(r["status"], "UNKNOWN")
        self.assertEqual(r["rows"][0]["evidence_error"], "INSUFFICIENT_WITNESSES")

    def test_unmatched_site_still_needs_a_valid_probe_batch(self):
        data = evidence()
        # Move only the design site and its probes outside the matching radius.
        for row in data["probe"]["results"]:
            for p in [row["point_mm"], row["interval_origin_mm"]]:
                p[1] += 2
            for span in row["material_intervals_world_mm"]:
                for p in span.values():
                    p[1] += 2
        self.assertEqual(check(data, expected_xy_mm=[(10, 2)])["status"], "FAIL")
        data["probe"]["results"][-1] = data["probe"]["results"][-2]
        self.assertEqual(check(data, expected_xy_mm=[(10, 2)])["status"], "UNKNOWN")

    def test_invalid_evidence_is_not_a_design_failure(self):
        for key in ("surface_pages", "edge_pages", "probe", "job", "verified"):
            with self.subTest(key=key):
                data = evidence()
                data[key] = None
                self.assertEqual(check(data)["status"], "UNKNOWN")

    def test_boundary_witness_is_not_evidence_of_open_space(self):
        data = evidence()
        data["probe"]["results"][5] = line(12, 0, False)
        r = check(data, witness_offsets_mm=[(2, 0), *DESIGN["witness_offsets_mm"][1:]])
        self.assertEqual(r["status"], "UNKNOWN")
        self.assertEqual(r["rows"][0]["evidence_error"], "BOUNDARY_WITNESS")

    def test_bad_wall(self):
        for key, value in (
            ("axis", [1, 0, 0]),
            ("area_mm2", 10),
            ("radius_mm", math.nan),
            ("axis_end_mm", [10, 0, 4]),
            ("body_id", 2),
            ("type", 99),
        ):
            with self.subTest(key=key):
                data = evidence()
                data["surface_pages"][0]["data"]["surfaces"][2][key] = value
                self.assertEqual(check(data)["status"], "UNKNOWN")

    def test_open_or_overlapping_arcs(self):
        for key, value in (
            ("midpoint_mm", [8, 0, 0]),
            ("adjacent_surfaces", [1, 42]),
            ("endpoints_mm", [[10, -2, 0], [10, 1.9, 0]]),
            ("curve_radius_mm", 1.9),
        ):
            with self.subTest(key=key):
                data = evidence()
                data["edge_pages"][0]["data"]["edges"][0][key] = value
                self.assertEqual(check(data)["status"], "UNKNOWN")

    def test_probe_snapshot(self):
        for key, value in (
            ("job_id", "other"),
            ("readonly", False),
            ("units", "in"),
            ("active_solid_surface_count", 0),
            ("revision", 2),
            ("model_id", "old"),
        ):
            with self.subTest(key=key):
                data = evidence()
                data["probe"][key] = value
                self.assertEqual(check(data)["status"], "UNKNOWN")
        data = evidence()
        data["verified"]["unchanged_after_queries"] = False
        self.assertEqual(check(data)["reason"], "UNVERIFIED_SNAPSHOT")

    def test_interior_and_exterior_conflicts(self):
        for index, bad in [(0, line(10, 0, True)), (5, line(13, 0, False)), (5, line(7, 0, True))]:
            with self.subTest(index=index):
                data = evidence()
                data["probe"]["results"][index] = bad
                r = check(data)
                self.assertEqual(r["status"], "UNKNOWN")
                self.assertIn("evidence_error", r["rows"][0])

    def test_invalid_layout(self):
        for change in (
            dict(z_limits_mm=(5, 0)),
            dict(radial_band_mm=(9, 12)),
            dict(witness_offsets_mm=[(0, 0)]),
            dict(clearance_offset_mm=2),
            dict(witness_offsets_mm=1),
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                check(evidence(), **change)
