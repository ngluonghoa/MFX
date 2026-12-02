"""Offline computed family composition regressions."""
from dataclasses import replace
import unittest
from test_mfx_p392_sim_range_stage_research import fixture
from mfx_research.p392_sim_range_stage_research import compute_paired_range_stage_research
from mfx_research.p517_sim_family_composition import compute_range_family,verify_range_family


class SimFamilyCompositionTests(unittest.TestCase):
    def test_p517_range_family_recomputes_both_sides_instead_of_accepting_label_claims(self):
        for label in ("B3","S4"):
            data,policy,decision=fixture(label)
            direct=compute_paired_range_stage_research(data,policy,decision)
            a=compute_range_family(data,policy,decision)
            self.assertEqual((a.pair_id,a.long.label,a.short.label),("E03","B3","S4"))
            self.assertEqual((a.long.phases,a.short.phases),(direct.buy.phase_flags,direct.sell.phase_flags))
            self.assertEqual((a.long.input_sha256,a.short.input_sha256),
                             (direct.buy.input_sha256,direct.sell.input_sha256))
            self.assertEqual(a.conflict,direct.dual_confirm_conflict)
            self.assertFalse(a.may_publish or a.release_ready or a.long.source_numeric_approved)
            self.assertEqual(verify_range_family(a,data,policy,decision),a)
            with self.assertRaisesRegex(ValueError,"FAMILY_DRIFT"):
                verify_range_family(replace(a,long=replace(a.long,input_sha256="0"*64)),data,policy,decision)

    def test_p518_first_pivot_family_preserves_computed_phases_and_source_binding(self):
        from test_mfx_p403_sim_first_pivot_research import fixture
        data,policy,decision=fixture()
        args=(data,policy,decision)
        from mfx_research.p403_sim_first_pivot_research import compute_paired_first_pivot_research
        from mfx_research.p517_sim_family_composition import compute_first_pivot_family,verify_first_pivot_family
        direct=compute_paired_first_pivot_research(*args)
        a=compute_first_pivot_family(*args)
        self.assertEqual((a.pair_id,a.long.label,a.short.label),("E04","B4","S5"))
        self.assertEqual((a.long.phases,a.short.phases),(direct.long.phase_flags,direct.short.phase_flags))
        self.assertEqual((a.long.source_blob,a.long.phase_anchors),(direct.long.source_blob,direct.long.phase_anchors))
        self.assertEqual(a.conflict,direct.dual_confirm_conflict)
        self.assertEqual(verify_first_pivot_family(a,*args),a)
        with self.assertRaisesRegex(ValueError,"FAMILY_DRIFT"):
            verify_first_pivot_family(replace(a,short=replace(a.short,source_numeric_approved=True)),*args)

    def test_p519_break_retest_family_preserves_computed_phases_and_source_binding(self):
        from decimal import Decimal
        from test_mfx_p416_sim_break_retest_research import fixture
        from mfx_research.p416_sim_break_retest_research import RetestRiskPolicy
        data,policy,decision=fixture()
        risk=RetestRiskPolicy("SIM:TEST",Decimal("0.001"),Decimal("0.1"),True)
        args=(data,policy,decision,risk)
        from mfx_research.p416_sim_break_retest_research import compute_paired_break_retest_research
        from mfx_research.p517_sim_family_composition import compute_break_retest_family,verify_break_retest_family
        direct=compute_paired_break_retest_research(*args)
        a=compute_break_retest_family(*args)
        self.assertEqual((a.pair_id,a.long.label,a.short.label),("E05","B5","S7"))
        self.assertEqual((a.long.phases,a.short.phases),(direct.long.phase_flags,direct.short.phase_flags))
        self.assertEqual((a.long.source_blob,a.long.phase_anchors),(direct.long.source_blob,direct.long.phase_anchors))
        self.assertEqual(a.conflict,direct.dual_confirm_conflict)
        self.assertEqual(verify_break_retest_family(a,*args),a)
        with self.assertRaisesRegex(ValueError,"FAMILY_DRIFT"):
            verify_break_retest_family(replace(a,short=replace(a.short,source_numeric_approved=True)),*args)

    def test_p520_compression_family_preserves_shared_quote_and_source_bound_phases(self):
        from datetime import timedelta
        from decimal import Decimal as D
        from test_mfx_p429_sim_compression_research import fixture
        from forex_trading.quotes import Quote, QuoteQuality, PriceSide
        from mfx_research.bidask_cost_aware_sim_risk import SimExitLevels, SimPerUnitCosts
        from mfx_research.p429_sim_compression_research import CompressionCostPolicy, CompressionCostInputs, compute_paired_compression_research
        from mfx_research.p517_sim_family_composition import compute_compression_family, verify_compression_family
        data,p,decision=fixture()
        q=Quote("SIM:OFFLINE","SIM:REV1",decision,decision,D("1.1420"),D("1.1422"),QuoteQuality.VERIFIED)
        costs=CompressionCostPolicy("SIM:COST",timedelta(minutes=2),D("0.5"),D("0.1"),D("1"))
        fees=SimPerUnitCosts("SIM:FEES",D("0.0001"),D("0.0001"),D("0.00005"),D("0.00005"))
        long=CompressionCostInputs(q,SimExitLevels("SIM:LONG",D("1.115"),D("1.200"),PriceSide.BID),fees)
        short=CompressionCostInputs(q,SimExitLevels("SIM:SHORT",D("1.200"),D("1.115"),PriceSide.ASK),fees)
        args=(data,p,decision,costs,long,short)
        direct=compute_paired_compression_research(*args)
        a=compute_compression_family(*args)
        self.assertEqual((a.pair_id,a.long.label,a.short.label),("E06","B6","FX-S9"))
        self.assertEqual((a.long.phases,a.short.phases),(direct.long.phase_flags,direct.short.phase_flags))
        self.assertEqual((a.long.input_sha256,a.short.input_sha256),(direct.long.input_sha256,direct.short.input_sha256))
        self.assertEqual((a.short.source_blob,a.short.phase_anchors),(direct.short.source_blob,direct.short.phase_anchors))
        self.assertEqual(a.conflict,direct.dual_confirm_conflict)
        self.assertEqual(verify_compression_family(a,*args),a)
        with self.assertRaisesRegex(ValueError,"FAMILY_DRIFT"):
            verify_compression_family(replace(a,may_publish=True),*args)
        with self.assertRaisesRegex(ValueError,"SHARED_QUOTE"):
            compute_compression_family(data,p,decision,costs,long,replace(short,quote=replace(q,source_revision="SIM:OTHER")))

    def test_p521_momentum_family_preserves_computed_source_phases_and_cost_lineage(self):
        from datetime import timedelta
        from decimal import Decimal as D
        from test_mfx_p443_sim_momentum_research import fixture
        from forex_trading.quotes import Quote, QuoteQuality, PriceSide
        from mfx_research.bidask_cost_aware_sim_risk import SimExitLevels, SimPerUnitCosts
        from mfx_research.p443_sim_momentum_research import (
            MomentumQualityPolicy, MomentumExecutionPolicy, MomentumCostInputs, compute_paired_momentum_research,
        )
        data,p,decision=fixture()
        q=MomentumQualityPolicy("SIM:BODY",D("0.6"))
        e=MomentumExecutionPolicy("SIM:EXEC",timedelta(minutes=2),D("0.5"),D("0.2"),D("0.01"),D("1"))
        quote=Quote("SIM:OFFLINE","SIM:REV1",decision,decision,D("1.138"),D("1.1382"),QuoteQuality.VERIFIED)
        fees=SimPerUnitCosts("SIM:FEES",D("0.0001"),D("0.0001"),D("0.00005"),D("0.00005"))
        long=MomentumCostInputs(quote,SimExitLevels("SIM:LONG",D("1.110"),D("1.210"),PriceSide.BID),fees)
        short=MomentumCostInputs(quote,SimExitLevels("SIM:SHORT",D("1.210"),D("1.110"),PriceSide.ASK),fees)
        from mfx_research.p517_sim_family_composition import compute_momentum_family, verify_momentum_family
        args=(data,p,decision,q,e,long,short)
        direct=compute_paired_momentum_research(*args)
        a=compute_momentum_family(*args)
        self.assertEqual((a.pair_id,a.long.label,a.short.label),("E07","B8","FX-S10"))
        self.assertEqual((a.long.phases,a.short.phases),(direct.long.phase_flags,direct.short.phase_flags))
        self.assertEqual((a.long.input_sha256,a.short.input_sha256),(direct.long.input_sha256,direct.short.input_sha256))
        self.assertEqual((a.long.source_blob,a.short.phase_anchors),(direct.long.source_blob,direct.short.phase_anchors))
        self.assertEqual(a.conflict,direct.dual_confirm_conflict)
        self.assertEqual(verify_momentum_family(a,*args),a)
        with self.assertRaisesRegex(ValueError,"FAMILY_DRIFT"):
            verify_momentum_family(replace(a,short=replace(a.short,source_numeric_approved=True)),*args)

    def test_p522_false_break_family_preserves_distinct_source_scope_and_cost_lineage(self):
        from datetime import timedelta
        from decimal import Decimal as D
        from test_mfx_p456_sim_false_break_research import fixture
        from forex_trading.quotes import Quote, QuoteQuality, PriceSide
        from mfx_research.bidask_cost_aware_sim_risk import SimExitLevels, SimPerUnitCosts
        from mfx_research.p456_sim_false_break_research import (
            FalseBreakScopePolicy, FalseBreakExecutionPolicy, FalseBreakCostInputs,
            compute_paired_false_break_research,
        )
        from mfx_research.p517_sim_family_composition import compute_false_break_family, verify_false_break_family
        data,p,decision=fixture()
        scope=FalseBreakScopePolicy("SIM:SCOPE",D("0.001"),D("0.040"),2)
        exe=FalseBreakExecutionPolicy("SIM:EXEC",timedelta(minutes=2),D("0.1"),D("1"))
        q=Quote("SIM:OFFLINE","SIM:REV1",decision,decision,D("1.110"),D("1.1102"),QuoteQuality.VERIFIED)
        fees=SimPerUnitCosts("SIM:FEES",D("0.0001"),D("0.0001"),D("0.00005"),D("0.00005"))
        short=FalseBreakCostInputs(q,SimExitLevels("SIM:SHORT",D("1.140"),D("1.040"),PriceSide.ASK),fees)
        long=FalseBreakCostInputs(q,SimExitLevels("SIM:LONG",D("1.080"),D("1.180"),PriceSide.BID),fees)
        args=(data,p,decision,scope,exe,long,short)
        direct=compute_paired_false_break_research(*args)
        a=compute_false_break_family(*args)
        self.assertEqual((a.pair_id,a.long.label,a.short.label),("E08","FX-B9","S6"))
        self.assertEqual((a.long.phases,a.short.phases),(direct.long.phase_flags,direct.short.phase_flags))
        self.assertEqual((a.long.input_sha256,a.short.input_sha256),(direct.long.input_sha256,direct.short.input_sha256))
        self.assertEqual((a.long.source_blob,a.short.phase_anchors),(direct.long.source_blob,direct.short.phase_anchors))
        self.assertEqual(a.conflict,direct.dual_confirm_conflict)
        self.assertEqual(verify_false_break_family(a,*args),a)
        with self.assertRaisesRegex(ValueError,"FAMILY_DRIFT"):
            verify_false_break_family(replace(a,long=replace(a.long,source_numeric_approved=True)),*args)

    def test_p523_major_family_preserves_original_anchors_and_recomputed_cost_lineage(self):
        from datetime import timedelta
        from decimal import Decimal as D
        from test_mfx_p471_sim_major_reversal_research import fixture
        from forex_trading.quotes import Quote, QuoteQuality, PriceSide
        from mfx_research.bidask_cost_aware_sim_risk import SimExitLevels, SimPerUnitCosts
        from mfx_research.p471_sim_major_reversal_research import (
            MajorLevelPolicy, MajorWatchPolicy, MajorExecutionPolicy, MajorCostInputs,
            compute_paired_major_research,
        )
        from mfx_research.p517_sim_family_composition import compute_major_family, verify_major_family
        data,p,decision=fixture()
        levels=MajorLevelPolicy("SIM:LEVEL",D("0.5"))
        watch=MajorWatchPolicy("SIM:WATCH",D("0.5"),D("0.5"),D("0.2"))
        exe=MajorExecutionPolicy("SIM:EXEC",timedelta(minutes=2),D("1.5"),D("0.1"),D("1"))
        q=Quote("SIM:OFFLINE","SIM:REV1",decision,decision,D("1.230"),D("1.2302"),QuoteQuality.VERIFIED)
        fees=SimPerUnitCosts("SIM:FEES",D("0.0001"),D("0.0001"),D("0.00005"),D("0.00005"))
        long=MajorCostInputs(q,SimExitLevels("SIM:LONG",D("1.180"),D("1.350"),PriceSide.BID),fees)
        short=MajorCostInputs(q,SimExitLevels("SIM:SHORT",D("1.280"),D("1.110"),PriceSide.ASK),fees)
        args=(data,p,decision,levels,watch,exe,long,short)
        direct=compute_paired_major_research(*args)
        a=compute_major_family(*args)
        self.assertEqual((a.pair_id,a.long.label,a.short.label),("E01","B1","S1"))
        self.assertEqual((a.long.phases,a.short.phases),(direct.long.phase_flags,direct.short.phase_flags))
        self.assertEqual((a.long.input_sha256,a.short.input_sha256),(direct.long.input_sha256,direct.short.input_sha256))
        self.assertEqual((a.long.phase_anchors,a.short.phase_anchors),(direct.long.phase_anchors,direct.short.phase_anchors))
        self.assertEqual(a.conflict,direct.dual_confirm_conflict)
        self.assertEqual(verify_major_family(a,*args),a)
        with self.assertRaisesRegex(ValueError,"FAMILY_DRIFT"):
            verify_major_family(replace(a,long=replace(a.long,phase_anchors=(18,19,20,22))),*args)

    def test_p524_countertrend_family_remains_watch_only_with_distinct_source_anchors(self):
        from datetime import timedelta
        from decimal import Decimal as D
        from test_mfx_p485_sim_countertrend_watch import fixture
        from forex_trading.quotes import Quote, QuoteQuality
        from mfx_research.p485_sim_countertrend_watch import CountertrendLevelPolicy, CountertrendQuotePolicy, compute_paired_countertrend_watch
        from mfx_research.p517_sim_family_composition import compute_countertrend_family, verify_countertrend_family
        data,p,decision=fixture()
        levels=CountertrendLevelPolicy("SIM:LEVEL",D("0.5"),D("0.5"))
        qp=CountertrendQuotePolicy("SIM:QUOTE",timedelta(minutes=1),D("0.1"))
        q=Quote("SIM:OFFLINE","SIM:REV1",decision,decision,D("1.184"),D("1.1842"),QuoteQuality.VERIFIED)
        args=(data,p,decision,levels,qp,q)
        direct=compute_paired_countertrend_watch(*args)
        a=compute_countertrend_family(*args)
        self.assertEqual((a.long.label,a.short.label),("B7","FX-S11"))
        self.assertEqual((a.long.role,a.short.role),("WATCH_ONLY","WATCH_ONLY"))
        self.assertEqual((a.long.observed,a.short.observed),(direct.long_watch.quality is not None,direct.short_watch.quality is not None))
        self.assertEqual((a.long.original_anchors,a.short.original_anchors),((83,93),None))
        self.assertEqual(a.long.input_sha256,direct.long_watch.input_sha256)
        self.assertFalse(a.long.may_open_position or a.short.may_auto_exit or a.may_publish)
        self.assertEqual(verify_countertrend_family(a,*args),a)
        with self.assertRaisesRegex(ValueError,"FAMILY_DRIFT"):
            verify_countertrend_family(replace(a,long=replace(a.long,role="ENTRY")),*args)

    def test_p525_protection_family_never_promotes_synthetic_warning_to_actual_exit(self):
        from datetime import timedelta
        from decimal import Decimal as D
        from test_mfx_p495_sim_position_protection import fixture, position
        from forex_trading.quotes import Quote, QuoteQuality
        from mfx_research.confirmed_swings import SyntheticPivotParameters
        from mfx_research.p495_sim_position_protection import SimProtectionLevelPolicy, SimProtectionQuotePolicy, compute_paired_sim_protection
        from mfx_research.p517_sim_family_composition import compute_protection_family, verify_protection_family
        data,decision=fixture()
        pivot=SyntheticPivotParameters("SIM:PIVOT",1,1)
        levels=SimProtectionLevelPolicy("SIM:LEVEL",3,D("0.5"))
        qp=SimProtectionQuotePolicy("SIM:QUOTE",timedelta(minutes=1),D("0.1"))
        p=replace(position(),planned_target=D("1.190"))
        q=Quote("SIM:OFFLINE","SIM:REV1",decision,decision,D("1.168"),D("1.1682"),QuoteQuality.VERIFIED)
        args=(data,pivot,decision,levels,p,None,qp,q)
        direct=compute_paired_sim_protection(*args)
        a=compute_protection_family(*args)
        self.assertEqual((a.long.label,a.short.label),("S3","FX-B10"))
        self.assertEqual((a.long.observed,a.short.observed),(direct.long.warning.research_protective_warning,direct.short.warning.research_protective_warning))
        self.assertEqual((a.long.original_anchors,a.short.original_anchors),((127,137),None))
        self.assertEqual((a.long.role,a.short.role),("EXIT_WARNING_ONLY","EXIT_WARNING_ONLY"))
        self.assertFalse(a.long.may_auto_exit or a.short.may_open_position or a.may_publish)
        self.assertEqual(verify_protection_family(a,*args),a)
        with self.assertRaisesRegex(ValueError,"FAMILY_DRIFT"):
            verify_protection_family(replace(a,long=replace(a.long,may_auto_exit=True)),*args)

    def test_p526_exhaustion_family_preserves_warning_scope_and_rejects_release_claim(self):
        from datetime import timedelta
        from decimal import Decimal as D
        from test_mfx_p506_sim_exhaustion_protection import fixture, T
        from forex_trading.quotes import Quote, QuoteQuality
        from mfx_research.p495_sim_position_protection import SimProtectionQuotePolicy, SimOpenProtectionPosition
        from mfx_research.p506_sim_exhaustion_protection import SimExhaustionPolicy, compute_paired_sim_exhaustion
        from mfx_research.p517_sim_family_composition import compute_exhaustion_family, verify_exhaustion_family
        data,p,decision=fixture()
        limits=SimExhaustionPolicy("SIM:LIMIT",D("2.5"),D("1.2"),D("0.5"),D("1"))
        qp=SimProtectionQuotePolicy("SIM:QUOTE",timedelta(minutes=2),D("0.1"))
        q=Quote("SIM:OFFLINE","SIM:REV1",decision,decision,D("1.190"),D("1.1902"),QuoteQuality.VERIFIED)
        pos=SimOpenProtectionPosition("SIM:LONG","SIM:EURUSD","LONG",T,T,D("1.100"),D("1.220"))
        short=SimOpenProtectionPosition("SIM:SHORT","SIM:EURUSD","SHORT",T,T,D("1.300"),D("1.180"))
        args=(data,p,decision,limits,pos,short,qp,q)
        direct=compute_paired_sim_exhaustion(*args)
        a=compute_exhaustion_family(*args)
        self.assertEqual((a.long.label,a.short.label),("S8","FX-B11"))
        self.assertEqual((a.long.observed,a.short.observed),(direct.long.warning.research_protective_warning,direct.short.warning.research_protective_warning))
        self.assertEqual((a.long.original_anchors,a.short.original_anchors),((182,192),None))
        self.assertEqual((a.long.role,a.short.role),("EXIT_WARNING_ONLY","EXIT_WARNING_ONLY"))
        self.assertFalse(a.long.may_auto_exit or a.short.may_open_position or a.may_publish)
        self.assertEqual(verify_exhaustion_family(a,*args),a)
        with self.assertRaisesRegex(ValueError,"FAMILY_DRIFT"):
            verify_exhaustion_family(replace(a,release_ready=True),*args)
