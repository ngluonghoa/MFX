"""Full rooted M5 readiness research; no market qualification or signal."""
from datetime import datetime, timedelta, timezone
from unittest import TestCase

START = datetime(2026, 1, 1, tzinfo=timezone.utc)
HOUR = timedelta(hours=1)


def clocks(n):
    return tuple((START+(i+1)*HOUR+timedelta(minutes=7), START+(i+1)*HOUR)
                 for i in range(n))


def fixture(n):
    from mfx_cache.td_m5_codec import ClosedM5Bar
    rows = tuple(ClosedM5Bar((START+timedelta(minutes=5*i)).isoformat(),
                             "1.1", "1.2", "1.0", "1.1")
                 for i in range(n*12))
    return rows, clocks(n)


class FullReadinessTests(TestCase):
    def test_p910_full_precursor_bound_explicit(self):
        from mfx_research.p232_delayed_middle_pairs import middle_pair_clock_census
        data = clocks(257)
        with self.assertRaisesRegex(ValueError, "P233_BOUNDED"):
            middle_pair_clock_census(data)
        full = middle_pair_clock_census(data, max_hours=1024)
        self.assertEqual(full.private_eligible_indices, tuple(range(4,257)))
        with self.assertRaisesRegex(ValueError, "P233_BOUNDED"):
            middle_pair_clock_census(data, max_hours=1025)

    def test_p911_full_decision_census_and_equal_clock_catchup(self):
        from mfx_research.p232_delayed_middle_pairs import decision_clock_coverage
        data = clocks(257)
        with self.assertRaisesRegex(ValueError, "P233_BOUNDED"):
            decision_clock_coverage(data)
        full = decision_clock_coverage(data, max_hours=1024)
        self.assertEqual(len(full),257)
        self.assertTrue(all(x.complete for x in full))
        known = data[1][0]
        equal = ((known,data[0][1]), data[1])
        self.assertEqual(decision_clock_coverage(equal,max_hours=1024)[0].observed_slots,5)

    def test_p912_same_suffix_only_recovers_real_history(self):
        from tools.mfx_p910_full_m5_readiness import clock_cohorts
        r = clock_cohorts(clocks(300))
        self.assertEqual(r["older_hours_outside_legacy_tail"],44)
        self.assertEqual(r["same_suffix_precursor_contexts_recovered"],4)
        self.assertEqual(r["older_precursor_contexts"],40)
        self.assertTrue(r["same_suffix_decision_grid_equal"])

    def test_p913_short_seed_is_bound_to_original_setup(self):
        from tools.mfx_p910_full_m5_readiness import seed_states, seed_partition
        states = seed_states(clocks(51))
        self.assertEqual(states[-1],"COMPLETE")
        self.assertEqual(seed_partition(states)["COMPLETE"],1)
        with self.assertRaisesRegex(ValueError,"P913_PINNED"):
            seed_states(clocks(51),49)

    def test_p914_long_seed_is_conditional_on_short(self):
        from tools.mfx_p910_full_m5_readiness import seed_comparison
        r = seed_comparison(clocks(101))
        self.assertEqual(r["short_clock_partition"]["COMPLETE"],51)
        self.assertEqual(r["paired_clock_complete"],1)
        self.assertEqual(sum(r["long_given_short_complete"].values()),51)

    def test_p915_late_seed_never_promoted_at_probe(self):
        from tools.mfx_p910_full_m5_readiness import late_seed_arrivals
        c = clocks(51)
        prior = c[-2][1]
        c = c[:-2]+((prior+timedelta(minutes=20),prior),)+c[-1:]
        r = late_seed_arrivals(c)
        self.assertEqual(r["late_only"],1)
        self.assertEqual(r["by_first_probe_close"],1)

    def test_p916_joint_coverage_distinguishes_stale_decision(self):
        from tools.mfx_p910_full_m5_readiness import joint_clock_readiness
        c = clocks(101)
        prior = c[-1][1]
        c = c[:-1]+((prior+timedelta(minutes=37),prior),)
        r = joint_clock_readiness(c)
        self.assertEqual(r["short_and_decision"],50)
        self.assertEqual(r["short_without_decision"],1)
        self.assertEqual(r["long_without_decision"],1)
        self.assertEqual(r["long_and_decision"],0)

    def test_p917_exact_raw_geometry_reuses_pinned_draft(self):
        from tools.mfx_p910_full_m5_readiness import draft_geometry_coverage
        raw,c = fixture(5)
        r = draft_geometry_coverage(raw,c)
        self.assertEqual(r["clock_eligible"],1)
        self.assertEqual(r["h1_draft_contexts"],1)
        self.assertEqual(r["early_observation_coverage"],1)
        with self.assertRaisesRegex(ValueError,"P917_RAW_HOUR"):
            draft_geometry_coverage((raw[1],raw[0])+raw[2:],c)

    def test_p918_actual_ema_uses_only_original_bounded_prefix(self):
        from tools.mfx_p910_full_m5_readiness import actual_ema_coverage
        raw,c = fixture(51)
        r = actual_ema_coverage(raw,c)
        self.assertEqual(r["short_clock_complete"],1)
        self.assertEqual(r["short_numeric_observation_coverage"],1)
        self.assertEqual(r["paired_numeric_observation_coverage"],0)

    def test_p919_report_is_redacted_and_has_no_authority(self):
        import json
        from tools.mfx_p910_full_m5_readiness import full_readiness
        raw,c = fixture(5)
        r = full_readiness(raw,c)
        self.assertEqual(r["joint_clock_readiness"]["verified_hours"],5)
        self.assertFalse(r["source_admission"])
        self.assertFalse(r["may_trade"])
        self.assertEqual(r["action"],"NO_SIGNAL")
        self.assertNotIn("2026-01-01",json.dumps(r))
        self.assertNotIn("near20",json.dumps(r))
        with self.assertRaisesRegex(ValueError,"P233_ARCHIVE_CLOCK"):
            full_readiness(raw,tuple((end,end) for _,end in c))
