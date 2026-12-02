"""Derived common-event replay regressions; hermetic offline evidence."""
from dataclasses import replace
from datetime import timedelta
import unittest

from mfx_research.p557_sim_event_windows import EventTriggerPlan
from mfx_research.p567_sim_event_adapters import SimEventRecipe, EventCostTerms
from mfx_research.p577_derived_event_history import DerivedRecipeEvent, compute_derived_event_evidence
from mfx_research.unified_modes import MfxMode
from test_mfx_p547_sim_common_event import shared_fixture


def event_fixture():
    packet, scenarios = shared_fixture()
    major, watch = (s.args for s in scenarios)
    data, policy = major[:2]
    cutoff, end = data.m15[0].key.bar_start_utc, data.m15[-1].key.bar_end_utc
    plan = EventTriggerPlan(cutoff, end, cutoff, data.confirm_h4[-1].key.bar_end_utc,
                             data.confirm_d1[-1].key.bar_end_utc)
    recipes = (SimEventRecipe("E01", scenarios[0].case_id, plan, policy,
                             (*major[3:-2], *(EventCostTerms(c.exits, c.costs) for c in major[-2:]))),
               SimEventRecipe("P01", scenarios[1].case_id, EventTriggerPlan(cutoff, end, cutoff, cutoff, cutoff),
                             watch[1], watch[3:-1]))
    return DerivedRecipeEvent(packet, recipes)


def later_event(event):
    return replace(event, packet=replace(event.packet, event_id="SIM:DERIVED-LATER",
                                          decision=event.packet.decision+timedelta(seconds=1)))


class DerivedEventHistoryTests(unittest.TestCase):
    def test_p577_exact_recipe_evidence_is_canonical_and_mode_independent(self):
        event = event_fixture()
        a = compute_derived_event_evidence(MfxMode.RESEARCH, event)
        b = compute_derived_event_evidence(MfxMode.VALIDATION, replace(event, recipes=event.recipes[::-1]))
        self.assertEqual(a, b)
        renamed = replace(event, recipes=(replace(event.recipes[0], case_id="SIM:RENAMED"), event.recipes[1]))
        c = compute_derived_event_evidence(MfxMode.RESEARCH, renamed)
        self.assertNotEqual(a.recipe_sha256, c.recipe_sha256)
        self.assertFalse(a.market_oos_verified or a.release_ready)
        with self.assertRaisesRegex(ValueError, "P577_UNIQUE"):
            compute_derived_event_evidence(MfxMode.RESEARCH, replace(event, recipes=(event.recipes[0],)*2))
