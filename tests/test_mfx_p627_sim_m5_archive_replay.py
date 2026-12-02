"""Causal archive-window and actual six-frame detector replay regressions."""
from dataclasses import replace
from datetime import timedelta
from decimal import Decimal as D
import unittest

from forex_trading.quotes import Quote, QuoteQuality
from mfx_research.p607_sim_m5_source import SimM5ProjectionPlan
from mfx_research.p627_sim_m5_archive_replay import SimArchiveWindow, slice_sim_m5_archive
from test_mfx_p607_sim_m5_source import m5_source, six_frame_fixture, T


def archive_fixture():
    from mfx_research.p627_sim_m5_archive_replay import SimArchiveRecipeCase
    from mfx_research.p577_derived_event_history import DerivedCoverageProfile
    e=six_frame_fixture()
    archive=m5_source(306)
    first=SimArchiveRecipeCase(SimArchiveWindow("SIM:FIRST",e.projection,e.source.decision),e.recipes)
    second=replace(first,window=SimArchiveWindow("SIM:SECOND",SimM5ProjectionPlan(T,archive.decision),archive.decision))
    return archive,(first,second),DerivedCoverageProfile(("E04","E05"))


class SimM5ArchiveReplayTests(unittest.TestCase):
    def test_p627_archive_slice_uses_only_exact_closed_known_window_and_its_own_quote(self):
        p=m5_source(24)
        end=T+timedelta(hours=1)
        quote=Quote("SIM:OFFLINE","SIM:REV1",end,end,D("1.110"),D("1.1102"),QuoteQuality.VERIFIED)
        w=SimArchiveWindow("SIM:EARLY",SimM5ProjectionPlan(T,end),end,quote)
        a=slice_sim_m5_archive(p,w)
        self.assertEqual((a.bars,a.decision,a.quote),(p.bars[:12],end,quote))
        with self.assertRaisesRegex(ValueError,"P627_ARCHIVE_QUOTE"):
            slice_sim_m5_archive(replace(p,quote=quote),w)
        late=replace(p.bars[11],observation=replace(p.bars[11].observation,retrieved_at_utc=end+timedelta(seconds=1)))
        with self.assertRaisesRegex(ValueError,"P608_REFERENCE_NOT_KNOWN"):
            slice_sim_m5_archive(replace(p,bars=p.bars[:11]+(late,)+p.bars[12:]),w)
        with self.assertRaises(ValueError):
            replace(w,decision=end-timedelta(seconds=1))


    def test_p628_archive_schedule_seals_once_and_requires_ordered_distinct_events(self):
        from unittest.mock import patch
        from mfx_research.p627_sim_m5_archive_replay import materialize_archive_schedule, _seal_archive
        p=m5_source(24)
        a=SimArchiveWindow("SIM:A",SimM5ProjectionPlan(T,T+timedelta(hours=1)),T+timedelta(hours=1))
        b=SimArchiveWindow("SIM:B",SimM5ProjectionPlan(T+timedelta(minutes=30),p.decision),p.decision)
        with patch("mfx_research.p627_sim_m5_archive_replay._seal_archive",wraps=_seal_archive) as seal:
            rows=materialize_archive_schedule(p,(a,b))
            self.assertEqual(seal.call_count,1)
        self.assertEqual((rows[0].bars,rows[1].bars),(p.bars[:12],p.bars[6:]))
        for windows in ((b,a),(a,replace(b,event_id=a.event_id)),(a,replace(a,event_id="SIM:B")),()):
            with self.assertRaises(ValueError):
                materialize_archive_schedule(p,windows)


    def test_p629_archive_case_computes_actual_profiled_six_frame_engine_without_future_archive_rows(self):
        from mfx_research.p627_sim_m5_archive_replay import SimArchiveRecipeCase,compute_archive_case
        from mfx_research.p577_derived_event_history import DerivedCoverageProfile
        from mfx_research.unified_modes import MfxMode
        e=six_frame_fixture()
        archive=m5_source(306)
        case=SimArchiveRecipeCase(SimArchiveWindow(e.source.event_id,e.projection,e.source.decision),e.recipes)
        profile=DerivedCoverageProfile(("E04","E05"))
        a=compute_archive_case(MfxMode.RESEARCH,archive,case,profile)
        b=compute_archive_case(MfxMode.VALIDATION,e.source,case,profile)
        self.assertEqual(a,b)
        self.assertEqual(a.plan_audit.required_count,10)
        self.assertFalse(a.computed.early_entry_authorized or a.release_ready)
        with self.assertRaises(ValueError):
            compute_archive_case(MfxMode.RESEARCH,archive,case,DerivedCoverageProfile(("E01","E04")))


    def test_p630_archive_case_schedule_freezes_policy_and_family_profile_before_replay(self):
        from mfx_research.p627_sim_m5_archive_replay import _case_schedule
        archive,cases,profile=archive_fixture()
        slices,policy=_case_schedule(archive,cases,profile)
        self.assertEqual(tuple(len(p.bars) for p in slices),(300,306))
        self.assertEqual(len(policy),64)
        changed=replace(cases[1].recipes[0],plan=replace(cases[1].recipes[0].plan,h1_count=6))
        with self.assertRaisesRegex(ValueError,"P630_ARCHIVE_POLICY"):
            _case_schedule(archive,(cases[0],replace(cases[1],recipes=(changed,cases[1].recipes[1]))),profile)
        with self.assertRaisesRegex(ValueError,"P580_MISSING"):
            _case_schedule(archive,(cases[0],replace(cases[1],recipes=(cases[1].recipes[0],replace(cases[1].recipes[1],pair_id="E03")))),profile)


    def test_p631_archive_replay_executes_coherent_engine_and_matches_independent_event_receipts(self):
        from mfx_research.p627_sim_m5_archive_replay import _case_schedule,_replay_archive_cases,compute_archive_case
        from mfx_research.unified_modes import MfxMode
        archive,cases,profile=archive_fixture()
        slices,_=_case_schedule(archive,cases,profile)
        receipts,chain=_replay_archive_cases(slices,cases)
        self.assertEqual(len(chain),2)
        self.assertEqual(receipts[0],compute_archive_case(MfxMode.VALIDATION,archive,cases[0],profile))
        self.assertEqual(receipts[1],compute_archive_case(MfxMode.VALIDATION,archive,cases[1],profile))
        self.assertFalse(receipts[1].computed.early_entry_authorized)


    def test_p632_archive_receipt_binds_full_source_but_prefix_does_not_depend_on_unseen_future_rows(self):
        from mfx_research.p627_sim_m5_archive_replay import replay_sim_m5_archive
        archive,cases,profile=archive_fixture()
        a=replay_sim_m5_archive(archive,cases[:1],profile)
        short=replace(archive,bars=archive.bars[:300],decision=cases[0].window.decision)
        b=replay_sim_m5_archive(short,cases[:1],profile)
        self.assertNotEqual(a.archive_sha256,b.archive_sha256)
        self.assertNotEqual(a.receipt_sha256,b.receipt_sha256)
        self.assertEqual(a.prefix_sha256,b.prefix_sha256)
        self.assertEqual(a.events,b.events)
        self.assertEqual(replay_sim_m5_archive(archive,cases,profile).prefix_sha256[:1],a.prefix_sha256)


    def test_p633_archive_label_history_preserves_event_identity_and_unevaluated_labels(self):
        from mfx_research.p627_sim_m5_archive_replay import archive_label_history
        archive,cases,profile=archive_fixture()
        rows=archive_label_history(archive,cases,profile)
        self.assertEqual(tuple(r.event_id for r in rows),("SIM:FIRST","SIM:SECOND"))
        self.assertEqual(tuple(r.decision for r in rows),tuple(c.window.decision for c in cases))
        for row in rows:
            self.assertEqual(len(row.states),22)
            self.assertEqual(sum(s.state=="UNEVALUATED" for s in row.states),18)
            self.assertEqual(len({s.label for s in row.states}),22)


    def test_p634_archive_observation_totals_never_count_unevaluated_labels_as_negative_outcomes(self):
        from mfx_research.p627_sim_m5_archive_replay import summarize_archive_observations
        archive,cases,profile=archive_fixture()
        totals=summarize_archive_observations(archive,cases,profile)
        self.assertEqual(len(totals),22)
        self.assertEqual(sum(t.evaluated for t in totals),8)
        self.assertEqual(sum(t.unevaluated for t in totals),36)
        for t in totals:
            self.assertEqual(t.evaluated,t.observed+t.not_observed)
            self.assertEqual(t.evaluated+t.unevaluated,2)


    def test_p635_archive_replay_verifier_rejects_forged_source_prefix_or_authority(self):
        from mfx_research.p627_sim_m5_archive_replay import replay_sim_m5_archive,verify_sim_m5_archive_replay
        archive,cases,profile=archive_fixture()
        original=replay_sim_m5_archive(archive,cases[:1],profile)
        self.assertEqual(verify_sim_m5_archive_replay(original,archive,cases[:1],profile),original)
        for forged in (replace(original,archive_sha256="0"*64),replace(original,prefix_sha256=("0"*64,)),
                       replace(original,release_ready=True),replace(original,market_oos_verified=True)):
            with self.assertRaisesRegex(ValueError,"P635_EXACT"):
                verify_sim_m5_archive_replay(forged,archive,cases[:1],profile)


    def test_p636_archive_append_verifies_immutable_raw_rows_and_preserves_event_prefix(self):
        from mfx_research.p627_sim_m5_archive_replay import replay_sim_m5_archive,append_sim_m5_archive_replay
        archive,cases,profile=archive_fixture()
        short=replace(archive,bars=archive.bars[:300],decision=cases[0].window.decision)
        prior=replay_sim_m5_archive(short,cases[:1],profile)
        result=append_sim_m5_archive_replay(prior,short,cases[:1],archive,cases[1:],profile)
        self.assertEqual(result,replay_sim_m5_archive(archive,cases,profile))
        self.assertEqual(result.prefix_sha256[:1],prior.prefix_sha256)
        self.assertEqual(result.events[:1],prior.events)
        revised=replace(archive,bars=(replace(archive.bars[0],close=archive.bars[0].high),)+archive.bars[1:])
        with self.assertRaisesRegex(ValueError,"P636_ARCHIVE_PREFIX"):
            append_sim_m5_archive_replay(prior,short,cases[:1],revised,cases[1:],profile)
        with self.assertRaisesRegex(ValueError,"P636_BOUNDED"):
            append_sim_m5_archive_replay(prior,short,cases[:1],archive,(),profile)
