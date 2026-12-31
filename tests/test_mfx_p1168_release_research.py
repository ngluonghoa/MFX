"""Release-first regression fixtures, not actual market results."""
from datetime import timedelta
from decimal import Decimal
from unittest import TestCase

from test_mfx_p232_delayed_middle_pairs import shaped
from test_mfx_p970_civil_day_evidence import source, START, H
from mfx_research.unified_modes import MfxMode
from tools.mfx_p1168_release_research import private_dataset


class P1168Tests(TestCase):
    def test_original_clock_dataset_and_mode(self):
        raw, clocks = shaped()
        n, rows = private_dataset(raw, clocks, (), ())
        self.assertEqual(n, 1)
        self.assertEqual(len(rows), 1)
        i, row = rows[0]
        self.assertEqual(row.archive_decision_utc, clocks[i][0])
        self.assertEqual(row.trigger_end_utc, clocks[i][1]-timedelta(minutes=15))
        self.assertEqual(private_dataset((), (), (), ()), (0, ()))
        with self.assertRaises(ValueError):
            private_dataset(raw, clocks, (), (), mode=MfxMode.PRODUCTION)


class P1169Tests(TestCase):
    def test_fixed_profiles_and_no_arbitrary_candidates(self):
        from tools.mfx_p1168_release_research import ResearchProfile, PROFILES
        self.assertEqual(len({p.key for p in PROFILES}), 6)
        with self.assertRaises(ValueError):
            ResearchProfile(True, Decimal("0"))
        with self.assertRaises(ValueError):
            ResearchProfile(1, Decimal("0.0002"))


class P1170Tests(TestCase):
    def test_actual_receipt_without_d1_cannot_candidate(self):
        from tools.mfx_p1168_release_research import candidate_at_original_clock, PROFILES
        raw, clocks = shaped()
        _, rows = private_dataset(raw, clocks, (), ())
        for p in PROFILES:
            self.assertEqual(candidate_at_original_clock(rows[0][1], None, p),
                             ("D1_UNAVAILABLE", ()))


class P1171Tests(TestCase):
    def test_future_path_and_gap_censoring(self):
        from tools.mfx_p1168_release_research import subsequent_mid_path
        raw, clocks = source(4)
        decision = START+H+timedelta(minutes=7)
        path = subsequent_mid_path(raw, clocks, decision, asof=clocks[-1][0])
        self.assertEqual(path.start, START+H+timedelta(minutes=10))
        self.assertTrue(path.complete)
        self.assertFalse(subsequent_mid_path(raw, clocks, decision, asof=decision).complete)
        raw, clocks = source(4, missing=(2,))
        path = subsequent_mid_path(raw, clocks, decision, asof=clocks[-1][0])
        self.assertEqual(len(path.bars), 10)
        self.assertFalse(path.complete)


class P1172Tests(TestCase):
    def test_mirrored_structural_plan_and_invalid_risk(self):
        from tools.mfx_p1168_release_research import Candidate, subsequent_mid_path, structural_mid_plan
        raw, clocks = source(4)
        decision = START+H+timedelta(minutes=7)
        path = subsequent_mid_path(raw, clocks, decision, asof=clocks[-1][0])
        entry = Decimal(path.bars[0].open)
        for rule, direction in (("B2", Decimal(1)), ("S2", Decimal(-1))):
            c = Candidate(rule, decision, "fixture", entry-direction, Decimal("0"))
            plan = structural_mid_plan(c, path)
            self.assertEqual(plan.risk, 1)
            self.assertEqual(plan.target, entry+2*direction)
            self.assertIsNone(structural_mid_plan(
                Candidate(rule, decision, "fixture", entry, Decimal("0")), path))


class P1173Tests(TestCase):
    def test_lifecycle_no_fabricated_intrabar_order(self):
        from dataclasses import replace
        from tools.mfx_p1168_release_research import (
            ForwardPath, MidPlan, replay_mid_lifecycle,
        )
        raw, _ = source(1)
        b = replace(raw[0], open="10", low="8", high="13", close="10")
        plan = MidPlan("B2", Decimal(10), Decimal(9), Decimal(12), Decimal(1))
        self.assertEqual(replay_mid_lifecycle(plan, ForwardPath(START,(b,),False)).status,
                         "AMBIGUOUS_INTRABAR")
        tp = replace(b, low="9.5")
        result = replay_mid_lifecycle(plan, ForwardPath(START,(tp,),False))
        self.assertEqual(result.status, "TP")
        self.assertEqual(result.net_r, (Decimal(2), Decimal("1.9999")))
        safe = replace(b, low="9.5", high="11")
        self.assertEqual(replay_mid_lifecycle(plan, ForwardPath(START,(safe,),False)).status,
                         "CENSORED")


class P1174Tests(TestCase):
    def test_dedup_overlap_and_drawdown(self):
        from tools.mfx_p1168_release_research import Candidate, ForwardPath, MidOutcome, score_mid_events
        a = Candidate("B2", START, "a", Decimal(9), Decimal(0))
        b = Candidate("B2", START+timedelta(minutes=30), "b", Decimal(9), Decimal(0))
        c = Candidate("S2", START+H, "c", Decimal(11), Decimal(0))
        win = MidOutcome("TP", Decimal(2), (Decimal(2), Decimal("1.9")))
        loss = MidOutcome("SL", Decimal(-1), (Decimal(-1), Decimal("-1.1")))
        rows = ((a,ForwardPath(START,(),False),win),
                (b,ForwardPath(b.decision,(),False),win),
                (c,ForwardPath(c.decision,(),False),loss))
        report = score_mid_events(rows+(rows[0],))
        self.assertEqual(report["resolved"],2)
        self.assertEqual(report["states"]["DUPLICATE"],1)
        self.assertEqual(report["states"]["OVERLAP"],1)
        self.assertEqual(report["net_r_total"],["1","0.8"])
        self.assertEqual(report["max_drawdown_r"],["1","1.1"])


class P1175Tests(TestCase):
    def test_clock_partition_and_embargo(self):
        from tools.mfx_p1168_release_research import retrospective_partition, calibration_path_allowed, ForwardPath
        _, clocks = source(6)
        a,b,boundary = retrospective_partition(clocks)
        self.assertEqual((a,b,boundary),(4,2,clocks[4][0]))
        self.assertFalse(calibration_path_allowed(ForwardPath(boundary-H,(),False),boundary))
        self.assertTrue(calibration_path_allowed(ForwardPath(boundary-2*H,(),False),boundary))
        self.assertEqual(retrospective_partition(()),(0,0,None))


class P1176Tests(TestCase):
    def test_selection_calibration_only_insufficient_or_unresolved(self):
        from tools.mfx_p1168_release_research import PROFILES, select_research_profile
        scores = {p.key:{"resolved":0,"nonoverlapping_events":0,"mean_net_r":None} for p in PROFILES}
        self.assertIsNone(select_research_profile(scores))
        p,q = PROFILES[:2]
        scores[p.key] = {"resolved":20,"nonoverlapping_events":21,"mean_net_r":["2","1"]}
        scores[q.key] = {"resolved":20,"nonoverlapping_events":20,"mean_net_r":["1","0.5"]}
        self.assertEqual(select_research_profile(scores),q)
        scores[p.key]["nonoverlapping_events"] = 20
        self.assertEqual(select_research_profile(scores),p)
        scores[p.key]["mean_net_r"] = ["2","-1"]
        self.assertEqual(select_research_profile(scores),q)


class P1177Tests(TestCase):
    def test_private_real_path_no_d1_no_selection_and_redaction(self):
        import json
        from tools.mfx_p1168_release_research import release_research_with_technical
        from tools.mfx_p1167_full_delayed_replay import full_delayed_replay
        raw, clocks = shaped()
        technical, report = release_research_with_technical(raw,clocks,(),(),now=clocks[-1][0])
        self.assertEqual(technical,full_delayed_replay(raw,clocks,(),()))
        self.assertEqual(report["sampled_setups"],1)
        self.assertIsNone(report["selected_research_profile"])
        self.assertIsNone(report["retrospective_evaluation"])
        self.assertFalse(report["historical_oos_qualified"])
        self.assertEqual(report["action"],"NO_SIGNAL")
        public = json.dumps(report)
        for fragment in ('slot_sha256','"B2"','"S2"','2026-'):
            self.assertNotIn(fragment,public)
        empty = release_research_with_technical((),(),(),(),now=START)[1]
        self.assertEqual(empty["sampled_setups"],0)
        self.assertIsNone(empty["selected_research_profile"])


class P1178Tests(TestCase):
    def test_full_research_cohort_preserves_legacy_bounded_technical_summary(self):
        from tools.mfx_p1168_release_research import release_research_with_technical
        from tools.mfx_p1167_full_delayed_replay import full_delayed_replay
        raw, clocks = source(48)
        technical, report = release_research_with_technical(raw,clocks,(),(),now=clocks[-1][0])
        self.assertEqual(report["joint_clock_setups"],44)
        self.assertEqual(report["sampled_setups"],44)
        self.assertEqual(report["not_sampled"],0)
        self.assertGreater(report["calibration_setups"],0)
        self.assertGreater(report["evaluation_setups"],0)
        self.assertEqual(technical,full_delayed_replay(raw,clocks,(),()))
        self.assertEqual(technical["technical_coverage"]["middle_pairs_replayed"],32)


class P1179Tests(TestCase):
    def test_original_d1_binding_rejects_revised_or_future_vintage(self):
        from dataclasses import replace
        from test_mfx_p1144_option_b_ordinal_research import candidate, BASE, clocks
        from mfx_research.p228_pretrigger_native import calculate_pretrigger_native
        from tools.mfx_p1168_release_research import _require_original_d1_context
        snapshot = candidate()
        decision,end = clocks()[0]
        cutoff = end-timedelta(minutes=45)
        receipt = calculate_pretrigger_native((),((BASE,snapshot),),
                                              cutoff=cutoff,decision=decision)
        self.assertTrue(_require_original_d1_context(receipt,snapshot))
        with self.assertRaisesRegex(ValueError,"D1_CONTEXT_DRIFT"):
            _require_original_d1_context(receipt,None)
        with self.assertRaisesRegex(ValueError,"D1_CONTEXT_DRIFT"):
            _require_original_d1_context(replace(receipt,d1_context_sha256="0"*64),snapshot)
        with self.assertRaisesRegex(ValueError,"FUTURE_D1_VINTAGE"):
            _require_original_d1_context(receipt,replace(snapshot,observed=cutoff+timedelta(seconds=1)))


    def test_positive_shared_decision_hypothesis_and_delayed_chase_gate(self):
        # Hermetic positive-path unit fixture; not market or source approval.
        from dataclasses import replace
        from test_mfx_p1144_option_b_ordinal_research import candidate, BASE, clocks
        from mfx_research.p228_pretrigger_native import calculate_pretrigger_native
        from mfx_research.p227_pretrigger_h1 import PrivatePretriggerH1
        from mfx_research.p229_pretrigger_m15 import PrivatePretriggerM15, PrivateM15Geometry
        from mfx_research.p230_private_boundary_path import PrivateBoundaryPath, PrivateSetupBoundary, PrivateBoundaryReceipt
        from mfx_research.p231_private_trigger_identity import PrivateTriggerSlot, PrivateTriggerIdentity
        from mfx_research.p232_delayed_middle_pairs import PrivateDelayedMiddlePair, PrivateDelayedDecision, PrivateDecisionSide
        from mfx_research.p237_private_setup_context_identity import PrivateSetupContextIdentity
        from tools.mfx_p1168_release_research import candidate_at_original_clock, PROFILES
        snapshot = candidate()
        decision,end = clocks()[0]
        cutoff = end-timedelta(minutes=45)
        trigger = end-timedelta(minutes=15)
        native = calculate_pretrigger_native((),((BASE,snapshot),),
                                             cutoff=cutoff,decision=decision)
        native = replace(native,h4_status="PRETRIGGER_H4_DRAFT_STRUCTURE_COMPUTED",h4_trend="UP")
        h1 = PrivatePretriggerH1("PRETRIGGER_H1_DRAFT_CONTEXT_COMPUTED",4,cutoff,
                                  Decimal("0.01"),(Decimal("1.10"),Decimal("1.11")),
                                  (Decimal("1.12"),Decimal("1.13")))
        sides = tuple(PrivateM15Geometry(rule,Decimal("1.11"),True,True,True)
                      for rule in ("B2","S2"))
        m15 = PrivatePretriggerM15(cutoff,"PRIVATE_M15_DRAFT_GEOMETRY_COMPUTED",True,sides)
        path = PrivateBoundaryPath(1,True,Decimal("0.01"),False)
        boundary = PrivateBoundaryReceipt(cutoff,tuple(PrivateSetupBoundary(rule,path,path)
                                                        for rule in ("B2","S2")))
        identity = PrivateTriggerIdentity((PrivateTriggerSlot("1"*64,"2"*64),
                                          PrivateTriggerSlot("3"*64,"4"*64)))
        delayed = PrivateDelayedDecision(trigger,decision,1,True,
                    (PrivateDecisionSide("B2",Decimal("0.001"),True),
                     PrivateDecisionSide("S2",Decimal("0.001"),True)))
        row = PrivateDelayedMiddlePair(decision,trigger,h1,native,m15,boundary,identity,
                                       delayed,PrivateSetupContextIdentity("5"*64))
        reason, choices = candidate_at_original_clock(row,snapshot,PROFILES[0])
        self.assertEqual(reason,"RESEARCH_CANDIDATE")
        self.assertEqual(tuple(c.rule for c in choices),("B2",))
        self.assertEqual(choices[0].anchor,Decimal("1.10"))
        late = replace(row,delayed_decision=replace(delayed,sides=(
            replace(delayed.sides[0],within_draft_chase_window=False),delayed.sides[1])))
        self.assertEqual(candidate_at_original_clock(late,snapshot,PROFILES[0]),
                         ("SHARED_ENGINE_REJECTED",()))


class P1180Tests(TestCase):
    def test_equivalent_decimal_encodings_have_one_profile_identity(self):
        from tools.mfx_p1168_release_research import ResearchProfile, PROFILES
        self.assertEqual(ResearchProfile(1, Decimal("-0.00000")).key, PROFILES[0].key)
        self.assertEqual(ResearchProfile(1, Decimal("0.000050")).key, PROFILES[1].key)
        for value in ("NaN", "sNaN", "Infinity", "-Infinity"):
            with self.assertRaises(ValueError):
                ResearchProfile(1, Decimal(value))


class P1181Tests(TestCase):
    def test_report_binds_fixed_policy_and_changes_with_assumptions(self):
        from unittest.mock import patch
        from tools import mfx_p1168_release_research as research
        expected = research.research_policy_fingerprint()
        self.assertRegex(expected, r"^[a-f0-9]{64}$")
        report = research.release_research_with_technical((),(),(),(),now=START)[1]
        self.assertEqual(report["research_policy_sha256"], expected)
        with patch.object(research, "HORIZON", 13):
            self.assertNotEqual(research.research_policy_fingerprint(), expected)
        self.assertEqual(research.research_policy_fingerprint(), expected)


class P1182Tests(TestCase):
    def test_invalid_calibration_denominators_cannot_be_ranked(self):
        from tools.mfx_p1168_release_research import PROFILES, select_research_profile
        for invalid in (
            {"resolved":True,"nonoverlapping_events":1,"mean_net_r":["1","1"]},
            {"resolved":21,"nonoverlapping_events":20,"mean_net_r":["1","1"]},
            {"resolved":0,"nonoverlapping_events":0,"mean_net_r":["1","1"]},
            {"resolved":20,"nonoverlapping_events":20,"mean_net_r":None},
            {"resolved":20,"nonoverlapping_events":20,"mean_net_r":[1,1]},
        ):
            scores = {p.key:{"resolved":0,"nonoverlapping_events":0,"mean_net_r":None} for p in PROFILES}
            scores[PROFILES[0].key] = invalid
            with self.assertRaisesRegex(ValueError,"P1182"):
                select_research_profile(scores)


class P1183Tests(TestCase):
    def test_censored_returns_and_nonfinite_stress_are_rejected(self):
        from tools.mfx_p1168_release_research import Candidate, ForwardPath, MidOutcome, score_mid_events
        c = Candidate("B2", START, "a", Decimal(9), Decimal(0))
        path = ForwardPath(START, (), False)
        for outcome in (
            MidOutcome("CENSORED", Decimal(1), (Decimal(1),Decimal(1))),
            MidOutcome("TP", Decimal(2), (Decimal(2),Decimal("NaN"))),
            MidOutcome("TP", Decimal(2), (Decimal(2),Decimal(3))),
            MidOutcome("UNKNOWN", None, ()),
        ):
            with self.assertRaisesRegex(ValueError,"P1183"):
                score_mid_events(((c,path,outcome),))
        self.assertEqual(score_mid_events(((c,path,MidOutcome("CENSORED",None,())),))["resolved"],0)


class P1184Tests(TestCase):
    def test_m5_prefix_ignores_later_arrival_but_rejects_historical_revision(self):
        from dataclasses import replace
        from tools.mfx_p1168_release_research import m5_prefix_fingerprint
        raw, clocks = source(4)
        asof = clocks[1][0]
        expected = m5_prefix_fingerprint(raw,clocks,asof=asof)
        self.assertEqual(expected[0],2)
        self.assertEqual(expected,m5_prefix_fingerprint(raw[:24],clocks[:2],asof=asof))
        revised = (replace(raw[0],close="1.123456"),)+raw[1:]
        self.assertNotEqual(expected,m5_prefix_fingerprint(revised,clocks,asof=asof))
        with self.assertRaises(ValueError):
            m5_prefix_fingerprint(raw,clocks,asof=asof.replace(tzinfo=None))


class P1185Tests(TestCase):
    def test_native_vintage_revision_changes_frozen_identity(self):
        from dataclasses import replace
        from test_mfx_p1144_option_b_ordinal_research import candidate
        from tools.mfx_p1168_release_research import archive_prefix_fingerprint
        snap = candidate()
        raw, clocks = source(4)
        asof = max(clocks[-1][0],snap.observed)
        root = archive_prefix_fingerprint(raw,clocks,(),((snap.observed,snap),),asof=asof)
        revised = replace(snap, rows=(replace(snap.rows[0],close="1.123456"),)+snap.rows[1:])
        self.assertNotEqual(root,archive_prefix_fingerprint(raw,clocks,(),((snap.observed,revised),),asof=asof))
        future = replace(snap,observed=asof+H)
        self.assertEqual(root,archive_prefix_fingerprint(raw,clocks,(),((snap.observed,snap),(future.observed,future)),asof=asof))
        with self.assertRaisesRegex(ValueError,"P254"):
            archive_prefix_fingerprint(raw,clocks,(),((snap.observed-H,snap),),asof=asof)


class P1186Tests(TestCase):
    def setUp(self):
        from unittest.mock import patch
        # Isolate the older custody/clock fixture from the actual calibration
        # engine. P1200Tests exercises the unmocked observed archive replay.
        self.fixture_scores = {}
        patcher = patch("tools.mfx_p1168_release_research._replay_calibration_at_freeze",
                        side_effect=lambda *args, **kwargs: self.fixture_scores)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_freeze_requires_selection_and_binds_calibration_scores(self):
        from tools.mfx_p1168_release_research import PROFILES, freeze_research_profile
        raw, clocks = source(4)
        scores = {p.key:{"resolved":0,"nonoverlapping_events":0,"mean_net_r":None} for p in PROFILES}
        asof = clocks[-1][0]
        self.assertIsNone(freeze_research_profile(scores,raw,clocks,(),(),asof=asof))
        scores[PROFILES[0].key] = {"resolved":20,"nonoverlapping_events":20,"mean_net_r":["2","1"]}
        self.fixture_scores = scores
        receipt = freeze_research_profile(scores,raw,clocks,(),(),asof=asof)
        self.assertEqual(receipt.profile,PROFILES[0])
        self.assertEqual(receipt.rooted_hours,4)
        self.assertEqual(receipt,freeze_research_profile(scores,raw,clocks,(),(),asof=asof))
        scores[PROFILES[0].key]["mean_net_r"] = ["2","0.5"]
        self.assertNotEqual(receipt.freeze_sha256,freeze_research_profile(scores,raw,clocks,(),(),asof=asof).freeze_sha256)
        with self.assertRaisesRegex(ValueError,"P1186"):
            freeze_research_profile(scores,raw,clocks,(),(),asof=clocks[1][0])


class P1187Tests(TestCase):
    def setUp(self):
        from unittest.mock import patch
        # Isolate the older custody/clock fixture from the actual calibration
        # engine. P1200Tests exercises the unmocked observed archive replay.
        self.fixture_scores = {}
        patcher = patch("tools.mfx_p1168_release_research._replay_calibration_at_freeze",
                        side_effect=lambda *args, **kwargs: self.fixture_scores)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_freeze_verification_rejects_revisions_and_changed_selection(self):
        from dataclasses import replace
        from tools.mfx_p1168_release_research import PROFILES, freeze_research_profile, verify_profile_freeze
        raw, clocks = source(6)
        scores = {p.key:{"resolved":0,"nonoverlapping_events":0,"mean_net_r":None} for p in PROFILES}
        scores[PROFILES[0].key] = {"resolved":20,"nonoverlapping_events":20,"mean_net_r":["2","1"]}
        self.fixture_scores = scores
        receipt = freeze_research_profile(scores,raw[:48],clocks[:4],(),(),asof=clocks[3][0])
        self.assertEqual(receipt,verify_profile_freeze(receipt,scores,raw,clocks,(),(),now=clocks[-1][0]))
        revised = (replace(raw[0],close="1.123456"),)+raw[1:]
        with self.assertRaisesRegex(ValueError,"P1187"):
            verify_profile_freeze(receipt,scores,revised,clocks,(),(),now=clocks[-1][0])
        with self.assertRaisesRegex(ValueError,"P1187"):
            verify_profile_freeze(replace(receipt,freeze_sha256="0"*64),scores,raw,clocks,(),(),now=clocks[-1][0])
        scores[PROFILES[0].key]["mean_net_r"] = ["1","0.5"]
        with self.assertRaisesRegex(ValueError,"P1187"):
            verify_profile_freeze(receipt,scores,raw,clocks,(),(),now=clocks[-1][0])


class P1188Tests(TestCase):
    def setUp(self):
        from unittest.mock import patch
        # Isolate the older custody/clock fixture from the actual calibration
        # engine. P1200Tests exercises the unmocked observed archive replay.
        self.fixture_scores = {}
        patcher = patch("tools.mfx_p1168_release_research._replay_calibration_at_freeze",
                        side_effect=lambda *args, **kwargs: self.fixture_scores)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_prospective_cohort_excludes_original_and_delayed_old_setups(self):
        from tools.mfx_p1168_release_research import PROFILES, freeze_research_profile, prospective_research_rows
        raw, clocks = source(24)
        scores = {p.key:{"resolved":0,"nonoverlapping_events":0,"mean_net_r":None} for p in PROFILES}
        scores[PROFILES[0].key] = {"resolved":20,"nonoverlapping_events":20,"mean_net_r":["2","1"]}
        self.fixture_scores = scores
        receipt = freeze_research_profile(scores,raw[:48],clocks[:4],(),(),asof=clocks[3][0])
        self.assertEqual(prospective_research_rows(receipt,scores,raw[:48],clocks[:4],(),(),now=clocks[3][0]),())
        rows = prospective_research_rows(receipt,scores,raw,clocks,(),(),now=clocks[-1][0])
        self.assertTrue(rows)
        self.assertTrue(all(i >= 4 and row.h1.cutoff_utc > receipt.frozen_at
                            and row.archive_decision_utc > receipt.frozen_at for i,row in rows))
        with self.assertRaisesRegex(ValueError,"P1188"):
            prospective_research_rows(receipt,scores,raw,clocks,(),(),now=clocks[-2][0])


class P1189Tests(TestCase):
    def setUp(self):
        from unittest.mock import patch
        # Isolate the older custody/clock fixture from the actual calibration
        # engine. P1200Tests exercises the unmocked observed archive replay.
        self.fixture_scores = {}
        patcher = patch("tools.mfx_p1168_release_research._replay_calibration_at_freeze",
                        side_effect=lambda *args, **kwargs: self.fixture_scores)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_prospective_output_reuses_frozen_profile_without_oos_authority(self):
        from tools.mfx_p1168_release_research import (
            PROFILES, freeze_research_profile, evaluate_frozen_prospective,
            release_research_with_technical,
        )
        raw, clocks = source(24)
        scores = {p.key:{"resolved":0,"nonoverlapping_events":0,"mean_net_r":None} for p in PROFILES}
        scores[PROFILES[0].key] = {"resolved":20,"nonoverlapping_events":20,"mean_net_r":["2","1"]}
        self.fixture_scores = scores
        frozen = freeze_research_profile(scores,raw[:48],clocks[:4],(),(),asof=clocks[3][0])
        result = evaluate_frozen_prospective(frozen,scores,raw,clocks,(),(),now=clocks[-1][0])
        self.assertEqual(result["profile"],PROFILES[0].key)
        self.assertGreater(result["score"]["setups"],0)
        self.assertEqual(result["score"]["resolved"],0)
        self.assertFalse(result["untouched_oos_claimed"])
        self.assertFalse(result["historical_oos_qualified"])
        self.assertFalse(result["may_publish_buy_sell"])
        self.assertEqual(result["action"],"NO_SIGNAL")
        report = release_research_with_technical(raw,clocks,(),(),now=clocks[-1][0])[1]
        self.assertFalse(report["private_profile_freeze_proposed"])
        self.assertFalse(report["profile_freeze_persisted"])
        self.assertFalse(report["profile_freeze_independent_time_verified"])
        with self.assertRaises(ValueError):
            evaluate_frozen_prospective(frozen,scores,raw,clocks,(),(),now=clocks[-1][0],mode=MfxMode.PRODUCTION)


class P1193Tests(TestCase):
    def test_freeze_uses_actual_drive_visibility_not_runner_observation(self):
        from dataclasses import replace
        from test_mfx_p1144_option_b_ordinal_research import candidate
        from tools.mfx_p1168_release_research import archive_prefix_fingerprint
        snap = candidate()
        raw, clocks = source(4)
        cutoff = max(clocks[-1][0],snap.observed)
        visible = cutoff + timedelta(seconds=121)
        history = ((visible,snap),)
        before = archive_prefix_fingerprint(raw,clocks,(),(),asof=cutoff)
        self.assertEqual(before,archive_prefix_fingerprint(raw,clocks,(),history,asof=cutoff))
        after = archive_prefix_fingerprint(raw,clocks,(),history,asof=visible)
        self.assertNotEqual(after,before)
        shifted = replace(snap,observed=snap.observed-timedelta(seconds=1))
        self.assertNotEqual(after,archive_prefix_fingerprint(
            raw,clocks,(),((visible,shifted),),asof=visible))
        with self.assertRaisesRegex(ValueError,"P254"):
            archive_prefix_fingerprint(raw,clocks,(),((snap.observed-H,snap),),asof=visible)


class P1194Tests(TestCase):
    def test_unselected_report_binds_exact_observed_archive_prefix(self):
        from dataclasses import replace
        from tools.mfx_p1168_release_research import (
            archive_prefix_fingerprint, release_research_with_technical,
        )
        raw, clocks = source(6)
        now = clocks[-1][0]
        report = release_research_with_technical(raw,clocks,(),(),now=now)[1]
        self.assertIsNone(report["selected_research_profile"])
        self.assertEqual(report["archive_prefix_sha256"],
                         archive_prefix_fingerprint(raw,clocks,(),(),asof=now)[1])
        earlier = release_research_with_technical(raw[:48],clocks[:4],(),(),now=now)[1]
        self.assertNotEqual(report["archive_prefix_sha256"], earlier["archive_prefix_sha256"])
        changed = (replace(raw[0],close="1.123456"),)+raw[1:]
        self.assertNotEqual(report["archive_prefix_sha256"],
            archive_prefix_fingerprint(changed,clocks,(),(),asof=now)[1])
        self.assertEqual(report["action"],"NO_SIGNAL")


class P1196Tests(TestCase):
    def test_nonfinite_malformed_or_improving_cost_stress_cannot_select(self):
        from tools.mfx_p1168_release_research import PROFILES, select_research_profile
        scores = {p.key:{"resolved":0,"nonoverlapping_events":0,"mean_net_r":None} for p in PROFILES}
        for means in (["1","2"],["1","NaN"],["Infinity","1"],["invalid","1"]):
            for count in (1,20):
                scores[PROFILES[0].key] = {"resolved":count,"nonoverlapping_events":count,"mean_net_r":means}
                with self.assertRaisesRegex(ValueError,"P1196"):
                    select_research_profile(scores)
        scores[PROFILES[0].key] = {"resolved":20,"nonoverlapping_events":20,"mean_net_r":["2","1"]}
        self.assertEqual(select_research_profile(scores),PROFILES[0])


class P1198Tests(TestCase):
    def test_fixed_lifecycle_rejects_impossible_resolved_returns(self):
        from tools.mfx_p1168_release_research import Candidate, ForwardPath, MidOutcome, score_mid_events
        c = Candidate("B2", START, "a", Decimal(9), Decimal(0))
        path = ForwardPath(START, (), False)
        for status, gross in (("SL", "1"), ("TP", "3"), ("TIME_EXIT", "-1"), ("TIME_EXIT", "2")):
            value = Decimal(gross)
            outcome = MidOutcome(status, value, (value, value - Decimal("0.1")))
            with self.assertRaisesRegex(ValueError, "P1198"):
                score_mid_events(((c, path, outcome),))
        for status, gross in (("SL", "-1"), ("TP", "2"), ("TIME_EXIT", "0.5")):
            value = Decimal(gross)
            outcome = MidOutcome(status, value, (value, value - Decimal("0.1")))
            self.assertEqual(score_mid_events(((c, path, outcome),))["resolved"], 1)


class P1200Tests(TestCase):
    def test_freeze_rejects_self_consistent_scores_not_replayed_from_archive(self):
        from tools.mfx_p1168_release_research import (
            PROFILES, PrivateProfileFreeze, _freeze_digest,
            archive_prefix_fingerprint, freeze_research_profile,
            research_policy_fingerprint, verify_profile_freeze,
        )
        from mfx_cache.td_m5_codec import digest
        raw, clocks = source(6)
        asof = clocks[3][0]
        scores = {p.key: {"resolved": 0, "nonoverlapping_events": 0,
                          "mean_net_r": None} for p in PROFILES}
        profile = PROFILES[0]
        scores[profile.key] = {"resolved": 20, "nonoverlapping_events": 20,
                               "mean_net_r": ["2", "1"]}
        with self.assertRaisesRegex(ValueError, "P1200"):
            freeze_research_profile(scores, raw[:48], clocks[:4], (), (), asof=asof)
        count, archive = archive_prefix_fingerprint(raw, clocks, (), (), asof=asof)
        policy, score_sha = research_policy_fingerprint(), digest(scores)
        forged = PrivateProfileFreeze(
            profile, asof, count, archive, policy, score_sha,
            _freeze_digest(profile, asof, count, archive, policy, score_sha))
        with self.assertRaisesRegex(ValueError, "P1200"):
            verify_profile_freeze(forged, scores, raw, clocks, (), (), now=clocks[-1][0])

    def test_replay_uses_same_calibration_as_report_and_excludes_later_arrivals(self):
        from tools.mfx_p1168_release_research import (
            _replay_calibration_at_freeze, release_research_with_technical,
        )
        raw, clocks = source(24)
        asof = clocks[11][0]
        report = release_research_with_technical(
            raw[:144], clocks[:12], (), (), now=asof)[1]
        self.assertEqual(_replay_calibration_at_freeze(
            raw, clocks, (), (), asof=asof, count=12, mode=MfxMode.VALIDATION),
            report["calibration"])
        self.assertIsNone(report["selected_research_profile"])
