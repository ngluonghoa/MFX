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

    def test_p769_support_inventory_preserves_absent_empty_and_unresolved_keys(self):
        rows = tuple(SimpleNamespace(support=SimpleNamespace(development_status=s))
                     for s in ("ABSENT", "EMPTY", "UNRESOLVED_ONLY", "MATCHED", "MATCHED"))
        report = SimpleNamespace(key_rows=rows)
        self.assertEqual(artifact._support_inventory(report, "development"),
                         {"ABSENT": 1, "EMPTY": 1, "MATCHED": 2, "UNRESOLVED_ONLY": 1})
        with self.assertRaises(ValueError):
            artifact._support_inventory(report, "pooled")

    def test_p770_unique_opportunities_not_equal_to_repeated_label_members(self):
        values = dict(zip(artifact._OPPORTUNITY_FIELDS, (5, 3, 3, 2, 2, 1, 2, 2)))
        concentration = SimpleNamespace(**values)
        report = SimpleNamespace(overlap=SimpleNamespace(holdout=SimpleNamespace(concentration=concentration)))
        self.assertEqual(artifact._opportunity_inventory(report, "holdout"), values)
        concentration.unique_complete = 4
        with self.assertRaises(ValueError):
            artifact._opportunity_inventory(report, "holdout")

    def test_p771_caveats_are_counted_without_discarding_unsupported_keys(self):
        rows = (SimpleNamespace(support_caveats=("HOLDOUT_ABSENT", "DELETION_INCOMPLETE_SUPPORT")),
                SimpleNamespace(support_caveats=("HOLDOUT_ABSENT",)),
                SimpleNamespace(support_caveats=()))
        self.assertEqual(artifact._caveat_inventory(SimpleNamespace(key_rows=rows)),
                         {"DELETION_INCOMPLETE_SUPPORT": 1, "HOLDOUT_ABSENT": 2})

    def test_p772_manifest_refuses_untyped_or_authority_bearing_report(self):
        with self.assertRaises(ValueError):
            artifact._manifest(SimpleNamespace(action="NO_SIGNAL"))
        from mfx_research.p757_sim_integrated_validation import SimIntegratedValidation
        report = SimIntegratedValidation("a"*64, None, None, None, None, (), (), "b"*64,
                                         release_ready=True)
        with self.assertRaises(ValueError):
            artifact._manifest(report)

    def test_p773_encoding_is_deterministic_exact_and_size_bounded(self):
        self.assertEqual(artifact._encode_artifact({"z": 0, "a": False}),
                         b'{"a":false,"z":0}')
        with self.assertRaises(ValueError):
            artifact._encode_artifact({"x": "z"*artifact._MAX_ARTIFACT_BYTES})

    def test_p774_reader_rejects_duplicate_keys_noncanonical_and_wrong_schema(self):
        canonical = artifact._encode_artifact({"schema": artifact._SCHEMA, "x": 0})
        self.assertEqual(artifact._decode_artifact(canonical)["x"], 0)
        for bad in (canonical+b" ", canonical.replace(b'"x":0', b'"x":1,"x":0'),
                    b'{"schema":"other"}', bytearray(canonical), b"\xff", b"",
                    b'{"schema":"mfx.sim.validation-artifact.v1","x":NaN}'):
            with self.assertRaises(ValueError):
                artifact._decode_artifact(bad)

    def test_p775_actual_validation_artifact_binds_reports_and_excludes_raw_events(self):
        from test_mfx_p717_sim_holdout_comparison import TestHoldoutComparison
        args = TestHoldoutComparison()._actual()
        payload = artifact.run_validation_artifact(MfxMode.VALIDATION, *args)
        manifest = artifact._decode_artifact(payload)
        self.assertEqual(manifest["digests"]["evidence"], args[0].receipt_sha256)
        self.assertEqual((manifest["key_count"], manifest["label_count"]), (32, 16))
        self.assertEqual(manifest["action"], "NO_SIGNAL")
        self.assertFalse(manifest["market_oos_verified"])
        for forbidden in (b"event_id", b"decision", b"displacement", b"price"):
            self.assertNotIn(forbidden, payload)
        self.assertEqual(sum(manifest["development_support"].values()), 32)

    def test_p776_independent_rebuild_rejects_canonical_forged_manifest(self):
        from test_mfx_p717_sim_holdout_comparison import TestHoldoutComparison
        args = TestHoldoutComparison()._actual()
        payload = artifact.run_validation_artifact(MfxMode.VALIDATION, *args)
        self.assertEqual(artifact.verify_validation_artifact(payload, MfxMode.VALIDATION, *args),
                         payload)
        manifest = artifact._decode_artifact(payload)
        manifest["release_ready"] = True
        forged = artifact._encode_artifact(manifest)
        with self.assertRaisesRegex(ValueError, "P776_EXACT"):
            artifact.verify_validation_artifact(forged, MfxMode.VALIDATION, *args)
