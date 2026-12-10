"""Regression witnesses for exact private dependency-slot incidence."""
from unittest import TestCase
from test_mfx_p970_civil_day_evidence import START, H


class P1070Tests(TestCase):
    def test_private_grid_preserves_absent_and_late_slot_identities(self):
        from tools.mfx_p1070_dependency_slot_incidence import slot_partition
        cutoff = START + 24 * H
        clocks = {START + i * 4 * H: START + (i + 1) * 4 * H for i in range(5)}
        clocks[START + 16 * H] = cutoff + H
        deps = ((START, "PARTIAL_ARCHIVE", None),)
        slots = slot_partition(deps, clocks, cutoff, 4 * H)
        self.assertEqual(len(slots), 6)
        self.assertEqual(slots[START + 16 * H], "later_sealed")
        self.assertEqual(slots[START + 20 * H], "absent")
        self.assertEqual(slots[START], "visible")
        with self.assertRaisesRegex(ValueError, "P1070_DUPLICATE_SLOT"):
            slot_partition(deps + deps, clocks, cutoff, 4 * H)


class P1071Tests(TestCase):
    def test_fixed_slot_clearance_never_reclassifies_absence(self):
        from tools.mfx_p1070_dependency_slot_incidence import fixed_slot_transition
        a = {START: "later_sealed", START + H: "absent", START + 2 * H: "visible"}
        b = {START: "visible", START + H: "absent", START + 2 * H: "visible"}
        self.assertEqual(fixed_slot_transition(a, b),
                         {START: "cleared", START + H: "absent", START + 2 * H: "visible"})
        b[START + H] = "visible"
        with self.assertRaisesRegex(ValueError, "P1071_SLOT_TRANSITION_DRIFT"):
            fixed_slot_transition(a, b)
        del b[START]
        with self.assertRaisesRegex(ValueError, "P1071_SLOT_IDENTITY_DRIFT"):
            fixed_slot_transition(a, b)


class P1072Tests(TestCase):
    def test_added_closed_day_slots_do_not_enter_fixed_transition(self):
        from test_mfx_p990_daily_pivot_deficit import rows_for
        from test_mfx_p1050_suffix_dependencies import clocks_for
        from tools.mfx_p1070_dependency_slot_incidence import horizon_slot_maps
        rows = rows_for((13, 14, 13, 12), (7, 7, 7, 7))
        clocks = clocks_for(rows[:3])
        a, b = rows[2].day + 24 * H, rows[3].day + 24 * H
        before, after, transition, _, _ = horizon_slot_maps(rows[:3], rows[:3], clocks, a, b, H)
        self.assertEqual(len(before["local"]), 72)
        self.assertEqual(len(after["added"]), 24)
        self.assertEqual(set(after["added"].values()), {"absent"})
        self.assertEqual(list(transition["local"].values()).count("cleared"), 24)
        self.assertFalse(set(after["added"]) & set(transition["local"]))


class P1073Tests(TestCase):
    def test_repeated_slot_exposures_have_separate_unique_denominator(self):
        from tools.mfx_p1070_dependency_slot_incidence import incidence_histogram
        self.assertEqual(incidence_histogram({START: 3, START + H: 1, START + 2 * H: 3}),
                         {"unique": 3, "exposures": 7, "multiplicity": {"1": 1, "3": 2}})
        self.assertEqual(incidence_histogram({}), {"unique": 0, "exposures": 0, "multiplicity": {}})
        with self.assertRaisesRegex(ValueError, "P1073_INCIDENCE_COUNT"):
            incidence_histogram({START: True})


class P1074Tests(TestCase):
    def test_overlap_between_roles_across_setups_is_not_three_physical_slots(self):
        from tools.mfx_p1070_dependency_slot_incidence import role_overlap
        result = role_overlap({"local": {START, START + H},
                               "bridge": {START, START + 2 * H},
                               "added": {START, START + 2 * H, START + 3 * H}})
        self.assertEqual(result, {"unique": 4, "membership": {
            "added": 1, "bridge+added": 1, "local": 1, "local+bridge+added": 1}})
        with self.assertRaisesRegex(ValueError, "P1074_ROLE_GRID"):
            role_overlap({"local": {START}, "bridge": set()})


class P1075Tests(TestCase):
    def test_repeated_observations_preserve_monotone_custody_path(self):
        from tools.mfx_p1070_dependency_slot_incidence import slot_trajectories
        observations = {START: [(START + 3 * H, "visible"), (START + H, "later_sealed"),
                                (START + H, "later_sealed")],
                        START + H: [(START + 3 * H, "absent")]}
        self.assertEqual(slot_trajectories(observations), {"absent": 1, "later_sealed>visible": 1})
        observations[START].append((START + 4 * H, "later_sealed"))
        with self.assertRaisesRegex(ValueError, "P1075_TRAJECTORY_DRIFT"):
            slot_trajectories(observations)
        observations[START].append((START + H, "visible"))
        with self.assertRaisesRegex(ValueError, "P1075_CLOCK_STATE_DRIFT"):
            slot_trajectories(observations)


class P1076Tests(TestCase):
    def test_shared_slot_fanout_deduplicates_same_witness_across_setups(self):
        from tools.mfx_p1070_dependency_slot_incidence import witness_fanout
        a, b = (START, "HIGH"), (START + H, "LOW")
        result = witness_fanout({START: [a, a, b], START + 2 * H: [b, b]})
        self.assertEqual(result, {"unique": 2, "exposures": 3,
                                  "multiplicity": {"1": 1, "2": 1}, "unique_witnesses": 2})
        with self.assertRaisesRegex(ValueError, "P1076_EMPTY_WITNESS_SET"):
            witness_fanout({START: []})


class P1077Tests(TestCase):
    def test_same_seal_in_two_roles_and_two_setups_counts_once_physically(self):
        from tools.mfx_p1070_dependency_slot_incidence import seal_cohort_incidence
        seal = START + 50 * H
        local = ((START, "FULL_GRID_NOT_YET_SEALED", seal),)
        bridge = ((START + 24 * H, "FULL_GRID_NOT_YET_SEALED", seal),)
        result = seal_cohort_incidence(((local, bridge, seal - H, seal),
                                        (local, bridge, seal, seal)))
        self.assertEqual(result["all"], {"unique": 1, "exposures": 2, "multiplicity": {"2": 1}})
        self.assertEqual(result["sealed_role_day_exposures"], {"local": 2, "bridge": 2})
        self.assertEqual(result["by_clearance"]["cleared"]["exposures"], 1)
        self.assertEqual(result["by_clearance"]["already_visible"]["exposures"], 1)


class P1078Tests(TestCase):
    def test_repeated_missing_physical_slots_reconcile_prior_exposures_and_fanout(self):
        import json
        from test_mfx_p990_daily_pivot_deficit import rows_for
        from tools.mfx_p1060_dependency_seal_burden import burden_census
        from tools.mfx_p1070_dependency_slot_incidence import incidence_census
        rows = rows_for((13, 14, 13), (7, 7, 7))
        index = {r.day + i * H: (r.known, r.prices) for r in rows[:2] for i in range(24)}
        cutoff = rows[-1].known
        pairs = ((cutoff, cutoff), (cutoff + H, cutoff + H))
        old = burden_census(rows, rows[:2], index, {}, 1, pairs, step=H)
        result = incidence_census(rows, rows[:2], index, {}, 1, pairs, step=H, prior=old)
        missing = result["role_transition_incidence"]["local"]["absent"]
        self.assertEqual(missing, {"unique": 24, "exposures": 48, "multiplicity": {"2": 24}})
        self.assertEqual(result["deficit_witness_fanout"]["fixed_absent"]["unique_witnesses"], 1)
        self.assertEqual(result["physical_custody_paths"]["absent"], 24)
        self.assertNotIn(START.isoformat(), json.dumps(result))
        old["burden"]["local_missing_slot_exposures"] += 1
        with self.assertRaisesRegex(ValueError, "P1078_BURDEN_DRIFT"):
            incidence_census(rows, rows[:2], index, {}, 1, pairs, step=H, prior=old)


class P1079Tests(TestCase):
    def test_integrated_incidence_preserves_p1069_scope_and_fails_closed_on_burden_drift(self):
        from test_mfx_p970_civil_day_evidence import source
        from tools.mfx_p970_civil_day_evidence import evidence, m5_days
        from tools.mfx_p1070_dependency_slot_incidence import slot_incidence_evidence
        raw, commits = source(24)
        report = evidence(raw, commits, (), (), now=START + 25 * H)
        out = report["dependency_slot_incidence"]
        self.assertTrue(out["physical_slots_are_not_independent_setups"])
        self.assertTrue(out["archive_seal_is_not_publisher_first_known"])
        self.assertFalse(out["source_admission"])
        self.assertFalse(out["missing_slots_backfilled"])
        self.assertEqual(out["action"], "NO_SIGNAL")
        old = report["dependency_seal_burden"]
        old["widths"]["1"]["m5_only"]["full"]["burden"] = {"invalid": 1}
        with self.assertRaisesRegex(ValueError, "P1078_BURDEN_DRIFT"):
            slot_incidence_evidence(raw, commits, (), m5_days(raw, commits), (), prior=old)
