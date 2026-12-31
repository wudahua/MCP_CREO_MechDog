import unittest

from examples.ps5_dualsense import v31
from examples.ps5_dualsense.v3_checks import validate_v3_chain


class StreamlinedTests(unittest.TestCase):
    def test_stages(self):
        self.assertTrue(
            validate_v3_chain(
                dict(
                    upper=[
                        v31.split(True),
                        v31.ringops() + v31.keyframe(),
                        v31.controls(),
                        v31.lip(),
                    ],
                    lower=[v31.split(False)],
                    core=[
                        v31.wedge(),
                        v31.saddle_cut([dict(state_name="active", id=5)]),
                        v31.finishcore(),
                        v31.bevel(),
                    ],
                    pad=[v31.padcorners()],
                )
            )
        )
        with self.assertRaises(ValueError):
            v31.saddle_cut([])

    def test_grid(self):
        bed = [[x, y, 0] for x in range(-30, 31, 2) for y in range(6, 40, 2)]
        wings = [[x, y, 0, 0] for x in [-50, 50] for y in range(100)]
        data = {
            k: dict(valid=True, relative_error=0.0001) for k in ["lip", "lower", "shadow", "pad"]
        }
        data.update(
            seat=dict(samples=bed),
            wings=dict(samples=wings),
            shadow_pad=0.4,
            lip_pad=1,
            lip_lower=0.2,
        )
        self.assertTrue(v31.contact_passes(data))
        wings[0][2] = 0.1
        self.assertFalse(v31.contact_passes(data))
        wings[0][2] = 0
        bed[0][-1] = float("nan")
        self.assertFalse(v31.contact_passes(data))
        bed.pop(0)
        self.assertFalse(v31.contact_passes(data))
