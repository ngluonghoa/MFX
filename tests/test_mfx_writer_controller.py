"""Deterministic race, expiry, handover and recovery regressions."""
import unittest
from dataclasses import replace
from tools.mfx_writer_controller import Controller, Fence, State, MIGRATION_OWNER
from tools.mfx_writer_gitref import GitRefStore


class MemoryStore:
    def __init__(self):
        self.rev = 0
        self.state = State("MFX-test")
        self.before_cas = None

    def read(self):
        return str(self.rev), self.state

    def cas(self, expected, state):
        if self.before_cas:
            action, self.before_cas = self.before_cas, None
            action()
        if expected != str(self.rev):
            return False
        self.rev += 1
        self.state = state
        return True


class WriterTests(unittest.TestCase):
    def setUp(self):
        self.store = MemoryStore()
        self.now = 100
        self.c = Controller(self.store, lambda: self.now)

    def acquire(self):
        return self.c.acquire("MFX-test", "turn-a", 20)

    def test_state_strict_roundtrip(self):
        s = State("MFX-test")
        self.assertEqual(State.decode(s.encode()), s)
        with self.assertRaises(ValueError):
            State.decode(s.encode().replace('"epoch": 0', '"epoch": 0, "epoch": 0'))
        with self.assertRaises(ValueError):
            replace(s, pending="op", operation="merge")

    def test_acquire_race_has_one_winner(self):
        self.store.before_cas = lambda: self.c.acquire("MFX-test", "turn-b", 20)
        with self.assertRaisesRegex(ValueError, "CAS_CONFLICT"):
            self.acquire()
        self.assertEqual(self.store.state.owner, "turn-b")

    def test_second_writer_is_busy(self):
        self.acquire()
        with self.assertRaisesRegex(ValueError, "BUSY"):
            self.c.acquire("MFX-test", "turn-b", 20)

    def test_expiry_is_not_takeover(self):
        a = self.acquire()
        self.now = 120
        with self.assertRaisesRegex(ValueError, "EXPIRED"):
            self.c.begin(a, "merge", "op-a", "a"*64)
        with self.assertRaisesRegex(ValueError, "BUSY"):
            self.c.acquire("MFX-test", "turn-b", 20)

    def test_pending_blocks_handover_release_and_other_operation(self):
        a = self.acquire()
        self.c.begin(a, "handoff", "op-a", "a"*64)
        for f in (lambda: self.c.release(a, "readback"),
                  lambda: self.c.handover(a, "turn-b", 20, "readback"),
                  lambda: self.c.begin(a, "receipt", "op-b", "a"*64)):
            with self.assertRaisesRegex(ValueError, "IN_FLIGHT"):
                f()

    def test_completed_operation_needs_readback(self):
        a = self.acquire()
        self.c.begin(a, "receipt", "op-a", "a"*64)
        with self.assertRaisesRegex(ValueError, "READBACK"):
            self.c.finish(a, "op-a", "a"*64, "")
        with self.assertRaisesRegex(ValueError, "WRONG_OPERATION"):
            self.c.finish(a, "op-b", "a"*64, "readback")
        self.c.finish(a, "op-a", "a"*64, "receipt verified")
        with self.assertRaisesRegex(ValueError, "OPERATION"):
            self.c.begin(a, "receipt", "op-a", "a"*64)

    def test_replay_of_any_prior_operation_rejected_after_handover(self):
        a = self.acquire()
        for op in ("op-a", "op-b"):
            self.c.begin(a, "receipt", op, "a"*64)
            self.c.finish(a, op, "a"*64, "verified")
        b = self.c.handover(a, "turn-b", 20, "readback")
        with self.assertRaisesRegex(ValueError, "WRITER_OPERATION"):
            self.c.begin(b, "receipt", "op-a", "a"*64)
        self.assertEqual(State.decode(self.store.state.encode()), self.store.state)

    def test_handover_fences_old_epoch(self):
        a = self.acquire()
        b = self.c.handover(a, "turn-b", 20, "ledger/main verified")
        self.assertEqual(b.epoch, a.epoch+1)
        for f in (lambda: self.c.begin(a, "merge", "op-a", "a"*64),
                  lambda: self.c.renew(a, 20), lambda: self.c.release(a, "old")):
            with self.assertRaisesRegex(ValueError, "FENCED"):
                f()
        self.c.begin(b, "merge", "op-b", "a"*64)

    def test_recovery_needs_expiry_and_two_attestations(self):
        a = self.acquire()
        self.c.begin(a, "merge", "op-a", "a"*64)
        with self.assertRaisesRegex(ValueError, "NOT_EXPIRED"):
            self.c.recover(a, "old stopped", "merge verified")
        self.now = 120
        with self.assertRaisesRegex(ValueError, "RECOVERY_EVIDENCE"):
            self.c.recover(a, "", "merge verified")
        self.assertEqual(self.store.state.pending, "op-a")
        self.c.recover(a, "old stopped", "merge and ledger reconciled")
        b = self.c.acquire("MFX-test", "turn-b", 20)
        self.assertGreater(b.epoch, a.epoch)

    def test_begin_and_handover_race(self):
        a = self.acquire()
        self.store.before_cas = lambda: self.c.handover(a, "turn-b", 20, "readback")
        with self.assertRaisesRegex(ValueError, "CAS_CONFLICT"):
            self.c.begin(a, "merge", "op-a", "a"*64)
        self.assertIsNone(self.store.state.pending)

    def test_finish_after_expiry_permits_safe_release(self):
        a = self.acquire()
        self.c.begin(a, "pr", "op-a", "a"*64)
        self.now = 121
        self.c.finish(a, "op-a", "a"*64, "PR verified")
        self.c.release(a, "final ledger verified")
        self.assertIsNone(self.store.state.owner)

    def test_release_reacquire_same_owner_fences_prior_generation(self):
        a = self.acquire()
        self.c.release(a, "final readback")
        b = self.acquire()
        self.assertGreater(b.epoch, a.epoch)
        with self.assertRaisesRegex(ValueError, "FENCED"):
            self.c.begin(a, "merge", "old", "a"*64)


class GitRefTests(unittest.TestCase):
    def test_adapter_uses_direct_parent_and_nonforce_cas(self):
        old = "a"*40
        child = "b"*40
        tree = "c"*40
        data = {old: State("MFX-test").encode()}
        current = [old]
        def get(kind, *args):
            return current[0] if kind == "ref" else data[args[0]]
        def create_tree(path, raw):
            self.assertEqual(path, "mfx-writer-state.json")
            data[child] = raw
            return tree
        def create_commit(t, parent):
            self.assertEqual((t, parent), (tree, old))
            return child
        def advance(ref, expected, candidate, force):
            self.assertEqual((ref, expected, candidate, force),
                             ("mfx-writer-control-v1", old, child, False))
            current[0] = candidate
            return True
        store = GitRefStore(get, create_tree, create_commit, advance)
        fence = Controller(store, lambda: 100).acquire("MFX-test", "turn-a", 20)
        self.assertEqual(fence.epoch, 1)
        self.assertFalse(store.cas(old, State("MFX-test", sequence=2)))

    def test_adapter_rejects_moving_ref(self):
        heads = iter(["a"*40, "b"*40])
        def get(kind, *args):
            return next(heads) if kind == "ref" else State("MFX-test").encode()
        store = GitRefStore(get, None, None, None)
        with self.assertRaisesRegex(ValueError, "REF_CHANGED"):
            store.read()


class MigrationHoldTests(unittest.TestCase):
    def setUp(self):
        self.store = MemoryStore()
        self.store.state = State("MFX-P299-001", epoch=1, owner=MIGRATION_OWNER,
                                 deadline=1, evidence="MIGRATION_HOLD; synthetic")
        self.c = Controller(self.store, lambda: 100)
        self.f = Fence("MFX-P299-001", MIGRATION_OWNER, 1)

    def test_hold_blocks_normal_entry_and_recovery(self):
        with self.assertRaisesRegex(ValueError, "BUSY"):
            self.c.acquire("MFX-P299-001", "new-turn", 20)
        for call in (lambda: self.c.release(self.f, "old stopped"),
                     lambda: self.c.recover(self.f, "old stopped", "verified"),
                     lambda: self.c.handover(self.f, "new-turn", 20, "verified"),
                     lambda: self.c.begin(self.f, "merge", "op", "a"*64)):
            with self.assertRaisesRegex(ValueError, "MIGRATION_HOLD"):
                call()
        self.assertEqual(self.store.rev, 0)

    def test_transfer_requires_exact_revision_and_attestations(self):
        for args in (("stale", "new-turn", 20, "old stopped", "verified"),
                     ("0", "new-turn", 20, "", "verified"),
                     ("0", MIGRATION_OWNER, 20, "old stopped", "verified")):
            with self.assertRaises(ValueError):
                self.c.transfer_migration_hold(*args)
        self.assertEqual(self.store.rev, 0)

    def test_atomic_transfer_without_unowned_window(self):
        new = self.c.transfer_migration_hold("0", "new-turn", 20,
                                              "operator stop confirmation", "ledger/main snapshot")
        self.assertEqual((new.batch, new.owner, new.epoch),
                         ("MFX-P299-001", "new-turn", 2))
        self.assertEqual(self.store.state.sequence, 1)
        self.assertEqual(self.store.state.deadline, 120)
        self.assertIn("RECONCILIATION_REQUIRED", self.store.state.evidence)
        with self.assertRaisesRegex(ValueError, "FENCED"):
            self.c.begin(self.f, "receipt", "op", "a"*64)

    def test_transfer_contenders_cannot_both_win(self):
        self.store.before_cas = lambda: self.c.transfer_migration_hold(
            "0", "turn-b", 20, "confirmed", "snapshot")
        with self.assertRaisesRegex(ValueError, "CAS_CONFLICT"):
            self.c.transfer_migration_hold("0", "turn-a", 20, "confirmed", "snapshot")
        self.assertEqual(self.store.state.owner, "turn-b")

    def test_reserved_sentinel_cannot_be_reacquired(self):
        self.store.state = State("MFX-P299-001")
        with self.assertRaisesRegex(ValueError, "SCOPE"):
            self.c.acquire("MFX-P299-001", MIGRATION_OWNER, 20)
