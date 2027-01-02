"""Unit tests for the clean-room MechDog Exchange Profile validator and mapping matrix."""

from __future__ import annotations

import json
import tempfile
import typing
import unittest
from pathlib import Path

from creo_mechdog import schema
from creo_mechdog.crosscad import (
    ALLOWED_SCHEMA_VERSIONS,
    load_ir_document,
    load_mapping_matrix,
    validate_profile,
)

_FRAME_XY = {
    "origin": [0.0, 0.0, 0.0],
    "xdir": [1.0, 0.0, 0.0],
    "ydir": [0.0, 1.0, 0.0],
}


def _wrap(nodes: list[dict], **extra) -> dict:
    doc = {
        "schema_version": "0.8.0-mechdog-draft",
        "units": "meters",
        "nodes": nodes,
    }
    doc.update(extra)
    return doc


class MappingMatrixTests(unittest.TestCase):
    def test_matrix_has_36_nodes_and_valid_creo_ops(self) -> None:
        matrix = load_mapping_matrix()
        self.assertEqual(len(matrix["nodes"]), 39)
        self.assertEqual(len(matrix["by_type"]), 39)
        valid_tiers = {"Core", "Expanded", "Ext", "GAP-v1"}
        registered_ops = {
            model.model_fields["op"].annotation.__args__[0]
            for model in typing.get_args(typing.get_args(schema.Operation)[0])
        }
        for entry in matrix["nodes"]:
            for key in (
                "node_type",
                "tier",
                "creo_op",
                "required_fields",
                "preconditions",
                "gap_reason_code",
            ):
                self.assertIn(key, entry)
            self.assertIn(entry["tier"], valid_tiers)
            for op_name in entry["creo_ops"]:
                self.assertIn(op_name, registered_ops)


class ProfileValidatorTests(unittest.TestCase):
    def test_schema_version_allowlist_and_units(self) -> None:
        self.assertEqual(
            ALLOWED_SCHEMA_VERSIONS,
            {
                "0.8.0-mechdog-draft",
                "crosscad-ir/1.0",
                "crosscad-ir/1.1",
                "crosscad-ir/1.2",
                "crosscad-ir/1.3",
                "crosscad-ir/1.4",
                "crosscad-ir/1.5",
            },
        )
        box = {"id": "b1", "type": "box", "width": 0.05, "depth": 0.04, "height": 0.02}
        rep_ok = validate_profile(_wrap([box]))
        self.assertTrue(rep_ok.ok)

        rep_missing = validate_profile({"units": "meters", "nodes": [box]})
        self.assertFalse(rep_missing.ok)
        self.assertIn("MISSING_SCHEMA_VERSION", [e["code"] for e in rep_missing.errors])

        rep_unknown = validate_profile(_wrap([box], schema_version="9.9.9-bad"))
        self.assertFalse(rep_unknown.ok)
        self.assertIn("UNSUPPORTED_SCHEMA_VERSION", [e["code"] for e in rep_unknown.errors])

        rep_units = validate_profile(_wrap([box], units="mm"))
        self.assertFalse(rep_units.ok)
        self.assertIn("INVALID_UNITS", [e["code"] for e in rep_units.errors])

    def test_node_id_regex_and_duplicates(self) -> None:
        bad = {"id": "BadID", "type": "box", "width": 0.05, "depth": 0.04, "height": 0.02}
        rep = validate_profile(_wrap([bad]))
        self.assertIn("INVALID_NODE_ID", [e["code"] for e in rep.errors])

        b1 = {"id": "box_a", "type": "box", "width": 0.05, "depth": 0.04, "height": 0.02}
        b2 = {"id": "box_a", "type": "box", "width": 0.02, "depth": 0.02, "height": 0.01}
        rep_dup = validate_profile(_wrap([b1, b2]))
        self.assertIn("DUPLICATE_NODE_ID", [e["code"] for e in rep_dup.errors])

    def test_sketch_frame_mandatory_orthonormal_and_d4_warning(self) -> None:
        sk_missing = {
            "id": "sk1",
            "type": "sketch",
            "profile": [{"kind": "rectangle", "width": 0.04, "height": 0.02}],
        }
        rep = validate_profile(_wrap([sk_missing]))
        self.assertIn("MISSING_SKETCH_FRAME", [e["code"] for e in rep.errors])

        sk_non_ortho = {
            "id": "sk1",
            "type": "sketch",
            "frame": {
                "origin": [0.0, 0.0, 0.0],
                "xdir": [1.0, 0.0, 0.0],
                "ydir": [0.5, 0.5, 0.0],
            },
            "profile": [{"kind": "rectangle", "width": 0.04, "height": 0.02}],
        }
        rep_ortho = validate_profile(_wrap([sk_non_ortho]))
        self.assertIn("INVALID_SKETCH_FRAME", [e["code"] for e in rep_ortho.errors])

        sk_conflict = {
            "id": "sk1",
            "type": "sketch",
            "ref": {"datum": "top", "offset": 0.0},
            "frame": _FRAME_XY,
            "profile": [{"kind": "rectangle", "width": 0.04, "height": 0.02}],
        }
        rep_warn = validate_profile(_wrap([sk_conflict]))
        self.assertTrue(rep_warn.ok)
        self.assertIn("FRAME_REF_CONFLICT", [w["code"] for w in rep_warn.warnings])

        # BUG-358: SW canonical front (+Z) and top (+Y) frames must not trigger FRAME_REF_CONFLICT.
        sk_front_ok = {
            "id": "sk_f",
            "type": "sketch",
            "ref": {"datum": "front", "offset": 0.0},
            "frame": _FRAME_XY,
            "profile": [{"kind": "rectangle", "width": 0.04, "height": 0.02}],
        }
        sk_top_ok = {
            "id": "sk_t",
            "type": "sketch",
            "ref": {"datum": "top", "offset": 0.0},
            "frame": {
                "origin": [0.0, 0.0, 0.0],
                "xdir": [1.0, 0.0, 0.0],
                "ydir": [0.0, 0.0, -1.0],
            },
            "profile": [{"kind": "rectangle", "width": 0.04, "height": 0.02}],
        }
        rep_ok_both = validate_profile(_wrap([sk_front_ok, sk_top_ok]))
        self.assertTrue(rep_ok_both.ok)
        self.assertNotIn("FRAME_REF_CONFLICT", [w["code"] for w in rep_ok_both.warnings])

    def test_fake_zero_anchor_and_unresolved_gap(self) -> None:
        base = {"id": "b1", "type": "box", "width": 0.04, "depth": 0.04, "height": 0.02}
        fil_zero = {
            "id": "f1",
            "type": "fillet",
            "radius": 0.002,
            "edges": [{"near": [0.0, 0.0, 0.0], "kind": "line"}],
        }
        rep_zero = validate_profile(_wrap([base, fil_zero]))
        self.assertIn("FAKE_ZERO_ANCHOR", [e["code"] for e in rep_zero.errors])

        fil_ok_origin = {
            "id": "f1",
            "type": "fillet",
            "radius": 0.002,
            "edges": [{"near": [0.0, 0.0, 0.0], "origin_anchor_verified": True}],
        }
        self.assertFalse(validate_profile(_wrap([base, fil_ok_origin])).ok)
        fil_ok_origin["edges"][0]["kind"] = "line"
        self.assertTrue(validate_profile(_wrap([base, fil_ok_origin])).ok)

        fil_unresolved = {
            "id": "f1",
            "type": "fillet",
            "radius": 0.002,
            "edges": [{"near": [0.02, 0.0, 0.02], "anchor_unresolved": True}],
        }
        rep_gap = validate_profile(_wrap([base, fil_unresolved]))
        self.assertFalse(rep_gap.ok)
        self.assertIn("ANCHOR_UNRESOLVED", [g["code"] for g in rep_gap.gaps])

    def test_forward_ref_and_non_preceding_sketch(self) -> None:
        nodes = [
            {
                "id": "lp1",
                "type": "linear_pattern",
                "feature": "b1",
                "direction": "x",
                "spacing": 0.01,
                "count": 2,
            },
            {"id": "b1", "type": "box", "width": 0.02, "depth": 0.02, "height": 0.01},
        ]
        rep = validate_profile(_wrap(nodes))
        self.assertIn("FORWARD_OR_UNKNOWN_REF", [e["code"] for e in rep.errors])

        non_adj = [
            {
                "id": "sk1",
                "type": "sketch",
                "frame": _FRAME_XY,
                "profile": [{"kind": "rectangle", "width": 0.04, "height": 0.02}],
            },
            {"id": "b1", "type": "box", "width": 0.02, "depth": 0.02, "height": 0.01},
            {
                "id": "ex1",
                "type": "extrude",
                "sketch": "sk1",
                "operation": "boss",
                "end": "blind",
                "depth": 0.01,
            },
        ]
        rep_adj = validate_profile(_wrap(non_adj))
        self.assertIn("SKETCH_NOT_PRECEDING", [e["code"] for e in rep_adj.errors])

    def test_d9_circular_pattern_angle_deg_bounds(self) -> None:
        base = {"id": "b1", "type": "box", "width": 0.04, "depth": 0.04, "height": 0.01}
        bad_cp = {
            "id": "cp1",
            "type": "circular_pattern",
            "feature": "b1",
            "axis": {"datums": ["front", "right"]},
            "count": 4,
            "angle_deg": 400.0,
        }
        rep = validate_profile(_wrap([base, bad_cp]))
        self.assertIn("INVALID_ANGLE_RANGE", [e["code"] for e in rep.errors])

    def test_collects_multiple_errors_and_gaps_in_single_pass(self) -> None:
        nodes = [
            {"id": "b1", "type": "box", "width": 0.04, "depth": 0.04, "height": 0.01},
            {
                "id": "h1",
                "type": "hem",
                "edges": [{"near": [0.02, 0.0, 0.01]}],
            },
            {
                "id": "f1",
                "type": "fillet",
                "radius": 0.002,
                "edges": [{"near": [0.02, 0.0, 0.01], "anchor_unresolved": True}],
            },
            {
                "id": "sk1",
                "type": "sketch",
                "profile": [{"kind": "rectangle", "width": 0.01, "height": 0.01}],
            },
        ]
        rep = validate_profile(_wrap(nodes))
        self.assertFalse(rep.ok)
        self.assertIn("MISSING_SKETCH_FRAME", [e["code"] for e in rep.errors])
        gap_codes = [g["code"] for g in rep.gaps]
        self.assertIn("GAP_UNSUPPORTED_NODE_V1", gap_codes)
        self.assertIn("ANCHOR_UNRESOLVED", gap_codes)

    def test_load_ir_document_graph_and_analysis_envelope(self) -> None:
        graph = _wrap([{"id": "b1", "type": "box", "width": 0.05, "depth": 0.04, "height": 0.02}])
        with tempfile.TemporaryDirectory() as tmp:
            p_graph = Path(tmp) / "part.ir.json"
            p_graph.write_text(json.dumps(graph), encoding="utf-8")
            loaded, rec = load_ir_document(p_graph)
            self.assertEqual(loaded["schema_version"], "0.8.0-mechdog-draft")
            self.assertEqual(rec["source_format"], "graph_json")
            self.assertEqual(len(rec["sha256"]), 64)

            p_analysis = Path(tmp) / "part.analysis.json"
            envelope = {"artifact": {"ir": graph}, "recipe": {"mass_properties": {}}}
            p_analysis.write_text(json.dumps(envelope), encoding="utf-8")
            loaded_a, rec_a = load_ir_document(p_analysis)
            self.assertEqual(loaded_a["nodes"][0]["id"], "b1")
            self.assertEqual(rec_a["source_format"], "analysis_json")

            p_dup = Path(tmp) / "dup.json"
            p_dup.write_text('{"a": 1, "a": 2}', encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "duplicate JSON key"):
                load_ir_document(p_dup)

            with self.assertRaisesRegex(ValueError, "absolute"):
                load_ir_document("relative.json", require_absolute=True)

            with self.assertRaisesRegex(ValueError, "UNC"):
                load_ir_document(r"\\server\share\part.json", require_absolute=True)


if __name__ == "__main__":
    unittest.main()
