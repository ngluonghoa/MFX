"""MFX foreground writer coordination. No scheduler, trade, or release authority.

A durable operation reservation survives crashes. Expiration never transfers
ownership. The transport must provide linearizable compare-and-swap.
"""
from dataclasses import asdict, dataclass, replace
import json
import re
from typing import Callable, Protocol

IDENTITY = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,79}")
OPERATIONS = frozenset({"branch", "commit", "pr", "merge", "handoff", "receipt",
                        "turn_start", "turn_end", "governance"})
SCHEMA = "MFX_WRITER_V1"
MIGRATION_OWNER = "MFX36-legacy-migration-hold"
DIGEST = re.compile(r"[0-9a-f]{64}")


def valid_digest(value):
    return isinstance(value, str) and DIGEST.fullmatch(value) is not None


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def valid_id(value):
    return isinstance(value, str) and IDENTITY.fullmatch(value) is not None


@dataclass(frozen=True)
class State:
    batch: str
    epoch: int = 0
    owner: str | None = None
    deadline: int = 0
    pending: str | None = None
    operation: str | None = None
    pending_digest: str | None = None
    last_operation: str | None = None
    used_operations: tuple[str, ...] = ()
    sequence: int = 0
    evidence: str = "bootstrap"

    def __post_init__(self):
        require(valid_id(self.batch) and type(self.epoch) is int and self.epoch >= 0,
                "WRITER_STATE")
        require(type(self.sequence) is int and self.sequence >= 0
                and type(self.deadline) is int and self.deadline >= 0, "WRITER_SEQUENCE")
        require((self.owner is None and self.deadline == 0 and self.pending is None)
                or (valid_id(self.owner) and self.epoch > 0 and self.deadline > 0),
                "WRITER_OWNER")
        require((self.pending is None and self.operation is None and self.pending_digest is None)
                or (valid_id(self.pending) and self.operation in OPERATIONS
                    and valid_digest(self.pending_digest)),
                "WRITER_PENDING")
        require(isinstance(self.used_operations, tuple)
                and all(valid_id(op) for op in self.used_operations)
                and len(set(self.used_operations)) == len(self.used_operations)
                and self.pending not in self.used_operations
                and self.last_operation == (self.used_operations[-1] if self.used_operations else None),
                "WRITER_OPERATION_HISTORY")
        require(isinstance(self.evidence, str) and bool(self.evidence.strip()),
                "WRITER_EVIDENCE")
        if self.owner == MIGRATION_OWNER:
            require(self.batch == "MFX-P299-001" and self.epoch == 1 and self.deadline == 1
                    and self.sequence == 0 and self.pending is None and not self.used_operations
                    and self.evidence.startswith("MIGRATION_HOLD;"), "WRITER_MIGRATION_STATE")

    def encode(self):
        return json.dumps({"schema": SCHEMA, **asdict(self)}, sort_keys=True) + "\n"

    @classmethod
    def decode(cls, raw):
        def unique(pairs):
            result = {}
            for key, value in pairs:
                require(key not in result, "WRITER_DUPLICATE_FIELD")
                result[key] = value
            return result
        data = json.loads(raw, object_pairs_hook=unique)
        require(isinstance(data, dict) and data.pop("schema", None) == SCHEMA,
                "WRITER_SCHEMA")
        require(set(data) == set(cls.__dataclass_fields__), "WRITER_FIELDS")
        require(isinstance(data["used_operations"], list), "WRITER_OPERATION_HISTORY")
        data["used_operations"] = tuple(data["used_operations"])
        return cls(**data)


@dataclass(frozen=True)
class Fence:
    batch: str
    owner: str
    epoch: int


class Store(Protocol):
    def read(self) -> tuple[str, State]: ...
    def cas(self, expected: str, state: State) -> bool: ...


class Controller:
    """Cooperative lock; only a credential-isolated gateway can enforce all writes."""

    def __init__(self, store: Store, clock: Callable[[], int]):
        self.store = store
        self.clock = clock

    def _change(self, revision, old, **changes):
        new = replace(old, sequence=old.sequence + 1, **changes)
        require(self.store.cas(revision, new), "WRITER_CAS_CONFLICT")
        return new

    def _owned(self, state, fence, live=False):
        require(state.owner != MIGRATION_OWNER, "WRITER_MIGRATION_HOLD")
        require(isinstance(fence, Fence)
                and (state.batch, state.owner, state.epoch)
                == (fence.batch, fence.owner, fence.epoch), "WRITER_FENCED")
        if live:
            require(self.clock() < state.deadline, "WRITER_EXPIRED")

    def acquire(self, batch, owner, ttl):
        revision, state = self.store.read()
        require(state.batch == batch and valid_id(owner) and owner != MIGRATION_OWNER, "WRITER_SCOPE")
        require(state.owner is None and state.pending is None, "WRITER_BUSY")
        require(type(ttl) is int and 1 <= ttl <= 3600, "WRITER_TTL")
        new = self._change(revision, state, owner=owner, epoch=state.epoch+1,
                           deadline=self.clock()+ttl, evidence="acquire")
        return Fence(new.batch, owner, new.epoch)

    def renew(self, fence, ttl):
        revision, state = self.store.read()
        self._owned(state, fence, live=True)
        require(type(ttl) is int and 1 <= ttl <= 3600, "WRITER_TTL")
        self._change(revision, state, deadline=self.clock()+ttl, evidence="renew")

    def begin(self, fence, kind, op_id, intent_digest):
        revision, state = self.store.read()
        self._owned(state, fence, live=True)
        require(state.pending is None, "WRITER_IN_FLIGHT")
        require(kind in OPERATIONS and valid_id(op_id) and op_id not in state.used_operations
                and valid_digest(intent_digest),
                "WRITER_OPERATION")
        self._change(revision, state, pending=op_id, operation=kind, pending_digest=intent_digest, evidence="begin")

    def finish(self, fence, op_id, intent_digest, evidence):
        revision, state = self.store.read()
        self._owned(state, fence)
        require(state.pending == op_id and valid_id(op_id)
                and state.pending_digest == intent_digest, "WRITER_WRONG_OPERATION")
        require(isinstance(evidence, str) and bool(evidence.strip()), "WRITER_READBACK")
        self._change(revision, state, pending=None, operation=None, pending_digest=None,
                     last_operation=op_id, used_operations=state.used_operations+(op_id,), evidence=evidence)

    def release(self, fence, evidence):
        revision, state = self.store.read()
        self._owned(state, fence)
        require(state.pending is None, "WRITER_IN_FLIGHT")
        require(isinstance(evidence, str) and bool(evidence.strip()), "WRITER_READBACK")
        self._change(revision, state, owner=None, deadline=0, evidence=evidence)

    def handover(self, fence, new_owner, ttl, evidence):
        revision, state = self.store.read()
        self._owned(state, fence, live=True)
        require(state.pending is None, "WRITER_IN_FLIGHT")
        require(valid_id(new_owner) and new_owner not in (state.owner, MIGRATION_OWNER)
                and type(ttl) is int and 1 <= ttl <= 3600, "WRITER_HANDOVER")
        require(isinstance(evidence, str) and bool(evidence.strip()), "WRITER_READBACK")
        new = self._change(revision, state, owner=new_owner, epoch=state.epoch+1,
                           deadline=self.clock()+ttl, evidence=evidence)
        return Fence(new.batch, new_owner, new.epoch)

    def transfer_migration_hold(self, expected_revision, new_owner, ttl,
                                quiescence_evidence, reconciliation_evidence):
        """One-time atomic transfer to a reconciliation writer, never automatic.

        Quiescence evidence is an operator attestation, not inferred from CI.
        The new writer must reconcile the inherited open ledger turn before
        starting a functional checkpoint. No transient unowned state.
        """
        revision, state = self.store.read()
        require(revision == expected_revision and state.owner == MIGRATION_OWNER,
                "WRITER_MIGRATION_HOLD")
        require(valid_id(new_owner) and new_owner != MIGRATION_OWNER
                and type(ttl) is int and 1 <= ttl <= 3600, "WRITER_HANDOVER")
        require(all(isinstance(x, str) and bool(x.strip())
                    for x in (quiescence_evidence, reconciliation_evidence)),
                "WRITER_RECOVERY_EVIDENCE")
        new = self._change(revision, state, owner=new_owner, epoch=state.epoch+1,
                           deadline=self.clock()+ttl,
                           evidence="LEGACY_QUIESCENCE: "+quiescence_evidence
                           +" | RECONCILIATION_REQUIRED: "+reconciliation_evidence)
        return Fence(new.batch, new_owner, new.epoch)

    def recover(self, fence, quiescence_evidence, reconciliation_evidence):
        """Operator-attested recovery ONLY after independent quiescence/readback.

        A timeout, missing heartbeat, or absent CI does not prove quiescence.
        Callers must not infer it from this method. No automatic takeover.
        """
        revision, state = self.store.read()
        self._owned(state, fence)
        require(self.clock() >= state.deadline, "WRITER_NOT_EXPIRED")
        require(all(isinstance(x, str) and bool(x.strip())
                    for x in (quiescence_evidence, reconciliation_evidence)),
                "WRITER_RECOVERY_EVIDENCE")
        self._change(revision, state, owner=None, deadline=0, pending=None,
                     operation=None, pending_digest=None, last_operation=state.pending or state.last_operation,
                     used_operations=state.used_operations+((state.pending,) if state.pending else ()),
                     evidence="QUIESCENCE: "+quiescence_evidence+" | RECONCILED: "+reconciliation_evidence)
