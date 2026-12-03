"""Fixed-horizon SIM observation design regressions."""
from dataclasses import replace
from datetime import timedelta
import unittest
from mfx_research.p657_sim_forward_observations import SimForwardHorizon
from mfx_research.p667_sim_multi_horizon_study import SimFixedHorizonProfile


class SimMultiHorizonStudyTests(unittest.TestCase):
    def test_p667_profile_is_bounded_canonical_and_digest_binds_all_declared_horizons(self):
        a,b,c=(SimForwardHorizon(n) for n in (6,12,24))
        p=SimFixedHorizonProfile((a,b,c))
        self.assertEqual(len(p.profile_sha256),64)
        self.assertNotEqual(p.profile_sha256,SimFixedHorizonProfile((a,c)).profile_sha256)
        for invalid in ((a,), (b,a), (a,a), tuple(SimForwardHorizon(i) for i in range(1,10))):
            with self.assertRaises(ValueError):
                SimFixedHorizonProfile(invalid)
        with self.assertRaises(TypeError):
            SimFixedHorizonProfile((a,12))


    def test_p668_all_horizons_share_verified_detector_and_match_independent_schedule(self):
        from unittest.mock import patch
        from mfx_research.p637_sim_rolling_recipe_schedule import seal_rolling_recipe_template,point_from_archive_case
        from mfx_research.p647_sim_rolling_schedule_plan import plan_rolling_windows,SimRollingEventInputs,replay_planned_rolling_schedule,verify_planned_rolling_replay
        from mfx_research.p657_sim_forward_observations import evaluate_planned_forward_schedule
        from mfx_research.p667_sim_multi_horizon_study import evaluate_fixed_horizons
        from test_mfx_p627_sim_m5_archive_replay import archive_fixture
        archive,cases,coverage=archive_fixture()
        template=seal_rolling_recipe_template(archive,cases[0],coverage)
        plan=plan_rolling_windows(archive,template,0,1,timedelta(hours=1))
        point=point_from_archive_case(cases[0])
        inputs=(SimRollingEventInputs(point.window.event_id,point.window.decision,point.window.quote,point.terms),)
        replay=replay_planned_rolling_schedule(archive,template,plan,inputs)
        profile=SimFixedHorizonProfile((SimForwardHorizon(3),SimForwardHorizon(12)))
        args=(replay,archive,template,plan,inputs)
        with patch("mfx_research.p667_sim_multi_horizon_study.verify_planned_rolling_replay",wraps=verify_planned_rolling_replay) as verify:
            result=evaluate_fixed_horizons(*args,profile,archive.decision)
            self.assertEqual(verify.call_count,1)
        expected=tuple(evaluate_planned_forward_schedule(*args,h,archive.decision) for h in profile.horizons)
        self.assertEqual(result.schedules,expected)
        self.assertEqual(tuple(s.events[0].mid.path.status for s in result.schedules),("COMPLETE","PENDING_HORIZON"))
        self.assertFalse(result.market_oos_verified or result.release_ready)


    def test_p669_nested_paths_prove_shared_exact_prefix_and_censoring(self):
        from mfx_research.p667_sim_multi_horizon_study import evaluate_fixed_horizons,_nested_horizon_evidence
        from mfx_research.p637_sim_rolling_recipe_schedule import seal_rolling_recipe_template,point_from_archive_case
        from mfx_research.p647_sim_rolling_schedule_plan import plan_rolling_windows,SimRollingEventInputs,replay_planned_rolling_schedule
        from test_mfx_p627_sim_m5_archive_replay import archive_fixture
        archive,cases,coverage=archive_fixture()
        template=seal_rolling_recipe_template(archive,cases[0],coverage)
        plan=plan_rolling_windows(archive,template,0,1,timedelta(hours=1))
        point=point_from_archive_case(cases[0])
        inputs=(SimRollingEventInputs(point.window.event_id,point.window.decision,point.window.quote,point.terms),)
        receipt=replay_planned_rolling_schedule(archive,template,plan,inputs)
        profile=SimFixedHorizonProfile(tuple(SimForwardHorizon(n) for n in (1,3,12)))
        observation=evaluate_fixed_horizons(receipt,archive,template,plan,inputs,profile,archive.decision)
        row=_nested_horizon_evidence(observation)[0]
        self.assertEqual((row.completed_horizons,row.unresolved_horizons),((1,3),(12,)))
        second=observation.schedules[1]
        event=second.events[0]
        bad=replace(second,events=(replace(event,detector_sha256="0"*64),))
        with self.assertRaisesRegex(ValueError,"P669_NESTED_EVENT_IDENTITY"):
            _nested_horizon_evidence(replace(observation,schedules=(observation.schedules[0],bad,observation.schedules[2])))
        path=replace(event.mid.path,future=event.mid.path.future[::-1])
        bad=replace(second,events=(replace(event,mid=replace(event.mid,path=path)),))
        with self.assertRaisesRegex(ValueError,"P669_NESTED_PREFIX_DRIFT"):
            _nested_horizon_evidence(replace(observation,schedules=(observation.schedules[0],bad,observation.schedules[2])))


    def test_p670_every_label_retains_same_state_and_explicit_unresolved_horizon(self):
        from mfx_research.p667_sim_multi_horizon_study import observe_horizon_labels
        from mfx_research.p637_sim_rolling_recipe_schedule import seal_rolling_recipe_template,point_from_archive_case
        from mfx_research.p647_sim_rolling_schedule_plan import plan_rolling_windows,SimRollingEventInputs,replay_planned_rolling_schedule
        from test_mfx_p627_sim_m5_archive_replay import archive_fixture
        archive,cases,coverage=archive_fixture()
        template=seal_rolling_recipe_template(archive,cases[0],coverage)
        plan=plan_rolling_windows(archive,template,0,1,timedelta(hours=1))
        point=point_from_archive_case(cases[0])
        inputs=(SimRollingEventInputs(point.window.event_id,point.window.decision,point.window.quote,point.terms),)
        receipt=replay_planned_rolling_schedule(archive,template,plan,inputs)
        profile=SimFixedHorizonProfile((SimForwardHorizon(3),SimForwardHorizon(12)))
        rows=observe_horizon_labels(receipt,archive,template,plan,inputs,profile,archive.decision)
        self.assertEqual(len(rows),22)
        self.assertEqual(len({r.label for r in rows}),22)
        self.assertTrue(all(r.statuses==("COMPLETE","PENDING_HORIZON") and r.signed_mid[-1] is None for r in rows))
        self.assertTrue(all(r.signed_mid==(None,None) for r in rows if r.state!="OBSERVED"))


    def test_p671_matched_coverage_never_treats_unresolved_or_nonentry_as_complete(self):
        from decimal import Decimal
        from test_mfx_p607_sim_m5_source import T
        from mfx_research.p667_sim_multi_horizon_study import SimHorizonLabelSeries,_matched_horizon_coverage
        a=SimHorizonLabelSeries("SIM:A",T,"B4","ENTRY_LONG_CANDIDATE","OBSERVED",(3,6),
                                 ("COMPLETE","COMPLETE"),(Decimal("0"),Decimal("0.1")),"0"*64)
        b=replace(a,event_id="SIM:B",statuses=("COMPLETE","PENDING_HORIZON"),signed_mid=(Decimal("0.2"),None))
        c=replace(a,event_id="SIM:C",state="UNEVALUATED",signed_mid=(None,None))
        d=replace(a,label="B7",role="WATCH_ONLY",signed_mid=(None,None))
        rows={r.label:r for r in _matched_horizon_coverage((a,b,c,d))}
        self.assertEqual(rows["B4"].matched_ids,("SIM:A",))
        self.assertEqual(rows["B4"].unresolved_ids,("SIM:B",))
        self.assertEqual(rows["B4"].unevaluated_count,1)
        self.assertEqual(rows["B7"].observed_entry_ids,())


    def test_p672_joint_selection_uses_longest_horizon_even_when_first_event_unresolved(self):
        from decimal import Decimal
        from test_mfx_p607_sim_m5_source import T
        from mfx_research.p667_sim_multi_horizon_study import SimHorizonLabelSeries,_joint_horizon_cohorts
        a=SimHorizonLabelSeries("SIM:A",T,"B4","ENTRY_LONG_CANDIDATE","OBSERVED",(3,12),
                                 ("COMPLETE","PENDING_HORIZON"),(Decimal("0"),None),"0"*64)
        b=replace(a,event_id="SIM:B",decision=T+timedelta(minutes=30),
                  statuses=("COMPLETE","COMPLETE"),signed_mid=(Decimal("0.2"),Decimal("0.3")))
        c=replace(b,event_id="SIM:C",decision=T+timedelta(hours=1))
        row=_joint_horizon_cohorts((b,c,a))[0]
        self.assertEqual(row.selected_ids,("SIM:A","SIM:C"))
        self.assertEqual(row.overlap_excluded_ids,("SIM:B",))
        self.assertEqual(row.jointly_complete_ids,("SIM:C",))
        self.assertEqual(row.unresolved_ids,("SIM:A",))


    def test_p673_joint_split_purges_short_complete_observation_when_longest_crosses_boundary(self):
        from mfx_research.p667_sim_multi_horizon_study import partition_fixed_horizons
        from mfx_research.p637_sim_rolling_recipe_schedule import seal_rolling_recipe_template,point_from_archive_case
        from mfx_research.p647_sim_rolling_schedule_plan import plan_rolling_windows,SimRollingEventInputs,replay_planned_rolling_schedule
        from test_mfx_p627_sim_m5_archive_replay import archive_fixture
        from test_mfx_p607_sim_m5_source import m5_source
        _,cases,coverage=archive_fixture()
        archive=m5_source(348)
        template=seal_rolling_recipe_template(archive,cases[0],coverage)
        plan=plan_rolling_windows(archive,template,0,2,timedelta(hours=4))
        terms=point_from_archive_case(cases[0]).terms
        inputs=tuple(SimRollingEventInputs(w.event_id,w.decision,None,terms) for w in plan.windows)
        receipt=replay_planned_rolling_schedule(archive,template,plan,inputs)
        profile=SimFixedHorizonProfile((SimForwardHorizon(6),SimForwardHorizon(54)))
        rows=partition_fixed_horizons(receipt,archive,template,plan,inputs,profile,archive.decision,plan.windows[1].decision)
        self.assertEqual(rows[0].individual_partitions,("TRAIN","PURGED_CROSS_BOUNDARY"))
        self.assertEqual(rows[0].partition,"PURGED_CROSS_BOUNDARY")
        self.assertEqual(rows[1].partition,"VALIDATION_UNRESOLVED")


    def test_p674_agreement_counts_matched_signs_only_and_excludes_purged_events(self):
        from decimal import Decimal
        from test_mfx_p607_sim_m5_source import T
        from mfx_research.p667_sim_multi_horizon_study import (
            SimHorizonLabelSeries,SimJointHorizonFold,_joint_horizon_cohorts,_paired_horizon_agreement)
        a=SimHorizonLabelSeries("SIM:A",T,"B4","ENTRY_LONG_CANDIDATE","OBSERVED",(3,6),
                                 ("COMPLETE","COMPLETE"),(Decimal("0.1"),Decimal("-0.1")),"0"*64)
        b=replace(a,event_id="SIM:B",decision=T+timedelta(hours=1),signed_mid=(Decimal("0"),Decimal("0")))
        c=replace(a,event_id="SIM:C",decision=T+timedelta(hours=2),signed_mid=(Decimal("0.1"),Decimal("0.1")))
        rows=(a,b,c)
        folds=(SimJointHorizonFold("SIM:A","TRAIN",6,("TRAIN","TRAIN")),
               SimJointHorizonFold("SIM:B","VALIDATION",6,("VALIDATION","VALIDATION")),
               SimJointHorizonFold("SIM:C","PURGED_CROSS_BOUNDARY",6,("TRAIN","PURGED_CROSS_BOUNDARY")))
        result=_paired_horizon_agreement(rows,_joint_horizon_cohorts(rows),folds)
        self.assertEqual(tuple((r.partition,r.matched_count,r.same_sign,r.different_sign) for r in result),
                         (("TRAIN",1,0,1),("VALIDATION",1,1,0)))


    def test_p675_multi_horizon_study_rebuild_rejects_forged_coverage_or_authority(self):
        from mfx_research.p667_sim_multi_horizon_study import compute_multi_horizon_study,verify_multi_horizon_study
        from mfx_research.p637_sim_rolling_recipe_schedule import seal_rolling_recipe_template,point_from_archive_case
        from mfx_research.p647_sim_rolling_schedule_plan import plan_rolling_windows,SimRollingEventInputs,replay_planned_rolling_schedule
        from test_mfx_p627_sim_m5_archive_replay import archive_fixture
        from test_mfx_p607_sim_m5_source import m5_source
        _,cases,coverage=archive_fixture()
        archive=m5_source(348)
        template=seal_rolling_recipe_template(archive,cases[0],coverage)
        plan=plan_rolling_windows(archive,template,0,2,timedelta(hours=4))
        terms=point_from_archive_case(cases[0]).terms
        inputs=tuple(SimRollingEventInputs(w.event_id,w.decision,None,terms) for w in plan.windows)
        receipt=replay_planned_rolling_schedule(archive,template,plan,inputs)
        profile=SimFixedHorizonProfile((SimForwardHorizon(6),SimForwardHorizon(54)))
        args=(receipt,archive,template,plan,inputs,profile,archive.decision,plan.windows[1].decision)
        study=compute_multi_horizon_study(*args)
        self.assertEqual(len(study.labels),44)
        self.assertEqual(len(study.coverage),22)
        self.assertEqual(verify_multi_horizon_study(study,*args),study)
        for forged in (replace(study,market_oos_verified=True),replace(study,coverage=study.coverage[:-1])):
            with self.assertRaisesRegex(ValueError,"P675_EXACT"):
                verify_multi_horizon_study(forged,*args)

    def test_p676_joint_partition_coverage_preserves_purged_events_without_selecting_horizons(self):
        from mfx_research.p667_sim_multi_horizon_study import compute_multi_horizon_study,summarize_multi_horizon_partitions
        from mfx_research.p637_sim_rolling_recipe_schedule import seal_rolling_recipe_template,point_from_archive_case
        from mfx_research.p647_sim_rolling_schedule_plan import plan_rolling_windows,SimRollingEventInputs,replay_planned_rolling_schedule
        from test_mfx_p627_sim_m5_archive_replay import archive_fixture
        from test_mfx_p607_sim_m5_source import m5_source
        _,cases,coverage=archive_fixture()
        archive=m5_source(348)
        template=seal_rolling_recipe_template(archive,cases[0],coverage)
        plan=plan_rolling_windows(archive,template,0,2,timedelta(hours=4))
        terms=point_from_archive_case(cases[0]).terms
        inputs=tuple(SimRollingEventInputs(w.event_id,w.decision,None,terms) for w in plan.windows)
        receipt=replay_planned_rolling_schedule(archive,template,plan,inputs)
        profile=SimFixedHorizonProfile((SimForwardHorizon(6),SimForwardHorizon(54)))
        args=(receipt,archive,template,plan,inputs,profile,archive.decision,plan.windows[1].decision)
        study=compute_multi_horizon_study(*args)
        rows={r.partition:r for r in summarize_multi_horizon_partitions(study,*args)}
        self.assertEqual(sum(r.event_count for r in rows.values()),2)
        self.assertEqual(rows["PURGED_CROSS_BOUNDARY"].event_count,1)
        self.assertEqual(rows["VALIDATION_UNRESOLVED"].event_count,1)
        self.assertTrue(all(r.jointly_complete_label_events==0 for r in rows.values()))
        self.assertTrue(all(r.selected_label_events==r.jointly_complete_label_events+r.unresolved_label_events for r in rows.values()))
        with self.assertRaisesRegex(ValueError,"P675_EXACT"):
            summarize_multi_horizon_partitions(replace(study,release_ready=True),*args)

    def test_p677_forward_clock_matures_pending_paths_without_rewriting_completed_evidence(self):
        from mfx_research.p667_sim_multi_horizon_study import (
            evaluate_fixed_horizons, advance_fixed_horizon_clock, _require_forward_maturation)
        from mfx_research.p637_sim_rolling_recipe_schedule import seal_rolling_recipe_template, point_from_archive_case
        from mfx_research.p647_sim_rolling_schedule_plan import plan_rolling_windows, SimRollingEventInputs, replay_planned_rolling_schedule
        from test_mfx_p627_sim_m5_archive_replay import archive_fixture
        archive, cases, coverage = archive_fixture()
        template = seal_rolling_recipe_template(archive, cases[0], coverage)
        plan = plan_rolling_windows(archive, template, 0, 1, timedelta(hours=1))
        point = point_from_archive_case(cases[0])
        inputs = (SimRollingEventInputs(point.window.event_id, point.window.decision, point.window.quote, point.terms),)
        receipt = replay_planned_rolling_schedule(archive, template, plan, inputs)
        profile = SimFixedHorizonProfile(tuple(SimForwardHorizon(n) for n in (1, 3)))
        previous_asof = point.window.decision + timedelta(minutes=5)
        args = (receipt, archive, template, plan, inputs, profile)
        old = evaluate_fixed_horizons(*args, previous_asof)
        new = advance_fixed_horizon_clock(old, *args, previous_asof, archive.decision)
        self.assertEqual(tuple(s.events[0].mid.path.status for s in old.schedules), ("COMPLETE", "PENDING_HORIZON"))
        self.assertEqual(tuple(s.events[0].mid.path.status for s in new.schedules), ("COMPLETE", "COMPLETE"))
        self.assertEqual(old.schedules[0].events[0].mid.path.future, new.schedules[0].events[0].mid.path.future)
        self.assertNotEqual(old.receipt_sha256, new.receipt_sha256)
        with self.assertRaisesRegex(ValueError, "P677_EXACT_PREVIOUS"):
            advance_fixed_horizon_clock(replace(old, release_ready=True), *args, previous_asof, archive.decision)
        with self.assertRaisesRegex(ValueError, "P677_FIXED_PROFILE_FORWARD_CLOCK"):
            advance_fixed_horizon_clock(old, *args, previous_asof, previous_asof)
        s = new.schedules[0]
        e = s.events[0]
        forged = replace(s, events=(replace(e, mid=replace(e.mid, displacement=None)),))
        with self.assertRaisesRegex(ValueError, "P677_COMPLETED_OBSERVATION_CHANGED"):
            _require_forward_maturation(old, replace(new, schedules=(forged, new.schedules[1])))

    def test_p678_raw_archive_append_matures_longer_horizon_without_revising_prior_rows(self):
        from mfx_research.p667_sim_multi_horizon_study import evaluate_fixed_horizons, extend_fixed_horizon_archive
        from mfx_research.p637_sim_rolling_recipe_schedule import seal_rolling_recipe_template, point_from_archive_case
        from mfx_research.p647_sim_rolling_schedule_plan import plan_rolling_windows, SimRollingEventInputs, replay_planned_rolling_schedule
        from test_mfx_p627_sim_m5_archive_replay import archive_fixture
        from test_mfx_p607_sim_m5_source import m5_source
        archive, cases, coverage = archive_fixture()
        template = seal_rolling_recipe_template(archive, cases[0], coverage)
        plan = plan_rolling_windows(archive, template, 0, 1, timedelta(hours=1))
        point = point_from_archive_case(cases[0])
        inputs = (SimRollingEventInputs(point.window.event_id, point.window.decision, point.window.quote, point.terms),)
        receipt = replay_planned_rolling_schedule(archive, template, plan, inputs)
        profile = SimFixedHorizonProfile(tuple(SimForwardHorizon(n) for n in (3, 12)))
        old = evaluate_fixed_horizons(receipt, archive, template, plan, inputs, profile, archive.decision)
        extended = m5_source(324)
        current_receipt = replay_planned_rolling_schedule(extended, template, plan, inputs)
        args = (receipt, archive, template, plan, inputs, profile, archive.decision)
        new = extend_fixed_horizon_archive(old, *args, extended, current_receipt, extended.decision)
        self.assertEqual(old.schedules[1].events[0].mid.path.status, "PENDING_HORIZON")
        self.assertEqual(new.schedules[1].events[0].mid.path.status, "COMPLETE")
        self.assertEqual(old.schedules[0].events[0].detector_prefix_sha256, new.schedules[0].events[0].detector_prefix_sha256)
        self.assertEqual(old.schedules[0].events[0].mid.path.future, new.schedules[0].events[0].mid.path.future)
        revised = replace(extended, bars=(replace(extended.bars[0], close=extended.bars[0].high),) + extended.bars[1:])
        with self.assertRaisesRegex(ValueError, "P636_ARCHIVE_PREFIX_CHANGED"):
            extend_fixed_horizon_archive(old, *args, revised, current_receipt, extended.decision)


    def test_p679_schedule_extension_reuses_verified_detector_prefix_and_rejects_retroactive_decisions(self):
        from mfx_research.p667_sim_multi_horizon_study import evaluate_fixed_horizons, extend_fixed_horizon_schedule
        from mfx_research.p637_sim_rolling_recipe_schedule import seal_rolling_recipe_template, point_from_archive_case
        from mfx_research.p647_sim_rolling_schedule_plan import plan_rolling_windows, SimRollingEventInputs, replay_planned_rolling_schedule
        from test_mfx_p627_sim_m5_archive_replay import archive_fixture
        from test_mfx_p607_sim_m5_source import m5_source
        archive, cases, coverage = archive_fixture()
        template = seal_rolling_recipe_template(archive, cases[0], coverage)
        plan = plan_rolling_windows(archive, template, 0, 1, timedelta(hours=1))
        terms = point_from_archive_case(cases[0]).terms
        inputs = tuple(SimRollingEventInputs(w.event_id, w.decision, None, terms) for w in plan.windows)
        receipt = replay_planned_rolling_schedule(archive, template, plan, inputs)
        profile = SimFixedHorizonProfile(tuple(SimForwardHorizon(n) for n in (3, 12)))
        old = evaluate_fixed_horizons(receipt, archive, template, plan, inputs, profile, archive.decision)
        extended = m5_source(324)
        new_plan = plan_rolling_windows(extended, template, 0, 2, timedelta(hours=1))
        new_inputs = tuple(SimRollingEventInputs(w.event_id, w.decision, None, terms) for w in new_plan.windows)
        new = extend_fixed_horizon_schedule(old, receipt, archive, template, plan, inputs, profile,
                                            archive.decision, extended, new_plan, new_inputs, extended.decision)
        self.assertEqual(new, evaluate_fixed_horizons(replay_planned_rolling_schedule(extended, template, new_plan, new_inputs),
                                                    extended, template, new_plan, new_inputs, profile, extended.decision))
        self.assertEqual(len(new.schedules[0].events), 2)
        # A previously omitted decision at an already observed clock cannot be backfilled.
        later_old = evaluate_fixed_horizons(replay_planned_rolling_schedule(extended, template, plan, inputs),
                                            extended, template, plan, inputs, profile, extended.decision)
        with self.assertRaisesRegex(ValueError, "P679_RETROACTIVE"):
            extend_fixed_horizon_schedule(later_old, replay_planned_rolling_schedule(extended, template, plan, inputs),
                                          extended, template, plan, inputs, profile, extended.decision,
                                          extended, new_plan, new_inputs, extended.decision + timedelta(minutes=5))

    def test_p680_maturation_audit_binds_every_old_and_new_horizon_to_verified_snapshots(self):
        from mfx_research.p667_sim_multi_horizon_study import SimHorizonSnapshot, audit_fixed_horizon_maturation
        from mfx_research.p637_sim_rolling_recipe_schedule import seal_rolling_recipe_template, point_from_archive_case
        from mfx_research.p647_sim_rolling_schedule_plan import plan_rolling_windows, SimRollingEventInputs, replay_planned_rolling_schedule
        from test_mfx_p627_sim_m5_archive_replay import archive_fixture
        from test_mfx_p607_sim_m5_source import m5_source
        archive, cases, coverage = archive_fixture()
        template = seal_rolling_recipe_template(archive, cases[0], coverage)
        terms = point_from_archive_case(cases[0]).terms
        profile = SimFixedHorizonProfile(tuple(SimForwardHorizon(n) for n in (3, 12)))
        def snapshot(source, count):
            plan = plan_rolling_windows(source, template, 0, count, timedelta(hours=1))
            inputs = tuple(SimRollingEventInputs(w.event_id, w.decision, None, terms) for w in plan.windows)
            return SimHorizonSnapshot(source, plan, inputs, replay_planned_rolling_schedule(source, template, plan, inputs), source.decision)
        old, new = snapshot(archive, 1), snapshot(m5_source(324), 2)
        audit = audit_fixed_horizon_maturation(old, new, template, profile)
        self.assertEqual(len(audit.rows), 4)
        self.assertEqual(tuple((r.previous_status, r.current_status) for r in audit.rows),
                         (("COMPLETE", "COMPLETE"), (None, "COMPLETE"), ("PENDING_HORIZON", "COMPLETE"), (None, "COMPLETE")))
        self.assertTrue(all((r.previous_status is None) == (r.previous_receipt is None) for r in audit.rows))
        self.assertFalse(audit.release_ready)
        with self.assertRaisesRegex(ValueError, "P654_EXACT"):
            audit_fixed_horizon_maturation(old, replace(new, replay=replace(new.replay, release_ready=True)), template, profile)


    def test_p681_label_maturation_separates_pending_existing_entries_new_entries_and_missing_roles(self):
        from decimal import Decimal
        from unittest.mock import patch
        from test_mfx_p607_sim_m5_source import T
        from mfx_research.p667_sim_multi_horizon_study import (
            SimHorizonLabelSeries, SimMultiHorizonObservation, _label_maturation_totals)
        p = SimFixedHorizonProfile(tuple(SimForwardHorizon(n) for n in (3, 12)))
        old = SimMultiHorizonObservation(p, "a"*64, T, (), "b"*64)
        new = replace(old, evaluation_asof=T+timedelta(hours=1))
        entry = SimHorizonLabelSeries("SIM:A", T, "B4", "ENTRY_LONG_CANDIDATE", "OBSERVED", (3, 12),
                                      ("COMPLETE", "PENDING_HORIZON"), (Decimal("0"), None), "0"*64)
        matured = replace(entry, statuses=("COMPLETE", "COMPLETE"), signed_mid=(Decimal("0"), Decimal("0.1")))
        fresh = replace(entry, event_id="SIM:B", decision=T+timedelta(hours=1))
        watch = replace(fresh, label="B7", role="WATCH_ONLY", state="UNEVALUATED", signed_mid=(None, None))
        with patch("mfx_research.p667_sim_multi_horizon_study._horizon_label_series", side_effect=((entry,), (matured, fresh, watch))):
            rows = {(r.label, r.m5_count):r for r in _label_maturation_totals(old, new)}
        self.assertEqual((rows["B4",3].already_complete, rows["B4",12].newly_complete), (1,1))
        self.assertEqual((rows["B4",3].new_complete_entry, rows["B4",12].new_complete_entry), (1,0))
        self.assertEqual(rows["B7",3].new_unevaluated, 1)
        self.assertEqual(rows["B7",3].new_observed_entry, 0)
        with patch("mfx_research.p667_sim_multi_horizon_study._horizon_label_series", side_effect=((entry,), (replace(matured, state="NOT_OBSERVED"),))):
            with self.assertRaisesRegex(ValueError, "P681_PRIOR_LABEL_STATE"):
                _label_maturation_totals(old, new)

    def test_p682_fixed_split_preserves_purge_and_allows_only_forward_validation_maturation(self):
        from mfx_research.p667_sim_multi_horizon_study import (
            SimHorizonSnapshot, audit_fixed_partition_maturation, _partition_maturation, SimJointHorizonFold)
        from mfx_research.p637_sim_rolling_recipe_schedule import seal_rolling_recipe_template, point_from_archive_case
        from mfx_research.p647_sim_rolling_schedule_plan import plan_rolling_windows, SimRollingEventInputs, replay_planned_rolling_schedule
        from test_mfx_p627_sim_m5_archive_replay import archive_fixture
        from test_mfx_p607_sim_m5_source import m5_source
        from unittest.mock import patch
        _, cases, coverage = archive_fixture()
        archive = m5_source(348)
        template = seal_rolling_recipe_template(archive, cases[0], coverage)
        terms = point_from_archive_case(cases[0]).terms
        profile = SimFixedHorizonProfile(tuple(SimForwardHorizon(n) for n in (6,54)))
        def snapshot(source, count):
            plan = plan_rolling_windows(source, template, 0, count, timedelta(hours=4))
            inputs = tuple(SimRollingEventInputs(w.event_id,w.decision,None,terms) for w in plan.windows)
            return SimHorizonSnapshot(source,plan,inputs,replay_planned_rolling_schedule(source,template,plan,inputs),source.decision)
        old,new = snapshot(archive,2),snapshot(m5_source(420),3)
        split_at = old.plan.windows[1].decision
        result = audit_fixed_partition_maturation(old,new,template,profile,split_at)
        self.assertEqual(tuple((r.previous_partition,r.current_partition) for r in result),
                         (("PURGED_CROSS_BOUNDARY","PURGED_CROSS_BOUNDARY"),
                          ("VALIDATION_UNRESOLVED","VALIDATION"),(None,"VALIDATION_UNRESOLVED")))
        a = SimJointHorizonFold("SIM:A","TRAIN_UNRESOLVED",54,("TRAIN","TRAIN_UNRESOLVED"))
        with patch("mfx_research.p667_sim_multi_horizon_study._joint_horizon_fold",
                   side_effect=((a,), (replace(a, partition="TRAIN"),))):
            with self.assertRaisesRegex(ValueError,"P682_RETROACTIVE"):
                _partition_maturation(old,new,split_at)


    def test_p683_cohort_maturation_never_reselects_prior_events_based_on_completed_outcomes(self):
        from mfx_research.p667_sim_multi_horizon_study import SimJointHorizonCohort, _cohort_maturation
        old = SimJointHorizonCohort("B4","ENTRY_LONG_CANDIDATE",12,("A","C"),("B",),("C",),("A",))
        new = replace(old,selected_ids=("A","C","E"),overlap_excluded_ids=("B","D"),
                      jointly_complete_ids=("A","C"),unresolved_ids=("E",))
        row = _cohort_maturation((old,),(new,))[0]
        self.assertEqual((row.retained_selected_ids,row.retained_excluded_ids,row.newly_complete_ids),
                         (("A","C"),("B",),("A",)))
        self.assertEqual((row.new_selected_ids,row.new_excluded_ids),(("E",),("D",)))
        for forged in (replace(new,selected_ids=("C","E")),replace(new,overlap_excluded_ids=("D",)),
                       replace(new,jointly_complete_ids=("A",)),replace(new,longest_m5_count=3)):
            with self.assertRaisesRegex(ValueError,"P683_HISTORICAL_COHORT"):
                _cohort_maturation((old,),(forged,))

    def test_p684_study_maturation_binds_both_full_studies_and_all_causal_evidence(self):
        from mfx_research.p667_sim_multi_horizon_study import (
            SimHorizonSnapshot, audit_study_maturation, compute_multi_horizon_study)
        from mfx_research.p637_sim_rolling_recipe_schedule import seal_rolling_recipe_template, point_from_archive_case
        from mfx_research.p647_sim_rolling_schedule_plan import plan_rolling_windows, SimRollingEventInputs, replay_planned_rolling_schedule
        from test_mfx_p627_sim_m5_archive_replay import archive_fixture
        from test_mfx_p607_sim_m5_source import m5_source
        _, cases, coverage = archive_fixture()
        source = m5_source(348)
        template = seal_rolling_recipe_template(source,cases[0],coverage)
        terms = point_from_archive_case(cases[0]).terms
        profile = SimFixedHorizonProfile(tuple(SimForwardHorizon(n) for n in (6,54)))
        def snapshot(archive,count):
            plan = plan_rolling_windows(archive,template,0,count,timedelta(hours=4))
            inputs = tuple(SimRollingEventInputs(w.event_id,w.decision,None,terms) for w in plan.windows)
            return SimHorizonSnapshot(archive,plan,inputs,replay_planned_rolling_schedule(archive,template,plan,inputs),archive.decision)
        old,new = snapshot(source,2),snapshot(m5_source(420),3)
        split = old.plan.windows[1].decision
        def study(s):
            return compute_multi_horizon_study(s.replay,s.archive,template,s.plan,s.inputs,profile,s.evaluation_asof,split)
        before,after = study(old),study(new)
        audit = audit_study_maturation(old,new,template,profile,split)
        self.assertEqual((audit.previous_study_sha256,audit.current_study_sha256),(before.receipt_sha256,after.receipt_sha256))
        self.assertEqual((audit.observation_audit.previous_sha256,audit.observation_audit.current_sha256),
                         (before.observation.receipt_sha256,after.observation.receipt_sha256))
        self.assertEqual(len(audit.label_totals),44)
        self.assertEqual(len(audit.partitions),3)
        self.assertEqual(len(audit.cohorts),16)
        self.assertFalse(audit.market_oos_verified or audit.release_ready)


    def test_p685_maturation_history_preserves_exact_chain_and_refuses_nonchronological_snapshots(self):
        from mfx_research.p667_sim_multi_horizon_study import (
            SimHorizonSnapshot, replay_study_maturation)
        from mfx_research.p637_sim_rolling_recipe_schedule import seal_rolling_recipe_template, point_from_archive_case
        from mfx_research.p647_sim_rolling_schedule_plan import plan_rolling_windows, SimRollingEventInputs, replay_planned_rolling_schedule
        from test_mfx_p627_sim_m5_archive_replay import archive_fixture
        from test_mfx_p607_sim_m5_source import m5_source
        _, cases, coverage = archive_fixture()
        source = m5_source(348)
        template = seal_rolling_recipe_template(source,cases[0],coverage)
        terms = point_from_archive_case(cases[0]).terms
        profile = SimFixedHorizonProfile(tuple(SimForwardHorizon(n) for n in (6,54)))
        def snapshot(archive,count):
            plan = plan_rolling_windows(archive,template,0,count,timedelta(hours=4))
            inputs = tuple(SimRollingEventInputs(w.event_id,w.decision,None,terms) for w in plan.windows)
            return SimHorizonSnapshot(archive,plan,inputs,replay_planned_rolling_schedule(archive,template,plan,inputs),archive.decision)
        a,b,c = snapshot(source,2),snapshot(m5_source(420),3),snapshot(m5_source(480),4)
        split = a.plan.windows[1].decision
        first = replay_study_maturation((a,b),template,profile,split)
        from unittest.mock import patch
        from mfx_research import p667_sim_multi_horizon_study as study
        with patch.object(study, "evaluate_fixed_horizons", wraps=study.evaluate_fixed_horizons) as rebuild:
            full = replay_study_maturation((a,b,c),template,profile,split)
        self.assertEqual(rebuild.call_count, 3)
        self.assertEqual(full.transitions[1], study.audit_study_maturation(b,c,template,profile,split))
        self.assertEqual(full.prefix_sha256[:1],first.prefix_sha256)
        self.assertEqual(full.transitions[:1],first.transitions)
        self.assertEqual(full.transitions[0].current_study_sha256,full.transitions[1].previous_study_sha256)
        with self.assertRaises(ValueError):
            replay_study_maturation((a,b,b),template,profile,split)
        with self.assertRaisesRegex(ValueError,"P685_BOUNDED"):
            replay_study_maturation((a,),template,profile,split)

    def test_p686_verified_maturation_append_matches_full_rebuild_and_rejects_forged_history(self):
        from mfx_research.p667_sim_multi_horizon_study import (
            SimHorizonSnapshot, replay_study_maturation, verify_study_maturation_history,
            append_study_maturation_history)
        from mfx_research.p637_sim_rolling_recipe_schedule import seal_rolling_recipe_template, point_from_archive_case
        from mfx_research.p647_sim_rolling_schedule_plan import plan_rolling_windows, SimRollingEventInputs, replay_planned_rolling_schedule
        from test_mfx_p627_sim_m5_archive_replay import archive_fixture
        from test_mfx_p607_sim_m5_source import m5_source
        _,cases,coverage = archive_fixture()
        source = m5_source(348)
        template = seal_rolling_recipe_template(source,cases[0],coverage)
        terms = point_from_archive_case(cases[0]).terms
        profile = SimFixedHorizonProfile(tuple(SimForwardHorizon(n) for n in (6,54)))
        def snapshot(archive,count):
            plan = plan_rolling_windows(archive,template,0,count,timedelta(hours=4))
            inputs = tuple(SimRollingEventInputs(w.event_id,w.decision,None,terms) for w in plan.windows)
            return SimHorizonSnapshot(archive,plan,inputs,replay_planned_rolling_schedule(archive,template,plan,inputs),archive.decision)
        a,b,c = snapshot(source,2),snapshot(m5_source(420),3),snapshot(m5_source(480),4)
        split = a.plan.windows[1].decision
        first = replay_study_maturation((a,b),template,profile,split)
        from unittest.mock import patch
        from mfx_research import p667_sim_multi_horizon_study as study
        with patch.object(study, "evaluate_fixed_horizons", wraps=study.evaluate_fixed_horizons) as rebuild:
            full = append_study_maturation_history(first,(a,b),c,template,profile,split)
        self.assertEqual(rebuild.call_count, 3)
        self.assertEqual(full,replay_study_maturation((a,b,c),template,profile,split))
        self.assertEqual(full,verify_study_maturation_history(full,(a,b,c),template,profile,split))
        for forged in (replace(first,release_ready=True),replace(first,prefix_sha256=("0"*64,)),
                       replace(first,transitions=(replace(first.transitions[0],market_oos_verified=True),))):
            with patch.object(study, "evaluate_fixed_horizons", wraps=study.evaluate_fixed_horizons) as rebuild:
                with self.assertRaisesRegex(ValueError,"P686_EXACT"):
                    append_study_maturation_history(forged,(a,b),c,template,profile,split)
            self.assertEqual(rebuild.call_count, 2)
