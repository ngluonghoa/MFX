"""Partial-grid causal price evidence regressions."""
from unittest import TestCase
from decimal import Decimal
from test_mfx_p970_civil_day_evidence import H, START, source


def prices(o=10, hi=11, lo=9, c=10):
    return tuple(Decimal(x) for x in (o,hi,lo,c))


class P1030Tests(TestCase):
    def test_missing_hour_is_not_given_an_ohlc_envelope(self):
        from tools.mfx_p1030_partial_price_evidence import m5_hour_prices
        raw,commits=source(4,missing=(1,))
        out=m5_hour_prices(raw,commits)
        self.assertEqual(set(out),{START,START+2*H,START+3*H})
        self.assertEqual(out[START],(commits[0][0],prices()))


class P1031Tests(TestCase):
    def test_native_prices_keep_their_own_seal_and_no_missing_bar(self):
        from test_a04_p66_readonly_m5_h4_live_parity import native_batch
        from tools.mfx_p1030_partial_price_evidence import h4_bar_prices
        labels=tuple((START+i*4*H).strftime("%Y-%m-%d %H:%M:%S") for i in (0,2))
        bars=native_batch(labels).closed_bars
        history=((START+5*H,(bars[0],)),(START+13*H,(bars[1],)))
        out=h4_bar_prices(history)
        self.assertEqual(set(out),{START,START+8*H})
        self.assertEqual(out[START][0],START+5*H)


class P1032Tests(TestCase):
    def test_partial_extrema_do_not_invent_open_close_or_late_values(self):
        from tools.mfx_p1030_partial_price_evidence import observed_envelope
        index={START+H:(START+2*H,prices()),START+3*H:(START+5*H,prices(10,20,1,10))}
        out=observed_envelope(index,START,START+4*H,H,4)
        self.assertEqual(out,{"count":1,"high":Decimal(11),"low":Decimal(9),
                              "open":None,"close":None})


class P1033Tests(TestCase):
    def test_contained_partial_is_not_complete_parity(self):
        from tools.mfx_p1030_partial_price_evidence import envelope_relation
        a={"count":3,"high":Decimal(11),"low":Decimal(9),"open":None,"close":Decimal(10)}
        self.assertEqual(envelope_relation(a,prices(),4),"PARTIAL_CONTAINED")
        self.assertEqual(envelope_relation(dict(a,low=Decimal(8)),prices(),4),
                         "OBSERVED_EXTREMA_OUTSIDE")
        self.assertEqual(envelope_relation(dict(a,close=Decimal(9)),prices(),4),
                         "OBSERVED_ENDPOINT_MISMATCH")


class P1034Tests(TestCase):
    def test_aligned_day_counts_complete_partial_and_unobserved_separately(self):
        from tools.mfx_p1030_partial_price_evidence import aligned_price_relations
        m5={START+i*H:(START+(i+1)*H,prices()) for i in (0,1,2,3,4)}
        h4={START+i*4*H:(START+(i+1)*4*H,prices()) for i in range(6)}
        self.assertEqual(aligned_price_relations(m5,h4,START,START+24*H),
                         {"COMPLETE_EXACT":1,"PARTIAL_CONTAINED":1,"NO_OBSERVED_SLOTS":4})


class P1035Tests(TestCase):
    def test_partial_native_day_is_not_a_complete_reference(self):
        from tools.mfx_p1030_partial_price_evidence import day_price_relation
        m5={START:(START+H,prices())}
        h4={START+i*4*H:(START+(i+1)*4*H,prices()) for i in range(6)}
        self.assertEqual(day_price_relation(m5,h4,START,START+24*H),"PARTIAL_CONTAINED")
        del h4[START+20*H]
        self.assertEqual(day_price_relation(m5,h4,START,START+24*H),"NATIVE_NOT_VISIBLE")


class P1036Tests(TestCase):
    def test_partial_neighbor_can_refute_but_never_confirm_strict_pivot(self):
        from tools.mfx_p1030_partial_price_evidence import partial_neighbor_constraint
        a={"count":1,"high":Decimal(11),"low":Decimal(9)}
        self.assertEqual(partial_neighbor_constraint(prices(),a,"LOW"),"REFUTED_BY_OBSERVATION")
        self.assertEqual(partial_neighbor_constraint(prices(10,12,8,10),a,"LOW"),
                         "NOT_REFUTED_NOT_CONFIRMED")
        self.assertEqual(partial_neighbor_constraint(None,a,"HIGH"),"CENTER_UNAVAILABLE")


class P1037Tests(TestCase):
    def test_late_observed_extremum_cannot_refute_at_original_clock(self):
        from tools.mfx_p1030_partial_price_evidence import blocker_price_profile
        m5={START:(START+H,prices()),START+H:(START+25*H,prices(10,14,7,10))}
        h4={START+i*4*H:(START+(i+1)*4*H,prices(10,14,7,10)) for i in range(6)}
        a=blocker_price_profile(m5,h4,START,START+24*H,H,"RIGHT","LOW",prices(10,12,8,10))
        b=blocker_price_profile(m5,h4,START,START+25*H,H,"RIGHT","LOW",prices(10,12,8,10))
        self.assertEqual(a["constraint"],"NOT_REFUTED_NOT_CONFIRMED")
        self.assertEqual(b["constraint"],"REFUTED_BY_OBSERVATION")
        self.assertEqual((a["absent_slots"],b["absent_slots"]),(22,22))


class P1038Tests(TestCase):
    def test_repeated_blocker_has_one_unique_day_without_raw_prices(self):
        import json
        from test_mfx_p990_daily_pivot_deficit import rows_for
        from tools.mfx_p1030_partial_price_evidence import blocker_price_census
        a=rows_for((13,12,11),(9,7,9))
        m5={r.day+i*H:(r.known,r.prices) for r in a[:2] for i in range(24)}
        cutoff=a[-1].known
        out=blocker_price_census(a,a[:2],m5,{},1,((cutoff,cutoff),(cutoff+H,cutoff+H)),step=H)
        self.assertEqual((out["unique_witnesses"],out["unique_blocker_days"],
                          out["blocker_exposures"]),(1,1,2))
        self.assertNotIn(START.isoformat(),json.dumps(out))
        self.assertNotIn("prices",json.dumps(out))


class P1039Tests(TestCase):
    def test_live_partial_price_reconciles_p1029_and_never_reconstructs(self):
        import json
        from tools.mfx_p970_civil_day_evidence import evidence,m5_days
        from tools.mfx_p1030_partial_price_evidence import partial_price_evidence
        raw,commits=source(24)
        report=evidence(raw,commits,(),(),now=START+25*H)
        out=report["partial_price_evidence"]
        self.assertEqual(out["action"],"NO_SIGNAL")
        self.assertFalse(out["missing_prices_reconstructed"])
        self.assertFalse(out["partial_pivot_confirmed"])
        self.assertNotIn(START.isoformat(),json.dumps(out))
        prior=report["blocking_grid"]
        prior["widths"]["1"]["h4_only"]["full"]["blocker_exposures"]=1
        with self.assertRaisesRegex(ValueError,"P1039_BLOCKER_DRIFT"):
            partial_price_evidence(raw,commits,(),m5_days(raw,commits),(),prior=prior)
