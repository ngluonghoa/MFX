"""Offline multi-snapshot catalog replay; no live admission or signal authority."""
from __future__ import annotations

from dataclasses import dataclass

from mfx_research.p527_sim_catalog_suite import (
    SimCatalogReceipt, SimFamilyScenario, compute_sim_catalog_receipt, _fingerprint,
)
from mfx_research.p035_owner_proposal_intake import _same_typed_receipt


@dataclass(frozen=True, slots=True)
class SimCatalogTransition:
    snapshot_index: int
    retained_pairs: tuple[str, ...]
    replacement_pairs: tuple[str, ...]
    new_case_count: int
    idempotent_snapshot: bool


@dataclass(frozen=True, slots=True)
class SimCatalogReplay:
    snapshots: tuple[SimCatalogReceipt, ...]
    unique_case_count: int
    prefix_sha256: tuple[str, ...]
    transitions: tuple[SimCatalogTransition, ...]
    action: str = "NO_SIGNAL"
    may_publish: bool = False
    release_ready: bool = False


def replay_sim_catalog_history(
    history: tuple[tuple[SimFamilyScenario, ...], ...],
) -> SimCatalogReplay:
    """Rebuild independent scenario suites and forbid retired case resurrection."""
    if type(history) is not tuple or not 1 <= len(history) <= 64:
        raise ValueError("P537_BOUNDED_EXACT_HISTORY_REQUIRED")
    seen: set[str] = set()
    active: dict[str, str] = {}
    previous: SimCatalogReceipt | None = None
    receipts: list[SimCatalogReceipt] = []
    chain: list[str] = []
    transitions: list[SimCatalogTransition] = []
    for scenarios in history:
        receipt = compute_sim_catalog_receipt(scenarios)
        for case in receipt.suite.cases:
            if case.case_id in seen and active.get(case.pair_id) != case.case_id:
                raise ValueError("P537_RETIRED_CASE_ID_REUSED")
        if previous is not None:
            for old, new in zip(previous.suite.cases, receipt.suite.cases, strict=True):
                if old.case_id == new.case_id:
                    if not _same_typed_receipt(old, new):
                        raise ValueError("P537_IMMUTABLE_CASE_REVISED")
                elif new.decision <= old.decision:
                    raise ValueError("P537_NEW_CASE_CLOCK_NOT_ADVANCED")
        retained = tuple(case.pair_id for case in receipt.suite.cases
                         if active.get(case.pair_id) == case.case_id)
        replacements = tuple(case.pair_id for case in receipt.suite.cases
                             if active.get(case.pair_id) != case.case_id)
        transitions.append(SimCatalogTransition(len(receipts), retained, replacements,
                                                len(replacements), not replacements))
        active = {case.pair_id: case.case_id for case in receipt.suite.cases}
        seen.update(active.values())
        receipts.append(receipt)
        prior = chain[-1] if chain else "GENESIS"
        chain.append(_fingerprint(("MFX:SIM:CATALOG:HISTORY:V1", len(receipts), prior, receipt.receipt_sha256)))
        previous = receipt
    return SimCatalogReplay(tuple(receipts), len(seen), tuple(chain), tuple(transitions))
