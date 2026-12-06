"""P900+ independent full-history M5 source evidence, hermetic fixtures only."""
from datetime import timedelta
from unittest import TestCase
from test_a04_p66_readonly_m5_h4_live_parity import START, NOW, ReadOnlyStore, seed_m5
from tools.run_mfx_m5_h4_live_parity_audit import _m5_archive
from tools.mfx_m5_rolling_manifest_audit import MAX_ROOTED_MANIFESTS


class FullM5Tests(TestCase):
    def test_p900_extended_raw_audit_is_explicit_and_checks_old_bytes(self):
        store = ReadOnlyStore()
        seed_m5(store, range(257))
        with self.assertRaisesRegex(ValueError, "TOO_LARGE"):
            _m5_archive(store, now_utc=NOW)
        bars, evidence = _m5_archive(store, now_utc=NOW, max_hours=MAX_ROOTED_MANIFESTS)
        self.assertEqual(len(bars), 257*12)
        self.assertEqual(evidence["m5_manifest_chunk_pairs_full_sha_verified"], 257)
        self.assertTrue(evidence["m5_full_bounded_chain_verified"])
        with self.assertRaisesRegex(ValueError, "P900_EXACT"):
            _m5_archive(store, now_utc=NOW, max_hours=1025)
        store.records["chunk"][min(store.records["chunk"])]["bars"][0]["close"] = "1.10060"
        with self.assertRaises(ValueError):
            _m5_archive(store, now_utc=NOW, max_hours=MAX_ROOTED_MANIFESTS)

    def test_p901_three_observed_pins_and_rollback_floor(self):
        from mfx_cache.td_m5_codec import digest
        from tools.mfx_p901_m5_full_evidence import full_pinned_archive
        store = ReadOnlyStore()
        seed_m5(store, range(33))
        manifests = [store.records["manifest"][n] for n in store.list_names("manifest")]
        pins = tuple((i, manifests[i-1]["hour_utc"], digest(manifests[i-1]))
                     for i in (1, 31, 33))
        raw, receipt = full_pinned_archive(store, now=NOW, pins=pins)
        self.assertEqual(len(raw), 396)
        self.assertEqual(receipt["m5_manifest_chunk_pairs_full_sha_verified"], 33)
        with self.assertRaisesRegex(ValueError, "P901_PIN_OR_ROLLBACK"):
            full_pinned_archive(store, now=NOW, pins=pins[:2]+((33, pins[-1][1], "0"*64),))
        with self.assertRaisesRegex(ValueError, "P901_THREE"):
            full_pinned_archive(store, now=NOW)

    def test_p902_exact_metadata_ids_and_get_only_store(self):
        from unittest.mock import patch
        from mfx_research.p219_m5_archive_time_prefixes import ObservedObjectTime
        from mfx_cache.v2_batch_commit import CHUNK_PREFIX, MANIFEST_PREFIX
        from tools.mfx_p901_m5_full_evidence import MetadataBoundStore
        a = ObservedObjectTime(MANIFEST_PREFIX+"a", NOW, NOW)
        b = ObservedObjectTime(CHUNK_PREFIX+"b", NOW, NOW)
        metadata = {"manifest": (("manifest-id", a),), "chunk": (("chunk-id", b),)}
        store = MetadataBoundStore(None, metadata)
        self.assertFalse(hasattr(store, "put_if_absent"))
        with patch("tools.run_a04_p45_cloud_twelve_data_cache._drive_get",
                   side_effect=[{"v": 1}, {"v": 2}]) as read:
            self.assertEqual(store.read("manifest", a.name), {"v": 1})
            read.assert_called_with(None, "manifest-id")
            with self.assertRaisesRegex(ValueError, "P902_REPEATED"):
                store.read("manifest", a.name)
        with self.assertRaisesRegex(ValueError, "P902_OBJECT"):
            store.read("chunk", "unlisted")
        with self.assertRaisesRegex(ValueError, "P902_METADATA_ID"):
            MetadataBoundStore(None, {"manifest": (("same", a),), "chunk": (("same", b),)})

    def test_p903_full_clock_join_and_early_creation_rejected(self):
        from tools.mfx_p901_m5_full_evidence import MetadataBoundStore, commit_clocks
        from mfx_research.p219_m5_archive_time_prefixes import ObservedObjectTime
        source = ReadOnlyStore()
        seed_m5(source, range(2))
        end = START + timedelta(hours=1)
        metadata = {}
        for bucket in ("manifest", "chunk"):
            metadata[bucket] = tuple(
                (f"{bucket}-{i}", ObservedObjectTime(name, end+timedelta(hours=i),
                                                    end+timedelta(hours=i)))
                for i, name in enumerate(source.list_names(bucket)))
        store = MetadataBoundStore(None, metadata)
        store.manifests = source.records["manifest"].copy()
        self.assertEqual(commit_clocks(store, now=NOW), ((end,end), (end+timedelta(hours=1),)*2))
        ident, first = metadata["chunk"][0]
        bad = ObservedObjectTime(first.name, START, START)
        store.metadata["chunk"] = ((ident, bad), metadata["chunk"][1])
        with self.assertRaisesRegex(ValueError, "P903_ARCHIVE_COMMIT_CLOCK"):
            commit_clocks(store, now=NOW)

    def test_p904_availability_requires_archive_commit_by_cutoff(self):
        from tools.mfx_p901_m5_full_evidence import visibility_summary, visible_hours
        h = timedelta(hours=1)
        commits = ((START+2*h, START+h), (START+3*h, START+2*h))
        self.assertEqual(visible_hours(commits, cutoff=START+h), ())
        self.assertEqual(visible_hours(commits, cutoff=START+2*h), (START,))
        self.assertEqual(visibility_summary(commits, cutoff=START+2*h),
                         {"archive_hours_visible_by_cutoff": 1,
                          "archive_hours_not_yet_visible": 1,
                          "closed_m5_rows_visible_by_cutoff": 12,
                          "publisher_first_known_verified": False})
        with self.assertRaisesRegex(ValueError, "P904_INVALID"):
            visible_hours(tuple(reversed(commits)), cutoff=NOW)

    def test_p905_missing_hours_never_stitched(self):
        from tools.mfx_p901_m5_full_evidence import gap_coverage
        h = timedelta(hours=1)
        hours = tuple(START+i*h for i in (0,1,4,5,6,10))
        result = gap_coverage(hours)
        self.assertEqual(result["calendar_hours_spanned"], 11)
        self.assertEqual(result["missing_calendar_hours"], 5)
        self.assertEqual(result["gap_count"], 2)
        self.assertEqual(result["longest_gap_hours"], 3)
        self.assertEqual(result["contiguous_segments"], 3)
        self.assertEqual(result["longest_contiguous_hours"], 3)
        self.assertEqual(result["latest_contiguous_hours"], 1)
        self.assertEqual(gap_coverage(())["observed_hours"], 0)
        with self.assertRaisesRegex(ValueError, "P905_ORDERED"):
            gap_coverage((START, START))

    def test_p906_complete_partial_and_absent_h4_grids(self):
        from tools.mfx_p901_m5_full_evidence import calendar_windows
        h = timedelta(hours=1)
        hours = tuple(START+i*h for i in (0,1,2,3,4,5,12,13,14,15))
        result = calendar_windows(hours, width=4, cutoff=START+16*h)
        self.assertEqual(result["complete_closed_windows"], 2)
        self.assertEqual(result["partial_closed_windows"], 1)
        self.assertEqual(result["absent_closed_windows"], 1)
        self.assertFalse(result["market_session_calendar_verified"])
        whole_day = tuple(START+i*h for i in range(24))
        self.assertEqual(calendar_windows(whole_day, width=24,
                                          cutoff=START+24*h)["complete_closed_windows"], 1)
        with self.assertRaisesRegex(ValueError, "P906_FUTURE"):
            calendar_windows(whole_day, width=24, cutoff=START+23*h)

    def test_p907_archive_delay_is_not_publisher_delay(self):
        from tools.mfx_p901_m5_full_evidence import archive_latency
        h = timedelta(hours=1)
        commits = ((START+2*h,START+h), (START+26*h, START+2*h))
        before = archive_latency(commits, cutoff=START+25*h)
        self.assertEqual(before["maximum_seconds"], 3600)
        self.assertEqual(before["at_least_one_day"], 0)
        after = archive_latency(commits, cutoff=START+26*h)
        self.assertEqual(after["maximum_seconds"], 86400)
        self.assertEqual(after["at_least_one_day"], 1)
        self.assertFalse(after["provider_publication_latency_verified"])

    def test_p908_full_live_boundary_reconciles_raw_and_metadata(self):
        import json
        from unittest.mock import patch
        from mfx_cache.td_m5_codec import digest
        from mfx_research.p219_m5_archive_time_prefixes import ObservedObjectTime
        from tools.mfx_p901_m5_full_evidence import read_full_evidence
        source = ReadOnlyStore()
        seed_m5(source, (0,1,3))
        metadata = {}
        bodies = {}
        for bucket in ("manifest", "chunk"):
            entries = []
            for i, name in enumerate(source.list_names(bucket)):
                body = source.records[bucket][name]
                from datetime import datetime
                end = datetime.fromisoformat(body["hour_utc"])+timedelta(hours=1)
                ident = f"{bucket}-id-{i}"
                bodies[ident] = body
                settled = end+timedelta(seconds=15)
                entries.append((ident, ObservedObjectTime(name, settled, settled)))
            metadata["m5_"+bucket+"s"] = tuple(entries)
        manifests = [source.records["manifest"][n] for n in source.list_names("manifest")]
        pins = tuple((i, manifests[i-1]["hour_utc"], digest(manifests[i-1]))
                     for i in (1,2,3))
        with patch("tools.mfx_private_observed_replay_drive._metadata",
                   side_effect=lambda session, scope: metadata[scope]), patch(
                   "tools.run_a04_p45_cloud_twelve_data_cache._drive_get",
                   side_effect=lambda session, ident: bodies[ident]):
            report = read_full_evidence(None, now=NOW, pins=pins)
            self.assertEqual(report["verified_closed_m5_rows"], 36)
            self.assertEqual(report["p919_full_readiness"]["joint_clock_readiness"]["verified_hours"],3)
            self.assertEqual(report["calendar_gaps"]["missing_calendar_hours"], 1)
            self.assertFalse(report["source_admission"])
            self.assertNotIn("1.10000", json.dumps(report))
            self.assertNotIn("manifest-id-", json.dumps(report))
        before = [metadata["m5_manifests"], metadata["m5_chunks"]]
        with patch("tools.mfx_private_observed_replay_drive._metadata",
                   side_effect=before+[before[0], ()]), patch(
                   "tools.run_a04_p45_cloud_twelve_data_cache._drive_get",
                   side_effect=lambda session, ident: bodies[ident]):
            with self.assertRaisesRegex(ValueError, "P908_LIVE_METADATA_CHANGED"):
                read_full_evidence(None, now=NOW, pins=pins)

    def test_p909_protected_readonly_runtime_without_schedule(self):
        from pathlib import Path
        from unittest.mock import patch
        from tools import run_mfx_p909_m5_full_evidence as runner
        allowed = {"GITHUB_REPOSITORY": "ngluonghoa/MFX",
                   "GITHUB_REF": "refs/heads/main", "GITHUB_EVENT_NAME": "push",
                   "MFX_REAL_CACHE_ENABLED": "true", "MFX_V2_BATCH_CACHE_ACCEPTED": "true"}
        self.assertTrue(runner.authorized(allowed))
        for key in allowed:
            with self.subTest(key=key):
                self.assertFalse(runner.authorized({**allowed, key: "wrong"}))
        with patch.dict("os.environ", {}, clear=True), patch.object(runner, "_drive_auth_info") as auth:
            with self.assertRaises(SystemExit):
                runner.main()
            auth.assert_not_called()
        workflow = (Path(__file__).resolve().parents[1] / ".github/workflows/"
                    "mfx-p909-m5-full-evidence.yml").read_text()
        self.assertNotIn("\n  schedule:", workflow)
        self.assertNotIn("TWELVE_DATA_API_KEY", workflow)
        self.assertIn("group: mfx-twelvedata-private-cache", workflow)
        self.assertIn("queue: max", workflow)
        self.assertIn("branches: [main]", workflow)
        self.assertIn("persist-credentials: false", workflow)
