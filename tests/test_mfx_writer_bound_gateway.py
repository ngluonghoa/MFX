"""Regression checks for binding, exact destination and fail-closed cutover."""
from dataclasses import replace
import unittest
from tools.mfx_writer_admission import Surface, SURFACES, assess
from tools.mfx_writer_bound_gateway import BoundGateway, Intent
from tools.mfx_writer_controller import Controller, State
from test_mfx_writer_controller import MemoryStore


class AdmissionTests(unittest.TestCase):
    def verified(self):
        return [Surface(n, "DENIED", "VERIFIED", "synthetic probe") for n in sorted(SURFACES)]

    def assess(self, rows, **overrides):
        flags = dict(distinct_gateway_identity=True, ref_protected=True,
                     old_writer_quiescence=True, ledger_reconciled=True,
                     integration_passed=True)
        flags.update(overrides)
        return assess(rows, **flags)

    def test_direct_allowed_blocks_cutover(self):
        rows = self.verified()
        rows[0] = replace(rows[0], direct="ALLOWED")
        r = self.assess(rows)
        self.assertEqual(r["status"], "NO_GO")
        self.assertIn(rows[0].name+":DIRECT_DENIAL_NOT_VERIFIED", r["blockers"])

    def test_unknown_and_missing_surfaces_fail(self):
        rows = self.verified()
        rows[0] = replace(rows[0], gateway="UNKNOWN")
        r = self.assess(rows[:-1])
        self.assertEqual(r["status"], "NO_GO")
        self.assertGreaterEqual(len(r["blockers"]), 3)

    def test_all_true_only_review_never_auto_activation(self):
        r = self.assess(self.verified())
        self.assertEqual(r["status"], "REVIEW_REQUIRED")
        self.assertFalse(r["may_activate_automatically"])

    def test_old_writer_quiescence_independent_of_ci(self):
        r = self.assess(self.verified(), old_writer_quiescence=False)
        self.assertIn("LEGACY_QUIESCENCE:NOT_VERIFIED", r["blockers"])

    def test_duplicates_and_truthy_attestations_rejected(self):
        rows = self.verified()
        with self.assertRaisesRegex(ValueError, "DUPLICATE"):
            self.assess(rows+[rows[0]])
        self.assertEqual(self.assess(rows, ref_protected="yes")["status"], "NO_GO")


class BoundTests(unittest.TestCase):
    def setUp(self):
        self.store = MemoryStore()
        self.c = Controller(self.store, lambda: 100)
        self.f = self.c.acquire("MFX-test", "turn-a", 20)
        self.calls = []
        self.intent = Intent.build("merge", "op-a", {"pr": 1, "head": "a"*40,
                                  "base": "b"*40, "pr_run": 2})

    def gateway(self, admit=True, verify=None):
        def mutate(target, payload):
            self.assertEqual(self.store.state.pending_digest, self.intent.digest)
            self.calls.append((target, payload))
            return "result"
        return BoundGateway(self.c, {"merge": (mutate, verify or (lambda *_: "verified"))},
                            lambda *_: admit)

    def test_exact_payload_and_digest(self):
        self.assertEqual(self.gateway().execute(self.f, self.intent), "result")
        self.assertEqual(self.calls, [(self.intent.target, self.intent.payload())])
        self.assertIsNone(self.store.state.pending_digest)
        self.assertIn("op-a", self.store.state.used_operations)

    def test_target_and_noncanonical_payload_rejected(self):
        for changes in ({"target": "ngluonghoa/MST/main"},
                        {"canonical_payload": self.intent.canonical_payload+" "}):
            with self.assertRaises(ValueError):
                replace(self.intent, **changes)

    def test_forged_callback_or_unbound_kind_not_supported(self):
        with self.assertRaisesRegex(ValueError, "UNBOUND"):
            Intent.build("branch", "op-b", {})
        with self.assertRaisesRegex(ValueError, "ADMISSION_DENIED"):
            self.gateway(False).execute(self.f, self.intent)
        self.assertEqual(self.calls, [])
        self.assertIsNone(self.store.state.pending)

    def test_digest_binds_all_intent_fields(self):
        p = self.intent.payload()
        p["pr"] = 2
        other = Intent.build("merge", "op-a", p)
        self.assertNotEqual(self.intent.digest, other.digest)
        self.c.begin(self.f, "merge", "op-a", self.intent.digest)
        with self.assertRaisesRegex(ValueError, "WRONG_OPERATION"):
            self.c.finish(self.f, "op-a", other.digest, "different operation")
        self.assertEqual(State.decode(self.store.state.encode()), self.store.state)

    def test_missing_readback_keeps_digest_and_blocks_handover(self):
        with self.assertRaisesRegex(ValueError, "READBACK"):
            self.gateway(verify=lambda *_: "").execute(self.f, self.intent)
        self.assertEqual(self.store.state.pending_digest, self.intent.digest)
        with self.assertRaisesRegex(ValueError, "IN_FLIGHT"):
            self.c.handover(self.f, "turn-b", 20, "verified")

    def test_handoff_fixed_tab_and_merge_run_identity(self):
        with self.assertRaisesRegex(ValueError, "HANDOFF"):
            Intent.build("handoff", "op-b", {"revision": "rev", "tab": "t.1", "text": "text"})
        p = self.intent.payload()
        p["pr_run"] = 0
        with self.assertRaisesRegex(ValueError, "MERGE"):
            Intent.build("merge", "op-b", p)

    def test_exact_mfx_destinations_and_legacy_forex_rejection(self):
        intent = Intent.build("handoff", "op-mfx", {"revision": "rev", "tab": "t.0", "text": "text"})
        self.assertEqual(intent.target, "1WqLej9q0eN8MR_Nrx3oRqFg4ZFa7RkiabKsNdyy4C1k")
        with self.assertRaisesRegex(ValueError, "WRITER_TARGET"):
            replace(intent, target="1_F8yvAw5uBj25J5g7OUhhKyBgO2aO65qPtme4yHHgAE")
        self.assertEqual(self.intent.target, "ngluonghoa/MFX/main")
        turn = Intent.build("turn_start", "op-turn", {"batch_id": "MFX-P299-001", "turn_id": "turn-a", "start_completed": 14, "remaining_scope": None, "scope_ref": None})
        self.assertEqual(turn.target, "ngluonghoa/MFX/issues/304")
