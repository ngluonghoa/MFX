"""Remaining-entry owner-review preparation: qualitative slots, not approvals.

No numerical predicates are invented. No market/provider/Drive/broker I/O.
The 56 source-phase slots are not 56 numeric source-owner obligations.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from hashlib import sha256
import json
from typing import Any

from mfx_research.p035_owner_proposal_intake import (
    INTENTS, _SHA256, _keys, _safe_field, _same, _same_typed_receipt, _unique_pairs,
)

from mfx_research.p043_remaining_entry_source_gaps import (
    P029_BLOB, SOURCE_COMMIT, SOURCE_TREE,
    read_remaining_entry_gap_report, verify_remaining_entry_gap_report,
)

VERSION = "MFX_P381_REMAINING_ENTRY_QUALITATIVE_REVIEW_V1"


def _digest(value: object) -> str:
    return sha256(json.dumps(value, sort_keys=True, ensure_ascii=True,
                            separators=(",", ":")).encode("utf-8")).hexdigest()


@dataclass(frozen=True, slots=True)
class EntryPhaseReviewSlot:
    label: str
    mirror_label: str
    pair_id: str
    side: str
    phase: str
    source_scope: str
    source_paragraph_index: int | None
    source_context_sha256: str


@dataclass(frozen=True, slots=True)
class EntryPhaseInventory:
    version: str
    p029_source_git_blob: str
    inventory_sha256: str
    slots: tuple[EntryPhaseReviewSlot, ...]
    qualitative_phase_slots: int = 56
    original_source_anchored_slots: int = 52
    design_only_slots: int = 4
    original_b2s2_numeric_obligations_pending: int = 36
    approved_numeric_rules: int = 0
    action: str = "NO_SIGNAL"
    may_publish: bool = False
    may_trade: bool = False


def compile_entry_phase_inventory(report: object | None = None) -> EntryPhaseInventory:
    """Bind review identities and source context without exposing source text."""
    source = (read_remaining_entry_gap_report() if report is None
              else verify_remaining_entry_gap_report(report))
    slots = tuple(EntryPhaseReviewSlot(
        rule.label, rule.mirror_label, rule.pair_id, rule.side, phase.phase,
        phase.source_scope, phase.original_source_paragraph_index,
        _digest((rule.pair_qualitative_difference, rule.unresolved_source_topic,
                 phase.original_qualitative_description)),
    ) for rule in source.rules for phase in rule.phases)
    if (len(slots) != 56 or len({(s.label, s.phase) for s in slots}) != 56
            or sum(s.source_paragraph_index is not None for s in slots) != 52):
        raise ValueError("P381_EXACT_QUALITATIVE_SLOT_COVERAGE_REQUIRED")
    fingerprint = _digest({"version": VERSION, "p029_git_blob": P029_BLOB,
                           "source_commit": SOURCE_COMMIT, "source_tree": SOURCE_TREE,
                           "slots": [asdict(s) for s in slots]})
    return EntryPhaseInventory(VERSION, P029_BLOB, fingerprint, slots)

SCHEMA = "MFX_REMAINING_ENTRY_OWNER_REVIEW_PROPOSALS_V1"
SUBMISSION_MODE = "PUBLIC_SAFE_SUGGESTIONS_NOT_APPROVALS"


def compile_entry_review_template() -> dict[str, object]:
    """Empty proposal template pinned to the 56-slot source inventory."""
    inventory = compile_entry_phase_inventory()
    return {"schema": SCHEMA, "version": VERSION, "submission_mode": SUBMISSION_MODE,
            "source": {"original_forex_commit": SOURCE_COMMIT,
                       "original_forex_tree": SOURCE_TREE, "p029_git_blob": P029_BLOB,
                       "inventory_sha256": inventory.inventory_sha256},
            "proposal_rows": []}

MAX_REVIEW_BYTES = 65536
MAX_REVIEW_ROWS = 56


def _validate_review_envelope(data: object) -> list[Any]:
    expected = compile_entry_review_template()
    root = _keys(data, frozenset(expected), "remaining-entry envelope")
    for name in ("schema", "version", "submission_mode"):
        _same(root[name], expected[name], name)
    source = _keys(root["source"], frozenset(expected["source"]), "remaining-entry source")
    for name, value in expected["source"].items():
        _same(source[name], value, name)
    rows = root["proposal_rows"]
    if type(rows) is not list or len(rows) > MAX_REVIEW_ROWS:
        raise ValueError("P383_BOUNDED_PROPOSALS_LIST_REQUIRED")
    return rows


def decode_entry_review_envelope(raw: bytes) -> dict[str, Any]:
    """Decode only a bounded, source-bound envelope; no row acceptance."""
    if type(raw) is not bytes or not raw or len(raw) > MAX_REVIEW_BYTES:
        raise ValueError("P383_BOUNDED_JSON_BYTES_REQUIRED")
    data = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_pairs)
    _validate_review_envelope(data)
    return data

PROPOSAL_KEYS = frozenset((
    "label", "phase", "source_scope", "source_paragraph_index",
    "source_context_sha256", "review_intent", "formula", "units",
    "causal_asof_notes", "evidence_sha256", "rationale",
))


def _review_anchor(obj: object, valid: dict[tuple[str, str], EntryPhaseReviewSlot]
                   ) -> tuple[EntryPhaseReviewSlot, dict[str, Any]]:
    row = _keys(obj, PROPOSAL_KEYS, "remaining-entry proposal")
    label, phase = row["label"], row["phase"]
    if type(label) is not str or type(phase) is not str:
        raise ValueError("P384_TYPED_LABEL_AND_PHASE_REQUIRED")
    slot = valid.get((label, phase))
    if slot is None:
        raise ValueError("P384_UNKNOWN_REMAINING_ENTRY_PHASE")
    for name in ("source_scope", "source_paragraph_index", "source_context_sha256"):
        _same(row[name], getattr(slot, name), name)
    return slot, row


def _anchor_proposals(rows: list[Any], inventory: EntryPhaseInventory
                      ) -> tuple[tuple[EntryPhaseReviewSlot, dict[str, Any]], ...]:
    valid = {(slot.label, slot.phase): slot for slot in inventory.slots}
    seen: set[tuple[str, str]] = set()
    result = []
    for row in rows:
        slot, parsed = _review_anchor(row, valid)
        key = (slot.label, slot.phase)
        if key in seen:
            raise ValueError("P384_DUPLICATE_REMAINING_ENTRY_PHASE")
        seen.add(key)
        result.append((slot, parsed))
    return tuple(result)

def _review_text_payload(row: dict[str, Any]) -> tuple:
    intent = row["review_intent"]
    if type(intent) is not str or intent not in INTENTS:
        raise ValueError("P385_UNAPPROVED_REVIEW_INTENT_REQUIRED")
    is_formula = intent == "PROPOSE_FORMULA"
    payload = tuple(_safe_field(row[name], name, required=is_formula)
                    for name in ("formula", "units", "causal_asof_notes"))
    if not is_formula and any(value is not None for value in payload):
        raise ValueError("P385_NONFORMULA_SUGGESTION_CANNOT_CARRY_FORMULA")
    rationale = _safe_field(row["rationale"], "rationale", required=not is_formula)
    return (intent, *payload, rationale)

@dataclass(frozen=True, slots=True)
class EntryReviewProposal:
    review_intent: str
    formula: str | None
    units: str | None
    causal_asof_notes: str | None
    evidence_sha256: str | None
    rationale: str | None


def _review_evidence(row: dict[str, Any], intent: str) -> str | None:
    digest = row["evidence_sha256"]
    if intent == "PROPOSE_FORMULA":
        if type(digest) is not str or not _SHA256.fullmatch(digest):
            raise ValueError("P386_CANONICAL_UNVERIFIED_EVIDENCE_DIGEST_REQUIRED")
    elif digest is not None:
        raise ValueError("P386_NONFORMULA_SUGGESTION_CANNOT_CLAIM_EVIDENCE")
    return digest


def _parse_entry_payload(row: dict[str, Any]) -> EntryReviewProposal:
    intent, formula, units, causal, rationale = _review_text_payload(row)
    return EntryReviewProposal(intent, formula, units, causal,
                               _review_evidence(row, intent), rationale)

@dataclass(frozen=True, slots=True)
class EntryReviewLine:
    slot: EntryPhaseReviewSlot
    proposal: EntryReviewProposal | None
    source_numeric_approved: bool = False


@dataclass(frozen=True, slots=True)
class EntryReviewReceipt:
    version: str
    inventory_sha256: str
    receipt_sha256: str
    rows: tuple[EntryReviewLine, ...]
    proposals_count: int
    awaiting_proposal_slots: int
    approved_numeric_rules: int = 0
    original_b2s2_numeric_obligations_pending: int = 36
    action: str = "NO_SIGNAL"
    release_ready: bool = False


def compile_entry_review_receipt(data: object) -> EntryReviewReceipt:
    """Join proposed text to all canonical source-phase slots without approval."""
    raw = _validate_review_envelope(data)
    inventory = compile_entry_phase_inventory()
    anchored = _anchor_proposals(raw, inventory)
    by_key = {(slot.label, slot.phase): _parse_entry_payload(row)
              for slot, row in anchored}
    lines = tuple(EntryReviewLine(slot, by_key.get((slot.label, slot.phase)))
                  for slot in inventory.slots)
    digest = _digest({"version": VERSION, "inventory": inventory.inventory_sha256,
                      "rows": [asdict(line) for line in lines]})
    return EntryReviewReceipt(VERSION, inventory.inventory_sha256, digest, lines,
                              len(by_key), len(lines) - len(by_key))

def _proposal_from_line(line: object) -> dict[str, Any] | None:
    if type(line) is not EntryReviewLine or type(line.slot) is not EntryPhaseReviewSlot:
        raise TypeError("P388_EXACT_TYPED_REVIEW_LINE_REQUIRED")
    if line.proposal is None:
        return None
    if type(line.proposal) is not EntryReviewProposal:
        raise TypeError("P388_EXACT_TYPED_PROPOSAL_REQUIRED")
    anchor = {name: getattr(line.slot, name) for name in (
        "label", "phase", "source_scope", "source_paragraph_index", "source_context_sha256")}
    return dict(anchor, **asdict(line.proposal))


def verify_entry_review_receipt(receipt: object) -> EntryReviewReceipt:
    if type(receipt) is not EntryReviewReceipt:
        raise TypeError("P388_EXACT_TYPED_REVIEW_RECEIPT_REQUIRED")
    if type(receipt.rows) is not tuple or len(receipt.rows) != MAX_REVIEW_ROWS:
        raise ValueError("P388_EXACT_REVIEW_SLOT_COVERAGE_REQUIRED")
    proposals = [_proposal_from_line(line) for line in receipt.rows]
    data = compile_entry_review_template()
    data["proposal_rows"] = [row for row in proposals if row is not None]
    rebuilt = compile_entry_review_receipt(data)
    if not _same_typed_receipt(receipt, rebuilt):
        raise ValueError("P388_REVIEW_RECEIPT_REBUILD_MISMATCH")
    return rebuilt

def summarize_entry_review(receipt: object) -> dict[str, object]:
    """Public metadata only: no formula text, evidence reference or source contents."""
    verified = verify_entry_review_receipt(receipt)
    intents = [line.proposal.review_intent for line in verified.rows
               if line.proposal is not None]
    return {"version": VERSION, "inventory_sha256": verified.inventory_sha256,
            "receipt_sha256": verified.receipt_sha256, "qualitative_phase_slots": len(verified.rows),
            "proposals_count": verified.proposals_count,
            "formula_proposals": intents.count("PROPOSE_FORMULA"),
            "defer_suggestions": intents.count("SUGGEST_DEFER"),
            "reject_suggestions": intents.count("SUGGEST_REJECT"),
            "awaiting_proposal_slots": verified.awaiting_proposal_slots,
            "original_b2s2_numeric_obligations_pending": 36,
            "approved_numeric_rules": 0, "action": "NO_SIGNAL",
            "qualification": "NOT_QUALIFIED", "release_ready": False,
            "may_publish": False, "may_trade": False}
