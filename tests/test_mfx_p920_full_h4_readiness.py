"""Full rooted native H4 research regression; no live I/O."""
from datetime import timedelta
from unittest import TestCase
from unittest.mock import patch
from test_a04_p66_readonly_m5_h4_live_parity import START, NOW, fixtures, native_batch, m5_hour
from mfx_cache.td_m5_codec import digest
from mfx_research.p219_m5_archive_time_prefixes import ObservedObjectTime

HOUR = timedelta(hours=1)
H4 = 4*HOUR


def h4_history(n=2):
    labels = tuple((START+i*H4).strftime("%Y-%m-%d %H:%M:%S") for i in range(n))
    bars = native_batch(labels).closed_bars
    return tuple((START+(i+1)*H4+timedelta(minutes=10),(b,)) for i,b in enumerate(bars))


def m5_clocks(n=8):
    return tuple((START+(i+1)*HOUR+timedelta(minutes=7),START+(i+1)*HOUR)
                 for i in range(n))


def raw_hours(n=8):
    return tuple(b for i in range(n) for b in m5_hour(START+i*HOUR))


class FullH4Tests(TestCase):
    def test_p920_exact_native_metadata_pin_and_chain(self):
        from tools.mfx_p920_full_h4_readiness import H4MetadataStore, full_native_history
        _,native=fixtures()
        metadata={}; bodies={}
        for bucket in ("manifest","chunk"):
            entries=[]
            for i,name in enumerate(native.list_names(bucket)):
                ident=f"{bucket}-{i}"; bodies[ident]=native.read(bucket,name)
                entries.append((ident,ObservedObjectTime(name,START+9*HOUR,START+9*HOUR)))
            metadata[bucket]=tuple(entries)
        pin=(1,digest(native.read("manifest",native.list_names("manifest")[0])))
        store=H4MetadataStore(None,metadata)
        self.assertFalse(hasattr(store,"put_if_absent"))
        with patch("tools.run_a04_p45_cloud_twelve_data_cache._drive_get",
                   side_effect=lambda session,ident:bodies[ident]):
            self.assertEqual(len(full_native_history(store,now=NOW,pin=pin)),1)
            with self.assertRaisesRegex(ValueError,"P920_H4_ROLLBACK"):
                full_native_history(store,now=NOW,pin=(1,"0"*64))
            with self.assertRaisesRegex(ValueError,"P920_H4_OBJECT"):
                store.read("chunk","unlisted")

    def test_p921_full_raw_parity_detects_exact_mismatch(self):
        from dataclasses import replace
        from tools.mfx_p920_full_h4_readiness import full_parity
        h=h4_history()
        shadow,report=full_parity(raw_hours(),h,now=NOW)
        self.assertEqual(report.matches,2)
        changed=((h[0][0],(replace(h[0][1][0],high="1.10101"),)),h[1])
        _,r=full_parity(raw_hours(),changed,now=NOW)
        self.assertEqual(r.mismatches,1)
        self.assertEqual(r.rows[0].differing_fields,("high",))
        self.assertFalse(r.fully_verified)

    def test_p922_full_grid_preserves_missing_interior_windows(self):
        from tools.mfx_p920_full_h4_readiness import full_parity,full_grid
        raw=raw_hours(12)
        raw=raw[:48]+raw[96:]
        h=h4_history(3)
        shadow,_=full_parity(raw,h,now=NOW)
        r=full_grid(shadow,h)
        self.assertEqual((r["slots"],r["both"],r["native_only"]),(3,2,1))
        self.assertFalse(r["weekend_gaps_waived"])

    def test_p923_old_history_not_hidden_by_rolling_tail(self):
        from tools.mfx_p920_full_h4_readiness import full_parity,tail_comparison
        raw=raw_hours(260)
        h=h4_history(65)
        from datetime import timedelta
        now=NOW+timedelta(days=2)
        _,report=full_parity(raw,h,now=now)
        r=tail_comparison(raw,h,report,now=now)
        self.assertEqual((r["full_windows"],r["tail_windows"],r["additional_matches"]),(65,64,1))
        self.assertTrue(r["common_window_exact_equal"])

    def test_p924_pair_clock_requires_all_four_hour_seals(self):
        from tools.mfx_p920_full_h4_readiness import full_parity,paired_availability
        h=h4_history()
        _,r=full_parity(raw_hours(),h,now=NOW)
        c=m5_clocks()
        rows=paired_availability(c,h,r)
        self.assertEqual(rows[0],(START,c[3][0],h[0][0],"MATCH"))
        with self.assertRaisesRegex(ValueError,"P924_M5_CLOCK_JOIN"):
            paired_availability(c[:2]+c[3:],h,r)

    def test_p925_late_native_cannot_be_backfilled_at_m5_commit(self):
        from tools.mfx_p920_full_h4_readiness import availability_order
        c=START+H4
        rows=((START,c+timedelta(minutes=7),c+timedelta(hours=2),"MATCH"),
              (START+H4,c+H4,c+H4,"MATCH"),
              (START+2*H4,c+2*H4,None,"NATIVE_MISSING"))
        r=availability_order(rows)
        self.assertEqual((r["native_after_m5"],r["same_commit_clock"],r["native_missing"]),(1,1,1))
        self.assertEqual(r["joint_delay_at_least_one_hour"],1)
        self.assertFalse(r["publisher_first_known_verified"])

    def test_p926_pretrigger_does_not_see_later_h4_seal(self):
        from tools.mfx_p920_full_h4_readiness import pretrigger_freshness
        h=h4_history(1)
        states=pretrigger_freshness(m5_clocks(14),h)
        self.assertEqual(states[:4],("NO_ARCHIVE",)*4)
        self.assertEqual(states[4],"FRESH")
        self.assertEqual(states[12],"STALE")

    def test_p927_flat_h4_history_has_no_approved_structure(self):
        from tools.mfx_p920_full_h4_readiness import pretrigger_structure
        states=pretrigger_structure(m5_clocks(24),h4_history(6))
        self.assertEqual(states[:4],("NO_ARCHIVE",)*4)
        self.assertEqual(states[4:24],("PIVOTS_INSUFFICIENT",)*20)
        self.assertNotIn("DRAFT_STRUCTURE",states)

    def test_p928_join_keeps_original_denominator_and_no_d1_authority(self):
        from tools.mfx_p920_full_h4_readiness import joint_structure_coverage
        r=joint_structure_coverage(m5_clocks(24),h4_history(6))
        self.assertEqual(r["setups"],24)
        self.assertEqual(r["m5_precursor_decision"],20)
        self.assertEqual(r["m5_joint_without_h4_structure"],20)
        self.assertEqual(r["m5_joint_and_h4_structure"],0)
        self.assertFalse(r["d1_qualified"])
