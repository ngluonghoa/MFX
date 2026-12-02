"""Offline multi-snapshot catalog replay; no live admission or signal authority."""
from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime

from mfx_research.p527_sim_catalog_suite import (
    SimCatalogLabel, SimCatalogReceipt, SimFamilyScenario, compute_sim_catalog_receipt, _fingerprint,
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
class SimCaseLifetime:
    case_id: str
    pair_id: str
    decision: datetime
    input_sha256: str
    first_snapshot: int
    last_snapshot: int


@dataclass(frozen=True, slots=True)
class SimCaseObservation:
    case_id: str
    pair_id: str
    labels: tuple[SimCatalogLabel, ...]


@dataclass(frozen=True, slots=True)
class SimRoleObservationTotal:
    role: str
    label_case_count: int
    observed_count: int


@dataclass(frozen=True, slots=True)
class SimCatalogReplay:
    snapshots: tuple[SimCatalogReceipt, ...]
    unique_case_count: int
    prefix_sha256: tuple[str, ...]
    transitions: tuple[SimCatalogTransition, ...]
    case_lifetimes: tuple[SimCaseLifetime, ...]
    case_observations: tuple[SimCaseObservation, ...]
    role_totals: tuple[SimRoleObservationTotal, ...]
    within_case_conflicts: tuple[tuple[str, str], ...]
    action: str = "NO_SIGNAL"
    may_publish: bool = False
    release_ready: bool = False


def _role_totals(observations: tuple[SimCaseObservation, ...]) -> tuple[SimRoleObservationTotal, ...]:
    rows = tuple(row for observation in observations for row in observation.labels)
    return tuple(SimRoleObservationTotal(role, sum(row.design_role == role for row in rows),
                                         sum(row.design_role == role and row.observed for row in rows))
                 for role in sorted({row.design_role for row in rows}))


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
    lifetimes: dict[str, SimCaseLifetime] = {}
    observations: dict[str, SimCaseObservation] = {}
    conflicts: set[tuple[str, str]] = set()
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
        for case in receipt.suite.cases:
            prior_life = lifetimes.get(case.case_id)
            if prior_life is None:
                lifetimes[case.case_id] = SimCaseLifetime(case.case_id, case.pair_id, case.decision,
                                                          case.input_sha256, len(receipts), len(receipts))
            else:
                lifetimes[case.case_id] = replace(prior_life, last_snapshot=len(receipts))
        for case in receipt.suite.cases:
            rows = tuple(row for row in receipt.labels if row.case_id == case.case_id)
            observation = SimCaseObservation(case.case_id, case.pair_id, rows)
            if case.case_id in observations and not _same_typed_receipt(observations[case.case_id], observation):
                raise ValueError("P541_IMMUTABLE_CASE_LABELS_REVISED")
            observations[case.case_id] = observation
        conflicts.update(receipt.summary.within_case_conflicts)
        receipts.append(receipt)
        prior = chain[-1] if chain else "GENESIS"
        chain.append(_fingerprint(("MFX:SIM:CATALOG:HISTORY:V1", len(receipts), prior, receipt.receipt_sha256)))
        previous = receipt
    unique_observations = tuple(observations[k] for k in sorted(observations))
    return SimCatalogReplay(tuple(receipts), len(seen), tuple(chain), tuple(transitions),
                            tuple(lifetimes[k] for k in sorted(lifetimes)),
                            unique_observations, _role_totals(unique_observations), tuple(sorted(conflicts)))


def verify_sim_catalog_history(
    receipt: object, history: tuple[tuple[SimFamilyScenario, ...], ...],
) -> SimCatalogReplay:
    """Require the entire replay receipt to rebuild from the exact raw scenarios."""
    expected = replay_sim_catalog_history(history)
    if not _same_typed_receipt(receipt, expected):
        raise ValueError("P544_EXACT_HISTORY_REBUILD_MISMATCH")
    return expected


def append_sim_catalog_history(
    prior_receipt: object,
    previous_history: tuple[tuple[SimFamilyScenario, ...], ...],
    extended_history: tuple[tuple[SimFamilyScenario, ...], ...],
) -> SimCatalogReplay:
    """Prove append-only extension against a rebuilt, exact prior receipt."""
    previous = verify_sim_catalog_history(prior_receipt, previous_history)
    updated = replay_sim_catalog_history(extended_history)
    n = len(previous.snapshots)
    if len(updated.snapshots) <= n:
        raise ValueError("P545_HISTORY_EXTENSION_REQUIRED")
    if (updated.prefix_sha256[:n] != previous.prefix_sha256
            or not _same_typed_receipt(updated.snapshots[:n], previous.snapshots)):
        raise ValueError("P545_HISTORY_PREFIX_CHANGED")
    return updated


@dataclass(frozen=True, slots=True)
class SimCatalogHistorySummary:
    snapshot_count: int
    unique_case_count: int
    idempotent_snapshot_count: int
    history_sha256: str
    role_totals: tuple[SimRoleObservationTotal, ...]
    distinct_within_case_conflict_count: int
    scope: str = "INDEPENDENT_OFFLINE_SIM_HISTORY_NOT_MARKET_EVENTS"
    action: str = "NO_SIGNAL"
    may_publish: bool = False
    may_trade: bool = False
    source_numeric_approved: bool = False
    release_ready: bool = False


def summarize_verified_sim_catalog_history(
    receipt: object, history: tuple[tuple[SimFamilyScenario, ...], ...],
) -> SimCatalogHistorySummary:
    """Redacted review only: no raw OHLC, quotes, case IDs or source packets."""
    rebuilt = verify_sim_catalog_history(receipt, history)
    return SimCatalogHistorySummary(
        len(rebuilt.snapshots), rebuilt.unique_case_count,
        sum(item.idempotent_snapshot for item in rebuilt.transitions),
        rebuilt.prefix_sha256[-1], rebuilt.role_totals, len(rebuilt.within_case_conflicts),
    )
