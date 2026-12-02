"""Hermetic common-event adapter regressions."""
from dataclasses import replace
from datetime import timedelta
import unittest

from forex_trading.market_data import Timeframe
from mfx_research.p527_sim_catalog_suite import _market_bars
from mfx_research.p547_sim_common_event import SimEventPacket
from mfx_research.p557_sim_event_windows import EventPivotPlan, EventTriggerPlan
from mfx_research.p567_sim_event_adapters import derive_false_break_event_bars
from test_mfx_p527_sim_catalog_suite import _args_e08
from test_mfx_p456_sim_false_break_research import bar


class SimRemainingEventAdapterTests(unittest.TestCase):
    def test_p567_false_break_adapter_derives_separate_prebreak_seed_and_confirmations(self):
        data, policy, decision = _args_e08()[:3]
        first = data.breakout.h1[0].key.bar_start_utc
        seed = tuple(bar(Timeframe.H1, first-timedelta(hours=i), "1.220", "1.200", "1.210")
                     for i in (3, 2, 1, 0))
        data = replace(data, range_seed=seed)
        packet = SimEventPacket("SIM:FALSE", decision, _market_bars(data))
        cutoff = data.breakout.retest[0].key.bar_start_utc
        end = data.breakout.retest[-1].key.bar_end_utc
        pivot = EventPivotPlan(cutoff, end, len(data.breakout.h4), len(data.breakout.h1))
        trigger = EventTriggerPlan(cutoff, end, data.confirm_h1[-1].key.bar_end_utc,
                                   data.confirm_h4[-1].key.bar_end_utc, cutoff)
        self.assertEqual(derive_false_break_event_bars(packet, pivot, trigger, policy, 4), data)
        with self.assertRaisesRegex(ValueError, "P557_MISSING"):
            derive_false_break_event_bars(packet, pivot, trigger, policy, 5)
        with self.assertRaisesRegex(ValueError, "P567_TRIGGER"):
            derive_false_break_event_bars(packet, replace(pivot, trigger_end=end+timedelta(minutes=15)),
                                          trigger, policy, 4)


    def test_p568_protection_adapter_requires_exact_preknown_h4_h1_context(self):
        from mfx_research.p567_sim_event_adapters import derive_protection_event_bars
        from test_mfx_p527_sim_catalog_suite import _args_p02
        data, _, decision = _args_p02()[:3]
        packet = SimEventPacket("SIM:PROTECT", decision, _market_bars(data))
        plan = EventPivotPlan(data.m15[0].key.bar_start_utc, data.m15[-1].key.bar_end_utc,
                              len(data.h4), len(data.h1))
        self.assertEqual(derive_protection_event_bars(packet, plan), data)
        with self.assertRaises(ValueError):
            derive_protection_event_bars(packet, replace(plan, h1_count=6))


    def test_p569_exhaustion_adapter_derives_h1_h4_not_d1_confirmation(self):
        from mfx_research.p567_sim_event_adapters import derive_exhaustion_event_bars
        from test_mfx_p527_sim_catalog_suite import _args_p03
        data, policy, decision = _args_p03()[:3]
        packet = SimEventPacket("SIM:EXHAUST", decision, _market_bars(data))
        cutoff = data.major.m15[0].key.bar_start_utc
        plan = EventTriggerPlan(cutoff, data.major.m15[-1].key.bar_end_utc,
                               data.confirm_h1[-1].key.bar_end_utc,
                               data.major.confirm_h4[-1].key.bar_end_utc, cutoff)
        self.assertEqual(derive_exhaustion_event_bars(packet, plan, policy), data)
        with self.assertRaisesRegex(ValueError, "P569_D1"):
            derive_exhaustion_event_bars(packet, replace(plan, confirm_d1_end=cutoff+timedelta(days=1)), policy)


    def test_p570_pullback_adapter_reconstructs_both_pinned_numeric_draft_inputs(self):
        from mfx_research.p567_sim_event_adapters import EventPullbackPlan, derive_pullback_event_bars
        from mfx_research.p527_sim_catalog_suite import compute_b2s2_family
        from test_mfx_p189_b2s2_closed_ohlc_mirror import fixture
        for side in ("B2", "S2"):
            data, history, policy, decision = fixture(side)
            bars = tuple(dict.fromkeys(_market_bars((data, history))))
            packet = SimEventPacket("SIM:PULLBACK-"+side, decision, bars)
            plan = EventPullbackPlan(data.trigger_m15[0].key.bar_start_utc,
                                     len(data.daily), len(data.four_hour), len(history))
            actual, prior = derive_pullback_event_bars(packet, plan)
            self.assertEqual((actual, prior), (data, history))
            self.assertEqual(compute_b2s2_family(actual, prior, policy, decision),
                             compute_b2s2_family(data, history, policy, decision))
            with self.assertRaises(ValueError):
                derive_pullback_event_bars(packet, replace(plan, micro_count=len(history)+1))


    def test_p571_plain_entry_recipes_compute_from_event_not_caller_bars(self):
        from mfx_research.p567_sim_event_adapters import SimEventRecipe, derive_event_scenario
        from mfx_research.p527_sim_catalog_suite import compute_case_evidence, SimFamilyScenario
        from test_mfx_p527_sim_catalog_suite import _args_e04, _args_e05
        from test_mfx_p392_sim_range_stage_research import fixture
        for pair, args in (("E03", fixture("B3")), ("E04", _args_e04()), ("E05", _args_e05())):
            data, policy, decision = args[:3]
            packet = SimEventPacket("SIM:"+pair, decision, _market_bars(data))
            if pair == "E03":
                plan = data.trigger_m15[0].key.bar_start_utc
            elif pair == "E04":
                plan = EventPivotPlan(data.pullback_m15[0].key.bar_start_utc,
                                      data.pullback_m15[-1].key.bar_end_utc, len(data.four_hour), len(data.hourly))
            else:
                plan = EventPivotPlan(data.retest[0].key.bar_start_utc, data.retest[-1].key.bar_end_utc,
                                      len(data.h4), len(data.h1))
            recipe = SimEventRecipe(pair, "SIM:CASE", plan, policy, args[3:])
            expected = SimFamilyScenario(pair, "SIM:CASE", args)
            self.assertEqual(compute_case_evidence(derive_event_scenario(packet, recipe)),
                             compute_case_evidence(expected))
            with self.assertRaisesRegex(ValueError, "P571_NO_CALLER"):
                derive_event_scenario(packet, replace(recipe, terms=(data,)))


    def test_p572_cost_entry_recipes_inject_one_event_quote_for_both_directions(self):
        from mfx_research.p567_sim_event_adapters import SimEventRecipe, EventCostTerms, derive_event_scenario
        from test_mfx_p547_sim_common_event import fixture
        packet, args = fixture()
        data, policy = args[:2]
        cutoff = data.m15[0].key.bar_start_utc
        plan = EventTriggerPlan(cutoff, data.m15[-1].key.bar_end_utc, cutoff,
                                data.confirm_h4[-1].key.bar_end_utc, data.confirm_d1[-1].key.bar_end_utc)
        terms = (*args[3:-2], *(EventCostTerms(c.exits, c.costs) for c in args[-2:]))
        recipe = SimEventRecipe("E01", "SIM:MAJOR", plan, policy, terms)
        self.assertEqual(derive_event_scenario(packet, recipe).args, args)
        with self.assertRaisesRegex(ValueError, "P572_EXACT_EVENT_QUOTE"):
            derive_event_scenario(replace(packet, quote=None), recipe)
        with self.assertRaisesRegex(TypeError, "P572_BAR_FREE"):
            derive_event_scenario(packet, replace(recipe, terms=args[3:]))


    def test_p573_watch_recipe_derives_same_event_without_entry_confirmations(self):
        from mfx_research.p567_sim_event_adapters import SimEventRecipe, derive_event_scenario
        from test_mfx_p547_sim_common_event import shared_fixture
        packet, scenarios = shared_fixture()
        args = scenarios[1].args
        data, policy = args[:2]
        cutoff = data.m15[0].key.bar_start_utc
        plan = EventTriggerPlan(cutoff, data.m15[-1].key.bar_end_utc, cutoff, cutoff, cutoff)
        recipe = SimEventRecipe("P01", scenarios[1].case_id, plan, policy, args[3:-1])
        self.assertEqual(derive_event_scenario(packet, recipe), scenarios[1])
        with self.assertRaisesRegex(ValueError, "P561_WATCH"):
            derive_event_scenario(packet, replace(recipe, plan=replace(plan, confirm_h4_end=cutoff+timedelta(hours=4))))


    def test_p574_position_protection_recipes_preserve_nonentry_authority_and_roles(self):
        from mfx_research.p567_sim_event_adapters import SimEventRecipe, derive_event_scenario
        from mfx_research.p527_sim_catalog_suite import compute_case_evidence
        from test_mfx_p527_sim_catalog_suite import _args_p02, _args_p03
        for pair, args in (("P02", _args_p02()), ("P03", _args_p03())):
            data, policy, decision = args[:3]
            packet = SimEventPacket("SIM:"+pair, decision, _market_bars(data), args[-1])
            if pair == "P02":
                plan = EventPivotPlan(data.m15[0].key.bar_start_utc, data.m15[-1].key.bar_end_utc,
                                      len(data.h4), len(data.h1))
            else:
                cutoff = data.major.m15[0].key.bar_start_utc
                plan = EventTriggerPlan(cutoff, data.major.m15[-1].key.bar_end_utc,
                                        data.confirm_h1[-1].key.bar_end_utc,
                                        data.major.confirm_h4[-1].key.bar_end_utc, cutoff)
            recipe = SimEventRecipe(pair, "SIM:PROTECTION", plan, policy, args[3:-1])
            scenario = derive_event_scenario(packet, recipe)
            self.assertEqual(scenario.args, args)
            result = compute_case_evidence(scenario)
            self.assertEqual(result.action, "NO_SIGNAL")
            self.assertFalse(result.computed.long.may_auto_exit or result.computed.short.may_open_position)
            with self.assertRaisesRegex(ValueError, "P571_EXACT_RECIPE_TERMS"):
                derive_event_scenario(packet, replace(recipe, terms=recipe.terms[:-1]))


    def test_p575_pullback_recipe_reads_only_pinned_policy_and_computes_both_sides(self):
        from mfx_research.p567_sim_event_adapters import SimEventRecipe, EventPullbackPlan, derive_event_scenario
        from mfx_research.p527_sim_catalog_suite import compute_case_evidence, SimFamilyScenario
        from test_mfx_p189_b2s2_closed_ohlc_mirror import fixture
        args = fixture("B2")
        data, history, policy, decision = args
        packet = SimEventPacket("SIM:PULLBACK", decision, tuple(dict.fromkeys(_market_bars((data, history)))))
        plan = EventPullbackPlan(data.trigger_m15[0].key.bar_start_utc,
                                 len(data.daily), len(data.four_hour), len(history))
        recipe = SimEventRecipe("E02", "SIM:CASE", plan, None)
        scenario = derive_event_scenario(packet, recipe)
        self.assertEqual(compute_case_evidence(scenario), compute_case_evidence(SimFamilyScenario("E02", "SIM:CASE", args)))
        with self.assertRaisesRegex(ValueError, "P575_PULLBACK"):
            derive_event_scenario(packet, replace(recipe, policy=policy))


    def test_p576_derived_multi_family_engine_matches_same_event_receipt_across_modes(self):
        from mfx_research.p567_sim_event_adapters import SimEventRecipe, EventCostTerms, compute_derived_event_receipt
        from mfx_research.p547_sim_common_event import compute_sim_event_receipt
        from mfx_research.unified_modes import MfxMode
        from test_mfx_p547_sim_common_event import shared_fixture
        packet, scenarios = shared_fixture()
        major, watch = (s.args for s in scenarios)
        data, policy = major[:2]
        cutoff, end = data.m15[0].key.bar_start_utc, data.m15[-1].key.bar_end_utc
        major_plan = EventTriggerPlan(cutoff, end, cutoff, data.confirm_h4[-1].key.bar_end_utc,
                                      data.confirm_d1[-1].key.bar_end_utc)
        recipes = (SimEventRecipe("E01", scenarios[0].case_id, major_plan, policy,
                                  (*major[3:-2], *(EventCostTerms(c.exits, c.costs) for c in major[-2:]))),
                   SimEventRecipe("P01", scenarios[1].case_id, EventTriggerPlan(cutoff, end, cutoff, cutoff, cutoff),
                                  watch[1], watch[3:-1]))
        a = compute_derived_event_receipt(MfxMode.RESEARCH, packet, recipes)
        b = compute_derived_event_receipt(MfxMode.VALIDATION, packet, tuple(reversed(recipes)))
        self.assertEqual(a.candidate, compute_sim_event_receipt(packet, scenarios))
        self.assertEqual(a.candidate, b.candidate)
        self.assertFalse(a.release_ready or b.market_oos_verified)
        with self.assertRaises(ValueError):
            compute_derived_event_receipt(MfxMode.PRODUCTION, packet, recipes)
        with self.assertRaisesRegex(ValueError, "P576_DUPLICATE"):
            compute_derived_event_receipt(MfxMode.RESEARCH, packet, (recipes[0], recipes[0]))
