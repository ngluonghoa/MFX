"""P900+ independent full-history M5 source evidence, hermetic fixtures only."""
from datetime import timedelta
from unittest import TestCase
from test_a04_p66_readonly_m5_h4_live_parity import START, NOW, ReadOnlyStore, seed_m5
from tools.run_mfx_m5_h4_live_parity_audit import _m5_archive
from tools.mfx_m5_rolling_manifest_audit import MAX_ROOTED_MANIFESTS


class FullM5Tests(TestCase):
    def test_p900_extended_raw_audit_is_explicit_and_checks_old_bytes(self):
        store = ReadOnlyStore()
        seed_m5(store, range(257))
        with self.assertRaisesRegex(ValueError, "TOO_LARGE"):
            _m5_archive(store, now_utc=NOW)
        bars, evidence = _m5_archive(store, now_utc=NOW, max_hours=MAX_ROOTED_MANIFESTS)
        self.assertEqual(len(bars), 257*12)
        self.assertEqual(evidence["m5_manifest_chunk_pairs_full_sha_verified"], 257)
        self.assertTrue(evidence["m5_full_bounded_chain_verified"])
        with self.assertRaisesRegex(ValueError, "P900_EXACT"):
            _m5_archive(store, now_utc=NOW, max_hours=1025)
        store.records["chunk"][min(store.records["chunk"])]["bars"][0]["close"] = "1.10060"
        with self.assertRaises(ValueError):
            _m5_archive(store, now_utc=NOW, max_hours=MAX_ROOTED_MANIFESTS)
