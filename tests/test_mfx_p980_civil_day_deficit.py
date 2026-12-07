"""Exact causal daily deficit regression evidence."""
from datetime import timedelta
from unittest import TestCase
from test_mfx_p970_civil_day_evidence import START, H, source, SEAL_DELAY
from tools.mfx_p980_civil_day_deficit import day_occupancy, m5_slot_clocks


class P980Tests(TestCase):
    def test_missing_slot_and_late_seal_are_not_equivalent(self):
        clocks = m5_slot_clocks(*source(24, missing=(5,)))
        at_close = day_occupancy(clocks, START, START+24*H, H)
        self.assertEqual(at_close, {"expected":24,"visible":22,"later_sealed":1,"absent":1})
        self.assertEqual(day_occupancy(clocks, START, START+24*H+SEAL_DELAY, H),
                         {"expected":24,"visible":23,"later_sealed":0,"absent":1})
        with self.assertRaisesRegex(ValueError, "P980_CLOSED_DAY_GRID_REQUIRED"):
            day_occupancy(clocks, START, START+23*H, H)


class P981Tests(TestCase):
    def test_native_h4_gap_and_late_seal(self):
        from test_a04_p66_readonly_m5_h4_live_parity import native_batch
        from tools.mfx_p980_civil_day_deficit import h4_day_occupancy
        labels = tuple((START+i*4*H).strftime("%Y-%m-%d %H:%M:%S") for i in (0,1,3,4,5))
        bars = native_batch(labels).closed_bars
        history = tuple((START+(i+1)*4*H+H, (bar,))
                        for i,bar in zip((0,1,3,4,5),bars))
        self.assertEqual(h4_day_occupancy(history,START,START+24*H),
                         {"expected":6,"visible":4,"later_sealed":1,"absent":1})
        self.assertEqual(h4_day_occupancy(history,START,START+25*H)["visible"],5)


class P982Tests(TestCase):
    def test_complete_day_identity_and_seal_must_reconcile(self):
        from dataclasses import replace
        from tools.mfx_p970_civil_day_evidence import m5_days
        from tools.mfx_p980_civil_day_deficit import reconciled_complete_days
        raw, commits = source(48, missing=(5,))
        rows = m5_days(raw,commits)
        clocks = m5_slot_clocks(raw,commits)
        now = START+49*H
        self.assertEqual(reconciled_complete_days(clocks,rows,step=H,now=now),1)
        for wrong in ((), (replace(rows[0],known=rows[0].known+H),)):
            with self.assertRaisesRegex(ValueError,"P982_DAILY_GRID_RECONCILIATION"):
                reconciled_complete_days(clocks,wrong,step=H,now=now)


class P983Tests(TestCase):
    def test_day_states_partition_causal_and_eventual_observations(self):
        from tools.mfx_p980_civil_day_deficit import day_state
        clocks = m5_slot_clocks(*source(24))
        from datetime import datetime, timezone
        from mfx_research.p277_civil_day_research import START as ROOT_DATE
        root = datetime.combine(ROOT_DATE, datetime.min.time(), tzinfo=timezone.utc)
        self.assertEqual(day_state(clocks,root-H*24,root,H),"BEFORE_ROOT")
        self.assertEqual(day_state(clocks,START-H*24,START,H),"NO_ARCHIVE_SLOTS")
        self.assertEqual(day_state({},START,START+24*H,H),"NO_ARCHIVE_SLOTS")
        partial = {k:v for k,v in clocks.items() if k != START+5*H}
        self.assertEqual(day_state(partial,START,START+24*H,H),"PARTIAL_ARCHIVE")
        self.assertEqual(day_state(clocks,START,START+24*H,H),"FULL_GRID_NOT_YET_SEALED")
        self.assertEqual(day_state(clocks,START,START+24*H+SEAL_DELAY,H),"COMPLETE_VISIBLE")


class P984Tests(TestCase):
    def test_boundary_stays_at_gap_even_with_older_complete_day(self):
        from tools.mfx_p970_civil_day_evidence import m5_days
        from tools.mfx_p980_civil_day_deficit import source_boundary
        raw,commits = source(72,missing=tuple(range(24,48)))
        rows = m5_days(raw,commits)
        clocks = m5_slot_clocks(raw,commits)
        self.assertEqual(source_boundary(clocks,rows,START+73*H,H),(1,"NO_ARCHIVE_SLOTS"))
        self.assertEqual(source_boundary(clocks,rows,START+72*H,H),(0,"FULL_GRID_NOT_YET_SEALED"))


class P985Tests(TestCase):
    def test_joint_mismatch_not_reported_as_missing_source(self):
        from dataclasses import replace
        from decimal import Decimal
        from tools.mfx_p970_civil_day_evidence import m5_days
        from tools.mfx_p980_civil_day_deficit import joint_boundary
        raw,commits = source(24)
        rows = m5_days(raw,commits)
        m5 = m5_slot_clocks(raw,commits)
        h4 = {START+i*4*H:START+(i+1)*4*H+SEAL_DELAY for i in range(6)}
        mismatch = (replace(rows[0],prices=rows[0].prices[:3]+(Decimal("10.5"),)),)
        self.assertEqual(joint_boundary(m5,h4,rows,mismatch,START+25*H),(0,"OHLC_MISMATCH"))
        del h4[START+4*H]
        self.assertEqual(joint_boundary(m5,h4,rows,(),START+25*H),
                         (0,"COMPLETE_VISIBLE|PARTIAL_ARCHIVE"))


class P986Tests(TestCase):
    def test_seal_order_and_delay_use_closed_day_clock(self):
        from dataclasses import replace
        from tools.mfx_p970_civil_day_evidence import m5_days
        from tools.mfx_p980_civil_day_deficit import paired_seal_summary
        rows = m5_days(*source(48))
        h4 = (replace(rows[0],known=rows[0].known+H),rows[1])
        out = paired_seal_summary(rows,h4)
        self.assertEqual((out["m5_earlier"],out["same_seal"],out["h4_earlier"]),(1,1,0))
        self.assertEqual(out["m5_archive_lag"]["min_microseconds"],420_000_000)
        self.assertEqual(out["h4_archive_lag"]["max_microseconds"],4_020_000_000)
        self.assertFalse(out["publisher_first_known_verified"])


class P987Tests(TestCase):
    def test_row_short_is_not_geometry_short(self):
        from dataclasses import replace
        from decimal import Decimal
        from tools.mfx_p970_civil_day_evidence import m5_days
        from tools.mfx_p980_civil_day_deficit import geometry_state, original_geometry
        rows = m5_days(*source(144))
        self.assertEqual(geometry_state(rows[:5],1),"ROW_SHORT")
        self.assertEqual(geometry_state(rows,1),"BOTH_SHORT")
        self.assertEqual(geometry_state(rows,2),"ROW_SHORT")
        rows = tuple(replace(r,prices=(Decimal(10),Decimal(hi),Decimal(lo),Decimal(10)))
                     for r,hi,lo in zip(rows,(11,13,11,14,11,11),(9,9,7,9,6,9)))
        self.assertEqual(geometry_state(rows,1),"CAPACITY")
        end = START+145*H
        self.assertEqual(original_geometry(((end+SEAL_DELAY,end),),rows,rows),
                         {"one_one":{"CAPACITY":1},"two_two":{"ROW_SHORT":1}})


class P988Tests(TestCase):
    def test_midnight_decision_gain_never_rewrites_original(self):
        from tools.mfx_p970_civil_day_evidence import m5_days
        from tools.mfx_p980_civil_day_deficit import boundary_transitions
        raw,commits=source(24)
        rows=m5_days(raw,commits)
        m5=m5_slot_clocks(raw,commits)
        h4={START+i*4*H:START+(i+1)*4*H+SEAL_DELAY for i in range(6)}
        out=boundary_transitions(commits[-1:],m5,h4,rows,rows)
        self.assertEqual(out["full"],{"setups":1,"transitions":{
            "0:NO_ARCHIVE_SLOTS|NO_ARCHIVE_SLOTS>1:NO_ARCHIVE_SLOTS|NO_ARCHIVE_SLOTS|GAINED":1}})
        self.assertFalse(out["original_setup_reclassified"])


class P989Tests(TestCase):
    def test_full_deficit_reconciles_and_is_redacted(self):
        import json
        from tools.mfx_p970_civil_day_evidence import evidence
        raw,commits=source(24)
        report=evidence(raw,commits,(),(),now=START+25*H)
        out=report["daily_deficit"]
        self.assertEqual((out["m5_complete_days"],out["h4_complete_days"]),(1,0))
        self.assertEqual(out["original_joint_geometry"]["one_one"],{"ROW_SHORT":24})
        self.assertEqual(out["joint_boundary_transitions"]["full"]["setups"],24)
        self.assertEqual(sum(out["original_source_boundaries"]["m5"].values()),24)
        self.assertEqual(out["action"],"NO_SIGNAL")
        self.assertFalse(out["source_admission"])
        self.assertNotIn(START.isoformat(),json.dumps(out))
        self.assertNotIn("prices",json.dumps(out))


class P989FailureDiagnosticsTests(TestCase):
    def test_only_exact_known_codes_and_static_stages_are_reported(self):
        from tools.mfx_p970_civil_day_evidence import _safe_failure
        from tools.mfx_p980_civil_day_deficit import day_occupancy
        try:
            day_occupancy({}, START, START, H)
        except ValueError as exc:
            self.assertEqual(_safe_failure(exc, "ARCHIVE"),
                             "P979_CIVIL_DAY_AUDIT_FAILED_CLOSED:DAILY_DEFICIT:P980_CLOSED_DAY_GRID_REQUIRED")
        else:
            self.fail("closed-day gate must reject")

        class UnsafeError(ValueError):
            def __str__(self):
                raise AssertionError("raw exception must not be formatted")
        for exc in (ValueError("P982_SLOT_CLOCK private-id"),
                    ValueError("P982_SLOT_CLOCK", "private-id"),
                    UnsafeError("P982_SLOT_CLOCK"), RuntimeError("https://private.invalid/token")):
            self.assertEqual(_safe_failure(exc, "AUTH"),
                             "P979_CIVIL_DAY_AUDIT_FAILED_CLOSED:AUTH:UNCLASSIFIED")
        self.assertEqual(_safe_failure(ValueError("private-id"), "private-stage"),
                         "P979_CIVIL_DAY_AUDIT_FAILED_CLOSED:UNKNOWN:UNCLASSIFIED")

    def test_cli_failure_still_fails_closed_without_success_report(self):
        import io
        from contextlib import redirect_stdout
        from unittest.mock import patch
        from tools.mfx_p970_civil_day_evidence import main
        output = io.StringIO()
        with patch("tools.mfx_p940_full_d1_joint.authorized", return_value=True), patch(
                "tools.run_a04_p45_cloud_twelve_data_cache._drive_auth_info",
                side_effect=ValueError("private-token")), redirect_stdout(output):
            with self.assertRaisesRegex(RuntimeError,
                    "^P979_CIVIL_DAY_AUDIT_FAILED_CLOSED:AUTH:UNCLASSIFIED$") as caught:
                main()
        self.assertTrue(caught.exception.__suppress_context__)
        self.assertEqual(output.getvalue(), "")


class P989CanonicalEntrypointTests(TestCase):
    def test_module_launcher_nonempty_day_uses_canonical_type(self):
        import io
        import json
        import runpy
        import warnings
        from contextlib import redirect_stdout
        from types import SimpleNamespace
        from unittest.mock import patch
        from tools import mfx_p970_civil_day_evidence as canonical
        raw, commits = source(24)
        # Real aggregate path and a nonempty DayEvidence tuple. Empty rows
        # previously hid the duplicate __main__/canonical class identity.
        def synthetic_read(session, *, now):
            self.assertEqual(len(canonical.m5_days(raw, commits)), 1)
            return canonical.evidence(raw, commits, (), (), now=START+25*H)
        output = io.StringIO()
        with patch("tools.mfx_p940_full_d1_joint.authorized", return_value=True), patch(
                "tools.run_a04_p45_cloud_twelve_data_cache._drive_auth_info", return_value={}), patch(
                "tools.run_a04_p45_cloud_twelve_data_cache._require_oauth_cache_folders"), patch(
                "tools.run_a04_p45_cloud_twelve_data_cache._session", return_value=None), patch(
                "tools.run_mfx_v1_manual_drive_six_tf.GetOnlyDriveSession",
                return_value=SimpleNamespace(get_count=0)), patch.object(
                canonical, "read_civil_day_evidence", side_effect=synthetic_read) as read, redirect_stdout(output):
            with warnings.catch_warnings():
                warnings.filterwarnings("ignore", category=RuntimeWarning,
                                        message=r".*found in sys.modules.*")
                runpy.run_module(canonical.__name__, run_name="__main__", alter_sys=True)
        read.assert_called_once()
        marker, payload = output.getvalue().splitlines()
        self.assertEqual(marker, "MFX_P979_CIVIL_DAY_READONLY_RESULT")
        report = json.loads(payload)
        self.assertEqual(report["daily_deficit"]["m5_complete_days"], 1)
        self.assertEqual(report["daily_deficit"]["action"], "NO_SIGNAL")
        self.assertFalse(report["daily_deficit"]["source_admission"])
        self.assertEqual(report["drive_gets"], 0)

    def test_exact_day_type_gate_remains_fail_closed(self):
        from types import SimpleNamespace
        from tools.mfx_p970_civil_day_evidence import day_index, m5_days
        row, = m5_days(*source(24))
        self.assertEqual(day_index((row,)), {row.day: row})
        impostor = SimpleNamespace(day=row.day, known=row.known, prices=row.prices)
        with self.assertRaisesRegex(ValueError, "^P973_DAY_TYPE$"):
            day_index((impostor,))
