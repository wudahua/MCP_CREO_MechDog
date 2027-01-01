"""Synthetic native feature receipts and guarded edit regressions."""

import unittest
from copy import deepcopy

from creo_mechdog.hole_edit_check import check_native_hole_edit


def snapshot(revision, pattern=False):
    size = 6 if revision == 1 else 7
    key = dict(model_id="sample", revision=revision)
    digest = str(revision) * 64
    job_id = f"job{revision}"
    stages = [
        dict(name="verify_model_" + s)
        for s in ("save", "erase", "reload", "reload_regenerate", "reload_inspect", "compare")
    ]
    pins = [dict(id=11, expected_owner=20, expected_symbol="d11", expected_value=6, value=7)]
    job = dict(
        **key,
        status="succeeded",
        readonly=False,
        verify_mode="final_reload",
        job_id=job_id,
        operations=[dict(op="set_dimensions", values=pins)],
        result=dict(
            sha256=digest,
            success=True,
            delivery_complete=True,
            toolkit_code=0,
            verify_mode="final_reload",
            saved_file_reloaded_and_verified=True,
            verify_stages=stages,
            operations=[
                dict(
                    op="set_dimensions",
                    succeeded=True,
                    execution_status="succeeded",
                    effect_status="committed",
                )
            ],
        ),
    )
    leader = dict(
        id=20,
        type=911,
        type_name="hole",
        name="seed",
        pattern_status=int(pattern),
        pattern_query_code=0,
        status=0,
        incomplete=False,
        parent_ids=[],
        parents_query_code=0,
        child_ids=[21] if pattern else [],
        children_query_code=0,
    )
    features = [leader]
    dimension = dict(
        id=11,
        feature_id=20,
        owner_feature_id=20,
        owner_feature_name="seed",
        owner_query_code=0,
        type=4,
        value=size,
        symbol="d11",
        editable=True,
        relation_driven=False,
        relation_query_code=0,
    )
    dims = [dimension, dict(dimension, id=12, type=9, symbol="d12", value=25)]
    if pattern:
        features.extend(
            [
                dict(
                    leader,
                    id=21,
                    pattern_status=2,
                    parent_ids=[20],
                    parents_query_code=0,
                    child_ids=[],
                ),
                dict(
                    leader,
                    id=22,
                    name="array",
                    type=1232,
                    child_ids=[],
                    pattern_status=3,
                    parent_ids=[23],
                    parents_query_code=0,
                ),
                dict(leader, id=23, type=926, name="axis", child_ids=[22], pattern_status=0),
            ]
        )
        dims.append(
            dict(
                dimension,
                id=13,
                type=-1,
                feature_id=22,
                owner_feature_id=22,
                owner_feature_name="array",
                symbol="p13",
                value=2,
            )
        )

        dims.extend(dict(d, feature_id=21) for d in dims[:2])

    def page(name, items):
        return dict(
            **key,
            part_sha256=digest,
            last_job=job_id,
            status="ready",
            model_type="part",
            pending_job=None,
            section=name,
            detail="full",
            complete=True,
            next_cursor=None,
            offset=0,
            total_count=len(items),
            returned_count=len(items),
            page_count=len(items),
            snapshot=dict(
                saved_at="t" + str(revision),
                source="saved_verified",
                revision=revision,
                mutation_pending=False,
            ),
            inspection=dict(
                inspection_source="saved_reloaded",
                units="mm",
                healthy=True,
                has_solid=True,
                units_query_code=0,
                length_unit=dict(scale_to_mm_known=True, scale_to_mm=1, query_code=0),
                counts=dict(bodies=1, features=len(features), pattern_instances=int(pattern)),
            ),
            data={name: items},
        )

    rows = [
        dict(
            kind="circle",
            issues=[],
            xy_mm=[x, 0],
            diameter_mm=size,
            steps=[],
            five_line_clearance="PASS",
            witnesses=dict(empty=5, solid=4),
        )
        for x in ([25, -25] if pattern else [25])
    ]
    return dict(
        job=job,
        features=page("features", features),
        dimensions=page("dimensions", dims),
        geometry=dict(
            **key,
            probe_job_id=f"probe{revision}",
            status="PASS",
            part_sha256=digest,
            extra_indices=[],
            rows=rows,
        ),
    )


def check(after, pattern=False):
    return check_native_hole_edit(snapshot(1, pattern), after, expected_values={11: 7})


class EditEvidenceTests(unittest.TestCase):
    def test_pinned_native_edit_and_pattern(self):
        for pattern in (False, True):
            after = snapshot(2, pattern)
            original = deepcopy(after)
            r = check(after, pattern)
            self.assertEqual(r["status"], "PASS")
            self.assertEqual(r["changed"][0]["actual"], 7)
            self.assertEqual(after, original)

    def test_release_stage_required(self):
        after = snapshot(2)
        after["job"]["result"]["verify_stages"].pop(1)
        self.assertEqual(check(after)["reason"], "INCOMPLETE_RELOAD")

    def test_edited_owner_changed(self):
        after = snapshot(2)
        after["job"]["operations"][0]["values"][0]["expected_owner"] = 40
        self.assertEqual(check(after)["reason"], "INVALID_EDIT_PIN")

    def test_replaced_feature(self):
        after = snapshot(2)
        after["features"]["data"]["features"][0]["type"] = 917
        self.assertEqual(check(after)["status"], "UNKNOWN")

    def test_disconnected_member(self):
        after = snapshot(2, True)
        after["features"]["data"]["features"][1]["parent_ids"] = []
        self.assertEqual(check(after, True)["reason"], "BROKEN_PATTERN")

    def test_no_axis(self):
        after = snapshot(2, True)
        after["features"]["data"]["features"][2]["parent_ids"] = []
        self.assertEqual(check(after, True)["reason"], "MISSING_PATTERN_AXIS")

    def test_partial_or_stale_evidence(self):
        for field, value in (
            ("complete", False),
            ("last_job", "old"),
            ("revision", 1),
            ("part_sha256", "wrong"),
        ):
            after = snapshot(2)
            after["features"][field] = value
            self.assertEqual(check(after)["status"], "UNKNOWN")
        self.assertEqual(check(snapshot(3))["reason"], "UNRELATED_REVISIONS")

    def test_extra_operation_or_changed_edit_scope(self):
        after = snapshot(2)
        after["job"]["operations"].append(dict(op="hole"))
        self.assertEqual(check(after)["status"], "UNKNOWN")
        after = snapshot(2)
        after["job"]["operations"][0]["values"] *= 2
        self.assertEqual(check(after)["reason"], "EDIT_SCOPE_MISMATCH")

    def test_readback_and_unrequested_changes(self):
        after = snapshot(2)
        dims = after["dimensions"]["data"]["dimensions"]
        dims[0]["value"] = 6
        dims[1]["value"] = 30
        r = check(after)
        self.assertEqual(r["status"], "FAIL")
        self.assertEqual(
            [i["code"] for i in r["issues"]], ["READBACK_MISMATCH", "UNEXPECTED_CHANGE"]
        )

    def test_relation_driven(self):
        after = snapshot(2)
        after["dimensions"]["data"]["dimensions"][0]["relation_driven"] = True
        self.assertEqual(check(after)["issues"][0]["code"], "NOT_EDITABLE")

    def test_same_shape_is_not_edit_proof(self):
        after = snapshot(2, True)
        after["geometry"]["rows"] = snapshot(1, True)["geometry"]["rows"][::-1]
        self.assertEqual(check(after, True)["issues"][0]["code"], "NO_GEOMETRIC_CHANGE")

    def test_geometry_verdict(self):
        after = snapshot(2)
        for status in ("FAIL", "UNKNOWN"):
            after["geometry"]["status"] = status
            self.assertEqual(check(after)["status"], status)
        after["geometry"]["status"] = "PASS"
        after["geometry"]["part_sha256"] = "a" * 64
        self.assertEqual(check(after)["status"], "UNKNOWN")

    def test_invalid_design(self):
        with self.assertRaises(ValueError):
            check_native_hole_edit(snapshot(1), snapshot(2), expected_values={11: float("nan")})

    def test_member_alias_conflict_or_missing(self):
        for missing in (False, True):
            after = snapshot(2, True)
            rows = after["dimensions"]["data"]["dimensions"]
            if missing:
                rows[-1]["id"] = 33
            else:
                rows[-1]["value"] += 1
            self.assertEqual(
                check(after, True)["reason"],
                "INCOMPLETE_MEMBER_DIMENSIONS" if missing else "MEMBER_DIMENSION_CONFLICT",
            )

    def test_pattern_count_edit_requires_matching_count_and_geometry(self):
        before, after = snapshot(1, True), snapshot(2, True)
        fs = after["features"]["data"]["features"]
        fs[0]["child_ids"].append(24)
        fs.append(dict(fs[1], id=24))
        dims = after["dimensions"]["data"]["dimensions"]
        dims[2]["value"] = 3
        dims.extend(dict(d, feature_id=24) for d in dims[:2])
        for name in ("dimensions", "features"):
            p = after[name]
            p["inspection"]["counts"].update(features=len(fs), pattern_instances=2)
            n = len(p["data"][name])
            p.update(total_count=n, returned_count=n, page_count=n)
        rows = after["geometry"]["rows"]
        rows.append(dict(rows[0], xy_mm=[0, 25]))
        pins = after["job"]["operations"][0]["values"]
        pins.append(
            dict(id=13, expected_owner=22, expected_symbol="p13", expected_value=2, value=3)
        )
        r = check_native_hole_edit(before, after, expected_values={11: 7, 13: 3})
        self.assertEqual(r["status"], "PASS")
        self.assertEqual(r["counts"], [2, 3])
        pins.pop()
        self.assertEqual(check(after, True)["reason"], "UNVERIFIED_PATTERN_COUNT")

    def test_unrelated_dimension_or_feature_change(self):
        before, after = snapshot(1, True), snapshot(2, True)
        for snap in (before, after):
            dims = snap["dimensions"]["data"]["dimensions"]
            dims.append(
                dict(
                    dims[0],
                    id=1,
                    feature_id=23,
                    owner_feature_id=23,
                    owner_feature_name="axis",
                    symbol="d1",
                    value=10,
                )
            )
            snap["dimensions"].update(
                total_count=len(dims), returned_count=len(dims), page_count=len(dims)
            )
        dims[-1]["value"] = 12
        r = check_native_hole_edit(before, after, expected_values={11: 7})
        self.assertEqual(r["issues"], [dict(id=1, code="UNEXPECTED_CHANGE")])
        after["features"]["data"]["features"][-1]["parent_ids"] = [20]
        r = check_native_hole_edit(before, after, expected_values={11: 7})
        self.assertEqual(r["reason"], "CHANGED_FEATURE_IDENTITY")

    def test_reused_probe_or_failed_receipt(self):
        after = snapshot(2)
        after["geometry"]["probe_job_id"] = "probe1"
        self.assertEqual(check(after)["reason"], "UNRELATED_REVISIONS")
        after = snapshot(2)
        after["job"]["result"]["operations"][0]["execution_status"] = "failed"
        self.assertEqual(check(after)["reason"], "UNVERIFIED_EDIT")

    def test_invalid_unit_or_query(self):
        for field, bad in (("units", "in"), ("healthy", False), ("units_query_code", False)):
            after = snapshot(2)
            after["dimensions"]["inspection"][field] = bad
            self.assertEqual(check(after)["reason"], "STALE_INSPECTION")

    def test_partial_diameter_update(self):
        after = snapshot(2, True)
        after["geometry"]["rows"][1]["diameter_mm"] = 6
        self.assertEqual(
            check(after, True)["issues"], [dict(id=11, code="PROFILE_TARGET_MISMATCH")]
        )

    def test_changed_cone_angle_requires_matching_step(self):
        before, after = snapshot(1), snapshot(2)
        for snap, angle in ((before, 90), (after, 100)):
            snap["dimensions"]["data"]["dimensions"][0].update(type=21, value=angle)
            snap["geometry"]["rows"][0].update(
                diameter_mm=6, steps=[dict(diameter_mm=11, depth_mm=2, angle_deg=angle)]
            )
        after["job"]["operations"][0]["values"][0].update(expected_value=90, value=100)
        self.assertEqual(
            check_native_hole_edit(before, after, expected_values={11: 100})["status"], "PASS"
        )
        after["geometry"]["rows"][0]["steps"][0]["angle_deg"] = 95
        r = check_native_hole_edit(before, after, expected_values={11: 100})
        self.assertEqual(r["issues"], [dict(id=11, code="PROFILE_TARGET_MISMATCH")])
