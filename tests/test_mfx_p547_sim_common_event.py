"""Common-event feature and detector integration regressions."""
from dataclasses import replace
from datetime import timedelta
from decimal import Decimal
import unittest

from mfx_research.p527_sim_catalog_suite import _market_bars
from mfx_research.p547_sim_common_event import SimEventPacket, compute_sim_event_features
from test_mfx_p527_sim_catalog_suite import _args_e01


def fixture():
    args = _args_e01()
    return SimEventPacket("SIM:EVENT-1", args[2], _market_bars(args), args[6].quote), args


class SimCommonEventTests(unittest.TestCase):
    def test_p547_canonical_event_inventory_rejects_duplicate_future_and_mixed_bars(self):
        packet, _ = fixture()
        features = compute_sim_event_features(packet)
        self.assertEqual(features, compute_sim_event_features(replace(packet, bars=tuple(reversed(packet.bars)))))
        self.assertEqual(features.instrument_version, "SIM:EURUSD")
        self.assertEqual(len(features.input_sha256), 64)
        for bad in (replace(packet, bars=packet.bars + packet.bars[:1]),
                    replace(packet, decision=packet.decision - timedelta(days=1)),
                    replace(packet, event_id="REAL:EVENT")):
            with self.assertRaises(ValueError):
                compute_sim_event_features(bad)


    def test_p548_family_must_bind_exact_event_bars_and_same_decision(self):
        from mfx_research.p527_sim_catalog_suite import SimFamilyScenario
        from mfx_research.p547_sim_common_event import bind_sim_event_family
        packet, args = fixture()
        scenario = SimFamilyScenario("E01", "SIM:E01", args)
        self.assertEqual(len(bind_sim_event_family(packet, scenario)), 64)
        amended = replace(args[0], m15=(replace(args[0].m15[0], high=Decimal("1.300")),) + args[0].m15[1:])
        for invalid in (replace(scenario, args=(amended,) + args[1:]),
                        replace(scenario, args=args[:2] + (args[2] + timedelta(seconds=1),) + args[3:])):
            with self.assertRaises(ValueError):
                bind_sim_event_family(packet, invalid)


    def test_p549_shared_quote_is_causal_and_exact_across_detector_cost_inputs(self):
        from mfx_research.p527_sim_catalog_suite import SimFamilyScenario
        from mfx_research.p547_sim_common_event import bind_sim_event_family
        packet, args = fixture()
        scenario = SimFamilyScenario("E01", "SIM:E01", args)
        self.assertEqual(len(bind_sim_event_family(packet, scenario)), 64)
        changed = replace(args[6], quote=replace(args[6].quote, ask=Decimal("1.231")))
        with self.assertRaisesRegex(ValueError, "P549_FAMILY_QUOTE"):
            bind_sim_event_family(packet, replace(scenario, args=args[:6] + (changed,) + args[7:]))
        with self.assertRaisesRegex(ValueError, "P549_FAMILY_QUOTE"):
            bind_sim_event_family(replace(packet, quote=None), scenario)
        with self.assertRaisesRegex(ValueError, "P549_EXACT_CAUSAL"):
            compute_sim_event_features(replace(packet, quote=replace(args[6].quote,
                                       first_known_utc=packet.decision + timedelta(seconds=1))))


    def test_p550_computes_real_detector_from_bound_event_not_caller_observation(self):
        from mfx_research.p527_sim_catalog_suite import SimFamilyScenario, compute_case_evidence
        from mfx_research.p547_sim_common_event import compute_sim_event_family
        packet, args = fixture()
        scenario = SimFamilyScenario("E01", "SIM:E01", args)
        result = compute_sim_event_family(packet, scenario)
        self.assertEqual(result.case, compute_case_evidence(scenario))
        self.assertEqual(result.event_sha256, compute_sim_event_features(packet).input_sha256)
        self.assertFalse(result.may_trade or result.may_publish)


    def test_p551_major_and_countertrend_compute_on_one_event_with_distinct_windows(self):
        from mfx_research.p527_sim_catalog_suite import SimFamilyScenario
        from mfx_research.p547_sim_common_event import compute_sim_event_suite
        from test_mfx_p527_sim_catalog_suite import _args_p01
        packet, args = fixture()
        other = _args_p01()
        watch_data = replace(args[0], confirm_h4=(), confirm_d1=())
        watch_args = (watch_data, replace(other[1], structure=args[1]), args[2],
                      other[3], other[4], packet.quote)
        scenarios = (SimFamilyScenario("E01", "SIM:E01", args),
                     SimFamilyScenario("P01", "SIM:P01", watch_args))
        result = compute_sim_event_suite(packet, scenarios)
        self.assertEqual(result, compute_sim_event_suite(packet, tuple(reversed(scenarios))))
        self.assertEqual(tuple(f.case.pair_id for f in result.families), ("E01", "P01"))
        self.assertTrue(all(f.event_sha256 == result.features.input_sha256 for f in result.families))
        with self.assertRaisesRegex(ValueError, "P551_DUPLICATE_EVENT_FAMILY"):
            compute_sim_event_suite(packet, (scenarios[0], scenarios[0]))


    def test_p552_event_projection_reports_only_computed_labels_and_missing_families(self):
        from mfx_research.p547_sim_common_event import project_sim_event
        packet, scenarios = shared_fixture()
        result = project_sim_event(packet, scenarios)
        self.assertEqual(result.evaluated_pairs, ("E01", "P01"))
        self.assertEqual(len(result.unevaluated_pairs), 9)
        self.assertEqual({r.label for r in result.labels}, {"B1", "S1", "B7", "FX-S11"})
        self.assertEqual({r.design_role for r in result.labels},
                         {"ENTRY_LONG_CANDIDATE", "ENTRY_SHORT_CANDIDATE", "WATCH_ONLY"})
        self.assertFalse(result.may_publish)


    def test_p553_common_event_role_review_never_counts_watch_as_entry(self):
        from mfx_research.p547_sim_common_event import project_sim_event, review_sim_event_roles
        packet, scenarios = shared_fixture()
        projection = project_sim_event(packet, scenarios)
        review = review_sim_event_roles(packet, scenarios)
        expected = tuple(sorted(r.label for r in projection.labels
                                if r.design_role == "WATCH_ONLY" and r.observed))
        self.assertEqual(review.watch_only, expected)
        self.assertEqual(review.opposing_entry_pairs,
                         tuple((a, b) for a in review.entry_long for b in review.entry_short))
        self.assertFalse(set(review.entry_long + review.entry_short) & {"B7", "FX-S11"})
        self.assertFalse(review.may_open_position or review.may_auto_exit)


    def test_p554_rebuild_seals_event_roles_and_all_authority_fields(self):
        from mfx_research.p547_sim_common_event import compute_sim_event_receipt, verify_sim_event_receipt
        packet, scenarios = shared_fixture()
        receipt = compute_sim_event_receipt(packet, scenarios)
        self.assertEqual(verify_sim_event_receipt(receipt, packet, scenarios), receipt)
        for fake in (replace(receipt, source_numeric_approved=True),
                     replace(receipt, receipt_sha256="0"*64),
                     replace(receipt, roles=replace(receipt.roles, may_auto_exit=1))):
            with self.assertRaisesRegex(ValueError, "P554_EVENT_RECEIPT"):
                verify_sim_event_receipt(fake, packet, scenarios)


    def test_p555_research_and_validation_share_exact_candidate_production_denied(self):
        from mfx_research.p547_sim_common_event import compute_sim_event_in_mode
        from mfx_research.unified_modes import MfxMode
        packet, scenarios = shared_fixture()
        research = compute_sim_event_in_mode(MfxMode.RESEARCH, packet, scenarios)
        validation = compute_sim_event_in_mode(MfxMode.VALIDATION, packet, scenarios)
        self.assertEqual(research.candidate, validation.candidate)
        self.assertFalse(validation.market_oos_verified or validation.may_publish or validation.release_ready)
        with self.assertRaisesRegex(ValueError, "P271_PRODUCTION"):
            compute_sim_event_in_mode(MfxMode.PRODUCTION, packet, scenarios)
        with self.assertRaises(TypeError):
            compute_sim_event_in_mode("VALIDATION", packet, scenarios)


    def test_p556_chronological_event_replay_preserves_prefix_and_rejects_revision(self):
        from mfx_research.p547_sim_common_event import replay_sim_events
        packet, scenarios = shared_fixture()
        clock = packet.decision + timedelta(seconds=1)
        later = replace(packet, event_id="SIM:EVENT-2", decision=clock)
        newer = tuple(replace(s, args=s.args[:2] + (clock,) + s.args[3:]) for s in scenarios)
        before = replay_sim_events(((packet, scenarios),))
        after = replay_sim_events(((packet, scenarios), (later, newer)))
        self.assertEqual(after.prefix_sha256[:1], before.prefix_sha256)
        self.assertFalse(after.market_oos_verified or after.release_ready)
        with self.assertRaisesRegex(ValueError, "P556_EVENT_ID_REUSED"):
            replay_sim_events(((packet, scenarios), (replace(later, event_id=packet.event_id), newer)))
        revised = replace(later, bars=(replace(later.bars[0], high=Decimal("1.400")),) + later.bars[1:])
        changed = []
        for scenario in newer:
            data = scenario.args[0]
            d1 = (replace(data.d1[0], high=Decimal("1.400")),) + data.d1[1:]
            changed.append(replace(scenario, args=(replace(data, d1=d1),) + scenario.args[1:]))
        with self.assertRaisesRegex(ValueError, "P556_EVENT_HISTORY_REVISED"):
            replay_sim_events(((packet, scenarios), (revised, tuple(changed))))


def shared_fixture():
    from mfx_research.p527_sim_catalog_suite import SimFamilyScenario
    from test_mfx_p527_sim_catalog_suite import _args_p01
    packet, args = fixture()
    other = _args_p01()
    watch_data = replace(args[0], confirm_h4=(), confirm_d1=())
    watch_args = (watch_data, replace(other[1], structure=args[1]), args[2],
                  other[3], other[4], packet.quote)
    return packet, (SimFamilyScenario("E01", "SIM:E01", args),
                    SimFamilyScenario("P01", "SIM:P01", watch_args))
