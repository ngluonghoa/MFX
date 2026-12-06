"""Governance regressions; no functional checkpoint credit."""
from dataclasses import replace
import unittest

from tools.mfx_ci_admission import PRIdentity, Run, queue_advice, staging_advice


class AdmissionTests(unittest.TestCase):
    def setUp(self):
        self.pr = PRIdentity("ngluonghoa/MFX", 463, 7, "a"*40, "b"*40, "c"*40)
        self.run_now = Run("ngluonghoa/MFX", 463, 7, 100, 1, "pull_request",
                           "a"*40, "b"*40, "c"*40, "queued")

    def reasons(self, *runs):
        rows = queue_advice(self.pr, runs)
        self.assertTrue(all(r["cancel_authorized"] is False for r in rows))
        return [r["advice"] for r in rows]

    def test_group_stages_until_complete(self):
        self.assertEqual(staging_advice(10, eligible_scope_complete=False), "STAGE_WITHOUT_PR")
        self.assertEqual(staging_advice(10, eligible_scope_complete=True), "PUBLISH_GROUP_ONCE")
        self.assertEqual(staging_advice(25, eligible_scope_complete=True), "PUBLISH_GROUP_ONCE")

    def test_short_scope_requires_reason(self):
        self.assertEqual(staging_advice(3, eligible_scope_complete=True), "STAGE_WITHOUT_PR")
        self.assertEqual(staging_advice(3, eligible_scope_complete=True,
                                         short_scope_reason="remaining eligible scope"),
                         "PUBLISH_GROUP_ONCE")
        self.assertEqual(staging_advice(0, eligible_scope_complete=True,
                                         short_scope_reason="none"), "STAGE_WITHOUT_PR")

    def test_invalid_group(self):
        for n in (-1, True, "10"):
            with self.assertRaises(ValueError):
                staging_advice(n, eligible_scope_complete=True)

    def test_current_exact_is_protected(self):
        self.assertEqual(self.reasons(self.run_now), ["PROTECT_CURRENT_EXACT"])

    def test_duplicate_exact_only_advisory(self):
        self.assertEqual(self.reasons(self.run_now, replace(self.run_now, run_id=101)),
                         ["REVIEW_EXACT_DUPLICATES_KEEP_REQUIRED_CHECKS"]*2)

    def test_stale_requires_replacement(self):
        old = replace(self.run_now, run_id=99, head="d"*40)
        self.assertEqual(self.reasons(old), ["PROTECT_UNVERIFIED_OR_BASE_CHANGED"])
        self.assertEqual(self.reasons(old, self.run_now),
                         ["REVIEW_SUPERSEDED_HEAD", "PROTECT_CURRENT_EXACT"])

    def test_same_head_different_base_is_protected(self):
        other = replace(self.run_now, run_id=101, base="d"*40, tested_sha="e"*40)
        self.assertEqual(self.reasons(other, self.run_now),
                         ["PROTECT_UNVERIFIED_OR_BASE_CHANGED", "PROTECT_CURRENT_EXACT"])

    def test_other_pr_main_audit_and_repo_protected(self):
        for changes in ({"number": 464}, {"event": "push"}, {"event": "issue_comment"},
                        {"event": "schedule"}, {"workflow_id": 8},
                        {"repository": "other/repo"}, {"head": ""}):
            self.assertEqual(self.reasons(replace(self.run_now, **changes)),
                             ["PROTECT_OTHER_OR_UNVERIFIED"])

    def test_completed_evidence_preserved(self):
        self.assertEqual(self.reasons(replace(self.run_now, status="completed")),
                         ["PRESERVE_HISTORICAL_EVIDENCE"])

    def test_conflicting_snapshot_rejected(self):
        with self.assertRaises(ValueError):
            queue_advice(replace(self.pr, tested_sha=""), [self.run_now])
        with self.assertRaises(ValueError):
            queue_advice(self.pr, [self.run_now, replace(self.run_now, status="in_progress")])
