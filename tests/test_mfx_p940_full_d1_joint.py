"""Hermetic full-rooted private D1 cohort tests, no source or execution authority."""
from datetime import timedelta
from unittest import TestCase
from test_mfx_p278_d1_vintage_research import BASE, H, row, snap


def clocks(n=1):
    return tuple((BASE + (i + 1) * H + timedelta(minutes=7), BASE + (i + 1) * H)
                 for i in range(n))


class FullD1JointTests(TestCase):
    def test_p940_later_visible_whole_vintage_never_backfills_setup(self):
        from tools.mfx_p940_full_d1_joint import vintage_pairs
        a = snap(BASE, (row(24), row(25)))
        b = snap(BASE + timedelta(minutes=20), (row(25),))
        history = ((BASE, a), (BASE + timedelta(minutes=30), b))
        self.assertEqual(vintage_pairs(clocks(), history), ((a, b),))
        self.assertEqual(vintage_pairs(clocks(), history[1:]), ((None, b),))

    def test_p941_stale_latest_is_not_replaced_by_older_long_history(self):
        from tools.mfx_p940_full_d1_joint import setup_d1_states
        long = snap(BASE - H, tuple(row(i) for i in range(21, 26)))
        short = snap(BASE, (row(18),))
        history = ((BASE - H, long), (BASE, short))
        self.assertEqual(setup_d1_states(clocks(), history), ("STALE",))
        self.assertEqual(setup_d1_states(clocks(), ((BASE, snap(BASE, (row(25),))),)),
                         ("HISTORY_INSUFFICIENT",))
        self.assertEqual(setup_d1_states(clocks(), history[:1]),
                         ("VINTAGE_PRESENT_CALENDAR_UNQUALIFIED",))

    def test_p942_setup_weighted_gaps_not_distinct_vintage_counts(self):
        from tools.mfx_p940_full_d1_joint import setup_calendar_exposure
        a = snap(BASE, (row(23), row(25)))
        result = setup_calendar_exposure(clocks(2), ((BASE, a),))
        self.assertEqual((result["visible_setups"], result["distinct_vintages"]), (2, 1))
        self.assertEqual(result["row_exposures"], 4)
        self.assertEqual(result["missing_civil_date_exposures"], 2)
        self.assertFalse(result["market_session_calendar_verified"])

    def test_p943_terminal_capacity_is_not_qualified_trend(self):
        from tools.mfx_p940_full_d1_joint import setup_capacity_exposure
        a = snap(BASE, (row(18), row(19, high="12"), row(20, low="8"),
                        row(21, high="13"), row(22, low="7"), row(23)))
        result = setup_capacity_exposure(clocks(2), ((BASE, a),))
        self.assertEqual(result["one_one_full"], 2)
        self.assertEqual(result["one_one_lost"], 2)
        self.assertFalse(result["d1_trend_qualified"])

    def test_p944_newly_visible_d1_is_not_original_context(self):
        from tools.mfx_p940_full_d1_joint import decision_transitions
        a = snap(BASE, (row(25),))
        result = decision_transitions(clocks(), ((BASE + timedelta(minutes=30), a),))
        self.assertEqual(result["transitions"],
                         {"NO_ARCHIVE|HISTORY_INSUFFICIENT|newly_visible": 1})
        self.assertFalse(result["frozen_setup_replaced"])

    def test_p945_exact_revision_delta_separates_terminal_and_older_changes(self):
        from tools.mfx_p940_full_d1_joint import setup_decision_revision_exposure
        a = snap(BASE, (row(22), row(23), row(24)))
        b = snap(BASE + timedelta(minutes=30), (row(22, high="12"), row(24, low="8"), row(25)))
        history = ((BASE, a), (BASE + timedelta(minutes=30), b))
        result = setup_decision_revision_exposure(clocks(), history)
        self.assertEqual((result["overlap_rows"], result["changed_rows"]), (2, 2))
        self.assertEqual((result["terminal_changed_rows"], result["older_changed_rows"]), (1, 1))
        self.assertEqual((result["added_rows"], result["removed_rows"]), (1, 1))

    def test_p946_second_probe_arrival_is_not_original_visibility(self):
        from tools.mfx_p940_full_d1_joint import probe_d1_transitions
        a = snap(BASE, (row(25),))
        result = probe_d1_transitions(clocks(), ((BASE + timedelta(minutes=40), a),))
        self.assertEqual(result["state_transitions"],
                         {"NO_ARCHIVE|NO_ARCHIVE|HISTORY_INSUFFICIENT": 1})
        self.assertEqual(result["first_probe_vintage_changes"], 0)
        self.assertEqual(result["second_probe_vintage_changes"], 1)
        self.assertFalse(result["original_context_replaced"])

    def test_p947_joint_d1_denominator_tracks_p929_cohort(self):
        from tools.mfx_p940_full_d1_joint import joint_d1_coverage
        from unittest.mock import patch
        commits = clocks(60)
        a = snap(BASE, tuple(row(i) for i in range(21, 26)))
        with patch("tools.mfx_p920_full_h4_readiness.pretrigger_structure",
                   return_value=("DRAFT_STRUCTURE",) * len(commits)):
            result = joint_d1_coverage(commits, (), ((BASE, a),))
        self.assertEqual(result["full"]["setups"], 60)
        self.assertEqual(result["h4_joint"]["setups"], result["m5_joint"]["setups"])
        self.assertGreater(result["ema_joint"]["setups"], 0)
        for key in ("full", "m5_joint", "h4_joint", "ema_joint"):
            self.assertEqual(sum(result[key]["d1_states"].values()), result[key]["setups"])
        self.assertFalse(result["d1_trend_qualified"])

    def test_p948_missing_terminal_resets_witness_until_new_observation(self):
        from tools.mfx_p940_full_d1_joint import terminal_witness_exposure
        a = snap(BASE - 2 * H, (row(24), row(25)))
        b = snap(BASE - H, (row(24),))
        c = snap(BASE, (row(24), row(25)))
        d = snap(BASE + H, (row(24), row(25)))
        history = tuple((s.observed, s) for s in (a, b, c, d))
        result = terminal_witness_exposure(clocks(2), history)
        self.assertEqual(result["terminal_without_followup"], 1)
        self.assertEqual(result["terminal_with_followup"], 1)
        self.assertEqual(result["max_witness_seconds"], 3600)
        self.assertFalse(result["maturity_policy_selected"])

    def test_p949_exact_full_readonly_boundary_and_original_root_drift(self):
        import json
        from datetime import datetime
        from pathlib import Path
        from unittest.mock import patch
        from mfx_cache.td_m5_codec import digest
        from mfx_research.p219_m5_archive_time_prefixes import ObservedObjectTime
        from test_a04_p66_readonly_m5_h4_live_parity import fixtures, NOW, START
        from tools.mfx_p940_full_d1_joint import read_full_d1_joint, authorized, RevisedD1MetadataStore
        from mfx_cache.p209_d1_revision_snapshot_cache import PREFIX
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
            result = read_full_d1_joint(None, now=NOW, m5_pins=pins, h4_pin=hpin)
        self.assertEqual(result["joint_d1_coverage"]["full"]["d1_states"], {"NO_ARCHIVE": 8})
        self.assertFalse(result["may_trade"])
        self.assertNotIn("1.10000", json.dumps(result))
        self.assertNotIn("manifest-0", json.dumps(result))
        with patch("tools.mfx_private_observed_replay_drive._metadata",
                   side_effect=lambda session, key: metadata[key]), patch(
                   "tools.run_a04_p45_cloud_twelve_data_cache._drive_get",
                   side_effect=lambda session, ident: bodies[ident]), patch(
                   "tools.mfx_p940_full_d1_joint._original_root",
                   side_effect=[("root", None), ("changed", None)]), patch(
                   "tools.mfx_p890_d1_live_evidence.audit_snapshot_records", return_value=()):
            with self.assertRaisesRegex(ValueError, "P949_LIVE_CUSTODY_CHANGED"):
                read_full_d1_joint(None, now=NOW, m5_pins=pins, h4_pin=hpin)
        dname = PREFIX + "synthetic.json"
        ds = RevisedD1MetadataStore(None, (("d1-id", ObservedObjectTime(dname, START, START)),))
        with patch("tools.run_a04_p45_cloud_twelve_data_cache._drive_get", return_value={}) as read:
            self.assertEqual(ds.read("chunk", dname), {})
            read.assert_called_once_with(None, "d1-id")
        settings = {"GITHUB_REPOSITORY": "ngluonghoa/MFX", "GITHUB_REF": "refs/heads/main",
                    "GITHUB_EVENT_NAME": "push", "MFX_REAL_CACHE_ENABLED": "true",
                    "MFX_V2_BATCH_CACHE_ACCEPTED": "true", "MFX_NATIVE_HTF_DRIVE_WRITE_ACCEPTED": "true",
                    "MFX_D1_OWNER_CUTOFF_20261118": "true"}
        self.assertTrue(authorized(settings))
        self.assertFalse(authorized({**settings, "MFX_D1_OWNER_CUTOFF_20261118": "false"}))
        workflow = (Path(__file__).resolve().parents[1] / ".github/workflows/mfx-p949-full-d1-joint.yml").read_text()
        self.assertNotIn("\n  schedule:", workflow)
        self.assertNotIn("TWELVE_DATA_API_KEY", workflow)
        self.assertIn("queue: max", workflow)
