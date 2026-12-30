"""Unit tests for FEAT-271 Task 4.1: cross-job persistent quilt aliases (`as_quilt`)."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from creo_mechdog import (
    bridge,
    generic_bridge,
    model_queries,
    model_registry,
    quilt_aliases,
)
from creo_mechdog.quilt_aliases import QuiltAliasError
from creo_mechdog.schema import validate_operations


def _make_model(
    model_id: str = "a" * 32,
    revision: int = 1,
    quilts: list[dict] | None = None,
    quilt_alias_entries: dict | None = None,
) -> dict:
    model: dict = {
        "model_id": model_id,
        "model_name": "quilt_alias_test",
        "revision": revision,
        "status": "ready",
        "model_type": "part",
        "aliases": {},
        "inspection": {
            "quilts": quilts if quilts is not None else [],
            "features": [],
        },
    }
    if quilt_alias_entries is not None:
        model["quilt_aliases"] = quilt_alias_entries
    return model


def _active_entry(
    alias: str,
    *,
    model_id: str = "a" * 32,
    revision: int = 1,
    quilt_id: int = 21,
    source_op: str = "surface_fill",
    source_label: str = "fill_1",
    source_feature_id: int = 42,
) -> dict:
    return {
        "alias": alias,
        "status": "active",
        "model_id": model_id,
        "revision": revision,
        "created_at_revision": revision,
        "source_op": source_op,
        "source_label": source_label,
        "source_feature_id": source_feature_id,
        "last_op": source_op,
        "last_label": source_label,
        "last_feature_id": source_feature_id,
        "tracked_feature_ids": [source_feature_id],
        "quilt_id": quilt_id,
        "invalidation_reason": None,
    }


class TestQuiltAliasSchema(unittest.TestCase):
    def test_as_quilt_accepted_on_surface_producing_ops(self) -> None:
        ops = [
            {"op": "surface_fill", "label": "f1", "sketch": "sk1", "as_quilt": "fill_q"},
            {
                "op": "surface_loft",
                "label": "l1",
                "sections": ["sk1", "sk2"],
                "as_quilt": "loft_q",
            },
            {
                "op": "surface_trim",
                "label": "t1",
                "target": {"kind": "quilt_alias", "alias": "loft_q"},
                "tool": {"kind": "datum_plane", "label": "FRONT"},
                "keep_side": "one",
                "as_quilt": "trimmed_q",
            },
            {
                "op": "quilt_merge",
                "label": "m1",
                "target": {"kind": "quilt_alias", "alias": "fill_q"},
                "tool": {"kind": "quilt_alias", "alias": "trimmed_q"},
                "as_quilt": "merged_q",
            },
            {
                "op": "surface_extend",
                "label": "e1",
                "quilt": {"kind": "quilt_alias", "alias": "merged_q"},
                "distance": 5.0,
                "all_boundary_edges": True,
                "as_quilt": "extended_q",
            },
            {
                "op": "mirror",
                "label": "mir1",
                "plane": {"kind": "datum_plane", "axis": "x"},
                "references": [{"kind": "quilt_alias", "alias": "extended_q"}],
                "as_quilt": "mirrored_q",
            },
            {
                "op": "surface_round",
                "label": "sr1",
                "target": {"kind": "quilt_alias", "alias": "mirrored_q"},
                "references": [
                    {"surfaces": [{"kind": "surface", "id": 10}, {"kind": "surface", "id": 11}]}
                ],
                "radius": 2.0,
                "as_quilt": "rounded_q",
            },
            {
                "op": "extrude",
                "label": "ex_s",
                "sketch": "sk1",
                "depth": 10.0,
                "mode": "surface",
                "as_quilt": "extrude_q",
            },
            {
                "op": "revolve",
                "label": "rev_s",
                "sketch": "sk1",
                "angle": 180.0,
                "mode": "surface",
                "as_quilt": "revolve_q",
            },
            {
                "op": "sweep",
                "label": "sw_s",
                "trajectory": "sk1",
                "profile": [{"type": "line", "name": "l1", "start": [0, 0], "end": [10, 0]}],
                "mode": "surface",
                "as_quilt": "sweep_q",
            },
        ]
        validated = validate_operations(ops)
        self.assertEqual(len(validated), len(ops))
        self.assertEqual(validated[0]["as_quilt"], "fill_q")
        self.assertEqual(validated[5]["as_quilt"], "mirrored_q")

    def test_as_quilt_rejected_on_solid_modes(self) -> None:
        with self.assertRaises(ValueError) as ctx:
            validate_operations(
                [
                    {
                        "op": "extrude",
                        "label": "ex1",
                        "sketch": "sk1",
                        "depth": 10.0,
                        "mode": "add",
                        "as_quilt": "bad_q",
                    }
                ]
            )
        self.assertIn("QUILT_ALIAS_UNSUPPORTED_OP", str(ctx.exception))

        with self.assertRaises(ValueError):
            validate_operations(
                [
                    {
                        "op": "revolve",
                        "label": "rev1",
                        "sketch": "sk1",
                        "angle": 90.0,
                        "mode": "cut",
                        "as_quilt": "bad_q",
                    }
                ]
            )

        with self.assertRaises(ValueError):
            validate_operations(
                [
                    {
                        "op": "sweep",
                        "label": "sw1",
                        "trajectory": "sk1",
                        "profile": [{"type": "line", "name": "l1", "start": [0, 0], "end": [5, 0]}],
                        "mode": "add",
                        "as_quilt": "bad_q",
                    }
                ]
            )

    def test_consumers_accept_quilt_alias_and_legacy_int_id(self) -> None:
        ops = [
            {
                "op": "surface_group_measure",
                "references": [
                    {"kind": "quilt_alias", "alias": "q_a"},
                    {"kind": "quilt", "id": 21},
                ],
            },
            {
                "op": "surface_curvature",
                "target": {"kind": "quilt_alias", "alias": "q_a"},
                "faces": [0],
            },
            {
                "op": "thicken",
                "label": "th1",
                "reference": {"kind": "quilt_alias", "alias": "q_a"},
                "thickness": 2.0,
            },
            {
                "op": "solidify",
                "label": "sol1",
                "reference": {"kind": "quilt_alias", "alias": "q_a"},
                "mode": "add",
            },
            {
                "op": "surface_offset",
                "label": "off1",
                "reference": {"kind": "quilt_alias", "alias": "q_a"},
                "distance": 1.5,
            },
            {
                "op": "delete_quilt",
                "label": "dq1",
                "reference": {"kind": "quilt_alias", "alias": "q_a"},
            },
            {
                "op": "intersect_curve",
                "label": "ic1",
                "mode": "quilt_quilt",
                "first": {"kind": "quilt_alias", "alias": "q_a"},
                "second": {"kind": "quilt", "id": 22},
            },
            {
                "op": "surface_curve_offset",
                "label": "sco1",
                "source": {"kind": "curve", "id": 12},
                "surface": {"kind": "quilt_alias", "alias": "q_a"},
                "distance_mm": 3.0,
                "offset_semantics": "kernel_normal_to_surface",
            },
        ]
        validated = validate_operations(ops)
        self.assertEqual(len(validated), len(ops))

        # Self-intersect with identical quilt_alias is rejected
        with self.assertRaises(ValueError) as ctx:
            validate_operations(
                [
                    {
                        "op": "intersect_curve",
                        "label": "ic_self",
                        "mode": "quilt_quilt",
                        "first": {"kind": "quilt_alias", "alias": "same_q"},
                        "second": {"kind": "quilt_alias", "alias": "same_q"},
                    }
                ]
            )
        self.assertIn("INTERSECT_SELF_REFERENCE", str(ctx.exception))


class TestQuiltAliasLifecycleAndPersistence(unittest.TestCase):
    def test_create_bind_persist_reload_and_cross_job_resolve(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            model_dir = root / "models" / ("a" * 32)
            model_dir.mkdir(parents=True)
            model = _make_model(
                revision=1,
                quilts=[{"quilt_id": 21, "feature_ids": [42], "surface_count": 1}],
            )
            result = {
                "success": True,
                "operations": [
                    {
                        "index": 0,
                        "op": "surface_fill",
                        "label": "base_fill",
                        "feature_id": 42,
                        "quilt_id": 21,
                        "execution_status": "succeeded",
                        "effect_status": "committed",
                    }
                ],
                "aliases": {"base_fill": {"op": "surface_fill", "feature_id": 42, "quilt_id": 21}},
                "inspection": model["inspection"],
            }
            _, plan_meta = quilt_aliases.prepare_plan(
                None,
                [
                    {
                        "op": "surface_fill",
                        "label": "base_fill",
                        "sketch": "sk1",
                        "as_quilt": "shell_base",
                    }
                ],
            )
            quilt_aliases.apply_job_result(
                model,
                [{"op": "surface_fill", "label": "base_fill", "sketch": "sk1"}],
                result,
                quilt_alias_plan=plan_meta,
                inspection=model["inspection"],
            )
            with mock.patch.object(bridge, "ROOT", root):
                model_registry.write_model(model_dir, model)
                reloaded = model_registry.read_control(model_dir)
                ledger = model_registry.quilt_aliases_of(reloaded)
                self.assertIn("shell_base", ledger)
                entry = ledger["shell_base"]
                self.assertEqual(entry["status"], "active")
                self.assertEqual(entry["model_id"], "a" * 32)
                self.assertEqual(entry["revision"], 1)
                self.assertEqual(entry["source_feature_id"], 42)
                self.assertEqual(entry["source_label"], "base_fill")
                self.assertEqual(entry["quilt_id"], 21)

                # Inspection section projection attaches active quilt_aliases
                quilt_rows = model_queries.section_records(reloaded, "quilts")
                self.assertIsNotNone(quilt_rows)
                assert quilt_rows is not None
                self.assertEqual(quilt_rows[0]["quilt_aliases"], ["shell_base"])

                # Cross-job plan resolves quilt_alias -> native integer quilt id
                rewritten, next_meta = quilt_aliases.prepare_plan(
                    reloaded,
                    [
                        {
                            "op": "surface_trim",
                            "label": "trim_1",
                            "target": {"kind": "quilt_alias", "alias": "shell_base"},
                            "tool": {"kind": "datum_plane", "label": "FRONT"},
                            "keep_side": "one",
                            "as_quilt": "shell_trimmed",
                        }
                    ],
                )
                self.assertEqual(rewritten[0]["target"], {"kind": "quilt", "id": 21})
                self.assertNotIn("as_quilt", rewritten[0])
                self.assertEqual(next_meta["resolutions"][0]["resolved_quilt_id"], 21)
                self.assertEqual(next_meta["declarations"][0]["as_quilt"], "shell_trimmed")

    def test_trim_updates_existing_alias_and_binds_new_alias(self) -> None:
        model = _make_model(
            revision=1,
            quilts=[
                {"quilt_id": 21, "feature_ids": [42]},
                {"quilt_id": 30, "feature_ids": [50]},
            ],
            quilt_alias_entries={
                "hull": _active_entry(
                    "hull", quilt_id=21, source_feature_id=42, source_label="hull_f"
                ),
                "cutter": _active_entry(
                    "cutter", quilt_id=30, source_feature_id=50, source_label="cut_f"
                ),
            },
        )
        ops, plan_meta = quilt_aliases.prepare_plan(
            model,
            [
                {
                    "op": "surface_trim",
                    "label": "trim_bow",
                    "target": {"kind": "quilt_alias", "alias": "hull"},
                    "tool": {"kind": "quilt_alias", "alias": "cutter"},
                    "keep_side": "one",
                    "as_quilt": "hull_trimmed",
                }
            ],
        )
        self.assertEqual(ops[0]["target"], {"kind": "quilt", "id": 21})
        self.assertEqual(ops[0]["tool"], {"kind": "quilt", "id": 30})

        # Simulate Creo 10 in-place trim where quilt 29 only keeps creator feature_id [42]
        # (not trim feature 60) in inspection["quilts"][].feature_ids.
        model["revision"] = 2
        insp_after = {
            "quilts": [
                {"quilt_id": 29, "feature_ids": [42]},
                {"quilt_id": 30, "feature_ids": [50]},
            ]
        }
        result = {
            "success": True,
            "operations": [
                {
                    "index": 0,
                    "op": "surface_trim",
                    "label": "trim_bow",
                    "feature_id": 60,
                    "target_quilt_id": 21,
                    "kept_quilt_id": 29,
                    "result_quilt_id": 29,
                    "execution_status": "succeeded",
                    "effect_status": "committed",
                }
            ],
            "inspection": insp_after,
        }
        ledger = quilt_aliases.apply_job_result(
            model, ops, result, quilt_alias_plan=plan_meta, inspection=insp_after
        )
        self.assertEqual(ledger["hull"]["status"], "active")
        self.assertEqual(ledger["hull"]["quilt_id"], 29)
        self.assertEqual(ledger["hull"]["previous_quilt_id"], 21)
        self.assertEqual(ledger["hull"]["revision"], 2)
        self.assertEqual(ledger["hull_trimmed"]["status"], "active")
        self.assertEqual(ledger["hull_trimmed"]["quilt_id"], 29)
        # Tool quilt alias is preserved
        self.assertEqual(ledger["cutter"]["status"], "active")
        self.assertEqual(ledger["cutter"]["quilt_id"], 30)
        self.assertEqual(ledger["cutter"]["revision"], 2)

    def test_merge_invalidates_consumed_alias_and_binds_merged_alias(self) -> None:
        model = _make_model(
            revision=2,
            quilts=[
                {"quilt_id": 21, "feature_ids": [42]},
                {"quilt_id": 22, "feature_ids": [43]},
            ],
            quilt_alias_entries={
                "left_half": _active_entry(
                    "left_half", revision=2, quilt_id=21, source_feature_id=42
                ),
                "right_half": _active_entry(
                    "right_half", revision=2, quilt_id=22, source_feature_id=43
                ),
            },
        )
        ops, plan_meta = quilt_aliases.prepare_plan(
            model,
            [
                {
                    "op": "quilt_merge",
                    "label": "merge_shell",
                    "target": {"kind": "quilt_alias", "alias": "left_half"},
                    "tool": {"kind": "quilt_alias", "alias": "right_half"},
                    "as_quilt": "full_shell",
                }
            ],
        )
        model["revision"] = 3
        insp_after = {"quilts": [{"quilt_id": 21, "feature_ids": [42, 43, 70]}]}
        result = {
            "success": True,
            "operations": [
                {
                    "index": 0,
                    "op": "quilt_merge",
                    "label": "merge_shell",
                    "feature_id": 70,
                    "result_quilt_id": 21,
                    "consumed_quilt_ids": [22],
                    "inputs": {"target_quilt_id": 21, "tool_quilt_id": 22},
                    "execution_status": "succeeded",
                    "effect_status": "committed",
                }
            ],
            "inspection": insp_after,
        }
        ledger = quilt_aliases.apply_job_result(
            model, ops, result, quilt_alias_plan=plan_meta, inspection=insp_after
        )
        self.assertEqual(ledger["full_shell"]["status"], "active")
        self.assertEqual(ledger["full_shell"]["quilt_id"], 21)
        self.assertEqual(ledger["left_half"]["status"], "active")
        self.assertEqual(ledger["left_half"]["quilt_id"], 21)
        self.assertEqual(ledger["right_half"]["status"], "invalidated")
        self.assertEqual(ledger["right_half"]["invalidation_reason"], "consumed_by_merge")
        self.assertEqual(ledger["right_half"]["superseded_by_quilt_id"], 21)
        self.assertEqual(ledger["right_half"]["superseded_by_alias"], "full_shell")

        # Referencing consumed right_half fails closed
        with self.assertRaises(QuiltAliasError) as ctx:
            quilt_aliases.resolve_alias(model, "right_half", inspection=insp_after)
        self.assertEqual(ctx.exception.code, "QUILT_ALIAS_INVALIDATED")
        self.assertEqual(ctx.exception.payload["reason"], "consumed_by_merge")

    def test_mirror_preserves_original_and_binds_mirrored_alias(self) -> None:
        model = _make_model(
            revision=1,
            quilts=[{"quilt_id": 21, "feature_ids": [42]}],
            quilt_alias_entries={
                "right_skin": _active_entry(
                    "right_skin", revision=1, quilt_id=21, source_feature_id=42
                ),
            },
        )
        ops, plan_meta = quilt_aliases.prepare_plan(
            model,
            [
                {
                    "op": "mirror",
                    "label": "mir_skin",
                    "plane": {"kind": "datum_plane", "axis": "x"},
                    "references": [{"kind": "quilt_alias", "alias": "right_skin"}],
                    "keep_original": True,
                    "as_quilt": "left_skin",
                }
            ],
        )
        self.assertEqual(ops[0]["references"], [{"kind": "quilt", "id": 21}])

        model["revision"] = 2
        insp_after = {
            "quilts": [
                {"quilt_id": 21, "feature_ids": [42]},
                {"quilt_id": 25, "feature_ids": [80]},
            ]
        }
        result = {
            "success": True,
            "operations": [
                {
                    "index": 0,
                    "op": "mirror",
                    "label": "mir_skin",
                    "feature_id": 80,
                    "execution_status": "succeeded",
                    "effect_status": "committed",
                }
            ],
            "inspection": insp_after,
        }
        ledger = quilt_aliases.apply_job_result(
            model, ops, result, quilt_alias_plan=plan_meta, inspection=insp_after
        )
        self.assertEqual(ledger["right_skin"]["status"], "active")
        self.assertEqual(ledger["right_skin"]["quilt_id"], 21)
        self.assertEqual(ledger["left_skin"]["status"], "active")
        self.assertEqual(ledger["left_skin"]["quilt_id"], 25)
        self.assertEqual(ledger["left_skin"]["source_feature_id"], 80)

    def test_mirror_without_keep_original_invalidates_source(self) -> None:
        model = _make_model(
            revision=1,
            quilts=[{"quilt_id": 21, "feature_ids": [42]}],
            quilt_alias_entries={
                "orig_q": _active_entry("orig_q", revision=1, quilt_id=21, source_feature_id=42),
            },
        )
        ops, plan_meta = quilt_aliases.prepare_plan(
            model,
            [
                {
                    "op": "mirror",
                    "label": "mir_move",
                    "plane": {"kind": "datum_plane", "axis": "x"},
                    "references": [{"kind": "quilt_alias", "alias": "orig_q"}],
                    "keep_original": False,
                    "as_quilt": "moved_q",
                }
            ],
        )
        model["revision"] = 2
        insp_after = {"quilts": [{"quilt_id": 25, "feature_ids": [81]}]}
        result = {
            "success": True,
            "operations": [
                {
                    "index": 0,
                    "op": "mirror",
                    "label": "mir_move",
                    "feature_id": 81,
                    "execution_status": "succeeded",
                    "effect_status": "committed",
                }
            ],
            "inspection": insp_after,
        }
        ledger = quilt_aliases.apply_job_result(
            model, ops, result, quilt_alias_plan=plan_meta, inspection=insp_after
        )
        self.assertEqual(ledger["orig_q"]["status"], "invalidated")
        self.assertEqual(
            ledger["orig_q"]["invalidation_reason"],
            "removed_by_mirror_without_keep_original",
        )
        self.assertEqual(ledger["moved_q"]["status"], "active")
        self.assertEqual(ledger["moved_q"]["quilt_id"], 25)

    def test_delete_quilt_and_feature_state_delete_suppress_resume(self) -> None:
        model = _make_model(
            revision=1,
            quilts=[
                {"quilt_id": 21, "feature_ids": [42]},
                {"quilt_id": 22, "feature_ids": [43]},
            ],
            quilt_alias_entries={
                "q_del": _active_entry(
                    "q_del", revision=1, quilt_id=21, source_feature_id=42, source_label="f42"
                ),
                "q_sup": _active_entry(
                    "q_sup", revision=1, quilt_id=22, source_feature_id=43, source_label="f43"
                ),
            },
        )
        # Step 1: delete_quilt q_del and suppress f43
        ops, plan_meta = quilt_aliases.prepare_plan(
            model,
            [
                {
                    "op": "delete_quilt",
                    "label": "del_1",
                    "reference": {"kind": "quilt_alias", "alias": "q_del"},
                },
                {
                    "op": "feature_state",
                    "action": "suppress",
                    "targets": ["f43"],
                },
            ],
        )
        model["revision"] = 2
        insp_empty = {"quilts": []}
        result = {
            "success": True,
            "operations": [
                {
                    "index": 0,
                    "op": "delete_quilt",
                    "label": "del_1",
                    "feature_id": 90,
                    "target_quilt_id": 21,
                    "execution_status": "succeeded",
                    "effect_status": "committed",
                },
                {
                    "index": 1,
                    "op": "feature_state",
                    "action": "suppress",
                    "targets": [{"feature_id": 43, "label": "f43"}],
                    "execution_status": "succeeded",
                    "effect_status": "committed",
                },
            ],
            "inspection": insp_empty,
        }
        ledger = quilt_aliases.apply_job_result(
            model, ops, result, quilt_alias_plan=plan_meta, inspection=insp_empty
        )
        self.assertEqual(ledger["q_del"]["status"], "invalidated")
        self.assertEqual(ledger["q_del"]["invalidation_reason"], "deleted_by_delete_quilt")
        self.assertEqual(ledger["q_sup"]["status"], "invalidated")
        self.assertEqual(ledger["q_sup"]["invalidation_reason"], "suppressed_by_feature_state")

        # Step 2: resume f43 -> uniquely re-binds q_sup to surviving quilt 35
        model["revision"] = 3
        insp_resumed = {"quilts": [{"quilt_id": 35, "feature_ids": [43]}]}
        resume_ops = [{"op": "feature_state", "action": "resume", "targets": ["f43"]}]
        resume_res = {
            "success": True,
            "operations": [
                {
                    "index": 0,
                    "op": "feature_state",
                    "action": "resume",
                    "targets": [{"feature_id": 43, "label": "f43"}],
                    "execution_status": "succeeded",
                    "effect_status": "committed",
                }
            ],
            "inspection": insp_resumed,
        }
        ledger = quilt_aliases.apply_job_result(
            model, resume_ops, resume_res, inspection=insp_resumed
        )
        self.assertEqual(ledger["q_sup"]["status"], "active")
        self.assertEqual(ledger["q_sup"]["quilt_id"], 35)
        self.assertEqual(ledger["q_del"]["status"], "invalidated")


class TestQuiltAliasFailClosedAndReconciliation(unittest.TestCase):
    def test_fail_closed_on_ambiguous_ownership_never_guesses_by_bbox_or_area(self) -> None:
        # Even when quilt 51 has identical bbox/area to original and quilt 52 differs,
        # multiple quilts owned by feature 42 MUST be marked ambiguous and refused!
        model = _make_model(
            revision=2,
            quilts=[
                {
                    "quilt_id": 51,
                    "feature_ids": [42],
                    "area_mm2": 1000.0,
                    "bbox": [[0, 0, 0], [100, 10, 0]],
                },
                {
                    "quilt_id": 52,
                    "feature_ids": [42],
                    "area_mm2": 9999.0,
                    "bbox": [[0, 0, 0], [500, 500, 0]],
                },
            ],
            quilt_alias_entries={
                "ambig_q": _active_entry("ambig_q", revision=1, quilt_id=21, source_feature_id=42),
            },
        )
        events = quilt_aliases.reconcile_model_quilt_aliases(model)
        self.assertEqual(model["quilt_aliases"]["ambig_q"]["status"], "ambiguous")
        self.assertIsNone(model["quilt_aliases"]["ambig_q"]["quilt_id"])
        self.assertEqual(model["quilt_aliases"]["ambig_q"]["candidate_quilt_ids"], [51, 52])
        self.assertEqual(events[0]["event"], "ambiguous")

        with self.assertRaises(QuiltAliasError) as ctx:
            quilt_aliases.resolve_alias(model, "ambig_q")
        self.assertEqual(ctx.exception.code, "QUILT_ALIAS_AMBIGUOUS")
        self.assertEqual(ctx.exception.payload["candidate_quilt_ids"], [51, 52])

    def test_reconcile_retracks_reindexed_quilt_id_only_when_unique(self) -> None:
        model = _make_model(
            revision=2,
            quilts=[{"quilt_id": 88, "feature_ids": [42]}],
            quilt_alias_entries={
                "reindexed_q": _active_entry(
                    "reindexed_q", revision=1, quilt_id=21, source_feature_id=42
                ),
            },
        )
        events = quilt_aliases.reconcile_model_quilt_aliases(model)
        self.assertEqual(model["quilt_aliases"]["reindexed_q"]["status"], "active")
        self.assertEqual(model["quilt_aliases"]["reindexed_q"]["quilt_id"], 88)
        self.assertEqual(model["quilt_aliases"]["reindexed_q"]["previous_quilt_id"], 21)
        self.assertEqual(model["quilt_aliases"]["reindexed_q"]["revision"], 2)
        self.assertEqual(events[0]["event"], "rebound_after_reload")

    def test_fail_closed_on_stale_revision_model_mismatch_missing_and_conflict(self) -> None:
        # Stale revision
        model = _make_model(
            revision=5,
            quilts=[{"quilt_id": 21, "feature_ids": [42]}],
            quilt_alias_entries={
                "stale_q": _active_entry("stale_q", revision=4, quilt_id=21, source_feature_id=42),
            },
        )
        with self.assertRaises(QuiltAliasError) as ctx:
            quilt_aliases.resolve_alias(model, "stale_q")
        self.assertEqual(ctx.exception.code, "QUILT_ALIAS_REVISION_MISMATCH")

        # Model ID mismatch
        model_mismatch = _make_model(
            model_id="b" * 32,
            revision=1,
            quilts=[{"quilt_id": 21, "feature_ids": [42]}],
            quilt_alias_entries={
                "foreign_q": _active_entry(
                    "foreign_q", model_id="a" * 32, revision=1, quilt_id=21, source_feature_id=42
                ),
            },
        )
        with self.assertRaises(QuiltAliasError) as ctx:
            quilt_aliases.resolve_alias(model_mismatch, "foreign_q")
        self.assertEqual(ctx.exception.code, "QUILT_ALIAS_MODEL_MISMATCH")

        # Missing quilt in saved inspection
        model_missing = _make_model(
            revision=1,
            quilts=[{"quilt_id": 99, "feature_ids": [77]}],
            quilt_alias_entries={
                "gone_q": _active_entry("gone_q", revision=1, quilt_id=21, source_feature_id=42),
            },
        )
        with self.assertRaises(QuiltAliasError) as ctx:
            quilt_aliases.resolve_alias(model_missing, "gone_q")
        self.assertEqual(ctx.exception.code, "QUILT_ALIAS_MISSING_QUILT")

        # Ownership conflict in saved inspection
        model_conflict = _make_model(
            revision=1,
            quilts=[{"quilt_id": 21, "feature_ids": [999]}],
            quilt_alias_entries={
                "hijacked_q": _active_entry(
                    "hijacked_q", revision=1, quilt_id=21, source_feature_id=42
                ),
            },
        )
        with self.assertRaises(QuiltAliasError) as ctx:
            quilt_aliases.resolve_alias(model_conflict, "hijacked_q")
        self.assertEqual(ctx.exception.code, "QUILT_ALIAS_OWNERSHIP_CONFLICT")

        # Duplicate active alias conflict in prepare_plan
        model_dup = _make_model(
            revision=1,
            quilts=[{"quilt_id": 21, "feature_ids": [42]}],
            quilt_alias_entries={
                "dup_q": _active_entry("dup_q", revision=1, quilt_id=21, source_feature_id=42),
            },
        )
        with self.assertRaises(QuiltAliasError) as ctx:
            quilt_aliases.prepare_plan(
                model_dup,
                [{"op": "surface_fill", "label": "f2", "sketch": "sk2", "as_quilt": "dup_q"}],
            )
        self.assertEqual(ctx.exception.code, "QUILT_ALIAS_CONFLICT")

    def test_same_plan_chain_and_trim_mirror_guard(self) -> None:
        # Same-plan fill -> trim resolves to quilt_feature
        ops, meta = quilt_aliases.prepare_plan(
            None,
            [
                {"op": "surface_fill", "label": "f1", "sketch": "sk1", "as_quilt": "q1"},
                {
                    "op": "surface_trim",
                    "label": "t1",
                    "target": {"kind": "quilt_alias", "alias": "q1"},
                    "tool": {"kind": "datum_plane", "label": "FRONT"},
                    "keep_side": "one",
                    "as_quilt": "q1_trimmed",
                },
            ],
        )
        self.assertEqual(ops[1]["target"], {"kind": "quilt_feature", "label": "f1"})
        self.assertEqual(meta["resolutions"][0]["scope"], "same_plan")

        # Same-plan surface_trim -> mirror is refused Fail-Closed (BUG-374)
        with self.assertRaises(QuiltAliasError) as ctx:
            quilt_aliases.prepare_plan(
                None,
                [
                    {"op": "surface_fill", "label": "f1", "sketch": "sk1", "as_quilt": "q1"},
                    {
                        "op": "surface_trim",
                        "label": "t1",
                        "target": {"kind": "quilt_alias", "alias": "q1"},
                        "tool": {"kind": "datum_plane", "label": "FRONT"},
                        "keep_side": "one",
                        "as_quilt": "q1_trimmed",
                    },
                    {
                        "op": "mirror",
                        "label": "mir1",
                        "plane": {"kind": "datum_plane", "axis": "x"},
                        "references": [{"kind": "quilt_alias", "alias": "q1_trimmed"}],
                        "as_quilt": "q1_mir",
                    },
                ],
            )
        self.assertEqual(ctx.exception.code, "QUILT_ALIAS_SAME_PLAN_TRIM_MIRROR_UNSUPPORTED")

        # Same-plan delete_quilt followed by use fails closed
        with self.assertRaises(QuiltAliasError) as ctx:
            quilt_aliases.prepare_plan(
                None,
                [
                    {"op": "surface_fill", "label": "f1", "sketch": "sk1", "as_quilt": "q1"},
                    {
                        "op": "delete_quilt",
                        "label": "dq1",
                        "reference": {"kind": "quilt_alias", "alias": "q1"},
                    },
                    {
                        "op": "thicken",
                        "label": "th1",
                        "reference": {"kind": "quilt_alias", "alias": "q1"},
                        "thickness": 2.0,
                    },
                ],
            )
        self.assertEqual(ctx.exception.code, "QUILT_ALIAS_INVALIDATED")

    def test_submit_and_runner_offline_pipeline_integration(self) -> None:
        """Exercise generic_bridge.submit + run_generic_job end-to-end offline."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            creo_root = root / "creo"
            tpl_dir = creo_root / "Common Files" / "templates"
            tpl_dir.mkdir(parents=True)
            (tpl_dir / "mmns_part_solid_abs.prt").write_bytes(b"template")

            cfg = {"creo_root": str(creo_root), "generic_timeout_seconds": 120}

            def _fake_spawn(*_args, **_kwargs):
                class _Proc:
                    pid = 99999

                return _Proc(), True

            with (
                mock.patch.object(bridge, "ROOT", root),
                mock.patch.object(bridge, "JOBS", root / "jobs"),
                mock.patch.object(generic_bridge, "MODELS", root / "models"),
                mock.patch.object(bridge, "config", return_value=cfg),
                mock.patch.object(bridge, "admission_holder", return_value=None),
                mock.patch.object(bridge, "spawn_detached_runner", side_effect=_fake_spawn),
                mock.patch.object(bridge, "write_channel_claim"),
                mock.patch(
                    "creo_mechdog.creo_startup.check_blocking_dialogs",
                    return_value={"blocking": False},
                ),
            ):
                # Job 1: create sketch + surface_fill(as_quilt="base_q")
                accepted1 = generic_bridge.submit(
                    [
                        {
                            "op": "sketch",
                            "label": "sk1",
                            "plane": "XY",
                            "entities": [
                                {"type": "rectangle", "name": "r1", "min": [0, 0], "max": [40, 20]}
                            ],
                        },
                        {
                            "op": "surface_fill",
                            "label": "fill1",
                            "sketch": "sk1",
                            "as_quilt": "base_q",
                        },
                    ],
                    model_name="alias_e2e_part",
                )
                model_id = accepted1["model_id"]
                job1_id = accepted1["job_id"]
                job1_dir = root / "jobs" / job1_id
                part_out = root / "models" / model_id / "output" / "alias_e2e_part.prt.1"
                part_out.parent.mkdir(parents=True, exist_ok=True)
                part_out.write_bytes(b"prt-v1")

                native_res1 = {
                    "success": True,
                    "saved_file_reloaded_and_verified": True,
                    "part_file": str(part_out),
                    "operations": [
                        {
                            "index": 0,
                            "op": "sketch",
                            "label": "sk1",
                            "feature_id": 10,
                            "succeeded": True,
                        },
                        {
                            "index": 1,
                            "op": "surface_fill",
                            "label": "fill1",
                            "feature_id": 11,
                            "quilt_id": 21,
                            "succeeded": True,
                        },
                    ],
                    "aliases": {
                        "sk1": {"op": "sketch", "feature_id": 10},
                        "fill1": {"op": "surface_fill", "feature_id": 11, "quilt_id": 21},
                    },
                    "inspection": {
                        "quilts": [{"quilt_id": 21, "feature_ids": [11], "surface_count": 1}],
                        "features": [{"id": 10, "name": "SK1"}, {"id": 11, "name": "FILL1"}],
                    },
                }

                def _fake_worker1(_exe, directory, _request, _manifest, _log):
                    (directory / "native_result.json").write_text(
                        json.dumps(native_res1), encoding="utf-8"
                    )
                    return 0

                with (
                    mock.patch.object(bridge, "build_native", return_value=root / "worker.exe"),
                    mock.patch.object(
                        generic_bridge, "_run_worker_with_watchdog", side_effect=_fake_worker1
                    ),
                    mock.patch("creo_mechdog.capability_pages.record_session_verified_ops"),
                ):
                    manifest1 = bridge.read_json(job1_dir / "job.json")
                    generic_bridge.run_generic_job(job1_id, manifest1)

                # Verify persisted model has active quilt_alias "base_q" -> quilt_id 21
                m1 = generic_bridge.model_info(model_id)
                self.assertEqual(m1["revision"], 1)
                self.assertEqual(m1["quilt_aliases"]["base_q"]["quilt_id"], 21)
                self.assertEqual(m1["quilt_aliases"]["base_q"]["status"], "active")

                # Job 2: cross-job surface_trim referencing quilt_alias "base_q"
                accepted2 = generic_bridge.submit(
                    [
                        {
                            "op": "surface_trim",
                            "label": "trim1",
                            "target": {"kind": "quilt_alias", "alias": "base_q"},
                            "tool": {"kind": "datum_plane", "label": "FRONT"},
                            "keep_side": "one",
                            "as_quilt": "trimmed_q",
                        }
                    ],
                    model_id=model_id,
                    expected_revision=1,
                )
                req2 = bridge.read_json(root / "jobs" / accepted2["job_id"] / "request.json")
                # Native request receives concrete integer quilt id 21, no raw as_quilt
                self.assertEqual(req2["operations"][0]["target"], {"kind": "quilt", "id": 21})
                self.assertNotIn("as_quilt", req2["operations"][0])
                self.assertEqual(req2["quilt_alias_plan"]["resolutions"][0]["alias"], "base_q")


if __name__ == "__main__":
    unittest.main()
