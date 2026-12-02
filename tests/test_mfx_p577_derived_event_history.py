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


def later_with_exhaustion(event):
    from test_mfx_p527_sim_catalog_suite import _args_p03
    later = later_event(event)
    major = event.recipes[0]
    cutoff = major.plan.cutoff
    plan = replace(major.plan, confirm_d1_end=cutoff)
    args = _args_p03()
    recipe = SimEventRecipe("P03", "SIM:EXHAUSTION", plan, major.policy,
                            (args[3], None, None, args[6]))
    return replace(later, recipes=(*later.recipes, recipe))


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


    def test_p578_rebuild_rejects_recipe_digest_and_nested_authority_tamper(self):
        from mfx_research.p577_derived_event_history import verify_derived_event_evidence
        event = event_fixture()
        a = compute_derived_event_evidence(MfxMode.RESEARCH, event)
        self.assertEqual(verify_derived_event_evidence(a, event), a)
        for bad in (replace(a, recipe_sha256="0"*64), replace(a, release_ready=True),
                    replace(a, candidate=replace(a.candidate, source_numeric_approved=True))):
            with self.assertRaisesRegex(ValueError, "P578_EXACT"):
                verify_derived_event_evidence(bad, event)
        with self.assertRaisesRegex(ValueError, "P578_EXACT"):
            verify_derived_event_evidence(a, later_event(event))


    def test_p579_replay_derives_windows_and_retains_common_event_causal_history(self):
        from decimal import Decimal
        from mfx_research.p577_derived_event_history import replay_derived_events
        event = event_fixture()
        later = later_event(event)
        prefix = replay_derived_events((event,))
        both = replay_derived_events((event, later))
        self.assertEqual(both.prefix_sha256[:1], prefix.prefix_sha256)
        self.assertEqual(both.events[1], compute_derived_event_evidence(MfxMode.VALIDATION, later))
        with self.assertRaisesRegex(ValueError, "P556_EVENT_ID_REUSED"):
            replay_derived_events((event, replace(later, packet=replace(later.packet, event_id=event.packet.event_id))))
        rows = later.packet.bars
        revised = replace(later, packet=replace(later.packet, bars=(replace(rows[0], high=Decimal("1.400")),)+rows[1:]))
        with self.assertRaisesRegex(ValueError, "P556_EVENT_HISTORY_REVISED"):
            replay_derived_events((event, revised))


    def test_p580_explicit_coverage_profile_cannot_silently_skip_required_family(self):
        from mfx_research.p577_derived_event_history import DerivedCoverageProfile, compute_profiled_derived_event
        event = event_fixture()
        profile = DerivedCoverageProfile(("E01", "P01"))
        result = compute_profiled_derived_event(MfxMode.RESEARCH, event, profile)
        self.assertEqual(result.candidate.projection.evaluated_pairs, profile.required_pairs)
        with self.assertRaisesRegex(ValueError, "P580_MISSING"):
            compute_profiled_derived_event(MfxMode.VALIDATION, event, DerivedCoverageProfile(("E01", "E02", "P01")))
        with self.assertRaisesRegex(ValueError, "P580_EXACT"):
            DerivedCoverageProfile(("P01", "E01"))


    def test_p581_policy_identity_distinguishes_parameter_changes_from_event_clocks(self):
        from mfx_research.p577_derived_event_history import derived_event_policy_identity
        event = event_fixture()
        first, watch = event.recipes
        digest = derived_event_policy_identity(event)
        self.assertEqual(digest, derived_event_policy_identity(later_event(event)))
        self.assertEqual(digest, derived_event_policy_identity(replace(event, recipes=(replace(first, case_id="SIM:OTHER"), watch))))
        changed = replace(first, policy=replace(first.policy, max_trigger_bars=first.policy.max_trigger_bars-1))
        self.assertNotEqual(digest, derived_event_policy_identity(replace(event, recipes=(changed, watch))))


    def test_p582_profiled_history_rejects_mid_replay_policy_drift(self):
        from mfx_research.p577_derived_event_history import DerivedCoverageProfile, replay_profiled_derived_events
        e = event_fixture()
        later = later_event(e)
        profile = DerivedCoverageProfile(("E01", "P01"))
        a = replay_profiled_derived_events((e, later), profile)
        self.assertEqual(a.coverage, profile)
        self.assertEqual(len(a.replay.events), 2)
        first = later.recipes[0]
        changed = replace(first, policy=replace(first.policy, max_trigger_bars=first.policy.max_trigger_bars-1))
        with self.assertRaisesRegex(ValueError, "P582_POLICY_DRIFT"):
            replay_profiled_derived_events((e, replace(later, recipes=(changed, later.recipes[1]))), profile)


    def test_p583_role_transitions_distinguish_new_evaluation_from_negative_evidence(self):
        from mfx_research.p577_derived_event_history import derived_label_transitions
        event = event_fixture()
        transitions, = derived_label_transitions((event, later_with_exhaustion(event)))
        self.assertEqual(len(transitions), 22)
        rows = {r.label:r for r in transitions}
        for label in ("S8", "FX-B11"):
            self.assertEqual(rows[label].before, "UNEVALUATED")
            self.assertIn(rows[label].after, ("OBSERVED", "NOT_OBSERVED"))
        self.assertEqual((rows["B2"].before, rows["B2"].after), ("UNEVALUATED",)*2)
        self.assertNotEqual(rows["S8"].role, "ENTRY_SHORT_CANDIDATE")


    def test_p584_observation_totals_keep_missing_families_out_of_evaluated_denominator(self):
        from mfx_research.p577_derived_event_history import summarize_derived_observations
        e = event_fixture()
        totals = {r.label:r for r in summarize_derived_observations((e, later_with_exhaustion(e)))}
        self.assertEqual(len(totals), 22)
        self.assertEqual((totals["B2"].evaluated, totals["B2"].unevaluated), (0, 2))
        self.assertEqual((totals["S8"].evaluated, totals["S8"].unevaluated), (1, 1))
        for row in totals.values():
            self.assertEqual(row.observed+row.not_observed, row.evaluated)
            self.assertEqual(row.evaluated+row.unevaluated, 2)


    def test_p585_verified_profiled_replay_rejects_prefix_policy_and_nested_receipt_tamper(self):
        from mfx_research.p577_derived_event_history import DerivedCoverageProfile, replay_profiled_derived_events, verify_profiled_derived_replay
        e = event_fixture()
        inputs = (e, later_event(e))
        profile = DerivedCoverageProfile(("E01", "P01"))
        a = replay_profiled_derived_events(inputs, profile)
        self.assertEqual(verify_profiled_derived_replay(a, inputs, profile), a)
        altered = replace(a.replay.events[0], release_ready=True)
        for bad in (replace(a, policy_sha256="0"*64),
                    replace(a, replay=replace(a.replay, prefix_sha256=("0"*64,)*2)),
                    replace(a, replay=replace(a.replay, events=(altered, a.replay.events[1])))):
            with self.assertRaisesRegex(ValueError, "P585_EXACT"):
                verify_profiled_derived_replay(bad, inputs, profile)


    def test_p586_append_only_profiled_history_preserves_verified_receipt_prefix(self):
        from mfx_research.p577_derived_event_history import DerivedCoverageProfile, replay_profiled_derived_events, append_profiled_derived_replay
        e = event_fixture()
        profile = DerivedCoverageProfile(("E01", "P01"))
        a = replay_profiled_derived_events((e,), profile)
        result = append_profiled_derived_replay(a, (e,), (later_event(e),), profile)
        self.assertEqual(result.replay.events[:1], a.replay.events)
        self.assertEqual(result.replay.prefix_sha256[:1], a.replay.prefix_sha256)
        with self.assertRaisesRegex(ValueError, "P586_BOUNDED"):
            append_profiled_derived_replay(a, (e,), (), profile)
        with self.assertRaisesRegex(ValueError, "P556_EVENT_ID_REUSED"):
            append_profiled_derived_replay(a, (e,), (replace(later_event(e), packet=replace(later_event(e).packet, event_id=e.packet.event_id)),), profile)
