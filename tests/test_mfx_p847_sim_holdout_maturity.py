"""Exact longitudinal synthetic maturity accounting; no market data."""
from dataclasses import replace
from datetime import timedelta
from types import SimpleNamespace as ns
import unittest
from unittest.mock import patch

from mfx_research import p847_sim_holdout_maturity as maturity
from mfx_research.unified_modes import MfxMode

LONG = "ENTRY_LONG_CANDIDATE"


def _event(identity, decision=1):
    return ns(fold_index=2, event_id=identity, decision=decision)


def _cohort(label, selected, complete=()):
    return ns(fold_index=2, label=label, role=LONG, selected=selected,
              complete=complete, unresolved=tuple(i for i in selected if i not in complete))


def _report(events, cohorts=()):
    return ns(events=tuple(events), cohorts=tuple(cohorts))


class TestHoldoutMaturity(unittest.TestCase):
    def test_p847_first_event_origin_is_not_recounted_and_clock_cannot_drift(self):
        a, b = _event("a"), _event("b", 2)
        old = _report((a,))
        new = _report((a, b))
        self.assertEqual(maturity._event_origins((old, new, new)), {(2,"a"):0,(2,"b"):1})
        for bad in (_report((b,)), _report((_event("a",2),)), _report((a,a))):
            with self.assertRaisesRegex(ValueError,"P847"):
                maturity._event_origins((old,bad))
