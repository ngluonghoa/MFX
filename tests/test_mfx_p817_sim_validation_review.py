"""Regression tests for verified human-readable SIM review."""
import json
import unittest
from unittest.mock import patch

from mfx_research import p817_sim_validation_review as review
from mfx_research.unified_modes import MfxMode


class TestValidationReview(unittest.TestCase):
    def test_p817_review_requires_independent_exact_bundle_verification(self):
        report = dict(schema="mfx.sim.validation-comparison-bundle.v1", action="NO_SIGNAL",
                      market_oos_verified=False, release_ready=False,
                      parameter_selection_authorized=False)
        args = (b"candidate", MfxMode.VALIDATION, b"old", b"new", (), ())
        with patch.object(review, "verify_validation_bundle",
                          return_value=json.dumps(report).encode()) as verify:
            self.assertEqual(review._verified_bundle(*args), report)
            verify.assert_called_once_with(*args)
        with patch.object(review, "verify_validation_bundle",
                          return_value=json.dumps(dict(report, release_ready=True)).encode()):
            with self.assertRaisesRegex(ValueError, "P817_REVIEW_AUTHORITY"):
                review._verified_bundle(*args)

    def test_p818_review_discloses_scope_changes_and_refuses_markup_tokens(self):
        aggregate = {"identities": {"integrated": {"previous": "a", "current": "b", "changed": True}}}
        keys = {"scope_changes": {"template": {"previous": "c", "current": "c", "same": True}}}
        rows = review._identity_section(aggregate, keys)
        self.assertIn("| evidence | integrated | a | b | CHANGED |", rows)
        self.assertIn("| scope | template | c | c | UNCHANGED |", rows)
        with self.assertRaisesRegex(ValueError, "P818_UNSAFE"):
            review._token("a|<script>")

    def test_p819_support_review_preserves_zero_and_absent_inventory(self):
        agg = {"support_changes": {"holdout": {
            "ABSENT": {"previous": 1, "current": 0, "delta": -1},
            "EMPTY": {"previous": 0, "current": 0, "delta": 0}}}}
        lines = review._support_section(agg)
        self.assertIn("| holdout | ABSENT | 1 | 0 | -1 |", lines)
        self.assertIn("| holdout | EMPTY | 0 | 0 | 0 |", lines)

    def test_p820_opportunity_review_separates_memberships_and_unique_events(self):
        agg = {"opportunity_changes": {"development": {
            "selected_members": {"previous": 4, "current": 6, "delta": 2},
            "unique_selected": {"previous": 2, "current": 2, "delta": 0}}}}
        lines = review._opportunity_section(agg)
        self.assertIn("| development | selected_members | 4 | 6 | 2 |", lines)
        self.assertIn("| development | unique_selected | 2 | 2 | 0 |", lines)
        self.assertIn("Label memberships and overlapping windows are not independent sample sizes.", lines)

    def test_p821_exact_rates_preserve_missing_signed_and_unreduced_values(self):
        self.assertEqual(review._ratio(None), "N/A")
        self.assertEqual(review._ratio((0, 32)), "0/32")
        self.assertEqual(review._ratio((-1, 3)), "-1/3")
        self.assertEqual(review._ratio((2, 4)), "2/4")
        with self.assertRaisesRegex(ValueError, "P821_EXACT"):
            review._ratio((1, 0))
        agg = {"support_rates": {"holdout": {"previous": None, "current": (0, 32)}},
               "overlap_rates": {"holdout": {"previous": {"completion": (1, 2)},
                                             "current": {"completion": None}}}}
        self.assertIn("| holdout | completion | 1/2 | N/A |", review._rate_section(agg))

    def test_p822_caveat_review_does_not_translate_absence_into_resolution(self):
        agg = {"caveat_changes": {"A": {"previous": 2, "current": 0, "delta": -2,
                                       "status": "RESOLVED"}}}
        lines = review._caveat_section(agg)
        self.assertIn("| A | 2 | 0 | -2 | ABSENT_NOW |", lines)
        self.assertIn("An absent flag is not proof that a previously affected cohort or source risk is resolved.", lines)

    def test_p823_key_detail_preserves_absent_and_zero_and_signed_contrasts(self):
        row = {"key": ("B4", "ENTRY_LONG_CANDIDATE", 3),
               "support": {"holdout": {"previous": "NOT_IN_RUN", "current": "EMPTY"}},
               "counts": {"holdout": {"previous": None, "current": {"selected": 0, "matched": 0}}},
               "frequency": {"previous": None, "current": (-1, 3)},
               "magnitude": {"mean_delta": {"previous": None, "current": (0, 1)},
                             "median_delta": {"previous": None, "current": None}}}
        lines = review._key_section({"rows": (row,)})
        self.assertIn("| B4 | ENTRY_LONG_CANDIDATE | 3 | holdout | NOT_IN_RUN | EMPTY | N/A | 0 | N/A | 0 |", lines)
        self.assertIn("| B4 | ENTRY_LONG_CANDIDATE | 3 | N/A | -1/3 | N/A | 0/1 | N/A | N/A |", lines)

    def test_p824_cohort_review_disables_matching_and_distinguishes_periods(self):
        row = {"previous_events": 2, "current_events": 3, "previous_members": 4,
               "current_members": 5, "event_counts": None, "member_counts": None}
        lines = review._cohort_section({"same_schedule_namespace": False,
                                        "periods": {"development": row, "holdout": row}})
        self.assertIn("### development", lines)
        self.assertIn("### holdout", lines)
        self.assertEqual(lines.count("Identity transition counts: N/A (incompatible namespace)."), 2)
        self.assertFalse(any("Changed unique opportunities" in line for line in lines))
        matched = dict(row, changed_unique_opportunities=1, transition_sha256="a"*64,
                       event_counts={"ADDED_ID": 1}, member_counts={"NOW_COMPLETE": 1},
                       label_counts=[{"label": "B4", "role": "ENTRY_LONG_CANDIDATE",
                                      "counts": {"NOW_COMPLETE": 1}}])
        lines = review._cohort_section({"same_schedule_namespace": True, "periods": {"holdout": matched}})
        self.assertIn("| event_counts | ADDED_ID | 1 |", lines)
        self.assertIn("| B4 | ENTRY_LONG_CANDIDATE | NOW_COMPLETE | 1 |", lines)

    def test_p825_verified_distinct_run_review_binds_bundle_and_all_sections(self):
        from dataclasses import replace
        from datetime import timedelta
        from hashlib import sha256
        from mfx_research.p707_sim_fixed_holdout import seal_holdout_freeze, compute_holdout_evidence
        from mfx_research.p767_sim_validation_artifact import run_validation_artifact
        from mfx_research.p807_sim_validation_bundle import export_validation_bundle
        from test_mfx_p607_sim_m5_source import m5_source
        from test_mfx_p717_sim_holdout_comparison import TestHoldoutComparison
        old = TestHoldoutComparison()._actual()
        window = replace(old[2], end=old[2].end+timedelta(minutes=5))
        freeze = seal_holdout_freeze(window, *old[3:12])
        later = m5_source(319)
        evidence = compute_holdout_evidence(freeze, window, *old[3:12], later, old[13])
        new = (evidence, freeze, window, *old[3:12], later, old[13])
        mode = MfxMode.VALIDATION
        previous, current = (run_validation_artifact(mode, *args) for args in (old, new))
        candidate = export_validation_bundle(mode, previous, current, old, new)
        result = review.render_validation_review(candidate, mode, previous, current, old, new)
        self.assertIn(sha256(candidate).hexdigest().encode(), result)
        for title in (b"Evidence and scope", b"Key support census", b"Opportunity census",
                      b"Exact rates", b"Support caveats", b"Key support detail", b"Key contrasts",
                      b"Cohort transitions", b"Action: NO_SIGNAL"):
            self.assertIn(title, result)
        with self.assertRaises(ValueError):
            review.render_validation_review(candidate+b" ", mode, previous, current, old, new)

    def test_p826_review_verifier_rejects_changed_authority_and_noncanonical_bytes(self):
        expected = b"# MFX SIM Validation review\nAction: NO_SIGNAL\n"
        args = (b"bundle", MfxMode.VALIDATION, b"old", b"new", (), ())
        with patch.object(review, "render_validation_review", return_value=expected) as build:
            self.assertEqual(review.verify_validation_review(expected, *args), expected)
            build.assert_called_once_with(*args)
            for invalid in (expected+b" ", expected.replace(b"NO_SIGNAL", b"BUY")):
                with self.assertRaisesRegex(ValueError, "P826_EXACT"):
                    review.verify_validation_review(invalid, *args)
            with self.assertRaisesRegex(ValueError, "P826_BOUNDED"):
                review.verify_validation_review(bytearray(expected), *args)
