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
