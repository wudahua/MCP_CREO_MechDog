"""Offline only. Synthetic receipts exercise the private Task 3.2 verifier."""

import io
import math
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest.mock import Mock

from pydantic import ValidationError

from creo_mechdog.capabilities import REGISTERED_OPERATIONS
from creo_mechdog.modeling_recipes import reference_route
from creo_mechdog.quilt_offset_probe import OffsetFailure, OffsetReceipt, QuiltOffsetProbe
from creo_mechdog.schema import validate_operations
from creo_mechdog.validation_errors import OperationValidationError
from tools.live_tests import test_feat271_task32_quilt_offset_live as driver


def snapshot():
    return dict(
        revision=1,
        source_quilt_id=7,
        source_geometry_sha256="a" * 64,
        nonempty_quilt_ids=[7],
        solid_body_count=0,
    )


def success():
    return dict(
        status="succeeded",
        route="standard_quilt_offset",
        feature_type="PRO_FEAT_OFFSET",
        result_kind="quilt",
        source_quilt_id=7,
        quilt_id=11,
        before=snapshot(),
        after=dict(snapshot(), revision=2, nonempty_quilt_ids=[7, 11]),
        measured_normal_distance_mm=1.5,
        direction="outward",
        saved_file_reloaded_and_verified=True,
    )


def failure(reason):
    return dict(
        status="failed",
        reason=reason,
        stage="regeneration",
        api="fixture",
        pro_error=-1,
        pro_error_list=[],
        before=snapshot(),
        after=snapshot(),
        rollback_verified=True,
    )


def measured(radius):
    return dict(
        saved_file_reloaded_and_verified=True,
        spheres={
            key: dict(radius_mm=r, area_mm2=4 * math.pi * r * r, center_distance_from_origin_mm=0)
            for key, r in (("7", radius), ("11", radius + 1.5))
        },
    )


class QuiltOffsetTest(unittest.TestCase):
    def test_schema(self):
        op = driver.request(7)
        for value in (True, "1", 0, -1, 100001, math.inf, math.nan, None):
            with self.subTest(distance=value), self.assertRaises(ValidationError):
                QuiltOffsetProbe.model_validate(dict(op, distance=value))
        for ref in (
            {"kind": "body", "id": 7},
            {"kind": "quilt", "id": True},
            {"kind": "quilt", "id": -1},
            {"kind": "quilt", "id": 2**31},
            {"kind": "quilt", "id": "1"},
            {},
            [],
        ):
            with self.subTest(ref=ref), self.assertRaises(ValidationError):
                QuiltOffsetProbe.model_validate(dict(op, reference=ref))
        for patch in (dict(direction="auto"), dict(side="one"), dict(direction=None)):
            with self.assertRaises(ValidationError):
                QuiltOffsetProbe.model_validate({**op, **patch})
        del op["direction"]
        with self.assertRaises(ValidationError):
            QuiltOffsetProbe.model_validate(op)

    def test_closed(self):
        self.assertNotIn("quilt_offset", REGISTERED_OPERATIONS)
        self.assertEqual(driver.offline()["reference"], reference_route("standard_quilt_offset"))
        with self.assertRaises(OperationValidationError) as caught:
            validate_operations([*driver.revolve_plan(), driver.request(7)])
        self.assertNotIn("surface_offset", str(caught.exception))
        self.assertEqual(caught.exception.errors()[0]["type"], "quilt_offset_unavailable")
        with redirect_stdout(io.StringIO()) as output:
            self.assertEqual(driver.main(["--live", "--confirm-session-usable"]), 2)
        self.assertIn("blocked", output.getvalue())

    def test_live_requires_confirmation_before_adapter_use(self):
        adapter = Mock()
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as caught:
            driver.main(["--live"], adapter=adapter)
        self.assertEqual(caught.exception.code, 2)
        adapter.build.assert_not_called()

    def test_receipt(self):
        receipt = OffsetReceipt.model_validate(success())
        self.assertNotEqual(receipt.source_quilt_id, receipt.quilt_id)
        for patch in (
            dict(quilt_id=7),
            dict(source_quilt_id=11),
            dict(result_kind="wall"),
            dict(feature_type="PRO_FEAT_FLX_OGF"),
            dict(volume_mm3=10),
            dict(saved_file_reloaded_and_verified=False),
            dict(measured_normal_distance_mm=None),
        ):
            with self.subTest(patch=patch), self.assertRaises(ValidationError):
                OffsetReceipt.model_validate({**success(), **patch})
        for patch in (
            dict(source_geometry_sha256="b" * 64),
            dict(nonempty_quilt_ids=[11]),
            dict(nonempty_quilt_ids=[7, 8, 11]),
            dict(solid_body_count=1),
        ):
            raw = success()
            raw["after"].update(patch)
            with self.assertRaises(ValidationError):
                OffsetReceipt.model_validate(raw)

    def test_failures(self):
        for reason in (
            "invalid_source",
            "ambiguous_direction",
            "excessive_offset",
            "self_intersection",
            "regeneration_failed",
        ):
            raw = failure(reason)
            self.assertEqual(OffsetFailure.model_validate(raw).reason, reason)
            with self.assertRaises(ValidationError):
                OffsetFailure.model_validate(dict(raw, rollback_verified=False))
            raw["after"]["revision"] += 1
            with self.assertRaises(ValidationError):
                OffsetFailure.model_validate(raw)

    def test_synthetic_sequence(self):
        adapter = Mock()
        adapter.build.return_value = ("fixture", snapshot())
        adapter.offset.side_effect = [
            success(),
            failure("excessive_offset"),
            failure("self_intersection"),
            failure("regeneration_failed"),
        ]
        adapter.reload_and_measure.side_effect = [measured(8), measured(9)]
        adapter.edit_radius.return_value = 3
        adapter.trim_copy.side_effect = [
            dict(
                saved_file_reloaded_and_verified=True,
                target_quilt_id=q,
                retained_area_mm2=2 * math.pi * r * (r - 4),
            )
            for q, r in ((7, 8), (11, 9.5))
        ]
        driver.run_live(adapter)
        self.assertEqual(
            [call.args[2][-1]["target"]["id"] for call in adapter.trim_copy.call_args_list], [7, 11]
        )
        self.assertTrue(adapter.offset.call_args.kwargs["inject_regen_failure"])
        with self.assertRaises(ValueError):
            driver.verify_spheres(measured(8), OffsetReceipt.model_validate(success()), 9)
