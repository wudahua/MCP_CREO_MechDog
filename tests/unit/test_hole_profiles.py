"""Design slot count, coaxial recesses and independent material witnesses."""

import math
import unittest
from copy import deepcopy

from creo_mechdog.flange_evidence import plan_flange_probes
from tests.unit.test_flange_evidence import DESIGN, check, evidence, line

OUTSIDE = [(5, 0), (-5, 0), (0, 5), (0, -5)]
WITNESSES = [(2.5, 0), (-2.5, 0), (3.5, 0), (-3.5, 0), *OUTSIDE]
STEPS = {0: [dict(diameter_mm=8, depth_mm=1), dict(diameter_mm=6, depth_mm=2)]}
SINK = {0: [dict(diameter_mm=8, angle_deg=90)]}


def profile_evidence(conical=False):
    data = evidence()
    faces = data["surface_pages"][0]["data"]["surfaces"]
    edges = sum([p["data"]["edges"] for p in data["edge_pages"]], [])
    raw = deepcopy(edges)
    edges.clear()
    for i, (bottom, top, radius, lo, hi) in enumerate(
        [(0, 3, 2, 1, 7), (3, 4, 3, 7, 8), (4, 5, 4, 8, 2)]
    ):
        if i:
            faces.append(
                dict(
                    id=lo,
                    body_id=1,
                    type=34,
                    normal=[0, 0, 1],
                    origin=[0, 0, bottom],
                    area_mm2=math.pi * (radius**2 - (radius - 1) ** 2),
                )
            )
        for half in (0, 1):
            side = 3 + half + i * 10
            face = dict(
                id=side,
                body_id=1,
                type=36,
                axis=[0, 0, 1],
                axis_start_mm=[10, 0, bottom],
                axis_end_mm=[10, 0, top],
                axis_span_mm=top - bottom,
                radius_mm=radius,
                area_mm2=math.pi * radius * (top - bottom),
            )
            if i:
                faces.append(face)
            else:
                faces[2 + half] = face
        for e in deepcopy(raw):
            e["id"] += 10 * i
            e["adjacent_surfaces"] = [
                {1: lo, 2: hi}.get(v, v + 10 * i) for v in e["adjacent_surfaces"]
            ]
            if "arc" in e:
                e["arc"]["radius"] = e["curve_radius_mm"] = radius
                e["arc"]["origin"][2] = bottom if e["arc"]["origin"][2] == 0 else top
                e["length_mm"] = math.pi * radius
            else:
                e["length_mm"] = top - bottom
            for p in [*e["endpoints_mm"], e["midpoint_mm"]]:
                p[:] = [
                    10 + (p[0] - 10) * radius / 2,
                    p[1] * radius / 2,
                    bottom + p[2] * (top - bottom) / 5,
                ]
            edges.append(e)
    if conical:
        # Replace both shoulders with a frustum from radius 2 at Z3 to 4 at Z5.
        faces = faces[:4] + [
            dict(id=i, body_id=1, type=37, area_mm2=3 * math.pi * math.sqrt(8)) for i in (23, 24)
        ]
        edges = [e for e in edges if e["id"] < 30 or e["id"] in (41, 42, 44, 45)]
        for e in edges:
            if 7 in e["adjacent_surfaces"]:
                side = e["adjacent_surfaces"][1]
                e["adjacent_surfaces"] = [side, side + 20]
            if e["id"] in (42, 45):
                sign = math.copysign(1, e["midpoint_mm"][1])
                e["endpoints_mm"][0] = [10, sign * 2, 3]
                e["midpoint_mm"] = [10, sign * 3, 4]
                e["length_mm"] = math.sqrt(8)
    for sec, rows in (("surfaces", faces), ("edges", edges)):
        page = data[sec[:-1] + "_pages"][0]
        data[sec[:-1] + "_pages"] = [page]
        page.update(
            total_count=len(rows),
            returned_count=len(rows),
            page_count=len(rows),
            data={sec: rows},
            complete=True,
            next_cursor=None,
        )
        page["inspection"]["counts"].update(surfaces=len(faces), edges=len(edges))
    data["probe"]["active_solid_surface_count"] = len(faces)
    samples = data["probe"]["results"][:5]
    for dx, dy in WITNESSES:
        ray = line(10 + dx, dy, True)
        z = {2.5: 3, 3.5: 4}.get(abs(dx), 5)
        if conical and abs(dx) in (2.5, 3.5):
            z += 0.5
        ray["ray_hits_mm"][1] = ray["material_intervals_mm"][0][1] = z + 1
        ray["material_intervals_world_mm"][0]["end_mm"][2] = z
        samples.append(ray)
    data["probe"]["results"] = samples
    data["verified"]["lines"] = len(samples)
    return data


def stepped(data, profiles=STEPS):
    return check(data, expected_steps=profiles, witness_offsets_mm=WITNESSES)


def mixed():
    # Keep the measured bore at +10, but require one at -10, with solid across that slot.
    data = evidence()
    samples = data["probe"]["results"]
    samples.extend(
        line(-10 + x, y, True) for x, y in [(0, 0), (1, 0), (-1, 0), (0, 1), (0, -1), *OUTSIDE]
    )
    data["verified"]["lines"] = len(samples)
    return data, dict(
        expected_xy_mm=[(-10, 0)],
        witness_offsets_mm=OUTSIDE,
        extra_witness_offsets_mm=DESIGN["witness_offsets_mm"],
    )


class ProfileTests(unittest.TestCase):
    def test_included_angle_from_rims(self):
        data = profile_evidence(conical=True)
        r = stepped(data, SINK)
        self.assertEqual(r["status"], "PASS")
        self.assertAlmostEqual(r["rows"][0]["steps"][0]["angle_deg"], 90)
        bad = stepped(data, {0: [dict(diameter_mm=8, angle_deg=100)]})
        self.assertEqual(bad["status"], "FAIL")
        self.assertEqual(bad["rows"][0]["issues"], ["SINK_ANGLE"])
        flat = stepped(data, {0: [dict(diameter_mm=8, depth_mm=2)]})
        self.assertEqual(flat["rows"][0]["issues"], ["WRONG_SEAT_TYPE"])

    def test_cone_must_have_two_sample_radii(self):
        data = profile_evidence(conical=True)
        del data["probe"]["results"][5:7]
        data["verified"]["lines"] -= 2
        r = check(data, expected_steps=SINK, witness_offsets_mm=WITNESSES[2:])
        self.assertEqual(r["status"], "UNKNOWN")
        self.assertEqual(r["rows"][0]["evidence_error"], "UNSAMPLED_SLOPE")

    def test_conflicting_cone_area_or_seam(self):
        data = profile_evidence(conical=True)
        data["surface_pages"][0]["data"]["surfaces"][-1]["area_mm2"] *= 2
        self.assertEqual(stepped(data, SINK)["reason"], "CONE_AREA_CONFLICT")
        data = profile_evidence(conical=True)
        data["edge_pages"][0]["data"]["edges"][-1]["length_mm"] = 2
        self.assertEqual(stepped(data, SINK)["reason"], "INVALID_SEAM")

    def test_equal_counts_do_not_hide_two_errors(self):
        data, design = mixed()
        result = check(data, **design)
        self.assertEqual(result["status"], "FAIL")
        self.assertIn("MISSING_HOLE", result["rows"][0]["issues"])
        self.assertEqual(result["extra_holes"][0]["issue"], "EXTRA_HOLE")

    def test_missing_requires_solid_on_all_lines(self):
        data, design = mixed()
        data["probe"]["results"][10] = line(-9, 0, False)
        result = check(data, **design)
        self.assertEqual(result["status"], "UNKNOWN")
        self.assertNotIn("MISSING_HOLE", result["rows"][0]["issues"])

    def test_extra_requires_exterior(self):
        data, design = mixed()
        data["probe"]["results"][5] = line(13, 0, False)
        result = check(data, **design)
        self.assertEqual(result["status"], "UNKNOWN")
        self.assertNotIn("issue", result["extra_holes"][0])

    def test_three_diameters_are_one_hole(self):
        data = profile_evidence()
        before = deepcopy(data)
        r = stepped(data)
        self.assertEqual(r["status"], "PASS")
        self.assertEqual(data, before)
        self.assertEqual(len(r["openings"]), 1)
        self.assertEqual(r["rows"][0]["witnesses"]["step_lines"], [2, 2])

    def test_only_inner_depth_wrong(self):
        expected = deepcopy(STEPS)
        expected[0][1]["depth_mm"] = 2.5
        r = stepped(profile_evidence(), expected)
        self.assertEqual(r["status"], "FAIL")
        self.assertEqual(r["rows"][0]["issues"], ["STEP_DEPTH"])
        self.assertEqual(r["rows"][0]["steps"][1]["depth_mm_error"], -0.5)

    def test_wrong_diameter_count_or_seat(self):
        data = profile_evidence()
        expected = deepcopy(STEPS)
        expected[0][0]["diameter_mm"] = 8.5
        self.assertEqual(stepped(data, expected)["rows"][0]["issues"], ["STEP_DIAMETER"])
        self.assertEqual(stepped(data, {})["rows"][0]["issues"], ["WRONG_STEP_COUNT"])
        r = stepped(data, {0: [dict(diameter_mm=8, angle_deg=90)]})
        self.assertIn("WRONG_SEAT_TYPE", r["rows"][0]["issues"])
        self.assertEqual(check(evidence(), expected_steps=STEPS)["status"], "FAIL")

    def test_bad_shoulder_area(self):
        data = profile_evidence()
        faces = data["surface_pages"][0]["data"]["surfaces"]
        next(f for f in faces if f["id"] == 7)["area_mm2"] += 1
        self.assertEqual(stepped(data)["reason"], "SHOULDER_CONFLICT")

    def test_unsupported_profile(self):
        for profiles in (
            {1: STEPS[0]},
            {0: STEPS[0][::-1]},
            {0: [dict(diameter_mm=8, depth_mm=6)]},
            {0: [dict(diameter_mm=8, angle_deg=180)]},
            {0: []},
            {0: [dict(diameter_mm=4, depth_mm=1)]},
        ):
            with self.subTest(profiles=profiles), self.assertRaises(ValueError):
                stepped(profile_evidence(), profiles)

    def test_depth_conflicts_with_ray(self):
        data = profile_evidence()
        data["probe"]["results"][5] = line(12.5, 0, True)
        self.assertEqual(stepped(data)["status"], "UNKNOWN")

    def test_no_inner_witnesses(self):
        data = profile_evidence()
        del data["probe"]["results"][5:7]
        data["verified"]["lines"] -= 2
        r = check(data, expected_steps=STEPS, witness_offsets_mm=WITNESSES[2:])
        self.assertEqual(r["status"], "UNKNOWN")
        self.assertEqual(r["rows"][0]["evidence_error"], "UNSAMPLED_STEP")

    def test_inclusive_tolerance(self):
        design = deepcopy(STEPS)
        design[0][0].update(depth_mm=1.1, diameter_mm=8.1)
        r = check(
            profile_evidence(),
            expected_steps=design,
            witness_offsets_mm=WITNESSES,
            diameter_tol_mm=0.1,
            depth_tol_mm=0.1,
        )
        self.assertEqual(r["status"], "PASS")

    def test_extra_without_evidence_cannot_be_confirmed(self):
        data, design = mixed()
        del data["probe"]["results"][:9]
        data["verified"]["lines"] -= 9
        self.assertEqual(check(data, **design)["status"], "UNKNOWN")

    def test_old_count_mode_still_reports_candidates(self):
        data, design = mixed()
        del data["probe"]["results"][:9]
        data["verified"]["lines"] -= 9
        del design["extra_witness_offsets_mm"]
        result = check(data, **design)
        self.assertEqual(result["status"], "FAIL")
        self.assertEqual(result["extra_indices"], [0])
        self.assertNotIn("MISSING_HOLE", result["rows"][0]["issues"])


def plan(data, **kwargs):
    return plan_flange_probes(
        data["surface_pages"], data["edge_pages"], job=data["job"], **(DESIGN | kwargs)
    )


class LayoutTests(unittest.TestCase):
    def test_discover_extra_center_without_probe_or_preselected_site(self):
        data, design = mixed()
        original = deepcopy(data)
        layout = plan(data, **design)
        self.assertEqual(data, original)
        self.assertEqual(layout["status"], "READY")
        self.assertEqual(layout["direction"], [0, 0, 1])
        self.assertEqual(layout["extra_centers_mm"], [[10, 0]])
        self.assertEqual(layout["part_sha256"], data["job"]["result"]["sha256"])
        self.assertCountEqual(layout["points"], [s["point_mm"] for s in data["probe"]["results"]])
        data["edge_pages"].reverse()
        self.assertEqual(plan(data, **design), layout)

    def test_incomplete_pages_or_stale_job_have_no_plan(self):
        for mutate in (
            lambda d: d["edge_pages"].pop(),
            lambda d: d["job"].update(verify_mode="none"),
            lambda d: d["surface_pages"][0].update(last_job="other"),
        ):
            data = evidence()
            mutate(data)
            result = plan(data)
            self.assertEqual(result["status"], "UNKNOWN")
            self.assertNotIn("points", result)

    def test_design_and_extra_positions_must_not_overlap(self):
        data, design = mixed()
        design["extra_witness_offsets_mm"] = [(-20, 0)]
        self.assertEqual(plan(data, **design)["reason"], "OVERLAPPING_WITNESSES")
        self.assertEqual(check(data, **design)["status"], "UNKNOWN")

    def test_invalid_extra_offsets(self):
        for bad in ([], 3, "abc", [(1, 0)], [(math.inf, 0)], [(1, 2), (1, 2)]):
            with self.subTest(offsets=bad), self.assertRaises(ValueError):
                plan(evidence(), extra_witness_offsets_mm=bad)

    def test_batch_limit_does_not_truncate_layout(self):
        offsets = [*OUTSIDE, *[(n, 2) for n in range(55)]]
        self.assertEqual(len(plan(evidence(), witness_offsets_mm=offsets)["points"]), 64)
        self.assertEqual(
            plan(evidence(), witness_offsets_mm=[*offsets, (60, 2)]),
            {"status": "UNKNOWN", "reason": "PROBE_LIMIT"},
        )

    def test_two_slots_cannot_share_one_candidate(self):
        self.assertEqual(
            plan(evidence(), expected_xy_mm=[(10, 0), (10, 0.5)])["reason"], "AMBIGUOUS_PATTERN"
        )
