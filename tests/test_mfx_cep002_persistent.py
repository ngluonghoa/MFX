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
