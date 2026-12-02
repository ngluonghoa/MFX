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
