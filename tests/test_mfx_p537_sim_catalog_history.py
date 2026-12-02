"""Multi-snapshot SIM catalog history regressions."""
from dataclasses import replace
from datetime import timedelta
import unittest

from mfx_research.p537_sim_catalog_history import replay_sim_catalog_history
from test_mfx_p527_sim_catalog_suite import _all_scenarios


class SimCatalogHistoryTests(unittest.TestCase):
    def test_p537_history_rejects_nonadjacent_case_resurrection_and_counts_distinct_cases(self):
        before = _all_scenarios()
        first = before[1]
        next_case = replace(first, case_id="SIM:NEW-E02",
                            args=first.args[:-1]+(first.args[-1]+timedelta(seconds=1),))
        after = before[:1]+(next_case,)+before[2:]
        r = replay_sim_catalog_history((before, after, after))
        self.assertEqual(r.unique_case_count, 12)
        self.assertEqual(len(r.snapshots), 3)
        self.assertFalse(r.may_publish or r.release_ready)
        resurrect = replace(first, args=first.args[:-1]+(first.args[-1]+timedelta(seconds=2),))
        with self.assertRaisesRegex(ValueError, "P537_RETIRED_CASE_ID_REUSED"):
            replay_sim_catalog_history((before, after, before[:1]+(resurrect,)+before[2:]))
        for bad in ((), (before,)*65, [before]):
            with self.assertRaises(ValueError):
                replay_sim_catalog_history(bad)

    def test_p538_replay_chain_is_ordered_and_prefix_stable(self):
        initial = _all_scenarios()
        first = replay_sim_catalog_history((initial,))
        repeated = replay_sim_catalog_history((initial, initial))
        self.assertEqual(first.prefix_sha256, repeated.prefix_sha256[:1])
        self.assertEqual(len(set(repeated.prefix_sha256)), 2)
        self.assertTrue(all(len(h) == 64 for h in repeated.prefix_sha256))
        self.assertEqual(repeated, replay_sim_catalog_history((tuple(reversed(initial)), initial)))

    def test_p539_transition_distinguishes_replacement_from_idempotent_snapshot(self):
        before = _all_scenarios()
        s = before[1]
        later = replace(s, case_id="SIM:SECOND-E02",
                        args=s.args[:-1]+(s.args[-1]+timedelta(seconds=1),))
        after = before[:1]+(later,)+before[2:]
        r = replay_sim_catalog_history((before, after, after))
        self.assertEqual([x.new_case_count for x in r.transitions], [11, 1, 0])
        self.assertEqual(r.transitions[1].replacement_pairs, ("E02",))
        self.assertEqual(len(r.transitions[1].retained_pairs), 10)
        self.assertTrue(r.transitions[2].idempotent_snapshot)
        self.assertEqual(sum(x.new_case_count for x in r.transitions), r.unique_case_count)

    def test_p540_lifetime_index_keeps_retired_case_and_actual_source_digest(self):
        before = _all_scenarios()
        s = before[1]
        after = before[:1]+(replace(s, case_id="SIM:REPLACEMENT-E02",
                                  args=s.args[:-1]+(s.args[-1]+timedelta(seconds=1),)),)+before[2:]
        r = replay_sim_catalog_history((before, after, after))
        lives = {x.case_id:x for x in r.case_lifetimes}
        self.assertEqual(len(lives), 12)
        old = lives[s.case_id]
        self.assertEqual((old.first_snapshot, old.last_snapshot), (0, 0))
        new = lives["SIM:REPLACEMENT-E02"]
        self.assertEqual((new.first_snapshot, new.last_snapshot), (1, 2))
        self.assertEqual(new.input_sha256, r.snapshots[1].suite.cases[1].input_sha256)
        self.assertEqual(lives[before[0].case_id].last_snapshot, 2)

    def test_p541_case_observation_index_keeps_two_labels_once_per_distinct_case(self):
        before = _all_scenarios()
        s = before[1]
        later = replace(s, case_id="SIM:NEW-LABEL-CASE",
                        args=s.args[:-1]+(s.args[-1]+timedelta(seconds=1),))
        after = before[:1]+(later,)+before[2:]
        r = replay_sim_catalog_history((before, after, after))
        observations = {x.case_id:x for x in r.case_observations}
        self.assertEqual(len(observations), 12)
        self.assertTrue(all(len(x.labels) == 2 for x in observations.values()))
        self.assertEqual(observations[s.case_id].labels,
                         tuple(x for x in r.snapshots[0].labels if x.case_id == s.case_id))
        self.assertEqual({x.label for x in observations[later.case_id].labels}, {"B2", "S2"})
        self.assertTrue(all(x.action == "NO_SIGNAL" for o in observations.values() for x in o.labels))

    def test_p542_history_role_totals_exclude_repeated_snapshots_and_keep_watch_separate(self):
        initial = _all_scenarios()
        one = replay_sim_catalog_history((initial,))
        repeated = replay_sim_catalog_history((initial, initial, initial))
        self.assertEqual(one.role_totals, repeated.role_totals)
        counts = {x.role:x.label_case_count for x in one.role_totals}
        self.assertEqual(counts, {"ENTRY_LONG_CANDIDATE":8, "ENTRY_SHORT_CANDIDATE":8,
                                 "WATCH_ONLY":2, "EXIT_LONG_WARNING_ONLY":2, "EXIT_SHORT_WARNING_ONLY":2})
        for total in repeated.role_totals:
            self.assertEqual(total.observed_count, sum(row.observed for case in repeated.case_observations
                             for row in case.labels if row.design_role == total.role))
        self.assertEqual(sum(x.label_case_count for x in repeated.role_totals), 22)

    def test_p543_history_conflicts_are_deduplicated_actual_within_case_evidence(self):
        initial = _all_scenarios()
        repeated = replay_sim_catalog_history((initial, initial, initial))
        expected = tuple(sorted({pair for snap in repeated.snapshots
                                 for pair in snap.summary.within_case_conflicts}))
        self.assertEqual(repeated.within_case_conflicts, expected)
        self.assertEqual(len(expected), len(set(expected)))
        self.assertTrue(all(any((o.pair_id, o.case_id) == item
                                for o in repeated.case_observations) for item in expected))
        self.assertEqual(repeated.action, "NO_SIGNAL")

    def test_p544_exact_history_rebuild_denies_forged_totals_chain_and_authority(self):
        from mfx_research.p537_sim_catalog_history import verify_sim_catalog_history
        cases = _all_scenarios()
        raw = (cases, cases)
        r = replay_sim_catalog_history(raw)
        self.assertEqual(verify_sim_catalog_history(r, raw), r)
        for fake in (replace(r, unique_case_count=True),
                     replace(r, prefix_sha256=("0"*64,)+r.prefix_sha256[1:]),
                     replace(r, role_totals=()),
                     replace(r, within_case_conflicts=(("E02", "SIM:FAKE"),)),
                     replace(r, release_ready=True)):
            with self.assertRaisesRegex(ValueError, "P544_EXACT_HISTORY_REBUILD_MISMATCH"):
                verify_sim_catalog_history(fake, raw)

    def test_p545_append_history_requires_verified_exact_prefix_without_truncation(self):
        from mfx_research.p537_sim_catalog_history import append_sim_catalog_history
        before = _all_scenarios()
        s = before[1]
        later = replace(s, case_id="SIM:APPEND-E02",
                        args=s.args[:-1]+(s.args[-1]+timedelta(seconds=1),))
        after = before[:1]+(later,)+before[2:]
        prior = replay_sim_catalog_history((before,))
        result = append_sim_catalog_history(prior, (before,), (before, after))
        self.assertEqual(result.prefix_sha256[:1], prior.prefix_sha256)
        with self.assertRaisesRegex(ValueError, "P545_HISTORY_EXTENSION_REQUIRED"):
            append_sim_catalog_history(prior, (before,), (before,))
        with self.assertRaisesRegex(ValueError, "P545_HISTORY_PREFIX_CHANGED"):
            append_sim_catalog_history(prior, (before,), (after, after))
        with self.assertRaisesRegex(ValueError, "P544_EXACT_HISTORY_REBUILD_MISMATCH"):
            append_sim_catalog_history(replace(prior, may_publish=True), (before,), (before, after))

    def test_p546_redacted_history_summary_rebuilds_before_disclosing_counts(self):
        from dataclasses import asdict
        from mfx_research.p537_sim_catalog_history import summarize_verified_sim_catalog_history
        cases = _all_scenarios()
        raw = (cases, cases)
        r = replay_sim_catalog_history(raw)
        summary = summarize_verified_sim_catalog_history(r, raw)
        self.assertEqual((summary.snapshot_count, summary.unique_case_count,
                          summary.idempotent_snapshot_count), (2, 11, 1))
        self.assertEqual(summary.history_sha256, r.prefix_sha256[-1])
        self.assertEqual(summary.role_totals, r.role_totals)
        self.assertFalse(summary.may_publish or summary.may_trade or summary.source_numeric_approved
                         or summary.release_ready)
        self.assertEqual(set(asdict(summary)), {"snapshot_count", "unique_case_count",
                         "idempotent_snapshot_count", "history_sha256", "role_totals",
                         "distinct_within_case_conflict_count", "scope", "action",
                         "may_publish", "may_trade", "source_numeric_approved", "release_ready"})
        self.assertNotIn(cases[0].case_id, repr(summary))
        with self.assertRaisesRegex(ValueError, "P544_EXACT_HISTORY_REBUILD_MISMATCH"):
            summarize_verified_sim_catalog_history(replace(r, unique_case_count=1), raw)
