"""Bound destination routing for foreground writer mutations.

The credential-owning host binds handlers at initialization. Clients cannot
supply callables or choose URLs. This is not a deployed authenticated service.
"""
from dataclasses import dataclass
from hashlib import sha256
import json
from types import MappingProxyType
from tools.mfx_writer_controller import Controller, OPERATIONS, require, valid_id
from tools.mfx_writer_admission import REPO, HANDOFF, LEDGER
from tools.mfx_writer_gitref import SHA


def canonical(data):
    return json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
                      allow_nan=False)


def valid_sha(value):
    return isinstance(value, str) and SHA.fullmatch(value) is not None


def positive(value):
    return type(value) is int and value > 0


FIELDS = MappingProxyType({
    "merge": frozenset({"pr", "head", "base", "pr_run"}),
    "handoff": frozenset({"revision", "tab", "text"}),
    "receipt": frozenset({"batch_id", "record"}),
    "turn_start": frozenset({"batch_id", "turn_id", "start_completed", "remaining_scope", "scope_ref"}),
    "turn_end": frozenset({"batch_id", "turn_id", "completed_in_turn", "batch_completed",
                           "turn_target", "reason", "next_checkpoint", "scope_exhausted"}),
})


@dataclass(frozen=True)
class Intent:
    kind: str
    op_id: str
    target: str
    canonical_payload: str

    @classmethod
    def build(cls, kind, op_id, payload):
        require(kind in FIELDS, "WRITER_ROUTE_UNBOUND")
        target = REPO+"/main" if kind == "merge" else HANDOFF if kind == "handoff" else REPO+"/issues/"+str(LEDGER)
        return cls(kind, op_id, target, canonical(payload))

    def __post_init__(self):
        require(self.kind in FIELDS and valid_id(self.op_id), "WRITER_ROUTE_UNBOUND")
        expected = REPO+"/main" if self.kind == "merge" else HANDOFF if self.kind == "handoff" else REPO+"/issues/"+str(LEDGER)
        require(self.target == expected, "WRITER_TARGET")
        data = json.loads(self.canonical_payload)
        require(isinstance(data, dict) and set(data) == FIELDS[self.kind]
                and canonical(data) == self.canonical_payload, "WRITER_PAYLOAD")
        if self.kind == "merge":
            require(all(positive(data[k]) for k in ("pr", "pr_run"))
                    and valid_sha(data["head"]) and valid_sha(data["base"]), "WRITER_MERGE")
        elif self.kind == "handoff":
            require(data["tab"] == "t.0" and all(isinstance(data[k], str) and bool(data[k].strip())
                    for k in ("revision", "text")), "WRITER_HANDOFF")
        else:
            require(valid_id(data["batch_id"]), "WRITER_BATCH")
            if self.kind == "receipt":
                from tools.mfx_cep002_batch import RECORD_FIELDS
                r = data["record"]
                require(isinstance(r, dict) and set(r) == RECORD_FIELDS
                        and all(positive(r[k]) for k in ("checkpoint", "pr", "pr_run", "main_run"))
                        and r["pr_run"] != r["main_run"] and valid_sha(r["merge"])
                        and isinstance(r["handoff_receipt"], str)
                        and bool(r["handoff_receipt"].strip()), "WRITER_RECEIPT")
            else:
                require(valid_id(data["turn_id"]), "WRITER_TURN")

    @property
    def digest(self):
        return sha256(canonical({"kind": self.kind, "op_id": self.op_id,
                                  "target": self.target, "payload": self.canonical_payload}).encode()).hexdigest()

    def payload(self):
        return json.loads(self.canonical_payload)


class BoundGateway:
    """Only fixed, host-supplied handlers are invoked; unbound writes fail closed."""

    def __init__(self, controller: Controller, routes, admission):
        require(set(routes) <= set(FIELDS) <= OPERATIONS, "WRITER_ROUTES")
        require(all(isinstance(v, tuple) and len(v) == 2 and all(callable(f) for f in v)
                    for v in routes.values()), "WRITER_HANDLERS")
        require(callable(admission), "WRITER_ADMISSION")
        self.controller = controller
        self.routes = MappingProxyType(dict(routes))
        self.admission = admission

    def execute(self, fence, intent):
        require(isinstance(intent, Intent) and intent.kind in self.routes, "WRITER_ROUTE_UNBOUND")
        payload = intent.payload()
        if intent.kind in ("receipt", "turn_start", "turn_end"):
            require(payload["batch_id"] == fence.batch, "WRITER_BATCH")
        if intent.kind in ("turn_start", "turn_end"):
            require(payload["turn_id"] == fence.owner, "WRITER_TURN")
        # Admission is a trusted host control, NOT a user-provided boolean.
        require(self.admission(fence, intent) is True, "WRITER_ADMISSION_DENIED")
        mutate, readback = self.routes[intent.kind]
        self.controller.begin(fence, intent.kind, intent.op_id, intent.digest)
        result = mutate(intent.target, payload)
        evidence = readback(intent.target, intent.payload(), result)
        require(isinstance(evidence, str) and bool(evidence.strip()), "WRITER_READBACK")
        self.controller.finish(fence, intent.op_id, intent.digest, evidence)
        return result
