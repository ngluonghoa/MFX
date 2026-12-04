"""Hermetic P330 incident-shaped archive and fail-closed mutation tests."""
from __future__ import annotations

import copy
from datetime import datetime, timedelta, timezone
import os
import unittest
from unittest.mock import patch
from typing import Any

from mfx_cache.native_fx_htf import NativeFXBar, NativeFXBatch
from mfx_cache.native_htf_archive import plan_native_sealed
from tools.run_mfx_p330_h4_orphan_recovery import main, recover_h4_orphan

UTC = timezone.utc
ROOT = datetime(2026, 10, 1, tzinfo=UTC)
NOW = datetime(2026, 11, 30, tzinfo=UTC)


class Store:
    def __init__(self, n: int = 93) -> None:
        self.objects: dict[str, dict[str, dict[str, Any]]] = {
            "chunk": {}, "manifest": {}}
        self.writes: list[tuple[str, str]] = []
        parent = None
        for i in range(n + 1):
            bar = NativeFXBar(
                symbol="EUR/USD", interval="4h",
                native_open_label=(ROOT + timedelta(hours=i * 4)).strftime(
                    "%Y-%m-%d %H:%M:%S"),
                time_reference="UTC_INTRADAY_OPEN",
                exchange_timezone="Australia/Sydney",
                open="1.10", high="1.11", low="1.09", close="1.10")
            plan = plan_native_sealed(NativeFXBatch(
                symbol="EUR/USD", interval="4h",
                exchange_timezone="Australia/Sydney",
                time_reference="UTC_INTRADAY_OPEN", closed_bars=(bar,),
                incomplete_excluded=0), previous=parent)
            assert plan is not None
            self.objects["chunk"][plan.chunk_name] = copy.deepcopy(plan.chunk)
            if i < n:
                self.objects["manifest"][plan.manifest_name] = copy.deepcopy(
                    plan.manifest)
                parent = plan.manifest
            else:
                self.orphan = plan.chunk_name

    def list_names(self, bucket: str) -> tuple[str, ...]:
        return tuple(sorted(self.objects[bucket]))

    def read(self, bucket: str, name: str) -> dict[str, Any]:
        return copy.deepcopy(self.objects[bucket][name])

    def put_if_absent(self, bucket: str, name: str,
                      body: dict[str, Any]) -> None:
        if name in self.objects[bucket]:
            raise AssertionError("unexpected existing destination")
        self.writes.append((bucket, name))
        self.objects[bucket][name] = copy.deepcopy(body)


class P330Tests(unittest.TestCase):
    def test_exact_one_manifest_and_no_other_mutation(self) -> None:
        store = Store()
        before = copy.deepcopy(store.objects)
        out = recover_h4_orphan(store, now_utc=NOW)
        self.assertEqual(out["status"], "H4_ORPHAN_MANIFEST_RECOVERED")
        self.assertEqual(len(store.writes), 1)
        self.assertEqual(store.writes[0][0], "manifest")
        self.assertEqual(store.objects["chunk"], before["chunk"])
        for name, value in before["manifest"].items():
            self.assertEqual(store.objects["manifest"][name], value)
        self.assertEqual(len(store.objects["manifest"]), 94)
        with self.assertRaisesRegex(ValueError, "P330_INCIDENT_STATE_CHANGED"):
            recover_h4_orphan(store, now_utc=NOW)
        self.assertEqual(len(store.writes), 1)

    def test_wrong_incident_count_and_utc_stop(self) -> None:
        store = Store(92)
        with self.assertRaisesRegex(ValueError, "P330_INCIDENT_STATE_CHANGED"):
            recover_h4_orphan(store, now_utc=NOW)
        with self.assertRaisesRegex(ValueError, "P330_UTC_REQUIRED"):
            recover_h4_orphan(store, now_utc=NOW.replace(tzinfo=None))
        self.assertEqual(store.writes, [])

    def test_orphan_tamper_and_unclosed_stop(self) -> None:
        store = Store()
        with self.assertRaisesRegex(ValueError, "P330_H4_NOT_PUBLICATION_ELIGIBLE"):
            recover_h4_orphan(store, now_utc=ROOT)
        store.objects["chunk"][store.orphan]["broker_orders"] = 1
        with self.assertRaisesRegex(ValueError, "P330_ORPHAN_NOT_EXACT"):
            recover_h4_orphan(store, now_utc=NOW)
        self.assertEqual(store.writes, [])

    def test_missing_explicit_manual_gate_stops_before_auth(self) -> None:
        with patch.dict(os.environ, {}, clear=True), patch(
                "tools.run_mfx_p330_h4_orphan_recovery._drive_auth_info") as auth:
            with self.assertRaisesRegex(ValueError, "P330_MANUAL_AUTHORIZATION"):
                main()
            auth.assert_not_called()



class P887Tests(unittest.TestCase):
    def test_p887_exact_review_is_read_only_and_rejects_wrong_fingerprint(self) -> None:
        from tools import mfx_p887_h4_incident_review as review
        from tools.run_mfx_native_htf_cache_audit import h4_orphan_review_fingerprint
        store = Store(94)
        before = copy.deepcopy(store.objects)
        fingerprint = h4_orphan_review_fingerprint(
            store, review._audit(store), now_utc=NOW)
        self.assertIsNotNone(fingerprint)
        self.assertNotEqual(fingerprint, review.INCIDENT_FINGERPRINT)
        with self.assertRaisesRegex(ValueError, "P887_INCIDENT_FINGERPRINT_MISMATCH"):
            review.review_incident(store, now_utc=NOW)
        with patch.object(review, "INCIDENT_FINGERPRINT", fingerprint):
            result = review.review_incident(store, now_utc=NOW)
            self.assertFalse(result["recovery_authorized"])
            self.assertFalse(result["source_admitted"])
            self.assertEqual(result["fingerprint_sha256"], fingerprint)
            self.assertEqual(result["manifest_count"], 94)
            self.assertEqual(result["chunk_count"], 95)
            with self.assertRaisesRegex(ValueError, "P887_INCIDENT_FINGERPRINT_MISMATCH"):
                review.review_incident(store, now_utc=ROOT)
            with self.assertRaisesRegex(ValueError, "P887_INCIDENT_STATE_CHANGED"):
                review.review_incident(Store(93), now_utc=NOW)
        self.assertEqual(store.objects, before)
        self.assertEqual(store.writes, [])



class P888Tests(unittest.TestCase):
    def test_p888_manifest_only_exact_recovery_and_no_retry(self) -> None:
        from tools import mfx_p887_h4_incident_review as review
        from tools import mfx_p888_h4_manifest_candidate as recovery
        from tools.run_mfx_native_htf_cache_audit import h4_orphan_review_fingerprint
        store = Store(94)
        before = copy.deepcopy(store.objects)
        fingerprint = h4_orphan_review_fingerprint(
            store, review._audit(store), now_utc=NOW)
        assert fingerprint is not None
        with patch.object(review, "INCIDENT_FINGERPRINT", fingerprint):
            with self.assertRaisesRegex(ValueError, "P888_EXACT_INCIDENT_CONFIRMATION"):
                recovery.recover_exact_incident(
                    store, now_utc=NOW, confirmation="RECOVER_H4_93_94",
                    approved_fingerprint=fingerprint)
            with self.assertRaisesRegex(ValueError, "P888_EXACT_INCIDENT_CONFIRMATION"):
                recovery.recover_exact_incident(
                    store, now_utc=NOW, confirmation=recovery.CONFIRMATION,
                    approved_fingerprint="0" * 64)
            self.assertEqual(store.objects, before)
            self.assertEqual(store.writes, [])
            out = recovery.recover_exact_incident(
                store, now_utc=NOW, confirmation=recovery.CONFIRMATION,
                approved_fingerprint=fingerprint)
            self.assertEqual(out["manifest_count_after"], 95)
            self.assertEqual(out["uncommitted_chunks_after"], 0)
            self.assertFalse(out["source_admitted"])
            self.assertTrue(out["independent_audit_required"])
            self.assertEqual(store.objects["chunk"], before["chunk"])
            self.assertEqual(len(store.writes), 1)
            self.assertEqual(store.writes[0][0], "manifest")
            for name, value in before["manifest"].items():
                self.assertEqual(store.objects["manifest"][name], value)
            with self.assertRaisesRegex(ValueError, "P887_INCIDENT_STATE_CHANGED"):
                recovery.recover_exact_incident(
                    store, now_utc=NOW, confirmation=recovery.CONFIRMATION,
                    approved_fingerprint=fingerprint)
            self.assertEqual(len(store.writes), 1)

    def test_p888_candidate_drift_and_ambiguous_write_are_not_retried(self) -> None:
        from tools import mfx_p887_h4_incident_review as review
        from tools import mfx_p888_h4_manifest_candidate as recovery
        from tools.run_mfx_native_htf_cache_audit import h4_orphan_review_fingerprint
        store = Store(94)
        before = copy.deepcopy(store.objects)
        state = review._audit(store)
        fingerprint = h4_orphan_review_fingerprint(store, state, now_utc=NOW)
        assert fingerprint is not None
        with patch.object(review, "INCIDENT_FINGERPRINT", fingerprint):
            with patch.object(review, "_audit", side_effect=[state, review._audit(Store(93))]):
                with self.assertRaisesRegex(ValueError, "P888_ARCHIVE_CHANGED"):
                    recovery.recover_exact_incident(
                        store, now_utc=NOW, confirmation=recovery.CONFIRMATION,
                        approved_fingerprint=fingerprint)
            self.assertEqual(store.objects, before)
            self.assertEqual(store.writes, [])
            original = store.put_if_absent
            def ambiguous(bucket: str, name: str, body: dict[str, Any]) -> None:
                original(bucket, name, body)
                raise OSError("ambiguous transport response")
            with patch.object(store, "put_if_absent", side_effect=ambiguous) as put:
                with self.assertRaises(OSError):
                    recovery.recover_exact_incident(
                        store, now_utc=NOW, confirmation=recovery.CONFIRMATION,
                        approved_fingerprint=fingerprint)
                self.assertEqual(put.call_count, 1)
            self.assertEqual(len(store.writes), 1)
            self.assertEqual(store.objects["chunk"], before["chunk"])


if __name__ == "__main__":
    unittest.main()
