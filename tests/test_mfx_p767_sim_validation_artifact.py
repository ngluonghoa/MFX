"""Synthetic validation artifact regressions, no market or release authority."""
import unittest

from mfx_research import p767_sim_validation_artifact as artifact
from mfx_research.unified_modes import MfxMode


class TestValidationArtifact(unittest.TestCase):
    def test_p767_validation_export_refuses_research_production_and_string_alias(self):
        self.assertIsNone(artifact.require_validation_artifact_mode(MfxMode.VALIDATION))
        for mode in (MfxMode.RESEARCH, MfxMode.PRODUCTION, "VALIDATION"):
            with self.assertRaises((TypeError, ValueError)):
                artifact.require_validation_artifact_mode(mode)
