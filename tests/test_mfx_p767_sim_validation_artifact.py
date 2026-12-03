"""Synthetic validation artifact regressions, no market or release authority."""
import unittest
from types import SimpleNamespace

from mfx_research import p767_sim_validation_artifact as artifact
from mfx_research.unified_modes import MfxMode


class TestValidationArtifact(unittest.TestCase):
    def test_p767_validation_export_refuses_research_production_and_string_alias(self):
        self.assertIsNone(artifact.require_validation_artifact_mode(MfxMode.VALIDATION))
        for mode in (MfxMode.RESEARCH, MfxMode.PRODUCTION, "VALIDATION"):
            with self.assertRaises((TypeError, ValueError)):
                artifact.require_validation_artifact_mode(mode)

    def test_p768_complete_receipt_inventory_refuses_invalid_digest(self):
        report = SimpleNamespace(evidence_sha256="a"*64, receipt_sha256="b"*64)
        for name, digit in zip(("comparison", "sensitivity", "magnitude", "overlap"), "cdef"):
            setattr(report, name, SimpleNamespace(receipt_sha256=digit*64))
        values = artifact._identities(report)
        self.assertEqual(set(values), {"evidence", "integrated", "comparison",
                                      "sensitivity", "magnitude", "overlap"})
        report.overlap.receipt_sha256 = "F"*64
        with self.assertRaises(ValueError):
            artifact._identities(report)
