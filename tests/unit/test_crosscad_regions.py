import unittest
from pathlib import Path
from types import SimpleNamespace

from creo_mechdog.crosscad.regions import select_regions
from tools.crosscad_p3_sw_worker import _explicit_boss_directions, _read_midplane_depths

FRAME = ([0, 0, 0], [1, 0, 0], [0, 1, 0])


def line(a, b, c, d):
    return dict(kind="line", x1=a / 1000, y1=b / 1000, x2=c / 1000, y2=d / 1000)


class RegionTests(unittest.TestCase):
    profile = [
        line(0, 0, 2, 0),
        line(2, 0, 2, 1),
        line(2, 1, 0, 1),
        line(0, 1, 0, 0),
        line(1, 0, 1, 1),
    ]
    left = dict(center=[0.0005, 0.0005, 0], edge_count=4, perimeter=0.004)
    right = dict(center=[0.0015, 0.0005, 0], edge_count=4, perimeter=0.004)

    def test_cancel_shared_edges(self):
        self.assertEqual(len(select_regions(self.profile, [self.left], FRAME)), 4)
        merged = select_regions(self.profile, [self.right, self.left], FRAME)
        self.assertEqual(len(merged), 6)
        self.assertFalse(any(e["x1"] == e["x2"] == 0.001 for e in merged))

    def test_reject_incomplete_duplicate_or_wrong_plane(self):
        for anchors in [
            [{}],
            [self.left, self.left],
            [dict(self.left, center=[0.0005, 0.0005, 0.0001])],
            [dict(self.left, edge_count=5)],
        ]:
            with self.assertRaises(ValueError):
                select_regions(self.profile, anchors, FRAME)

    def test_arc_preserved(self):
        profile = [line(-1, 0, 1, 0), dict(kind="circle", cx=0, cy=0, radius=0.001)]
        anchor = dict(center=[0, 0.000611, 0], edge_count=2, perimeter=0.005142)
        edges = select_regions(profile, [anchor], FRAME)
        (arc,) = (e for e in edges if e["kind"] == "arc")
        self.assertEqual(arc["dir"], 1)
        self.assertEqual(arc["x1"], 0.001)


class ReadbackTests(unittest.TestCase):
    def setUp(self):
        spec = dict(end="mid_plane", operation="boss", depth=0.002344)
        self.graph = dict(nodes=[dict(spec, type="extrude", id="n2")])
        feature = dict(
            name="boss", extrude=spec, dimensions=[dict(name="D1@boss@part", value_si=0.002344)]
        )
        self.artifact = dict(recipe=dict(features=dict(features=[feature])))
        self.doc = SimpleNamespace(
            GetPathName=str(Path("a.SLDPRT").absolute()),
            Parameter=lambda name: SimpleNamespace(SystemValue=0.00234375),
        )

    def test_restore_only_omitted_blind_boss_flags(self):
        boss = dict(type="extrude", operation="boss", end="blind")
        graph = dict(
            nodes=[
                dict(boss, id="a"),
                dict(boss, id="b", reversed=True),
                dict(boss, id="c", operation="cut"),
                dict(boss, id="d", end="mid_plane"),
            ]
        )
        output, changed = _explicit_boss_directions(graph)
        self.assertEqual(changed, ["a"])
        self.assertIs(output["nodes"][0]["reversed"], False)
        self.assertEqual(output["nodes"][1:], graph["nodes"][1:])
        self.assertNotIn("reversed", graph["nodes"][0])

    def test_native_read_is_audited(self):
        graph, changes = _read_midplane_depths(
            self.graph, self.artifact, self.doc, str(Path("a.SLDPRT").absolute())
        )
        self.assertEqual(graph["nodes"][0]["depth"], 0.00234375)
        self.assertEqual(changes[0]["rounded_m"], self.graph["nodes"][0]["depth"])

    def test_reject_document_or_depth_mismatch(self):
        with self.assertRaises(ValueError):
            _read_midplane_depths(self.graph, self.artifact, self.doc, "b.SLDPRT")
        self.doc.Parameter = lambda name: SimpleNamespace(SystemValue=0.003)
        with self.assertRaises(ValueError):
            _read_midplane_depths(
                self.graph, self.artifact, self.doc, str(Path("a.SLDPRT").absolute())
            )
