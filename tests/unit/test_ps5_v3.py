import copy
import json
import unittest
from pathlib import Path

from examples.ps5_dualsense.v3_checks import complete_v3, validate_v3_chain

ROOT = Path(__file__).parents[2] / "examples/ps5_dualsense"
PLAN = json.loads((ROOT / "v3_frozen_assertions.json").read_text())


def fixture():
    parts = {
        k: dict(
            model_id=k, revision=1, healthy=True, saved_file_reloaded_and_verified=True, volume=10
        )
        for k in PLAN["part_plans"]
    }
    g = {k: PLAN[k] for k in ("joysticks", "buttons", "cross")}
    g.update(
        bores_mm=[19] * 2,
        outer_mm=[27] * 2,
        button_diameters=[7] * 4,
        spacing_mm=42,
        concentric=True,
        independent_cuts=True,
        parting_gap_mm=0.4,
    )
    a = dict(
        saved_file_reloaded_and_verified=True,
        asm_complete=True,
        colored=True,
        method="pro_fit_exact",
        exact=True,
        unexpected_interference_pairs=0,
        step_bytes=100,
        step_valid=True,
        step_volumes=[10] * 4,
        jpeg_reviewed=dict.fromkeys(PLAN["views"], True),
    )
    dfm = {
        k: dict(
            pull=v,
            all_faces_complete=True,
            covered=10,
            faces=10,
            samples=100,
            negative=5,
            below=7,
            min=-10,
            max=60,
            worst=[1, 2, 3],
        )
        for k, v in PLAN["dfm"].items()
    }
    edits = {}
    rev = dict.fromkeys(parts, 1)
    for name, driver in PLAN["drivers"].items():
        mid = driver["model"]
        old = driver["nominal"]
        edits[name] = []
        for x in driver["sequence"]:
            edits[name].append(
                dict(
                    model_id=mid,
                    job_id=f"{mid}_{rev[mid]}",
                    expected_revision=rev[mid],
                    revision=rev[mid] + 1,
                    target=x,
                    probe_job_id="probe",
                    measured=x,
                    values=[
                        dict(expected_owner=1, expected_symbol="d1", expected_value=old, value=x)
                    ],
                    downstream_valid=True,
                    saved_file_reloaded_and_verified=True,
                    outer_mm=[27] * 2,
                    bores_mm=[x if "diameter" in name else 19] * 2,
                    concentric=True,
                )
            )
            rev[mid] += 1
            old = x
    return dict(hardcoded_topology_ids=0, parts=parts, geometry=g, assembly=a, dfm=dfm, edits=edits)


class V3Tests(unittest.TestCase):
    def test_plan(self):
        self.assertTrue(validate_v3_chain(PLAN["part_plans"]))
        ref = json.loads((ROOT / "reference_geometry.json").read_text(encoding="utf8"))
        for d in ref["parameter_edit_acceptance"]["drivers"]:
            self.assertEqual(PLAN["drivers"][d["id"]]["sequence"], d["probe_sequence"])
        for key in ("edge_id", "quilt_id"):
            plans = copy.deepcopy(PLAN["part_plans"])
            plans["ps5_v3_upper_shell"][0][0][key] = 1
            with self.assertRaisesRegex(ValueError, "topology"):
                validate_v3_chain(plans)

    def test_stale_pins_and_missing_probe(self):
        ev = fixture()
        ev["edits"]["overall_width_mm"][1]["values"][0]["expected_value"] = 160
        self.assertFalse(complete_v3(PLAN, ev))
        ev = fixture()
        del ev["edits"]["wall_thickness_mm"][0]["probe_job_id"]
        self.assertFalse(complete_v3(PLAN, ev))

    def test_complete(self):
        self.assertTrue(complete_v3(PLAN, fixture()))
        for group, key, value in [
            ("assembly", "step_volumes", []),
            ("assembly", "unexpected_interference_pairs", 1),
            ("geometry", "cross", []),
            ("dfm", "lower_shell", {}),
        ]:
            ev = fixture()
            ev[group][key] = value
            self.assertFalse(complete_v3(PLAN, ev))

    def test_restore(self):
        for name in PLAN["drivers"]:
            for field, value in (
                ("model_id", "other"),
                ("downstream_valid", False),
                ("measured", float("nan")),
                ("saved_file_reloaded_and_verified", False),
            ):
                ev = fixture()
                ev["edits"][name][-1][field] = value
                self.assertFalse(complete_v3(PLAN, ev))
            ev = fixture()
            ev["edits"][name].pop()
            self.assertFalse(complete_v3(PLAN, ev))
