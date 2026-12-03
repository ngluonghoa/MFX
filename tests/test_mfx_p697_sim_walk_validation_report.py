"""Regression tests for cross-fold validation accounting (synthetic only)."""
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import unittest

from mfx_research.p687_sim_walk_forward import (
    SimWalkForwardEvent, SimWalkForwardLabel, SimWalkForwardCohort,
)
from test_mfx_p687_sim_walk_forward import _plan
from mfx_research import p697_sim_walk_validation_report as report


def _clock(minutes):
    return datetime(2026, 1, 1, tzinfo=timezone.utc) + timedelta(minutes=minutes)


def _event(fold, identity, minute, state="VALIDATION"):
    return SimWalkForwardEvent(fold, identity, _clock(minute), (state,)*2, state, "a"*64)


class TestValidationReport(unittest.TestCase):
    def test_p697_validation_census_keeps_purged_rows_and_rejects_duplicate_identity(self):
        a = _event(0, "A", 70)
        b = _event(1, "B", 145, "PURGED_VALIDATION_BOUNDARY")
        c = _event(0, "C", 90, "VALIDATION_UNRESOLVED")
        rows = report._validation_events(_plan(), (b, c, a))
        self.assertEqual([(r.fold_index, r.event_id, r.partition) for r in rows],
                         [(0, "A", "VALIDATION"), (0, "C", "VALIDATION_UNRESOLVED"),
                          (1, "B", "PURGED_VALIDATION_BOUNDARY")])
        with self.assertRaises(ValueError):
            report._validation_events(_plan(), (a, replace(b, event_id="A")))
        with self.assertRaises(ValueError):
            report._validation_events(_plan(), (replace(a, decision=_clock(60)),))
