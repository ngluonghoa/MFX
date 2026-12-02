"""Causal archive-window and actual six-frame detector replay regressions."""
from dataclasses import replace
from datetime import timedelta
from decimal import Decimal as D
import unittest

from forex_trading.quotes import Quote, QuoteQuality
from mfx_research.p607_sim_m5_source import SimM5ProjectionPlan
from mfx_research.p627_sim_m5_archive_replay import SimArchiveWindow, slice_sim_m5_archive
from test_mfx_p607_sim_m5_source import m5_source, six_frame_fixture, T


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
        for windows in ((b,a),(a,replace(b,event_id=a.event_id)),(a,replace(b,decision=a.decision)),()):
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
