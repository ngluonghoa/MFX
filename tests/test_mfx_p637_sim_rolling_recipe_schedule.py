"""Reusable rolling schedule regressions, based on actual offline archive fixtures."""
from dataclasses import replace
from datetime import timedelta
import unittest

from mfx_research.p637_sim_rolling_recipe_schedule import translate_recipe_clock
from test_mfx_p627_sim_m5_archive_replay import archive_fixture


class SimRollingRecipeScheduleTests(unittest.TestCase):
    def test_p637_translate_exact_clock_plan_preserves_counts_and_rejects_future_or_off_grid(self):
        archive,cases,profile=archive_fixture()
        anchor=cases[0].window.decision
        for recipe in cases[0].recipes:
            shifted=translate_recipe_clock(recipe.plan,anchor,anchor+timedelta(hours=4))
            self.assertEqual(shifted,replace(recipe.plan,cutoff=recipe.plan.cutoff+timedelta(hours=4),
                              trigger_end=recipe.plan.trigger_end+timedelta(hours=4)))
        with self.assertRaises(ValueError):
            translate_recipe_clock(cases[0].recipes[0].plan,anchor,anchor+timedelta(minutes=15))
        with self.assertRaisesRegex(ValueError,"P637_CAUSAL"):
            translate_recipe_clock(cases[0].recipes[0].plan,anchor,anchor-timedelta(hours=1))
        with self.assertRaisesRegex(ValueError,"P637_CAUSAL"):
            translate_recipe_clock(replace(cases[0].recipes[0].plan,trigger_end=anchor+timedelta(hours=1)),anchor,anchor)
        with self.assertRaises(TypeError):
            translate_recipe_clock(object(),anchor,anchor)


    def test_p638_template_seals_canonical_family_policy_and_exact_anchor_clocks(self):
        from mfx_research.p637_sim_rolling_recipe_schedule import seal_rolling_recipe_template
        from mfx_research.p577_derived_event_history import DerivedCoverageProfile
        archive,cases,profile=archive_fixture()
        a=seal_rolling_recipe_template(archive,cases[0],profile)
        b=seal_rolling_recipe_template(archive,replace(cases[0],recipes=cases[0].recipes[::-1]),profile)
        self.assertEqual(a,b)
        self.assertEqual(a.profile,profile)
        self.assertEqual(len(a.policy_sha256),64)
        with self.assertRaisesRegex(ValueError,"P638_EXACT_TEMPLATE_PROFILE"):
            seal_rolling_recipe_template(archive,cases[0],DerivedCoverageProfile(("E01","E04")))


    def test_p639_rolling_point_requires_explicit_canonical_terms_and_exact_range_clock(self):
        from mfx_research.p637_sim_rolling_recipe_schedule import point_from_archive_case
        archive,cases,profile=archive_fixture()
        p=point_from_archive_case(cases[0])
        self.assertEqual(tuple(pair for pair,_ in p.terms),profile.required_pairs)
        for terms in (p.terms[::-1],p.terms+p.terms[:1]):
            with self.assertRaisesRegex(ValueError,"P639_CANONICAL"):
                replace(p,terms=terms)
        with self.assertRaises(TypeError):
            replace(p,terms=(("E04",[]),))
        cutoff=cases[0].recipes[0].plan.cutoff
        with self.assertRaisesRegex(ValueError,"P637_CAUSAL"):
            translate_recipe_clock(cutoff,cutoff+timedelta(minutes=30),cutoff+timedelta(minutes=30))
        self.assertEqual(translate_recipe_clock(cutoff,cutoff+timedelta(minutes=45),cutoff+timedelta(hours=1,minutes=45)),cutoff+timedelta(hours=1))


    def test_p640_compile_rolling_case_matches_anchor_and_rejects_forged_template_or_missing_terms(self):
        from mfx_research.p637_sim_rolling_recipe_schedule import seal_rolling_recipe_template,point_from_archive_case,compile_rolling_case
        archive,cases,profile=archive_fixture()
        a=seal_rolling_recipe_template(archive,cases[0],profile)
        p=point_from_archive_case(cases[0])
        self.assertEqual(compile_rolling_case(archive,a,p),a.anchor)
        with self.assertRaisesRegex(ValueError,"P640_EXACT"):
            compile_rolling_case(archive,replace(a,policy_sha256="0"*64),p)
        with self.assertRaisesRegex(ValueError,"P640_POINT_TERMS"):
            compile_rolling_case(archive,a,replace(p,terms=p.terms[:1]))
        late=replace(p,window=replace(p.window,decision=p.window.decision+timedelta(hours=4)))
        with self.assertRaises(ValueError):
            compile_rolling_case(archive,a,late)


    def test_p641_compile_rolling_schedule_verifies_template_once_and_exact_chronology(self):
        from unittest.mock import patch
        from mfx_research.p637_sim_rolling_recipe_schedule import (
            seal_rolling_recipe_template, point_from_archive_case, compile_rolling_schedule, _verify_template)
        archive,cases,profile=archive_fixture()
        template=seal_rolling_recipe_template(archive,cases[0],profile)
        point=point_from_archive_case(cases[0])
        with patch("mfx_research.p637_sim_rolling_recipe_schedule._verify_template",wraps=_verify_template) as verify:
            self.assertEqual(compile_rolling_schedule(archive,template,(point,)),(template.anchor,))
            self.assertEqual(verify.call_count,1)
        for points in ((),(point,point),(point,)*65):
            with self.assertRaises(ValueError):
                compile_rolling_schedule(archive,template,points)
        with self.assertRaises(TypeError):
            compile_rolling_schedule(archive,template,(object(),))


    def test_p642_rolling_replay_matches_actual_archive_engine_and_binds_template(self):
        from mfx_research.p637_sim_rolling_recipe_schedule import (
            seal_rolling_recipe_template, point_from_archive_case, replay_rolling_schedule)
        from mfx_research.p627_sim_m5_archive_replay import replay_sim_m5_archive
        archive,cases,profile=archive_fixture()
        template=seal_rolling_recipe_template(archive,cases[0],profile)
        points=(point_from_archive_case(cases[0]),)
        receipt=replay_rolling_schedule(archive,template,points)
        direct=replay_sim_m5_archive(archive,(template.anchor,),profile)
        self.assertEqual(receipt.archive_replay.events,direct.events)
        self.assertEqual(receipt.archive_replay.archive_sha256,direct.archive_sha256)
        self.assertEqual(receipt.archive_replay.policy_sha256,direct.policy_sha256)
        self.assertEqual(len(receipt.archive_replay.inventory_replay.receipts),1)
        self.assertEqual(receipt.archive_replay.inventory_replay.receipts[0].computed.built.plan,
                         direct.events[0].plan_audit.full)
        self.assertEqual(receipt.template_sha256,template.template_sha256)
        self.assertEqual(len(receipt.points_sha256),64)
        self.assertEqual(receipt.action,"NO_SIGNAL")
        self.assertFalse(receipt.market_oos_verified or receipt.release_ready)


    def test_p643_verify_rolling_replay_rejects_forged_nested_evidence_and_authority(self):
        from mfx_research.p637_sim_rolling_recipe_schedule import (
            seal_rolling_recipe_template, point_from_archive_case, replay_rolling_schedule, verify_rolling_replay)
        archive,cases,profile=archive_fixture()
        template=seal_rolling_recipe_template(archive,cases[0],profile)
        points=(point_from_archive_case(cases[0]),)
        receipt=replay_rolling_schedule(archive,template,points)
        self.assertEqual(verify_rolling_replay(receipt,archive,template,points),receipt)
        forged=(replace(receipt,points_sha256="0"*64),replace(receipt,release_ready=True),
                replace(receipt,archive_replay=replace(receipt.archive_replay,policy_sha256="0"*64)))
        for item in forged:
            with self.assertRaisesRegex(ValueError,"P643_EXACT"):
                verify_rolling_replay(item,archive,template,points)


    def test_p644_rolling_append_preserves_raw_archive_and_previous_compiled_event_receipts(self):
        from mfx_research.p637_sim_rolling_recipe_schedule import (
            seal_rolling_recipe_template, point_from_archive_case, replay_rolling_schedule, append_rolling_replay)
        from mfx_research.p627_sim_m5_archive_replay import SimArchiveWindow
        from mfx_research.p607_sim_m5_source import SimM5ProjectionPlan
        from test_mfx_p607_sim_m5_source import m5_source, T
        archive,cases,profile=archive_fixture()
        short=replace(archive,bars=archive.bars[:300],decision=cases[0].window.decision)
        extended=m5_source(348)
        template=seal_rolling_recipe_template(short,cases[0],profile)
        first=point_from_archive_case(cases[0])
        second=replace(first,window=SimArchiveWindow("SIM:SHIFTED",SimM5ProjectionPlan(T,extended.decision),extended.decision))
        receipt=replay_rolling_schedule(short,template,(first,))
        from mfx_research.p627_sim_m5_archive_replay import replay_sim_m5_archive
        from mfx_research.p637_sim_rolling_recipe_schedule import compile_rolling_schedule
        # The pre-existing strict minimal-inventory gate must still reject this case.
        with self.assertRaisesRegex(ValueError,"P556_RETROACTIVE_EVENT_HISTORY"):
            replay_sim_m5_archive(extended,compile_rolling_schedule(extended,template,(first,second)),profile)
        result=append_rolling_replay(receipt,short,template,(first,),extended,(second,))
        self.assertEqual(result,replay_rolling_schedule(extended,template,(first,second)))
        self.assertEqual(result.archive_replay.events[:1],receipt.archive_replay.events)
        self.assertEqual(result.archive_replay.prefix_sha256[:1],receipt.archive_replay.prefix_sha256)
        self.assertEqual(result.archive_replay.inventory_replay.prefix_sha256[:1],
                         receipt.archive_replay.inventory_replay.prefix_sha256)
        with self.assertRaisesRegex(ValueError,"P644_BOUNDED"):
            append_rolling_replay(receipt,short,template,(first,),extended,())
        revised=replace(extended,bars=(replace(extended.bars[0],close=extended.bars[0].high),)+extended.bars[1:])
        with self.assertRaises(ValueError):
            append_rolling_replay(receipt,short,template,(first,),revised,(second,))


    def test_p645_rolling_transitions_bind_adjacent_actual_events_and_preserve_unevaluated_roles(self):
        from mfx_research.p637_sim_rolling_recipe_schedule import (
            seal_rolling_recipe_template, point_from_archive_case, rolling_label_transitions)
        from mfx_research.p627_sim_m5_archive_replay import SimArchiveWindow
        from mfx_research.p607_sim_m5_source import SimM5ProjectionPlan
        from test_mfx_p607_sim_m5_source import m5_source, T
        _,cases,profile=archive_fixture()
        archive=m5_source(348)
        template=seal_rolling_recipe_template(archive,cases[0],profile)
        first=point_from_archive_case(cases[0])
        second=replace(first,window=SimArchiveWindow("SIM:SHIFTED",SimM5ProjectionPlan(T,archive.decision),archive.decision))
        rows=rolling_label_transitions(archive,template,(first,second))
        self.assertEqual(len(rows),22)
        self.assertEqual(len({row.label for row in rows}),22)
        self.assertEqual(sum(row.before==row.after=="UNEVALUATED" for row in rows),18)
        self.assertTrue(all((r.from_event,r.to_event,r.from_decision,r.to_decision)==
                            (first.window.event_id,second.window.event_id,first.window.decision,second.window.decision)
                            for r in rows))
        self.assertEqual(rolling_label_transitions(archive,template,(first,)),())

    def test_p646_transition_totals_separate_evaluated_pairs_and_missing_coverage(self):
        from mfx_research.p637_sim_rolling_recipe_schedule import (
            seal_rolling_recipe_template, point_from_archive_case, summarize_rolling_transitions)
        from mfx_research.p627_sim_m5_archive_replay import SimArchiveWindow
        from mfx_research.p607_sim_m5_source import SimM5ProjectionPlan
        from test_mfx_p607_sim_m5_source import m5_source, T
        _,cases,profile=archive_fixture()
        archive=m5_source(348)
        template=seal_rolling_recipe_template(archive,cases[0],profile)
        first=point_from_archive_case(cases[0])
        second=replace(first,window=SimArchiveWindow("SIM:SHIFTED",SimM5ProjectionPlan(T,archive.decision),archive.decision))
        totals=summarize_rolling_transitions(archive,template,(first,second))
        self.assertEqual(len(totals),22)
        self.assertEqual(sum(t.unevaluated for t in totals),18)
        for t in totals:
            self.assertEqual(t.observed_to_observed+t.observed_to_absent+t.absent_to_observed+t.absent_to_absent+t.unevaluated,1)
        single=summarize_rolling_transitions(archive,template,(first,))
        self.assertEqual(len(single),22)
        self.assertTrue(all(t.observed_to_observed+t.observed_to_absent+t.absent_to_observed+t.absent_to_absent+t.unevaluated==0 for t in single))
