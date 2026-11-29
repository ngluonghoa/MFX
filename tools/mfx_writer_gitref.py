"""GitHub append-only writer control ref adapter.

Transport is injected: no credentials or network calls in this module.
CAS uses a direct-child commit and a non-forced ref advance; competing sibling
commits cannot both become the ref head. Never use force or delete the ref.
"""
import re
from typing import Callable
from tools.mfx_writer_controller import State, require

REPO = "ngluonghoa/MFX"
REF = "mfx-writer-control-v1"
PATH = "mfx-writer-state.json"
SHA = re.compile(r"[0-9a-f]{40}")


class GitRefStore:
    def __init__(self, get: Callable, create_tree: Callable,
                 create_commit: Callable, advance_ref: Callable):
        self.get = get
        self.create_tree = create_tree
        self.create_commit = create_commit
        self.advance_ref = advance_ref

    def read(self):
        head = self.get("ref", REF)
        require(isinstance(head, str) and SHA.fullmatch(head), "WRITER_REF")
        raw = self.get("file", head, PATH)
        state = State.decode(raw)
        # Immutable SHA read followed by live ref read, fail on movement.
        require(self.get("ref", REF) == head, "WRITER_REF_CHANGED")
        return head, state

    def cas(self, expected, state):
        require(isinstance(expected, str) and SHA.fullmatch(expected), "WRITER_REF")
        head, old = self.read()
        if head != expected:
            return False
        require(state.batch == old.batch and state.sequence == old.sequence+1,
                "WRITER_STATE_TRANSITION")
        tree = self.create_tree(PATH, state.encode())
        require(isinstance(tree, str) and SHA.fullmatch(tree), "WRITER_TREE")
        child = self.create_commit(tree, expected)
        require(isinstance(child, str) and SHA.fullmatch(child), "WRITER_COMMIT")
        # The transport MUST reject concurrent ref updates, never retry blindly.
        changed = self.advance_ref(REF, expected, child, False)
        if changed is not True:
            return False
        actual, observed = self.read()
        require(actual == child and observed == state, "WRITER_CAS_READBACK")
        return True
