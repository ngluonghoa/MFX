"""Gateway and GitHub transport tests with deterministic fake destinations."""
import base64
import unittest
from tools.mfx_writer_controller import Controller, State
from tools.mfx_writer_gateway import MutationGateway
from tools.mfx_writer_github_api import GitHubControlAPI, GitHubRequest
from tools.mfx_writer_gitref import PATH, REF
from test_mfx_writer_controller import MemoryStore


class GatewayTests(unittest.TestCase):
    def setUp(self):
        self.store = MemoryStore()
        self.now = 100
        self.controller = Controller(self.store, lambda: self.now)
        self.fence = self.controller.acquire("MFX-test", "turn-a", 20)
        self.gateway = MutationGateway(self.controller)

    def test_reserve_then_mutate_then_verify_then_clear(self):
        order = []
        def mutate():
            self.assertEqual(self.store.state.pending, "op")
            order.append("mutate")
            return "sha"
        def verify(result):
            self.assertEqual(self.store.state.pending, "op")
            order.append("verify")
            return "verified "+result
        self.assertEqual(self.gateway.execute(self.fence, "merge", "op", "a"*64, mutate, verify), "sha")
        self.assertEqual(order, ["mutate", "verify"])
        self.assertIsNone(self.store.state.pending)

    def test_timeout_preserves_reservation_no_retries(self):
        count = []
        def mutate():
            count.append(1)
            raise TimeoutError("unknown outcome")
        with self.assertRaises(TimeoutError):
            self.gateway.execute(self.fence, "receipt", "op", "a"*64, mutate, str)
        with self.assertRaisesRegex(ValueError, "IN_FLIGHT"):
            self.gateway.execute(self.fence, "receipt", "op2", "a"*64, mutate, str)
        self.assertEqual(count, [1])

    def test_missing_readback_preserves_reservation(self):
        with self.assertRaisesRegex(ValueError, "READBACK"):
            self.gateway.execute(self.fence, "handoff", "op", "a"*64, lambda: "revision", lambda _: "")
        self.assertEqual(self.store.state.pending, "op")

    def test_old_fence_never_reaches_destination(self):
        b = self.controller.handover(self.fence, "turn-b", 20, "verified")
        called = []
        with self.assertRaisesRegex(ValueError, "FENCED"):
            self.gateway.execute(self.fence, "merge", "op", "a"*64, lambda: called.append(1), str)
        self.assertEqual(called, [])
        self.assertEqual(b.owner, "turn-b")


class GitHubAPITests(unittest.TestCase):
    def setUp(self):
        self.old = "a"*40
        self.child = "b"*40
        self.tree = "c"*40
        self.raw = State("MFX-test").encode()
        self.calls = []
        self.head = self.old
        self.patch_status = 200
        self.api = GitHubControlAPI(self.request)

    def request(self, method, path, body):
        self.calls.append((method, path, body))
        if path == "/git/ref/heads/"+REF:
            return 200, {"ref": "refs/heads/"+REF,
                         "object": {"type": "commit", "sha": self.head}}
        if path.startswith("/contents/"):
            return 200, {"type": "file", "path": PATH, "encoding": "base64",
                         "content": base64.b64encode(self.raw.encode()).decode()}
        if path == "/git/trees":
            self.raw = body["tree"][0]["content"]
            return 201, {"sha": self.tree}
        if path in ("/git/commits", "/git/commits/"+self.child):
            return (201 if method == "POST" else 200), {
                "sha": self.child, "tree": {"sha": self.tree}, "parents": [{"sha": self.old}]}
        if path == "/git/refs/heads/"+REF:
            if self.patch_status != 200:
                self.head = "d"*40
                return self.patch_status, {}
            self.head = body["sha"]
            return 200, {"ref": "refs/heads/"+REF, "object": {"sha": self.head}}
        raise AssertionError(path)

    def test_transport_binds_exact_ref_and_never_force(self):
        fence = Controller(self.api.store(), lambda: 100).acquire("MFX-test", "turn-a", 20)
        self.assertEqual(fence.epoch, 1)
        self.assertIn(("PATCH", "/git/refs/heads/"+REF,
                       {"sha": self.child, "force": False}), self.calls)
        self.assertIn(("GET", "/contents/"+PATH+"?ref="+self.child, None), self.calls)

    def test_rejects_wrong_ref_and_force(self):
        for ref, force in (("main", False), (REF, True)):
            with self.assertRaisesRegex(ValueError, "UPDATE_SCOPE"):
                self.api.advance_ref(ref, self.old, self.child, force)
        self.assertEqual(self.calls, [])

    def test_conflict_requires_changed_ref_readback(self):
        self.patch_status = 422
        self.assertFalse(self.api.advance_ref(REF, self.old, self.child, False))

    def test_wrong_parent_rejected_before_patch(self):
        with self.assertRaisesRegex(ValueError, "DIRECT_CHILD"):
            self.api.advance_ref(REF, "e"*40, self.child, False)
        self.assertFalse(any(method == "PATCH" for method, _, _ in self.calls))


class RequestScopeTests(unittest.TestCase):
    def test_rejects_non_control_endpoints_without_network(self):
        request = GitHubRequest("synthetic-placeholder")
        for method, path, body in (("PATCH", "/git/refs/heads/main", {"sha": "a"*40, "force": False}),
                                   ("PATCH", "/git/refs/heads/"+REF, {"sha": "a"*40, "force": True}),
                                   ("POST", "/issues/304/comments", {}),
                                   ("GET", "/contents/"+PATH+"?ref=main", None)):
            with self.assertRaisesRegex(ValueError, "HTTP_SCOPE"):
                request(method, path, body)
