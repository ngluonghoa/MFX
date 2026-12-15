"""Regression evidence for bounded daily proxy reconstruction."""
from datetime import timedelta
from unittest import TestCase
from test_mfx_p277_civil_day_research import START, H, source as legacy_source
from tools.mfx_p970_civil_day_evidence import m5_days


# P233 requires archive visibility at least 15 seconds after hour close.
# Keep the older P277 fixture unchanged and use realistic seven-minute seals here.
SEAL_DELAY = timedelta(minutes=7)


def source(hours, *, missing=(), delay=SEAL_DELAY):
    return legacy_source(hours, missing=missing, delay=delay)


class P970Tests(TestCase):
    def test_full_root_not_legacy_256_hour_limit(self):
        raw, commits = source(288, delay=H)
        days = m5_days(raw, commits)
        self.assertEqual(len(days), 12)
        self.assertEqual(days[-1].known, START+289*H)
        self.assertEqual(tuple(map(str, days[0].prices)), ("10", "11", "9", "10"))

    def test_missing_hour_not_reconstructed(self):
        self.assertEqual(len(m5_days(*source(48, missing=(5,)))), 1)
        with self.assertRaisesRegex(ValueError, "P233_ARCHIVE_CLOCK_DRIFT"):
            m5_days(*source(24, delay=timedelta(0)))


class P971Tests(TestCase):
    def test_native_complete_grid_and_clock(self):
        from test_a04_p66_readonly_m5_h4_live_parity import native_batch
        from tools.mfx_p970_civil_day_evidence import h4_days
        labels = tuple((START+i*4*H).strftime("%Y-%m-%d %H:%M:%S") for i in range(6))
        bars = native_batch(labels).closed_bars
        history = tuple((START+(i+1)*4*H+H, (b,)) for i,b in enumerate(bars))
        days = h4_days(history)
        self.assertEqual(len(days), 1)
        self.assertEqual(days[0].known, START+25*H)
        self.assertEqual(h4_days(history[:2]+history[3:]), ())


class P972Tests(TestCase):
    def test_close_only_mismatch_is_not_parity(self):
        from dataclasses import replace
        from decimal import Decimal
        from tools.mfx_p970_civil_day_evidence import daily_parity
        a = m5_days(*source(48))
        b = (replace(a[0], prices=a[0].prices[:3]+(Decimal("10.5"),)),)
        r = daily_parity(a, b)
        self.assertEqual((r["common"], r["mismatch"], r["m5_only"]), (1, 1, 1))
        self.assertEqual(r["differing_fields"]["close"], 1)
        self.assertFalse(r["native_d1_comparable"])


class P973Tests(TestCase):
    def test_joint_clock_is_later_and_duplicate_rejected(self):
        from dataclasses import replace
        from tools.mfx_p970_civil_day_evidence import paired_day_clocks
        a = m5_days(*source(24))
        b = (replace(a[0], known=a[0].known+H),)
        self.assertEqual(paired_day_clocks(a,b), ((START, START+25*H+SEAL_DELAY, True),))
        with self.assertRaisesRegex(ValueError, "P973_DAY_IDENTITY_CLOCK"):
            paired_day_clocks(a+a,b)
        with self.assertRaisesRegex(ValueError, "P973_DAY_IDENTITY_CLOCK"):
            paired_day_clocks(a,(replace(a[0],known=START),))


class P974Tests(TestCase):
    def test_gap_and_late_seal_do_not_bridge(self):
        from tools.mfx_p970_civil_day_evidence import visible_day_suffix
        a = m5_days(*source(72, missing=tuple(range(24,48)), delay=H))
        self.assertEqual(visible_day_suffix(a,cutoff=START+72*H), ())
        self.assertEqual(visible_day_suffix(a,cutoff=START+73*H), a[-1:])
        self.assertEqual(visible_day_suffix(a,cutoff=START+24*H), ())


class P975Tests(TestCase):
    def test_source_availability_independent_at_original_clock(self):
        from dataclasses import replace
        from tools.mfx_p970_civil_day_evidence import independent_capacity
        a = m5_days(*source(24))
        b = (replace(a[0], known=a[0].known+2*H),)
        commits = ((START+25*H+SEAL_DELAY, START+25*H),)
        (m5,h4), = independent_capacity(commits,a,b)
        self.assertEqual((m5["days"],h4["days"]), (1,0))
        self.assertFalse(m5["one_one"])


class P976Tests(TestCase):
    def test_mismatch_breaks_common_contiguous_context(self):
        from dataclasses import replace
        from decimal import Decimal
        from tools.mfx_p970_civil_day_evidence import agreed_days, visible_day_suffix
        a = m5_days(*source(72))
        b = (a[0],replace(a[1],prices=a[1].prices[:3]+(Decimal("10.5"),)),a[2])
        common = agreed_days(a,b)
        self.assertEqual(common, (a[0],a[2]))
        self.assertEqual(visible_day_suffix(common,cutoff=START+72*H+SEAL_DELAY),a[2:])


class P977Tests(TestCase):
    def test_native_absence_not_promoted_by_proxy(self):
        from test_mfx_p940_full_d1_joint import clocks
        from tools.mfx_p970_civil_day_evidence import native_proxy_exposure
        r = native_proxy_exposure(clocks(), (), (), ())
        self.assertEqual(r["joint_states"], {
            "NO_ARCHIVE|D1_NO_CAPACITY|M5_NO_CAPACITY|H4_NO_CAPACITY|AGREED_NO_CAPACITY":1})
        self.assertFalse(r["native_d1_replacement_authorized"])


class P978Tests(TestCase):
    def test_late_capacity_not_reclassified(self):
        from dataclasses import replace
        from decimal import Decimal
        from tools.mfx_p970_civil_day_evidence import proxy_decision_cohorts
        a = m5_days(*source(144))
        a = tuple(replace(row,prices=(Decimal("10"),Decimal(hi),Decimal(lo),Decimal("10")))
                  for row,hi,lo in zip(a,(11,13,11,14,11,11),(9,9,7,9,6,9)))
        end = START+145*H
        decision = end+SEAL_DELAY
        a = a[:-1]+(replace(a[-1],known=decision),)
        r = proxy_decision_cohorts(((decision,end),),a,a)
        self.assertEqual(r["full"]["decision_only"],1)
        self.assertFalse(r["original_setup_reclassified"])


class P979Tests(TestCase):
    def test_p979_full_readonly_custody_and_redaction(self):
        import json
        from datetime import datetime, timedelta
        from pathlib import Path
        from unittest.mock import patch
        from mfx_cache.td_m5_codec import digest
        from mfx_research.p219_m5_archive_time_prefixes import ObservedObjectTime
        from test_a04_p66_readonly_m5_h4_live_parity import fixtures, NOW, START
        from tools.mfx_p970_civil_day_evidence import read_civil_day_evidence
        m5, h4 = fixtures()
        metadata, bodies = {}, {}
        for prefix, store in (("m5", m5), ("h4", h4)):
            for bucket in ("manifest", "chunk"):
                entries = []
                for i, name in enumerate(store.list_names(bucket)):
                    body = store.read(bucket, name)
                    ident = f"{prefix}-{bucket}-{i}"
                    bodies[ident] = body
                    known = (datetime.fromisoformat(body["hour_utc"]) + H + timedelta(minutes=7)
                             if prefix == "m5" else START + 9 * H)
                    entries.append((ident, ObservedObjectTime(name, known, known)))
                metadata[f"{prefix}_{bucket}s"] = tuple(entries)
        metadata["revised_d1_times"] = ()
        manifests = [m5.read("manifest", n) for n in m5.list_names("manifest")]
        pins = tuple((i, manifests[i-1]["hour_utc"], digest(manifests[i-1])) for i in (1, 4, 8))
        hpin = (1, digest(h4.read("manifest", h4.list_names("manifest")[0])))
        with patch("tools.mfx_private_observed_replay_drive._metadata",
                   side_effect=lambda session, key: metadata[key]), patch(
                   "tools.run_a04_p45_cloud_twelve_data_cache._drive_get",
                   side_effect=lambda session, ident: bodies[ident]), patch(
                   "tools.mfx_p940_full_d1_joint._original_root", return_value=("root", None)), patch(
                   "tools.mfx_p890_d1_live_evidence.audit_snapshot_records", return_value=()):
            result = read_civil_day_evidence(None, now=NOW, m5_pins=pins, h4_pin=hpin)
            self.assertEqual(result["p1147_revision_episode_runtime"]["episodes_started"], 0)
        self.assertEqual(result["original_exposure"]["setups"], 8)
        self.assertEqual(result["option_b_ordinal_trend_research"]["setups"], 8)
        buffers = result["option_b_buffered_invalidation_research"]
        self.assertEqual(buffers["rooted_hours"], 8)
        self.assertEqual(buffers["joint_clock_setups"],
                         result["option_b_ordinal_trend_research"]["m5_joint_setups"])
        self.assertFalse(buffers["parameter_selected"])
        self.assertEqual(result["option_b_ordinal_trend_research"]["widths"]["1"]["full"]["NO_ORDINAL_CAPACITY"], 8)
        self.assertTrue(result["legacy_tail_reconciled"])
        proof = result["p1145_legacy_buffer_runtime"]
        self.assertEqual(proof["rooted_hours"], 8)
        self.assertEqual(proof["replayed_hours"], 8)
        self.assertFalse(proof["full_root_census"])
        self.assertFalse(proof["buffer_research"]["parameter_selected"])
        self.assertFalse(result["may_trade"])
        gate = result["release_signal_output"]
        self.assertEqual(gate["calibration_status"],"NO_QUALIFIED_PROFILE")
        self.assertEqual(gate["release_status"],"NOT_QUALIFIED")
        self.assertEqual(gate["action"],"NO_SIGNAL")
        self.assertNotIn("1.10000", json.dumps(result))
        self.assertNotIn("manifest-0", json.dumps(result))
        with patch("tools.mfx_private_observed_replay_drive._metadata",
                   side_effect=lambda session, key: metadata[key]), patch(
                   "tools.run_a04_p45_cloud_twelve_data_cache._drive_get",
                   side_effect=lambda session, ident: bodies[ident]), patch(
                   "tools.mfx_p940_full_d1_joint._original_root",
                   side_effect=[("root", None), ("changed", None)]), patch(
                   "tools.mfx_p890_d1_live_evidence.audit_snapshot_records", return_value=()):
            with self.assertRaisesRegex(ValueError, "P979_LIVE_CUSTODY_CHANGED"):
                read_civil_day_evidence(None, now=NOW, m5_pins=pins, h4_pin=hpin)
        workflow = (Path(__file__).resolve().parents[1] / ".github/workflows/mfx-p979-civil-day-evidence.yml").read_text()
        self.assertNotIn("\n  schedule:",workflow)
        self.assertNotIn("TWELVE_DATA_API_KEY",workflow)
        self.assertIn("queue: max",workflow)


class P1146Tests(TestCase):
    def test_p1146_exact_legacy_replay_buffer_parity_and_full_root_census(self):
        import json
        from test_mfx_p232_delayed_middle_pairs import shaped
        from mfx_research.p232_delayed_middle_pairs import replay_delayed_middle_pairs
        from tools.mfx_p970_civil_day_evidence import full_buffer_research
        raw, clocks = shaped()
        expected = replay_delayed_middle_pairs(raw, clocks, (), ()).public_summary()[
            "option_b_buffered_invalidation_research"]
        actual = full_buffer_research(raw, clocks, (), ())
        self.assertEqual({key: actual[key] for key in expected}, expected)
        self.assertEqual(actual["joint_clock_setups"], 1)
        self.assertNotIn("1.17", json.dumps(actual))
        self.assertNotIn('"B2"', json.dumps(actual))
        self.assertFalse(actual["source_admission"])
        full_raw, full_clocks = source(300)
        full = full_buffer_research(full_raw, full_clocks, (), ())
        self.assertEqual(full["rooted_hours"], 300)
        self.assertEqual(full["joint_clock_setups"], 296)
        self.assertEqual(full["setups"], 32)
        self.assertEqual(full["not_replayed_due_to_limit"], 264)
        self.assertEqual(full["side_observations_per_profile"], 64)
        self.assertFalse(full["parameter_selected"])


class P1145RuntimeProofTests(TestCase):
    def test_existing_p232_runtime_receipt_exact_and_redacted(self):
        import json
        from test_mfx_p232_delayed_middle_pairs import shaped
        from mfx_research.p232_delayed_middle_pairs import replay_delayed_middle_pairs
        from tools.mfx_p970_civil_day_evidence import legacy_buffer_runtime_evidence
        raw, clocks = shaped()
        expected = replay_delayed_middle_pairs(raw, clocks, (), ()).public_summary()[
            "option_b_buffered_invalidation_research"]
        actual = legacy_buffer_runtime_evidence(raw, clocks, (), ())
        self.assertEqual(actual["buffer_research"], expected)
        self.assertEqual(actual["replayed_hours"], len(clocks))
        self.assertEqual(actual["older_hours_excluded"], 0)
        self.assertFalse(actual["full_root_census"])
        self.assertFalse(actual["source_admission"])
        self.assertNotIn('"B2"', json.dumps(actual))
        self.assertNotIn("1.17", json.dumps(actual))

    def test_bounded_exact_suffix_and_fail_closed_receipt(self):
        from unittest.mock import Mock, patch
        from mfx_research.p232_delayed_middle_pairs import MAX_HOURS
        from tools.mfx_p970_civil_day_evidence import legacy_buffer_runtime_evidence
        raw, clocks = source(300)
        receipt = Mock(verified_hours=MAX_HOURS, joint_clock_samples=())
        receipt.public_summary.return_value = {"option_b_buffered_invalidation_research": {
            "schema": "MFX_P1145_PRIVATE_BUFFER_RESEARCH_V1", "setups": 0,
            "side_observations_per_profile": 0, "parameter_selected": False,
            "may_publish_buy_sell": False, "may_trade": False, "action": "NO_SIGNAL"}}
        with patch("mfx_research.p232_delayed_middle_pairs.replay_delayed_middle_pairs",
                   return_value=receipt) as replay:
            result = legacy_buffer_runtime_evidence(raw, clocks, (), ())
            replay.assert_called_once_with(raw[-12*MAX_HOURS:], clocks[-MAX_HOURS:], (), ())
            self.assertEqual(result["older_hours_excluded"], 300-MAX_HOURS)
            self.assertEqual(result["rooted_hours"], 300)
            receipt.public_summary.return_value["option_b_buffered_invalidation_research"][
                "may_trade"] = True
            with self.assertRaisesRegex(ValueError, "P1145_RUNTIME_RECEIPT_DRIFT"):
                legacy_buffer_runtime_evidence(raw, clocks, (), ())


class P1192Tests(TestCase):
    def test_actual_research_projection_rejects_forged_selection_and_oos_flags(self):
        import json
        from copy import deepcopy
        from tools.mfx_p1168_release_research import release_research_with_technical
        from tools.mfx_p970_civil_day_evidence import release_signal_from_research
        raw, clocks = source(6)
        report = release_research_with_technical(raw,clocks,(),(),now=clocks[-1][0])[1]
        result = release_signal_from_research(report)
        self.assertEqual(result["evidence_scope"],"ORIGINAL_CLOCK_ARCHIVE_REPLAY")
        self.assertEqual(result["calibration_status"],"NO_QUALIFIED_PROFILE")
        self.assertIsNone(result["entry_price"])
        self.assertFalse(result["historical_oos_qualified"])
        self.assertNotIn("mean_net_r",json.dumps(result))
        self.assertNotIn("research_policy_sha256",json.dumps(result))
        for field,value in (("selected_research_profile","1:0"),
                            ("private_profile_freeze_proposed",True),
                            ("historical_oos_qualified",True),
                            ("profile_freeze_persisted",True)):
            altered = deepcopy(report)
            altered[field] = value
            with self.assertRaisesRegex(ValueError,"P1192"):
                release_signal_from_research(altered)


class P1195Tests(TestCase):
    def test_projection_rejects_wrong_policy_root_and_cohort_denominators(self):
        from copy import deepcopy
        from tools.mfx_p1168_release_research import release_research_with_technical
        from tools.mfx_p970_civil_day_evidence import release_signal_from_research
        raw, clocks = source(6)
        report = release_research_with_technical(raw,clocks,(),(),now=clocks[-1][0])[1]
        self.assertEqual(release_signal_from_research(report)["action"],"NO_SIGNAL")
        for field,value in (("research_policy_sha256","0"*64),
                            ("archive_prefix_sha256","unbound"),
                            ("not_sampled",1),("rooted_hours",True),
                            ("evaluation_setups",report["evaluation_setups"]+1)):
            invalid = deepcopy(report)
            invalid[field] = value
            with self.assertRaisesRegex(ValueError,"P1195"):
                release_signal_from_research(invalid)
        invalid = deepcopy(report)
        next(iter(invalid["calibration"].values()))["setups"] += 1
        with self.assertRaisesRegex(ValueError,"P1195"):
            release_signal_from_research(invalid)


class P1197Tests(TestCase):
    def test_projection_rejects_invented_events_outside_setup_cohort(self):
        from copy import deepcopy
        from tools.mfx_p1168_release_research import PROFILES, release_research_with_technical
        from tools.mfx_p970_civil_day_evidence import release_signal_from_research
        report = release_research_with_technical((), (), (), (), now=START)[1]
        self.assertEqual(release_signal_from_research(report)["action"], "NO_SIGNAL")
        invalid = deepcopy(report)
        score = invalid["calibration"][PROFILES[0].key]
        score.update(input_events=20, nonoverlapping_events=20, resolved=20,
                     states={"TP": 20}, mean_net_r=["2", "1"])
        invalid.update(selected_research_profile=PROFILES[0].key,
                       status="RESEARCH_PROFILE_SELECTED_UNQUALIFIED",
                       private_profile_freeze_proposed=True)
        with self.assertRaisesRegex(ValueError, "P1197"):
            release_signal_from_research(invalid)
        invalid = deepcopy(report)
        invalid["calibration"][PROFILES[0].key]["setup_states"] = {"D1_UNAVAILABLE": 1}
        with self.assertRaisesRegex(ValueError, "P1197"):
            release_signal_from_research(invalid)


class P1199Tests(TestCase):
    def test_unselected_report_cannot_contain_retrospective_evaluation(self):
        from copy import deepcopy
        from tools.mfx_p1168_release_research import PROFILES, release_research_with_technical
        from tools.mfx_p970_civil_day_evidence import release_signal_from_research
        report = release_research_with_technical((), (), (), (), now=START)[1]
        self.assertIsNone(report["selected_research_profile"])
        invalid = deepcopy(report)
        invalid["retrospective_evaluation"] = deepcopy(report["calibration"][PROFILES[0].key])
        with self.assertRaisesRegex(ValueError, "P1199"):
            release_signal_from_research(invalid)
