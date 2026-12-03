"""Synthetic cohort transition regressions."""
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from mfx_research import p797_sim_validation_cohort_transition as cohort
from mfx_research.unified_modes import MfxMode

_T = datetime(2026, 1, 1, tzinfo=timezone.utc)


def _event(identity, fold=0, minute=0, partition="VALIDATION"):
    from mfx_research.p697_sim_walk_validation_report import SimValidationEvent
    return SimValidationEvent(fold, identity, _T+timedelta(minutes=minute), partition)


def _report(*events):
    return SimpleNamespace(events=events)


class TestCohortTransition(unittest.TestCase):
    def test_p797_event_index_preserves_purged_and_unresolved_and_rejects_duplicate(self):
        a, b = _event("SIM:A"), _event("SIM:B", partition="PURGED_VALIDATION_BOUNDARY")
        self.assertEqual(cohort._event_index(_report(b, a)), {"SIM:A": a, "SIM:B": b})
        with self.assertRaisesRegex(ValueError, "P797_DUPLICATE"):
            cohort._event_index(_report(a, replace(a, fold_index=1)))

    def test_p798_identity_namespace_requires_same_template_anchor_and_stride(self):
        freeze = SimpleNamespace(template_sha256="a")
        plan = SimpleNamespace(cadence=SimpleNamespace(anchor=_T), stride=timedelta(hours=1))
        args = (None, freeze, None, None, None, None, None, None, plan)
        self.assertTrue(cohort._same_namespace(args, args))
        for changed in (SimpleNamespace(cadence=plan.cadence, stride=timedelta(hours=2)),
                        SimpleNamespace(cadence=SimpleNamespace(anchor=_T+timedelta(hours=1)),
                                        stride=plan.stride)):
            self.assertFalse(cohort._same_namespace(args, (*args[:8], changed)))
        self.assertFalse(cohort._same_namespace(args, (None, SimpleNamespace(template_sha256="b"), *args[2:])))
