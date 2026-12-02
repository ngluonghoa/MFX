"""Planner tests on actual MFX synthetic recipe fixtures."""
from dataclasses import replace
from datetime import timedelta
import unittest

from mfx_research.p647_sim_rolling_schedule_plan import family_clock_stride
from test_mfx_p627_sim_m5_archive_replay import archive_fixture


class SimRollingSchedulePlanTests(unittest.TestCase):
    def test_p647_family_clock_stride_matches_actual_eleven_adapter_cutoff_grids(self):
        from test_mfx_p617_sim_auto_parent_plan import full_catalog_fixture
        _,recipes=full_catalog_fixture()
        expected={"E01":1440,"E02":15,"E03":60,"E04":60,"E05":60,
                  "E06":240,"E07":1440,"E08":240,"P01":1440,"P02":60,"P03":1440}
        self.assertEqual({r.pair_id:family_clock_stride(r)//timedelta(minutes=1) for r in recipes},expected)
        with self.assertRaisesRegex(ValueError,"P647_FAMILY_CLOCK_SHAPE"):
            family_clock_stride(replace(recipes[0],pair_id="E03"))


    def test_p648_common_cadence_binds_verified_template_and_projection_grid(self):
        from mfx_research.p637_sim_rolling_recipe_schedule import seal_rolling_recipe_template
        from mfx_research.p647_sim_rolling_schedule_plan import compute_rolling_cadence
        archive,cases,profile=archive_fixture()
        template=seal_rolling_recipe_template(archive,cases[0],profile)
        cadence=compute_rolling_cadence(archive,template)
        self.assertEqual(cadence.minimum_stride,timedelta(hours=1))
        self.assertEqual(cadence.family_strides,(("E04",timedelta(hours=1)),("E05",timedelta(hours=1))))
        self.assertEqual(cadence.anchor,cases[0].window.decision)
        self.assertEqual(cadence.template_sha256,template.template_sha256)
        with self.assertRaises(ValueError):
            compute_rolling_cadence(archive,replace(template,policy_sha256="0"*64))


    def test_p649_generated_windows_keep_origin_phase_and_never_invent_economic_terms(self):
        from mfx_research.p637_sim_rolling_recipe_schedule import seal_rolling_recipe_template
        from mfx_research.p647_sim_rolling_schedule_plan import plan_rolling_windows
        from test_mfx_p607_sim_m5_source import m5_source
        _,cases,profile=archive_fixture()
        archive=m5_source(348)
        template=seal_rolling_recipe_template(archive,cases[0],profile)
        plan=plan_rolling_windows(archive,template,0,2,timedelta(hours=4))
        first,second=plan.windows
        self.assertEqual(first.event_id,cases[0].window.event_id)
        self.assertEqual(second.decision-first.decision,timedelta(hours=4))
        self.assertEqual(first.projection.start,second.projection.start)
        self.assertTrue(all(w.quote is None for w in plan.windows))
        self.assertEqual(plan,plan_rolling_windows(archive,template,0,2,timedelta(hours=4)))
        with self.assertRaisesRegex(ValueError,"P649_SCHEDULE_BEYOND"):
            plan_rolling_windows(archive,template,0,3,timedelta(hours=4))
        with self.assertRaisesRegex(ValueError,"P649_ALIGNED"):
            plan_rolling_windows(archive,template,0,1,timedelta(minutes=90))
        with self.assertRaisesRegex(ValueError,"P649_BOUNDED"):
            plan_rolling_windows(archive,template,True,1,timedelta(hours=4))


    def test_p650_audit_rebuilds_plan_and_rejects_late_known_raw_m5(self):
        from mfx_research.p637_sim_rolling_recipe_schedule import seal_rolling_recipe_template
        from mfx_research.p647_sim_rolling_schedule_plan import plan_rolling_windows,audit_rolling_windows
        from test_mfx_p607_sim_m5_source import m5_source
        _,cases,profile=archive_fixture()
        archive=m5_source(348)
        template=seal_rolling_recipe_template(archive,cases[0],profile)
        plan=plan_rolling_windows(archive,template,0,2,timedelta(hours=4))
        audit=audit_rolling_windows(archive,template,plan)
        self.assertEqual(tuple(w.m5_count for w in audit.windows),(300,348))
        self.assertTrue(all(w.known_at<=w.decision for w in audit.windows))
        with self.assertRaisesRegex(ValueError,"P650_EXACT"):
            audit_rolling_windows(archive,template,replace(plan,receipt_sha256="0"*64))
        last=archive.bars[-1]
        late=replace(last,observation=replace(last.observation,
                     retrieved_at_utc=archive.decision+timedelta(seconds=1)))
        delayed=replace(archive,bars=archive.bars[:-1]+(late,),decision=archive.decision+timedelta(minutes=5))
        with self.assertRaisesRegex(ValueError,"P608_REFERENCE_NOT_KNOWN"):
            audit_rolling_windows(delayed,template,plan)


    def test_p651_inputs_require_exact_order_event_clock_and_explicit_terms(self):
        from mfx_research.p637_sim_rolling_recipe_schedule import seal_rolling_recipe_template,point_from_archive_case
        from mfx_research.p647_sim_rolling_schedule_plan import plan_rolling_windows,SimRollingEventInputs,bind_rolling_inputs
        from test_mfx_p607_sim_m5_source import m5_source
        _,cases,profile=archive_fixture()
        archive=m5_source(348)
        template=seal_rolling_recipe_template(archive,cases[0],profile)
        plan=plan_rolling_windows(archive,template,0,2,timedelta(hours=4))
        terms=point_from_archive_case(cases[0]).terms
        inputs=tuple(SimRollingEventInputs(w.event_id,w.decision,None,terms) for w in plan.windows)
        points=bind_rolling_inputs(archive,template,plan,inputs)
        self.assertEqual(tuple(p.window for p in points),plan.windows)
        self.assertTrue(all(p.terms==terms for p in points))
        with self.assertRaisesRegex(ValueError,"P651_EXACT_INPUT_COVERAGE"):
            bind_rolling_inputs(archive,template,plan,inputs[:1])
        with self.assertRaisesRegex(ValueError,"P651_EVENT_INPUT_IDENTITY"):
            bind_rolling_inputs(archive,template,plan,inputs[::-1])
        with self.assertRaisesRegex(ValueError,"P651_EVENT_INPUT_IDENTITY"):
            bind_rolling_inputs(archive,template,plan,(inputs[0],replace(inputs[1],decision=inputs[0].decision)))


    def test_p652_compiled_plan_shifts_actual_recipe_clocks_and_rejects_missing_family_terms(self):
        from mfx_research.p637_sim_rolling_recipe_schedule import seal_rolling_recipe_template,point_from_archive_case
        from mfx_research.p647_sim_rolling_schedule_plan import plan_rolling_windows,SimRollingEventInputs,compile_planned_rolling_schedule
        from test_mfx_p607_sim_m5_source import m5_source
        _,cases,profile=archive_fixture()
        archive=m5_source(348)
        template=seal_rolling_recipe_template(archive,cases[0],profile)
        plan=plan_rolling_windows(archive,template,0,2,timedelta(hours=4))
        terms=point_from_archive_case(cases[0]).terms
        inputs=tuple(SimRollingEventInputs(w.event_id,w.decision,None,terms) for w in plan.windows)
        result=compile_planned_rolling_schedule(archive,template,plan,inputs)
        self.assertEqual(result.cases[0],template.anchor)
        for a,b in zip(result.cases[0].recipes,result.cases[1].recipes):
            self.assertEqual(b.plan.cutoff-a.plan.cutoff,timedelta(hours=4))
        self.assertEqual(result.audit.plan_sha256,plan.receipt_sha256)
        with self.assertRaisesRegex(ValueError,"P640_POINT_TERMS"):
            compile_planned_rolling_schedule(archive,template,plan,(inputs[0],replace(inputs[1],terms=terms[:1])))


    def test_p653_planned_replay_matches_independent_actual_detector_engine(self):
        from mfx_research.p637_sim_rolling_recipe_schedule import seal_rolling_recipe_template,point_from_archive_case,replay_rolling_schedule
        from mfx_research.p647_sim_rolling_schedule_plan import plan_rolling_windows,SimRollingEventInputs,replay_planned_rolling_schedule
        archive,cases,profile=archive_fixture()
        template=seal_rolling_recipe_template(archive,cases[0],profile)
        plan=plan_rolling_windows(archive,template,0,1,timedelta(hours=4))
        point=point_from_archive_case(cases[0])
        inputs=(SimRollingEventInputs(point.window.event_id,point.window.decision,point.window.quote,point.terms),)
        result=replay_planned_rolling_schedule(archive,template,plan,inputs)
        self.assertEqual(result.replay,replay_rolling_schedule(archive,template,(point,)))
        self.assertEqual(result.compiled.plan_sha256,plan.receipt_sha256)
        self.assertFalse(result.market_oos_verified or result.release_ready)
        self.assertEqual(result.action,"NO_SIGNAL")


    def test_p654_planned_replay_verifier_rejects_forged_nested_audit_and_authority(self):
        from mfx_research.p637_sim_rolling_recipe_schedule import seal_rolling_recipe_template,point_from_archive_case
        from mfx_research.p647_sim_rolling_schedule_plan import (
            plan_rolling_windows,SimRollingEventInputs,replay_planned_rolling_schedule,verify_planned_rolling_replay)
        archive,cases,profile=archive_fixture()
        template=seal_rolling_recipe_template(archive,cases[0],profile)
        plan=plan_rolling_windows(archive,template,0,1,timedelta(hours=4))
        point=point_from_archive_case(cases[0])
        inputs=(SimRollingEventInputs(point.window.event_id,point.window.decision,point.window.quote,point.terms),)
        result=replay_planned_rolling_schedule(archive,template,plan,inputs)
        self.assertEqual(verify_planned_rolling_replay(result,archive,template,plan,inputs),result)
        forged=replace(result,compiled=replace(result.compiled,audit=replace(result.compiled.audit,receipt_sha256="0"*64)))
        for invalid in (forged,replace(result,release_ready=True)):
            with self.assertRaisesRegex(ValueError,"P654_EXACT"):
                verify_planned_rolling_replay(invalid,archive,template,plan,inputs)


    def test_p655_planned_append_preserves_compiled_inputs_and_raw_window_audit_prefix(self):
        from mfx_research.p637_sim_rolling_recipe_schedule import seal_rolling_recipe_template,point_from_archive_case
        from mfx_research.p647_sim_rolling_schedule_plan import (
            plan_rolling_windows,SimRollingEventInputs,replay_planned_rolling_schedule,append_planned_rolling_replay)
        from test_mfx_p607_sim_m5_source import m5_source
        _,cases,profile=archive_fixture()
        short=m5_source(300)
        long=m5_source(348)
        template=seal_rolling_recipe_template(short,cases[0],profile)
        first=plan_rolling_windows(short,template,0,1,timedelta(hours=4))
        both=plan_rolling_windows(long,template,0,2,timedelta(hours=4))
        terms=point_from_archive_case(cases[0]).terms
        inputs=tuple(SimRollingEventInputs(w.event_id,w.decision,None,terms) for w in both.windows)
        prior=replay_planned_rolling_schedule(short,template,first,inputs[:1])
        result=append_planned_rolling_replay(prior,short,template,first,inputs[:1],long,both,inputs)
        self.assertEqual(result.compiled.audit.windows[:1],prior.compiled.audit.windows)
        self.assertEqual(result.replay.archive_replay.prefix_sha256[:1],prior.replay.archive_replay.prefix_sha256)
        self.assertEqual(result.compiled.points[:1],prior.compiled.points)
        with self.assertRaisesRegex(ValueError,"P655_PLAN_PREFIX"):
            append_planned_rolling_replay(prior,short,template,first,inputs[:1],long,first,inputs[:1])

    def test_p656_full_catalog_plan_evaluates_all_22_labels_from_one_coherent_synthetic_m5_archive(self):
        from mfx_research.p637_sim_rolling_recipe_schedule import seal_rolling_recipe_template,point_from_archive_case
        from mfx_research.p647_sim_rolling_schedule_plan import (
            plan_rolling_windows,SimRollingEventInputs,replay_full_catalog_plan)
        from mfx_research.p607_sim_m5_source import SimM5ProjectionPlan
        from mfx_research.p627_sim_m5_archive_replay import SimArchiveWindow,SimArchiveRecipeCase
        from mfx_research.p577_derived_event_history import DerivedCoverageProfile
        from test_mfx_p617_sim_auto_parent_plan import full_catalog_fixture
        from test_mfx_p607_sim_m5_source import m5_source,T
        # Synthetic fixture construction only: repeat known test OHLC into exact M5 slots.
        # Never infer real intrabar price data from an external M15 candle.
        packet,recipes=full_catalog_fixture()
        raw=m5_source(len(packet.bars)*3)
        rows=tuple(replace(b,open=packet.bars[i//3].open,high=packet.bars[i//3].high,
                           low=packet.bars[i//3].low,close=packet.bars[i//3].close)
                   for i,b in enumerate(raw.bars))
        archive=replace(raw,bars=rows)
        anchor=SimArchiveRecipeCase(SimArchiveWindow(packet.event_id,SimM5ProjectionPlan(T,packet.decision),
                                                      packet.decision,packet.quote),recipes)
        profile=DerivedCoverageProfile(tuple(r.pair_id for r in recipes))
        template=seal_rolling_recipe_template(archive,anchor,profile)
        plan=plan_rolling_windows(archive,template,0,1,timedelta(days=1))
        self.assertEqual(plan.cadence.minimum_stride,timedelta(days=1))
        point=point_from_archive_case(anchor)
        inputs=(SimRollingEventInputs(point.window.event_id,point.window.decision,point.window.quote,point.terms),)
        result=replay_full_catalog_plan(archive,template,plan,inputs)
        projection=result.replay.archive_replay.events[0].computed.computed.derived.evidence.candidate.projection
        self.assertEqual(len(projection.labels),22)
        self.assertEqual(len(projection.evaluated_pairs),11)
        self.assertEqual(projection.unevaluated_pairs,())
        self.assertFalse(result.market_oos_verified or result.release_ready)
        partial,cases,subprofile=archive_fixture()
        sub=seal_rolling_recipe_template(partial,cases[0],subprofile)
        with self.assertRaisesRegex(ValueError,"P656_FULL_CATALOG_PROFILE"):
            replay_full_catalog_plan(partial,sub,plan,inputs)
