"""Synthetic candidate regression; no live baseline authority."""
from copy import deepcopy
from hashlib import sha256
from http.client import RemoteDisconnected
import json
import unittest

from tools.mfx_cep002_incremental import (export_candidate, incremental_candidate,
                                           ImmutableReader, canonical, load_baseline)
A, B, C, D = (c * 40 for c in "abcd")


def commit(key, parent):
    return {"sha": key, "parents": [{"sha": parent}],
            "commit": {"tree": {"sha": D}, "message": "subject"}}


class IncrementalTests(unittest.TestCase):
    def setUp(self):
        self.calls = []
        self.state = {"native_activation": {}, "batch_id": "MFX-test"}
        self.records = [{"merge": B}]
        self.mutable = True
        self.head = B

    def get(self, path):
        self.calls.append(path)
        if path == "/branches/main":
            return {"commit": {"sha": self.head}}
        if path == "/pulls/1":
            return {"merged": self.mutable, "commits": 2, "head": {"sha": B}, "base": {"sha": C}}
        if path == "/pulls/1/commits?per_page=100":
            return [commit(A, C), commit(B, A)]
        if path == "/commits/" + B:
            return commit(B, A)
        if path == "/commits/" + A:
            return commit(A, C)
        if path == "/contents/.github/workflows/ci.yml?ref=" + B:
            return {"sha": D}
        if path == "/actions/runs/1":
            return {"success": self.mutable}
        raise AssertionError(path)

    def snapshot(self, get, issue):
        return deepcopy(self.state), deepcopy(self.records), {}

    def verify(self, get, state, records):
        pr = get("/pulls/1")
        if not pr["merged"] or not get("/actions/runs/1")["success"]:
            raise ValueError("MUTABLE_FAILED")
        for key in (A, B):
            self.assertEqual(get("/commits/" + key)["sha"], key)
        self.assertEqual(get("/contents/.github/workflows/ci.yml?ref=" + B)["sha"], D)
        return {"main_sha": get("/branches/main")["commit"]["sha"],
                "bcg": "PASS", "pre_end": "REVIEW_REQUIRED", "completed": len(records)}

    def export(self):
        raw = export_candidate(self.get, 304, D, "independent docs pending operator approval",
                               self.snapshot, self.verify, lambda x: x)
        self.calls.clear()
        return raw, sha256(raw).hexdigest()

    def run_candidate(self, raw, pin):
        return incremental_candidate(self.get, 304, raw, pin, D,
                                     self.snapshot, self.verify, lambda x: x)

    def test_prefix_reuse_and_mutable_rechecks(self):
        raw, pin = self.export()
        self.records.append({"merge": A})
        result = self.run_candidate(raw, pin)
        self.assertEqual(result["audit_mode"], "INCREMENTAL_IMMUTABLE_CANDIDATE")
        self.assertEqual(result["new_records"], 1)
        self.assertEqual(result["completed"], 2)
        self.assertIn("/pulls/1", self.calls)
        self.assertIn("/actions/runs/1", self.calls)
        self.assertNotIn("/pulls/1/commits?per_page=100", self.calls)
        self.assertNotIn("/commits/" + B, self.calls)
        self.assertNotIn("/contents/.github/workflows/ci.yml?ref=" + B, self.calls)
        self.assertFalse(result["incremental_baseline_authorized"])

    def test_wrong_pin_and_prefix_drift_fallback(self):
        raw, pin = self.export()
        self.assertEqual(self.run_candidate(raw, "0"*64)["audit_mode"], "FULL_LIVE_GITHUB_FALLBACK")
        self.records[0]["merge"] = C
        self.assertEqual(self.run_candidate(raw, pin)["fallback_reason"], "BASELINE_PREFIX_DRIFT")
        self.assertIn("/pulls/1/commits?per_page=100", self.calls)

    def test_mutable_failure_not_masked(self):
        raw, pin = self.export()
        self.mutable = False
        with self.assertRaisesRegex(ValueError, "MUTABLE_FAILED"):
            self.run_candidate(raw, pin)

    def test_corrupt_and_wrong_verifier_fail_closed(self):
        raw, pin = self.export()
        with self.assertRaisesRegex(ValueError, "BASELINE_IDENTITY"):
            load_baseline(raw, pin, 304, A)
        modified = json.loads(raw)
        modified["commits"][B]["sha"] = C
        corrupt = canonical(modified)
        with self.assertRaisesRegex(ValueError, "BASELINE_COMMIT_IDENTITY"):
            load_baseline(corrupt, sha256(corrupt).hexdigest(), 304, D)
        duplicate = raw[:-1] + b',"repo":"bad"}'
        with self.assertRaisesRegex(ValueError, "BASELINE_DUPLICATE_KEY"):
            load_baseline(duplicate, sha256(duplicate).hexdigest(), 304, D)

    def test_noncanonical_bytes_rejected_even_with_matching_digest(self):
        raw, _ = self.export()
        modified = raw + b"\n"
        with self.assertRaisesRegex(ValueError, "BASELINE_CANONICAL_BYTES"):
            load_baseline(modified, sha256(modified).hexdigest(), 304, D)

    def test_partial_chain_requeries_and_no_mutable_cache(self):
        reader = ImmutableReader(self.get, {B: commit(B, A)})
        reader("/pulls/1")
        self.assertIn("/pulls/1/commits?per_page=100", self.calls)
        self.calls.clear()
        reader("/pulls/1")
        reader("/actions/runs/1")
        reader("/actions/runs/1")
        self.assertEqual(self.calls, ["/pulls/1", "/actions/runs/1", "/actions/runs/1"])

    def test_transient_incremental_failure_falls_back(self):
        raw, pin = self.export()
        failed = False
        def flaky(path):
            nonlocal failed
            if path == "/actions/runs/1" and not failed:
                failed = True
                raise RemoteDisconnected("synthetic")
            return self.get(path)
        # Native transport retry is exercised independently. Simulate a
        # semantic failure in the incremental verifier after its live read.
        def verifier(get, state, records):
            if isinstance(get, ImmutableReader):
                raise RemoteDisconnected("incremental verifier transport exhausted")
            return self.verify(get, state, records)
        result = incremental_candidate(flaky, 304, raw, pin, D,
                                       self.snapshot, verifier, lambda x: x)
        self.assertEqual(result["audit_mode"], "FULL_LIVE_GITHUB_FALLBACK")
        self.assertIn("incremental verifier transport exhausted", result["fallback_reason"])
        self.assertTrue(failed)

    def test_main_drift_during_audit_fails_closed(self):
        raw, pin = self.export()
        heads = iter([B, B, C, B, B, C])
        def changing(path):
            if path == "/branches/main":
                return {"commit": {"sha": next(heads)}}
            return self.get(path)
        with self.assertRaisesRegex(ValueError, "HOSTED_MAIN_CHANGED"):
            incremental_candidate(changing, 304, raw, pin, D,
                                  self.snapshot, self.verify, lambda x: x)
