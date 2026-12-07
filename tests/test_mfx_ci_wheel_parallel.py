"""Exact wheel-parallel workflow schema; synthetic only, no functional credit."""
import unittest
from tools import mfx_cep002_batch as batch


class WheelParallelTests(unittest.TestCase):
    def setUp(self):
        self.sha = "a" * 40
        self.run = 123
        self.names = batch.WHEEL_PARALLEL_MAIN_JOBS
        self.jobs = [
            {"name": name, "id": i+1, "run_id": self.run, "head_sha": self.sha,
             "run_attempt": 1, "status": "completed",
             "conclusion": "skipped" if name == batch.DIAGNOSTIC_JOB else "success"}
            for i, name in enumerate(sorted(self.names))]
        self.checks = [
            {**j, "app": {"slug": "github-actions"},
             "details_url": f"https://github.com/{batch.REPO}/actions/runs/{self.run}/job/{j['id']}"}
            for j in self.jobs]
        self.data = {
            f"/contents/{batch.WORKFLOW}?ref={self.sha}": {"sha": batch.WHEEL_PARALLEL_WORKFLOW_BLOB},
            f"/actions/runs/{self.run}": {"run_attempt": 1},
            f"/actions/runs/{self.run}/jobs?filter=latest&per_page=100":
                {"jobs": self.jobs, "total_count": len(self.jobs)},
            f"/commits/{self.sha}/check-runs?filter=all&per_page=100&page=1":
                {"check_runs": self.checks},
            f"/commits/{self.sha}/status": {"statuses": [
                {"context": batch.CONTEXT, "state": "success",
                 "target_url": f"https://github.com/{batch.REPO}/actions/runs/{self.run}"}]},
        }

    def verify(self):
        return batch.native_job_status(self.data.__getitem__, self.sha, self.run,
                                       "WHEEL_PARALLEL", "push")

    def test_exact_new_schema(self):
        self.assertEqual(len(self.names), 17)
        self.assertEqual(batch.workflow_schema(self.data.__getitem__, self.sha), "WHEEL_PARALLEL")
        self.assertEqual(batch.expected_main_jobs(self.data.__getitem__, self.sha, self.jobs), self.names)
        self.verify()

    def test_historical_schema_preserved(self):
        self.data[f"/contents/{batch.WORKFLOW}?ref={self.sha}"]["sha"] = batch.PARALLEL_WORKFLOW_BLOB
        self.assertEqual(batch.workflow_schema(self.data.__getitem__, self.sha), "PARALLEL")
        self.assertEqual(batch.expected_main_jobs(self.data.__getitem__, self.sha,
                         [{"name": n} for n in batch.PARALLEL_MAIN_JOBS]), batch.PARALLEL_MAIN_JOBS)
        with self.assertRaises(ValueError):
            batch.expected_main_jobs(self.data.__getitem__, self.sha, self.jobs)

    def test_unrecognized_blob_rejected(self):
        self.data[f"/contents/{batch.WORKFLOW}?ref={self.sha}"]["sha"] = "f"*40
        with self.assertRaises(ValueError):
            batch.workflow_schema(self.data.__getitem__, self.sha)

    def test_missing_wheel_rejected(self):
        self.jobs.pop(next(i for i,j in enumerate(self.jobs) if j["name"].startswith("Reproducible wheel")))
        with self.assertRaises(ValueError):
            self.verify()

    def test_wheel_failure_rejected(self):
        next(j for j in self.jobs if j["name"].startswith("Reproducible wheel"))["conclusion"] = "failure"
        with self.assertRaises(ValueError):
            self.verify()

    def test_mixed_attempt_rejected(self):
        next(j for j in self.jobs if j["name"].startswith("Reproducible wheel"))["run_attempt"] = 2
        with self.assertRaises(ValueError):
            self.verify()

    def test_native_wheel_check_required(self):
        self.checks.pop(next(i for i,j in enumerate(self.checks) if j["name"].startswith("Reproducible wheel")))
        with self.assertRaises(ValueError):
            self.verify()
