"""Regressions for ordered synthetic Validation series evidence."""
import unittest
from unittest.mock import patch

from mfx_research import p827_sim_validation_series as series
from mfx_research.unified_modes import MfxMode

ARGS = (None,) * 14


class TestValidationSeries(unittest.TestCase):
    def test_p827_exact_bounded_inventory_and_validation_only(self):
        mode = MfxMode.VALIDATION
        series._inventory(mode, (b"a", b"b"), (ARGS, ARGS))
        for artifacts, args in (((b"a",), (ARGS,)), ((b"a", b"b"), (ARGS,)),
                                ([b"a", b"b"], (ARGS, ARGS)),
                                ((b"a", bytearray(b"b")), (ARGS, ARGS)),
                                ((b"a", b""), (ARGS, ARGS)),
                                ((b"a", b"b"*16385), (ARGS, ARGS)),
                                ((b"a",)*9, (ARGS,)*9),
                                ((b"a", b"b"), (ARGS, ()))):
            with self.subTest(artifacts=type(artifacts)), self.assertRaisesRegex(ValueError, "P827"):
                series._inventory(mode, artifacts, args)
        with self.assertRaises(ValueError):
            series._inventory(MfxMode.RESEARCH, (b"a", b"b"), (ARGS, ARGS))
