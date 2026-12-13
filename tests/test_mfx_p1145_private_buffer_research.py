"""P1145 private boundary comparator uses strict buffered closes, not fills."""
from dataclasses import replace
from decimal import Decimal
import json
from unittest import TestCase

from mfx_research.p230_private_boundary_path import (
    PrivateBoundaryPath, PrivateBoundaryReceipt, PrivateSetupBoundary,
)
from mfx_research.unified_modes import MfxMode
from test_mfx_p278_d1_vintage_research import BASE
from mfx_research.p1145_private_buffer_research import (
    evaluate_private_buffered_invalidation, summarize_private_buffer_research,
)


def path(distance, complete=True):
    minimum = None if distance is None else Decimal(distance)
    return PrivateBoundaryPath(0 if minimum is None else 1, complete, minimum,
                               minimum is not None and minimum < 0)


def receipt(h1, h4):
    return PrivateBoundaryReceipt(BASE, (PrivateSetupBoundary("B2", h1, h4),
                                        PrivateSetupBoundary("S2", h1, h4)))


class P1145Tests(TestCase):
    def test_p1145_strict_mirrored_buffer_boundary_and_unknown(self):
        p = Decimal("0.00005")
        intact = receipt(path("-0.00005"), path(None))
        self.assertEqual(evaluate_private_buffered_invalidation(intact, buffer=p),
                         (("B2", False), ("S2", False)))
        breached = receipt(path("-0.000051", False), None)
        self.assertEqual(evaluate_private_buffered_invalidation(breached, buffer=p),
                         (("B2", True), ("S2", True)))
        incomplete = receipt(path("-0.000049", False), path(None))
        self.assertEqual(evaluate_private_buffered_invalidation(incomplete, buffer=p),
                         (("B2", None), ("S2", None)))
        missing_anchor = receipt(None, path(None))
        self.assertEqual(evaluate_private_buffered_invalidation(missing_anchor, buffer=p),
                         (("B2", None), ("S2", None)))

    def test_p1145_profile_sensitivity_and_no_direction_or_price_leak(self):
        row = receipt(path("-0.000051", False), path(None))
        report = summarize_private_buffer_research((row,), mode=MfxMode.VALIDATION)
        self.assertEqual([p["INVALIDATED"] for p in report["profiles"].values()], [2, 2, 0])
        self.assertEqual(report["profiles"]["0.0001"]["UNKNOWN"], 2)
        self.assertFalse(report["parameter_selected"])
        self.assertFalse(report["historical_oos_qualified"])
        self.assertNotIn("-0.000051", json.dumps(report))
        self.assertNotIn('"B2"', json.dumps(report))
        self.assertNotIn('"S2"', json.dumps(report))
        with self.assertRaisesRegex(ValueError, "DISTINCT_SETUP_CLOCKS"):
            summarize_private_buffer_research((row, row))

    def test_p1145_rejects_forged_receipts_and_production(self):
        a = receipt(path(None), path(None))
        with self.assertRaisesRegex(ValueError, "AUTHORITY_DRIFT"):
            evaluate_private_buffered_invalidation(
                replace(a, invalidation_rule_approved=True), buffer=Decimal("0"))
        with self.assertRaisesRegex(ValueError, "BUFFER_REQUIRED"):
            evaluate_private_buffered_invalidation(a, buffer=Decimal("NaN"))
        with self.assertRaisesRegex(ValueError, "DISTANCE_DRIFT"):
            evaluate_private_buffered_invalidation(
                receipt(PrivateBoundaryPath(1, True, None, False), path(None)),
                buffer=Decimal("0"))
        with self.assertRaisesRegex(ValueError, "PRODUCTION_PROFILE"):
            summarize_private_buffer_research((a,), mode=MfxMode.PRODUCTION)

    def test_p1145_existing_private_replay_has_bounded_profile_receipt(self):
        from test_mfx_p237_private_setup_context_identity import run
        replay = run()
        public = replay.public_summary()
        report = public["option_b_buffered_invalidation_research"]
        self.assertEqual(report["setups"], len(replay.joint_clock_samples))
        self.assertTrue(all(sum(row.values()) == 2 * report["setups"]
                            for row in report["profiles"].values()))
        self.assertFalse(report["may_publish_buy_sell"])
