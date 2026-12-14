"""P1157 paired transitions distinguish incomplete from intact."""
import json
from dataclasses import replace
from unittest import TestCase

from mfx_research.unified_modes import MfxMode
from test_mfx_p1145_private_buffer_research import path, receipt
from tools.mfx_p1157_buffer_transition import buffer_transitions


class P1157Tests(TestCase):
    def test_paired_boundary_transitions_and_redaction(self):
        a = receipt(path("-0.00005"), path(None))
        b = replace(receipt(path("-0.000051", False), None),
                    cutoff_utc=a.cutoff_utc.replace(hour=1))
        r = buffer_transitions((a, b))
        self.assertEqual(r["transitions"]["0_TO_0.00005"]["INVALIDATED_TO_INTACT_OBSERVED_GRID"], 2)
        self.assertEqual(r["transitions"]["0.00005_TO_0.0001"]["INVALIDATED_TO_UNKNOWN"], 2)
        self.assertNotIn("-0.000051", json.dumps(r))
        self.assertNotIn('"B2"', json.dumps(r))
        self.assertFalse(r["parameter_selected"])

    def test_duplicate_and_production_rejected(self):
        a = receipt(path(None), path(None))
        with self.assertRaisesRegex(ValueError, "DISTINCT_SETUP_CLOCKS"):
            buffer_transitions((a, a))
        with self.assertRaisesRegex(ValueError, "PRODUCTION_PROFILE"):
            buffer_transitions((), mode=MfxMode.PRODUCTION)
        self.assertEqual(buffer_transitions(())["sides_per_transition"], 0)
