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
    def reader(self, batches, *, sleep=lambda delay: None):
        connections = []
        batches = iter(batches)

        def factory(host, timeout):
            self.assertEqual((host, timeout), ("api.github.com", 30))
            connection = FakeConnection(next(batches))
            connections.append(connection)
            return connection

        return PersistentGitHubRead(factory, sleep=sleep), connections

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

    def test_gateway_backoff_does_not_add_gets_and_success_clears_diagnostic(self):
        delays = []
        reader, connections = self.reader([
            [FakeResponse(502, b'{}')], [FakeResponse(503, b'{}')],
            [FakeResponse(200, b'{"fresh":true}')],
        ], sleep=delays.append)
        outer = []
        with reader:
            self.assertEqual(retry_get(reader, "/actions/runs/1", sleep=outer.append),
                             {"fresh": True})
            self.assertIsNone(reader.gateway_diagnostic)
        self.assertEqual(delays, [2.0, 4.0])
        self.assertEqual(outer, [0.25, 0.5])
        self.assertEqual(len(connections), 3)
        self.assertTrue(all(c.requests == [("GET", "/repos/ngluonghoa/MFX/actions/runs/1")]
                            and c.closed for c in connections))

    def test_gateway_exhaustion_reports_safe_endpoint_without_body_or_query(self):
        delays = []
        reader, connections = self.reader([
            [FakeResponse(502, b'private payload')],
            [FakeResponse(502, b'private payload')],
            [FakeResponse(504, b'private payload')],
        ], sleep=delays.append)
        with reader:
            with self.assertRaisesRegex(ValueError, "^CEP002_GITHUB_HTTP_504$"):
                retry_get(reader, "/pulls/123?untrusted=private-query",
                          sleep=lambda delay: None)
        self.assertEqual(reader.gateway_diagnostic, {
            "endpoint": "/pulls/123", "http_status": 504, "consecutive_attempts": 3,
        })
        self.assertEqual(delays, [2.0, 4.0])
        self.assertEqual(len(connections), 3)
        self.assertTrue(all(c.closed for c in connections))

    def test_gateway_diagnostic_redacts_unknown_route_and_resets_on_different_path(self):
        delays = []
        reader, connections = self.reader([
            [FakeResponse(502, b'private payload')], [FakeResponse(403, b'{}')],
        ], sleep=delays.append)
        with reader:
            with self.assertRaisesRegex(ValueError, "CEP002_GITHUB_HTTP_502"):
                reader("/unexpected/private-path")
            self.assertEqual(reader.gateway_diagnostic, {
                "endpoint": "UNKNOWN", "http_status": 502, "consecutive_attempts": 1,
            })
            with self.assertRaisesRegex(ValueError, "CEP002_GITHUB_HTTP_403"):
                retry_get(reader, "/pulls/1", sleep=lambda delay: None)
            self.assertIsNone(reader.gateway_diagnostic)
        self.assertEqual(delays, [])
        self.assertEqual(len(connections), 2)

    def test_runtime_emits_gateway_diagnostic_without_acceptance_or_payload(self):
        from contextlib import redirect_stdout
        from io import StringIO
        import json
        from unittest.mock import patch
        from tools.mfx_cep002_runtime import main

        reader, _ = self.reader([
            [FakeResponse(502, b'private-body')], [FakeResponse(502, b'private-body')],
            [FakeResponse(502, b'private-body')],
        ])
        output = StringIO()

        def failed_audit(get, issue):
            self.assertEqual(issue, 304)
            return retry_get(get, "/issues/304/comments?secret=private-query",
                             sleep=lambda delay: None)

        with patch("sys.argv", ["runtime", "--issue", "304"]), \
                patch("tools.mfx_cep002_runtime.runtime_reader",
                      return_value=(reader, "PINNED_PERSISTENT_GET")), \
                patch("tools.mfx_cep002_runtime.audit_with_reader",
                      side_effect=failed_audit), redirect_stdout(output):
            self.assertEqual(main(), 2)
        self.assertNotIn("private", output.getvalue())
        self.assertEqual(json.loads(output.getvalue()), {
            "bcg": "UNVERIFIED", "turn_gate": "UNVERIFIED", "pre_end": "NOT_MET",
            "error": "CEP002_GITHUB_HTTP_502",
            "runtime_gateway_diagnostic": {
                "endpoint": "/issues/304/comments", "http_status": 502,
                "consecutive_attempts": 3,
            },
        })
