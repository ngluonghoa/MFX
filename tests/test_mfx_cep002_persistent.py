"""Persistent connection semantics; live requests must never be memoized."""
from http.client import RemoteDisconnected
from io import BytesIO
import unittest

from tools.mfx_cep002_persistent import PersistentGitHubRead
from tools.mfx_cep002_transport import retry_get


class FakeResponse(BytesIO):
    def __init__(self, status, body):
        super().__init__(body)
        self.status = status


class FakeConnection:
    def __init__(self, responses):
        self.responses = iter(responses)
        self.requests = []
        self.closed = False

    def request(self, method, path, headers):
        self.requests.append((method, path))
        if self.closed:
            raise AssertionError("closed connection reused")

    def getresponse(self):
        response = next(self.responses)
        if isinstance(response, Exception):
            raise response
        return response

    def close(self):
        self.closed = True


class PersistentReadTests(unittest.TestCase):
    def reader(self, batches):
        connections = []
        batches = iter(batches)

        def factory(host, timeout):
            self.assertEqual((host, timeout), ("api.github.com", 30))
            connection = FakeConnection(next(batches))
            connections.append(connection)
            return connection

        return PersistentGitHubRead(factory), connections

    def test_repeated_path_reads_live_and_context_closes(self):
        reader, connections = self.reader([[
            FakeResponse(200, b'{"status":"in_progress"}'),
            FakeResponse(200, b'{"status":"completed"}'),
        ]])
        with reader:
            self.assertEqual(reader("/actions/runs/1")["status"], "in_progress")
            self.assertEqual(reader("/actions/runs/1")["status"], "completed")
            self.assertEqual(len(connections), 1)
            self.assertEqual(connections[0].requests,
                             [("GET", "/repos/ngluonghoa/MFX/actions/runs/1")] * 2)
        self.assertTrue(connections[0].closed)

    def test_existing_retry_reopens_after_disconnect(self):
        reader, connections = self.reader([[RemoteDisconnected("test")],
                                           [FakeResponse(200, b'{"id":1}')]])
        with reader:
            self.assertEqual(retry_get(reader, "/actions/runs/1",
                                       sleep=lambda delay: None), {"id": 1})
        self.assertEqual(len(connections), 2)
        self.assertTrue(all(c.closed for c in connections))

    def test_http_and_json_fail_closed(self):
        for response, expected in ((FakeResponse(404, b'{}'), "CEP002_GITHUB_HTTP_404"),
                                   (FakeResponse(200, b'{'), "Expecting")):
            reader, connections = self.reader([[response]])
            with reader:
                with self.assertRaisesRegex(ValueError, expected):
                    retry_get(reader, "/pulls/1", sleep=lambda delay: None)
                self.assertTrue(connections[0].closed)
                self.assertEqual(len(connections), 1)

    def test_invalid_paths_never_create_connection(self):
        reader, connections = self.reader([])
        with reader:
            for path in ("//other.example", "https://other.example", "/x\r\nInjected", None):
                with self.assertRaisesRegex(ValueError, "CEP002_API_PATH"):
                    reader(path)
        self.assertEqual(connections, [])


    def test_exact_attempt_recovery_reads_all_pages_and_rechecks_live_run(self):
        from unittest.mock import patch
        reader = PersistentGitHubRead()
        path = "/actions/runs/7/jobs?filter=latest&per_page=100"
        run = dict(id=7, run_attempt=2, head_sha="a"*40,
                   status="completed", conclusion="success")
        rows = [dict(id=i, run_id=7, run_attempt=2, head_sha="a"*40)
                for i in (10, 11)]
        responses = [ValueError("CEP002_GITHUB_HTTP_502"), run,
                     {"total_count": 2, "jobs": rows[:1]},
                     {"total_count": 2, "jobs": rows[1:]}, dict(run)]
        with patch.object(reader, "_read", side_effect=responses) as get:
            self.assertEqual(reader(path), {"total_count": 2, "jobs": rows})
            self.assertEqual([c.args[0] for c in get.call_args_list], [
                path, "/actions/runs/7",
                "/actions/runs/7/attempts/2/jobs?per_page=1&page=1",
                "/actions/runs/7/attempts/2/jobs?per_page=1&page=2",
                "/actions/runs/7"])
        self.assertEqual(reader.job_recoveries, 1)

    def test_attempt_recovery_rejects_duplicate_or_drift(self):
        from unittest.mock import patch
        path = "/actions/runs/7/jobs?filter=latest&per_page=100"
        run = dict(id=7, run_attempt=2, head_sha="a"*40,
                   status="completed", conclusion="success")
        row = dict(id=10, run_id=7, run_attempt=2, head_sha="a"*40)
        page = {"total_count": 2, "jobs": [row]}
        for second, after, code in (
            (page, run, "RECOVERY_JOB"),
            ({"total_count": 3, "jobs": [dict(row, id=11)]}, run, "RECOVERY_PAGE"),
            ({"total_count": 2, "jobs": [dict(row, id=11, run_attempt=1)]}, run, "RECOVERY_JOB"),
            ({"total_count": 2, "jobs": [dict(row, id=11)]},
             dict(run, run_attempt=3), "RECOVERY_DRIFT"),
        ):
            reader = PersistentGitHubRead()
            with patch.object(reader, "_read", side_effect=[
                    ValueError("CEP002_GITHUB_HTTP_502"), run, page, second, after]):
                with self.assertRaisesRegex(ValueError, code):
                    reader(path)
            self.assertEqual(reader.job_recoveries, 0)

    def test_recovery_not_used_for_other_paths_or_errors(self):
        from unittest.mock import patch
        reader = PersistentGitHubRead()
        for path, error in (("/pulls/7", "CEP002_GITHUB_HTTP_502"),
                            ("/actions/runs/7/jobs?filter=latest&per_page=100",
                             "CEP002_GITHUB_HTTP_404")):
            with patch.object(reader, "_read", side_effect=ValueError(error)) as get:
                with self.assertRaisesRegex(ValueError, error):
                    reader(path)
                get.assert_called_once_with(path)
