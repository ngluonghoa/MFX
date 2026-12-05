import copy
import unittest

from tools.mfx_cep002_compare import compare_reports, unique


class AuditComparisonTests(unittest.TestCase):
    def setUp(self):
        self.full = {"audit_mode": "FULL_LIVE_GITHUB", "main_sha": "a"*40,
                     "ledger_fingerprint": "b"*64, "record_count": 111, "completed": 651,
                     "bcg": "PASS", "pre_end": "REVIEW_REQUIRED", "api_requests": 1059,
                     "immutable_commit_cache_hits": 733, "acceptance_authority": False,
                     "incremental_baseline_authorized": False, "parked_drafts": [{"pr": 8, "draft": True}],
                     "main_matches_ledger": False}
        self.inc = {**copy.deepcopy(self.full), "audit_mode": "INCREMENTAL_IMMUTABLE_CANDIDATE",
                    "api_requests": 500, "immutable_commit_cache_hits": 800,
                    "immutable_workflow_cache_hits": 111, "baseline_records": 111,
                    "new_records": 0, "all_mutable_receipt_checks_live": True}

    def test_same_snapshot_measurement_is_not_authority(self):
        result = compare_reports(self.full, self.inc)
        self.assertEqual(result["api_requests_saved"], 559)
        self.assertTrue(result["semantic_parity"])
        self.assertFalse(result["acceptance_authority"])
        self.assertFalse(result["native_archive_identity_verified_by_this_tool"])

    def test_no_savings_is_reported_without_claiming_speedup(self):
        self.inc["api_requests"] = 1060
        self.assertEqual(compare_reports(self.full, self.inc)["api_requests_saved"], -1)

    def test_every_semantic_field_must_match(self):
        for key, value in (("main_sha", "c"*40), ("ledger_fingerprint", "d"*64),
                           ("main_matches_ledger", 0), ("parked_drafts", []),
                           ("future_field", "drift")):
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "SEMANTIC_DRIFT"):
                compare_reports(self.full, {**self.inc, key: value})

    def test_fallback_or_authority_cannot_pass(self):
        for key, value in (("audit_mode", "FULL_LIVE_GITHUB_FALLBACK"),
                           ("acceptance_authority", True), ("incremental_baseline_authorized", True),
                           ("bcg", "FAIL"), ("pre_end", "CONSISTENT"),
                           ("all_mutable_receipt_checks_live", False)):
            with self.subTest(key=key), self.assertRaises(ValueError):
                compare_reports(self.full, {**self.inc, key: value})

    def test_invalid_measurements_fail(self):
        for key, value in (("api_requests", True), ("api_requests", 0),
                           ("immutable_workflow_cache_hits", -1), ("baseline_records", 110),
                           ("new_records", False), ("immutable_commit_cache_hits", -1)):
            with self.subTest(key=key), self.assertRaises(ValueError):
                compare_reports(self.full, {**self.inc, key: value})

    def test_duplicate_json_key_rejected(self):
        with self.assertRaisesRegex(ValueError, "DUPLICATE_KEY"):
            unique([("key", 1), ("key", 2)])


if __name__ == "__main__":
    unittest.main()
