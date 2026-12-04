"""Exact legacy and sharded main CI identities; no network or acceptance."""
from copy import deepcopy
from pathlib import Path
import hashlib
import unittest

from tools.mfx_cep002_batch import (MAIN_JOBS, SHARDED_MAIN_JOBS,
                                    SHARDED_WORKFLOW_BLOB, expected_main_jobs,
                                    main_status)
from tools.read_main_push_ci_diagnostic import inspect_main_push
from test_mfx_cep002_batch import fixture
from test_a04_p37_main_push_diagnostics import data, env


class ShardedMainCompatibilityTests(unittest.TestCase):
    def test_workflow_blob_pin_and_transitive_required_checks(self):
        raw = Path(".github/workflows/ci.yml").read_bytes()
        self.assertEqual(hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest(),
                         SHARDED_WORKFLOW_BLOB)
        text = raw.decode()
        self.assertIn("python-unittest:\n    needs: regression-shard", text)
        self.assertIn("needs: [python-unittest, cross-python-wheel-parity]", text)
        self.assertIn('part: ["0", "1", "2", "3"]', text)
        self.assertIn("mfx_ci_shard_shadow", text)
        self.assertIn("python tools/check_a03_coverage.py", text)

    def test_legacy_and_sharded_exact_job_inventory(self):
        sha = "a"*40
        self.assertEqual(expected_main_jobs(lambda _: self.fail("legacy needs no new lookup"),
                                           sha, [{"name": n} for n in MAIN_JOBS]), MAIN_JOBS)
        names = [{"name": n} for n in SHARDED_MAIN_JOBS]
        self.assertEqual(len(names), 13)
        self.assertEqual(expected_main_jobs(lambda p: {"sha": SHARDED_WORKFLOW_BLOB},
                                           sha, names), SHARDED_MAIN_JOBS)
        for bad in (names[:-1], names + [{"name": "other"}]):
            with self.assertRaisesRegex(ValueError, "CEP002_MAIN_JOB_SET"):
                expected_main_jobs(lambda _: {}, sha, bad)
        with self.assertRaisesRegex(ValueError, "CEP002_SHARDED_WORKFLOW_IDENTITY"):
            expected_main_jobs(lambda _: {"sha": "f"*40}, sha, names)

    def test_sharded_native_checks_and_publisher_remain_exact(self):
        state, rows = fixture(1)
        sha = state["records"][0]["merge"]
        jobs = rows["/actions/runs/2000/jobs?filter=latest&per_page=100"]
        checks = rows[f"/commits/{sha}/check-runs?filter=all&per_page=100&page=1"]["check_runs"]
        for i, name in enumerate(sorted(SHARDED_MAIN_JOBS - MAIN_JOBS), 100):
            j = {"id": i, "name": name, "run_id": 2000, "head_sha": sha,
                 "status": "completed", "conclusion": "success"}
            jobs["jobs"].append(j)
            checks.append({**j, "app": {"slug": "github-actions"},
                           "details_url": f"https://github.com/ngluonghoa/MFX/actions/runs/2000/job/{i}"})
        jobs["total_count"] = 13
        rows[f"/contents/.github/workflows/ci.yml?ref={sha}"] = {"sha": SHARDED_WORKFLOW_BLOB}
        main_status(rows.__getitem__, sha, 2000)
        for field, bad in (("conclusion", "failure"), ("head_sha", "f"*40), ("run_id", 42)):
            invalid = deepcopy(rows)
            invalid["/actions/runs/2000/jobs?filter=latest&per_page=100"]["jobs"][-1][field] = bad
            with self.assertRaises(ValueError):
                main_status(invalid.__getitem__, sha, 2000)

    def test_diagnostic_sharded_shape_requires_workflow_pin(self):
        sha = "a"*40
        runs, jobs, statuses = data(sha)
        for i, name in enumerate(sorted(SHARDED_MAIN_JOBS - MAIN_JOBS), 100):
            jobs["jobs"].append({"id": i, "name": name, "run_id": 1234567,
                                 "head_sha": sha, "status": "completed", "conclusion": "success"})
        jobs["total_count"] = 13
        pin = SHARDED_WORKFLOW_BLOB
        def get(path):
            if path.endswith("/branches/main"):
                return {"commit": {"sha": sha}}
            if "/actions/runs?" in path:
                return runs
            if "/jobs?" in path:
                return jobs
            if "/statuses?" in path:
                return statuses
            if "/contents/.github/workflows/ci.yml?" in path:
                return {"sha": pin}
            raise AssertionError(path)
        self.assertTrue(inspect_main_push(env(), get)["push_jobs_and_native_status_verified"])
        pin = "f"*40
        self.assertFalse(inspect_main_push(env(), get)["push_jobs_and_native_status_verified"])
