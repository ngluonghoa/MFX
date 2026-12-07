"""Exact legacy and sharded main CI identities; no network or acceptance."""
from copy import deepcopy
from pathlib import Path
import hashlib
import unittest

from tools.mfx_cep002_batch import (MAIN_JOBS, SHARDED_MAIN_JOBS,
                                    SHARDED_WORKFLOW_BLOB, SHARDED_WORKFLOW_BLOBS, expected_main_jobs,
                                    PARALLEL_WORKFLOW_BLOB, PARALLEL_MAIN_JOBS,
                                    WHEEL_PARALLEL_WORKFLOW_BLOB, WHEEL_PARALLEL_MAIN_JOBS,
                                    main_status, native_job_status, workflow_schema,
                                    SERIAL_WORKFLOW_BLOBS, DIAGNOSTIC_JOB, PUBLISH_JOB)
from tools.read_main_push_ci_diagnostic import inspect_main_push
from test_mfx_cep002_batch import fixture
from test_a04_p37_main_push_diagnostics import data, env


class ShardedMainCompatibilityTests(unittest.TestCase):
    def test_workflow_blob_pin_and_transitive_required_checks(self):
        raw = Path(".github/workflows/ci.yml").read_bytes()
        self.assertEqual(hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest(),
                         WHEEL_PARALLEL_WORKFLOW_BLOB)
        text = raw.decode()
        self.assertIn("python-unittest:\n    needs: regression-shard", text)
        self.assertIn("needs: [python-unittest, cross-python-wheel-parity]", text)
        self.assertIn("needs: [qa-independent, python-unittest, wheel-build]", text)
        self.assertIn("  wheel-build:\n    name: Reproducible wheel", text)
        self.assertEqual(len(WHEEL_PARALLEL_MAIN_JOBS - PARALLEL_MAIN_JOBS), 2)
        self.assertNotIn("\n    needs:", text.split("  wheel-build:\n", 1)[1].split("\n  python-unittest:", 1)[0])
        self.assertIn("  qa-independent:\n    runs-on:", text)
        self.assertIn('part: ["0", "1", "2", "3"]', text)
        self.assertIn("mfx_ci_v2_profile_runner run", text)
        self.assertIn("mfx_ci_v2_profile_runner verify", text)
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
        rows["/actions/runs/2000"]["run_attempt"] = 1
        for job in jobs["jobs"]:
            job["run_attempt"] = 1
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

    def test_workflow_schema_is_pinned_even_for_serial_inventory(self):
        sha = "a"*40
        for pin in SERIAL_WORKFLOW_BLOBS:
            self.assertEqual(workflow_schema(lambda _: {"sha": pin}, sha), "SERIAL")
        self.assertEqual(len(SHARDED_WORKFLOW_BLOBS), 2)
        for pin in SHARDED_WORKFLOW_BLOBS:
            self.assertEqual(workflow_schema(lambda _: {"sha": pin}, sha), "SHARDED")
            self.assertEqual(expected_main_jobs(lambda _: {"sha": pin}, sha,
                                               [{"name": n} for n in SHARDED_MAIN_JOBS]), SHARDED_MAIN_JOBS)
        with self.assertRaisesRegex(ValueError, "CEP002_WORKFLOW_IDENTITY"):
            workflow_schema(lambda _: {"sha": "f"*40}, sha)

    def test_sharded_pr_native_checks_reject_mixed_attempt_and_publisher(self):
        sha, run = "a"*40, 123
        path = f"/actions/runs/{run}"
        jobs = [{"id": n, "name": name, "run_id": run, "head_sha": sha,
                 "run_attempt": 2, "status": "completed",
                 "conclusion": "skipped" if name == PUBLISH_JOB else "success"}
                for n, name in enumerate(sorted(SHARDED_MAIN_JOBS), 100)]
        checks = [{**j, "app": {"slug": "github-actions"},
                   "details_url": f"https://github.com/ngluonghoa/MFX/actions/runs/{run}/job/{j['id']}"}
                  for j in jobs]
        rows = {path: {"run_attempt": 2},
                path + "/jobs?filter=latest&per_page=100": {"total_count": 13, "jobs": jobs},
                f"/commits/{sha}/check-runs?filter=all&per_page=100&page=1": {"check_runs": checks}}
        native_job_status(rows.__getitem__, sha, run, "SHARDED", "pull_request")
        for bad in (1, True, None):
            changed = deepcopy(rows)
            changed[path + "/jobs?filter=latest&per_page=100"]["jobs"][0]["run_attempt"] = bad
            with self.assertRaisesRegex(ValueError, "CEP002_MIXED_RUN_ATTEMPT"):
                native_job_status(changed.__getitem__, sha, run, "SHARDED", "pull_request")
        next(j for j in jobs if j["name"] == PUBLISH_JOB)["conclusion"] = "success"
        with self.assertRaisesRegex(ValueError, "CEP002_MAIN_JOB_EVIDENCE"):
            native_job_status(rows.__getitem__, sha, run, "SHARDED", "pull_request")

    def test_parallel_schema_pinned_and_exact_inventory(self):
        sha = "a"*40
        self.assertEqual(len(PARALLEL_MAIN_JOBS), 15)
        names = [{"name": n} for n in PARALLEL_MAIN_JOBS]
        self.assertEqual(workflow_schema(lambda _: {"sha": PARALLEL_WORKFLOW_BLOB}, sha), "PARALLEL")
        self.assertEqual(expected_main_jobs(lambda _: {"sha": PARALLEL_WORKFLOW_BLOB}, sha, names),
                         PARALLEL_MAIN_JOBS)
        with self.assertRaisesRegex(ValueError, "CEP002_PARALLEL_WORKFLOW_IDENTITY"):
            expected_main_jobs(lambda _: {"sha": SHARDED_WORKFLOW_BLOB}, sha, names)
        with self.assertRaises(ValueError):
            expected_main_jobs(lambda _: {"sha": PARALLEL_WORKFLOW_BLOB}, sha, names[:-1])

    def test_parallel_native_rejects_missing_qa_or_mixed_attempt(self):
        sha, run = "a"*40, 123
        path = f"/actions/runs/{run}"
        jobs = [{"id": n, "name": name, "run_id": run, "head_sha": sha,
                 "run_attempt": 1, "status": "completed",
                 "conclusion": "skipped" if name == PUBLISH_JOB else "success"}
                for n, name in enumerate(sorted(PARALLEL_MAIN_JOBS), 100)]
        checks = [{**j, "app": {"slug": "github-actions"},
                   "details_url": f"https://github.com/ngluonghoa/MFX/actions/runs/{run}/job/{j['id']}"}
                  for j in jobs]
        rows = {path: {"run_attempt": 1},
                path + "/jobs?filter=latest&per_page=100": {"total_count": 15, "jobs": jobs},
                f"/commits/{sha}/check-runs?filter=all&per_page=100&page=1": {"check_runs": checks}}
        native_job_status(rows.__getitem__, sha, run, "PARALLEL", "pull_request")
        qa = next(j for j in jobs if j["name"] == "qa-independent (3.11)")
        qa["run_attempt"] = 2
        with self.assertRaisesRegex(ValueError, "CEP002_MIXED_RUN_ATTEMPT"):
            native_job_status(rows.__getitem__, sha, run, "PARALLEL", "pull_request")
        qa["run_attempt"] = 1
        qa["conclusion"] = "failure"
        with self.assertRaisesRegex(ValueError, "CEP002_MAIN_JOB_EVIDENCE"):
            native_job_status(rows.__getitem__, sha, run, "PARALLEL", "pull_request")
