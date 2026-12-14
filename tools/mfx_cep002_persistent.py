"""Read-only persistent HTTPS candidate; no evidence caching or waiver."""
from http.client import HTTPSConnection
import json
import os
import re

from tools.mfx_cep002_batch import REPO, require


class PersistentGitHubRead:
    """One foreground reader; each invocation still makes a new live GET.

    Reuse only the fixed-host connection, never any previous response. Close
    on any failure so the existing bounded retry can open a fresh connection.
    Not thread-safe; no concurrent or asynchronous calls.
    """

    def __init__(self, connection_factory=HTTPSConnection):
        self._factory = connection_factory
        self._connection = None
        self.http_requests = 0
        self.job_recoveries = 0

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback):
        self.close()

    def close(self):
        connection = self._connection
        self._connection = None
        if connection is not None:
            connection.close()

    def __call__(self, path):
        try:
            return self._read(path)
        except ValueError as exc:
            match = (re.fullmatch(r"/actions/runs/([1-9][0-9]*)/jobs\?filter=latest&per_page=100", path)
                     if isinstance(path, str) else None)
            if match is None or exc.args != ("CEP002_GITHUB_HTTP_502",):
                raise
            return self._attempt_jobs(int(match.group(1)))

    def _attempt_jobs(self, run_id):
        """Fresh exact current-attempt pages; never substitute cached evidence."""
        root = f"/actions/runs/{run_id}"
        before = self._read(root)
        attempt = before.get("run_attempt")
        head = before.get("head_sha")
        require(before.get("id") == run_id and type(attempt) is int and attempt > 0
                and isinstance(head, str) and re.fullmatch(r"[0-9a-f]{40}", head)
                and before.get("status") == "completed"
                and before.get("conclusion") == "success",
                "CEP002_ATTEMPT_RECOVERY_RUN")
        jobs = []
        ids = set()
        total = None
        for page in range(1, 33):
            doc = self._read(f"{root}/attempts/{attempt}/jobs?per_page=1&page={page}")
            count = doc.get("total_count")
            rows = doc.get("jobs")
            require(type(count) is int and 1 <= count <= 32
                    and (total is None or count == total)
                    and isinstance(rows, list) and len(rows) == 1,
                    "CEP002_ATTEMPT_RECOVERY_PAGE")
            total = count
            job = rows[0]
            ident = job.get("id")
            require(type(ident) is int and ident > 0 and ident not in ids
                    and job.get("run_id") == run_id and job.get("head_sha") == head
                    and type(job.get("run_attempt")) is int and job["run_attempt"] == attempt,
                    "CEP002_ATTEMPT_RECOVERY_JOB")
            ids.add(ident)
            jobs.append(job)
            if len(jobs) == total:
                break
        after = self._read(root)
        keys = ("id", "run_attempt", "head_sha", "status", "conclusion")
        require(len(jobs) == total and all(before.get(k) == after.get(k) for k in keys),
                "CEP002_ATTEMPT_RECOVERY_DRIFT")
        self.job_recoveries += 1
        return {"total_count": total, "jobs": jobs}

    def _read(self, path):
        require(isinstance(path, str) and path.startswith("/") and not path.startswith("//")
                and not any(ch in path for ch in "\r\n"), "CEP002_API_PATH")
        headers = {"Accept": "application/vnd.github+json", "User-Agent": "MFX-CEP-002"}
        token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
        if token:
            headers["Authorization"] = "Bearer " + token
        try:
            if self._connection is None:
                self._connection = self._factory("api.github.com", timeout=30)
            self.http_requests += 1
            self._connection.request("GET", "/repos/" + REPO + path, headers=headers)
            response = self._connection.getresponse()
            require(response.status == 200, "CEP002_GITHUB_HTTP_" + str(response.status))
            # json.load consumes the complete body before the next request.
            return json.load(response)
        except Exception:
            self.close()
            raise
