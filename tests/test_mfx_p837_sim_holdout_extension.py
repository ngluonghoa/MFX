"""Nested holdout continuation checks; all fixtures are synthetic."""
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from types import SimpleNamespace as ns
import unittest
from unittest.mock import patch

from mfx_research import p837_sim_holdout_extension as extension
from mfx_research.unified_modes import MfxMode

CLOCK = datetime(2026, 1, 1, tzinfo=timezone.utc)


def _args(end, count=1, *, start=CLOCK+timedelta(minutes=5), scope="fixed", inputs=()):
    window = ns(frozen_at=CLOCK, start=start, end=end)
    freeze = ns(**{name: scope for name in extension._FIXED}, event_count=count)
    return (None, freeze, window, *("fixed",)*9, None, inputs)


class TestHoldoutExtension(unittest.TestCase):
    def test_p837_requires_strict_clock_and_unchanged_frozen_development(self):
        a = _args(CLOCK+timedelta(hours=1))
        b = _args(CLOCK+timedelta(hours=2))
        extension._fixed_scope(a, b)
        for bad in (a, _args(CLOCK+timedelta(minutes=30)),
                    _args(b[2].end, start=CLOCK+timedelta(minutes=10)),
                    _args(b[2].end, scope="changed"), (*b[:3], "changed", *b[4:])):
            with self.assertRaisesRegex(ValueError, "P837"):
                extension._fixed_scope(a, bad)
