"""Forward observations use actual sealed synthetic M5 rows, not trading returns."""
from dataclasses import replace
from datetime import timedelta
from decimal import Decimal as D
import unittest

from mfx_research.p657_sim_forward_observations import SimForwardHorizon,read_sim_forward_path
from test_mfx_p607_sim_m5_source import m5_source,T


class SimForwardObservationTests(unittest.TestCase):
    def test_p657_forward_path_excludes_future_rows_until_horizon_and_retrieval_are_known(self):
        archive=m5_source(24)
        decision=T+timedelta(hours=1)
        horizon=SimForwardHorizon(6)
        pending=read_sim_forward_path(archive,decision,horizon,decision+timedelta(minutes=25))
        self.assertEqual((pending.status,pending.future),("PENDING_HORIZON",()))
        end=decision+timedelta(minutes=30)
        complete=read_sim_forward_path(archive,decision,horizon,end)
        self.assertEqual((complete.status,complete.baseline,complete.future),
                         ("COMPLETE",archive.bars[11],archive.bars[12:18]))
        row=archive.bars[17]
        late=replace(row,observation=replace(row.observation,retrieved_at_utc=end+timedelta(seconds=1)))
        delayed=replace(archive,bars=archive.bars[:17]+(late,)+archive.bars[18:])
        held=read_sim_forward_path(delayed,decision,horizon,end)
        self.assertEqual((held.status,held.future),("NOT_KNOWN_AT_EVALUATION",()))
        truncated=replace(archive,bars=archive.bars[:16])
        missing=read_sim_forward_path(truncated,decision,horizon,end)
        self.assertEqual((missing.status,missing.future),("INCOMPLETE_REFERENCE",()))
        with self.assertRaises(ValueError):
            read_sim_forward_path(archive,decision+timedelta(seconds=1),horizon,end)
        with self.assertRaises(ValueError):
            SimForwardHorizon(True)


    def test_p658_mid_observation_scores_only_complete_synthetic_reference_displacement(self):
        from mfx_research.p657_sim_forward_observations import observe_sim_forward_mid
        archive=m5_source(24)
        changed=replace(archive.bars[17],close=D("1.115"))
        archive=replace(archive,bars=archive.bars[:17]+(changed,)+archive.bars[18:])
        decision=T+timedelta(hours=1)
        result=observe_sim_forward_mid(archive,decision,SimForwardHorizon(6),decision+timedelta(minutes=30))
        self.assertEqual((result.reference_close,result.final_close,result.high,result.low,result.displacement),
                         (D("1.110"),D("1.115"),D("1.120"),D("1.100"),D("0.005")))
        self.assertFalse(result.is_trade_return or result.fill_verified)
        pending=observe_sim_forward_mid(archive,decision,SimForwardHorizon(6),decision+timedelta(minutes=5))
        self.assertEqual((pending.reference_close,pending.final_close,pending.high,pending.low,pending.displacement),
                         (None,None,None,None,None))


    def test_p659_event_forward_binds_exact_verified_detector_receipt_and_prefix(self):
        from mfx_research.p637_sim_rolling_recipe_schedule import seal_rolling_recipe_template,point_from_archive_case
        from mfx_research.p647_sim_rolling_schedule_plan import (
            plan_rolling_windows,SimRollingEventInputs,replay_planned_rolling_schedule)
        from mfx_research.p657_sim_forward_observations import observe_verified_planned_event
        from test_mfx_p627_sim_m5_archive_replay import archive_fixture
        archive,cases,profile=archive_fixture()
        template=seal_rolling_recipe_template(archive,cases[0],profile)
        plan=plan_rolling_windows(archive,template,0,1,timedelta(hours=1))
        point=point_from_archive_case(cases[0])
        inputs=(SimRollingEventInputs(point.window.event_id,point.window.decision,point.window.quote,point.terms),)
        receipt=replay_planned_rolling_schedule(archive,template,plan,inputs)
        result=observe_verified_planned_event(receipt,archive,template,plan,inputs,0,SimForwardHorizon(6),archive.decision)
        self.assertEqual(result.detector_sha256,receipt.replay.archive_replay.events[0].receipt_sha256)
        self.assertEqual(result.detector_prefix_sha256,receipt.replay.archive_replay.prefix_sha256[0])
        self.assertEqual(result.mid.path.status,"COMPLETE")
        with self.assertRaisesRegex(ValueError,"P654_EXACT"):
            observe_verified_planned_event(replace(receipt,release_ready=True),archive,template,plan,inputs,0,SimForwardHorizon(6),archive.decision)


    def test_p660_schedule_forward_receipt_keeps_complete_and_right_censored_events_separate(self):
        from mfx_research.p637_sim_rolling_recipe_schedule import seal_rolling_recipe_template,point_from_archive_case
        from mfx_research.p647_sim_rolling_schedule_plan import (
            plan_rolling_windows,SimRollingEventInputs,replay_planned_rolling_schedule)
        from mfx_research.p657_sim_forward_observations import evaluate_planned_forward_schedule
        from test_mfx_p627_sim_m5_archive_replay import archive_fixture
        _,cases,profile=archive_fixture()
        archive=m5_source(348)
        template=seal_rolling_recipe_template(archive,cases[0],profile)
        plan=plan_rolling_windows(archive,template,0,2,timedelta(hours=4))
        terms=point_from_archive_case(cases[0]).terms
        inputs=tuple(SimRollingEventInputs(w.event_id,w.decision,None,terms) for w in plan.windows)
        replay=replay_planned_rolling_schedule(archive,template,plan,inputs)
        result=evaluate_planned_forward_schedule(replay,archive,template,plan,inputs,SimForwardHorizon(6),archive.decision)
        self.assertEqual(tuple(e.mid.path.status for e in result.events),("COMPLETE","PENDING_HORIZON"))
        self.assertEqual(tuple(e.detector_prefix_sha256 for e in result.events),replay.replay.archive_replay.prefix_sha256)
        self.assertEqual(result.planned,replay)
        self.assertFalse(result.market_oos_verified or result.release_ready)


    def test_p661_directional_mid_displacement_never_scores_watch_absent_or_unevaluated_labels(self):
        from mfx_research.p657_sim_forward_observations import _signed_mid,observe_sim_forward_mid,observe_planned_label_horizons
        archive=m5_source(24)
        archive=replace(archive,bars=archive.bars[:17]+(replace(archive.bars[17],close=D("1.115")),)+archive.bars[18:])
        mid=observe_sim_forward_mid(archive,T+timedelta(hours=1),SimForwardHorizon(6),T+timedelta(hours=2))
        self.assertEqual(_signed_mid("ENTRY_LONG_CANDIDATE","OBSERVED",mid),D("0.005"))
        self.assertEqual(_signed_mid("ENTRY_SHORT_CANDIDATE","OBSERVED",mid),D("-0.005"))
        for role,state in (("WATCH_ONLY","OBSERVED"),("EXIT_LONG_WARNING_ONLY","OBSERVED"),
                           ("ENTRY_LONG_CANDIDATE","UNEVALUATED"),("ENTRY_SHORT_CANDIDATE","NOT_OBSERVED")):
            self.assertIsNone(_signed_mid(role,state,mid))
        from mfx_research.p637_sim_rolling_recipe_schedule import seal_rolling_recipe_template,point_from_archive_case
        from mfx_research.p647_sim_rolling_schedule_plan import plan_rolling_windows,SimRollingEventInputs,replay_planned_rolling_schedule
        from test_mfx_p627_sim_m5_archive_replay import archive_fixture
        archive,cases,profile=archive_fixture()
        template=seal_rolling_recipe_template(archive,cases[0],profile)
        plan=plan_rolling_windows(archive,template,0,1,timedelta(hours=1))
        point=point_from_archive_case(cases[0])
        inputs=(SimRollingEventInputs(point.window.event_id,point.window.decision,None,point.terms),)
        replay=replay_planned_rolling_schedule(archive,template,plan,inputs)
        rows=observe_planned_label_horizons(replay,archive,template,plan,inputs,SimForwardHorizon(6),archive.decision)
        self.assertEqual(len(rows),22)
        self.assertEqual(sum(r.state=="UNEVALUATED" for r in rows),18)
        self.assertTrue(all(r.signed_mid_displacement is None for r in rows if r.state!="OBSERVED"))


    def test_p662_forward_totals_account_for_unresolved_entries_and_unobserved_roles(self):
        from mfx_research.p657_sim_forward_observations import SimLabelForwardObservation,_summarize_label_rows
        t=T+timedelta(hours=1)
        row=SimLabelForwardObservation("SIM:A",t,t+timedelta(minutes=30),"B4","ENTRY_LONG_CANDIDATE",
                                       "OBSERVED","COMPLETE",D("0.005"),"0"*64)
        rows=(row,replace(row,event_id="SIM:B",path_status="PENDING_HORIZON",signed_mid_displacement=None),
              replace(row,event_id="SIM:C",state="NOT_OBSERVED",signed_mid_displacement=None),
              replace(row,event_id="SIM:D",state="UNEVALUATED",signed_mid_displacement=None),
              replace(row,label="B7",role="WATCH_ONLY",signed_mid_displacement=None))
        totals={x.label:x for x in _summarize_label_rows(rows)}
        b=totals["B4"]
        self.assertEqual((b.observed,b.not_observed,b.unevaluated,b.scored_entry,b.unresolved_entry),(2,1,1,1,1))
        self.assertEqual((b.positive_mid,b.negative_mid,b.flat_mid),(1,0,0))
        self.assertEqual((totals["B7"].observed,totals["B7"].scored_entry,totals["B7"].unresolved_entry),(1,0,0))


    def test_p663_disjoint_cohort_is_selected_by_clock_not_outcome_value_or_availability(self):
        from mfx_research.p657_sim_forward_observations import SimLabelForwardObservation,_disjoint_forward_cohorts
        t=T+timedelta(hours=1)
        a=SimLabelForwardObservation("SIM:A",t,t+timedelta(hours=1),"B4","ENTRY_LONG_CANDIDATE",
                                     "OBSERVED","PENDING_HORIZON",None,"0"*64)
        b=replace(a,event_id="SIM:B",decision=t+timedelta(minutes=30),horizon_end=t+timedelta(minutes=90),
                  path_status="COMPLETE",signed_mid_displacement=D("0.99"))
        c=replace(a,event_id="SIM:C",decision=t+timedelta(hours=1),horizon_end=t+timedelta(hours=2),
                  path_status="COMPLETE",signed_mid_displacement=D("-0.01"))
        result=_disjoint_forward_cohorts((c,b,a))[0]
        self.assertEqual(result.selected_event_ids,("SIM:A","SIM:C"))
        self.assertEqual(result.overlap_excluded_ids,("SIM:B",))
        self.assertEqual((result.scored_count,result.unresolved_count),(1,1))
        changed=_disjoint_forward_cohorts((replace(c,signed_mid_displacement=D("1")),b,a))[0]
        self.assertEqual(changed.selected_event_ids,result.selected_event_ids)


    def test_p664_split_purges_crossing_and_late_known_paths_before_validation(self):
        from mfx_research.p657_sim_forward_observations import (
            observe_sim_forward_mid,SimEventForwardObservation,_partition_forward_event)
        archive=m5_source(36)
        t=T+timedelta(hours=1)
        h=SimForwardHorizon(6)
        mid=observe_sim_forward_mid(archive,t,h,archive.decision)
        a=SimEventForwardObservation("SIM:A",t,"0"*64,"1"*64,mid,"2"*64)
        self.assertEqual(_partition_forward_event(a,t+timedelta(minutes=15)).partition,"PURGED_CROSS_BOUNDARY")
        self.assertEqual(_partition_forward_event(a,t+timedelta(minutes=30)).partition,"TRAIN")
        self.assertEqual(_partition_forward_event(a,t).partition,"VALIDATION")
        row=archive.bars[17]
        late=replace(row,observation=replace(row.observation,retrieved_at_utc=t+timedelta(minutes=31)))
        delayed=replace(archive,bars=archive.bars[:17]+(late,)+archive.bars[18:])
        late_mid=observe_sim_forward_mid(delayed,t,h,archive.decision)
        self.assertEqual(_partition_forward_event(replace(a,mid=late_mid),t+timedelta(minutes=30)).partition,
                         "PURGED_LATE_KNOWLEDGE")


    def test_p665_forward_study_binds_and_rebuilds_sim_evidence_without_oos_authority(self):
        from mfx_research.p637_sim_rolling_recipe_schedule import seal_rolling_recipe_template,point_from_archive_case
        from mfx_research.p647_sim_rolling_schedule_plan import plan_rolling_windows,SimRollingEventInputs,replay_planned_rolling_schedule
        from mfx_research.p657_sim_forward_observations import compute_forward_study,verify_forward_study
        from test_mfx_p627_sim_m5_archive_replay import archive_fixture
        _,cases,profile=archive_fixture()
        archive=m5_source(348)
        template=seal_rolling_recipe_template(archive,cases[0],profile)
        plan=plan_rolling_windows(archive,template,0,2,timedelta(hours=4))
        terms=point_from_archive_case(cases[0]).terms
        inputs=tuple(SimRollingEventInputs(w.event_id,w.decision,None,terms) for w in plan.windows)
        replay=replay_planned_rolling_schedule(archive,template,plan,inputs)
        args=(replay,archive,template,plan,inputs,SimForwardHorizon(6),archive.decision,plan.windows[1].decision)
        result=compute_forward_study(*args)
        self.assertEqual(len(result.labels),44)
        self.assertEqual(len(result.totals),22)
        self.assertEqual(tuple(r.partition for r in result.fold),("TRAIN","VALIDATION_UNRESOLVED"))
        self.assertEqual(verify_forward_study(result,*args),result)
        for forged in (replace(result,market_oos_verified=True),replace(result,labels=result.labels[:-1])):
            with self.assertRaisesRegex(ValueError,"P665_EXACT"):
                verify_forward_study(forged,*args)

    def test_p666_partition_summary_excludes_purged_and_unresolved_outcomes_from_scored_subsets(self):
        from mfx_research.p637_sim_rolling_recipe_schedule import seal_rolling_recipe_template,point_from_archive_case
        from mfx_research.p647_sim_rolling_schedule_plan import plan_rolling_windows,SimRollingEventInputs,replay_planned_rolling_schedule
        from mfx_research.p657_sim_forward_observations import compute_forward_study,summarize_forward_partitions
        from test_mfx_p627_sim_m5_archive_replay import archive_fixture
        _,cases,profile=archive_fixture()
        archive=m5_source(348)
        template=seal_rolling_recipe_template(archive,cases[0],profile)
        plan=plan_rolling_windows(archive,template,0,2,timedelta(hours=4))
        terms=point_from_archive_case(cases[0]).terms
        inputs=tuple(SimRollingEventInputs(w.event_id,w.decision,None,terms) for w in plan.windows)
        replay=replay_planned_rolling_schedule(archive,template,plan,inputs)
        args=(replay,archive,template,plan,inputs,SimForwardHorizon(54),archive.decision,plan.windows[1].decision)
        study=compute_forward_study(*args)
        result={row.partition:row for row in summarize_forward_partitions(study,*args)}
        self.assertEqual(sum(row.event_count for row in result.values()),2)
        self.assertEqual(result["PURGED_CROSS_BOUNDARY"].event_count,1)
        self.assertEqual(result["VALIDATION_UNRESOLVED"].event_count,1)
        self.assertEqual(result["TRAIN"].event_count,0)
        for name in ("PURGED_CROSS_BOUNDARY","VALIDATION_UNRESOLVED"):
            self.assertEqual(len(result[name].labels),22)
            self.assertTrue(all(row.scored_entry==0 for row in result[name].labels))
        with self.assertRaisesRegex(ValueError,"P665_EXACT"):
            summarize_forward_partitions(replace(study,release_ready=True),*args)
