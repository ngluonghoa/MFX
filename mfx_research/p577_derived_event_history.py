"""Causal history of the common-event derived recipe engine; SIM only."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from mfx_research.p035_owner_proposal_intake import _same_typed_receipt
from mfx_research.p527_sim_catalog_suite import _ENTRY, _NONENTRY, _fingerprint
from mfx_research.p547_sim_common_event import SimEventPacket, SimEventReceipt, replay_sim_events
from mfx_research.p567_sim_event_adapters import (
    SimEventRecipe, compute_derived_event_receipt, derive_event_scenario,
)
from mfx_research.unified_modes import MfxMode


@dataclass(frozen=True, slots=True)
class DerivedRecipeEvent:
    packet: SimEventPacket = field(repr=False)
    recipes: tuple[SimEventRecipe, ...] = field(repr=False)


@dataclass(frozen=True, slots=True)
class DerivedEventEvidence:
    recipe_sha256: str
    candidate: SimEventReceipt = field(repr=False)
    evidence_sha256: str
    action: str = "NO_SIGNAL"
    market_oos_verified: bool = False
    release_ready: bool = False


def _canonical_recipes(event: DerivedRecipeEvent) -> tuple[SimEventRecipe, ...]:
    if type(event) is not DerivedRecipeEvent or type(event.packet) is not SimEventPacket:
        raise TypeError("P577_EXACT_DERIVED_EVENT")
    recipes = event.recipes
    if type(recipes) is not tuple or not 2 <= len(recipes) <= 11:
        raise ValueError("P577_BOUNDED_RECIPES")
    if any(type(r) is not SimEventRecipe or type(r.pair_id) is not str
           or type(r.case_id) is not str for r in recipes):
        raise TypeError("P577_EXACT_RECIPE")
    if len({r.pair_id for r in recipes}) != len(recipes) or len({r.case_id for r in recipes}) != len(recipes):
        raise ValueError("P577_UNIQUE_RECIPE_IDENTITIES")
    return tuple(sorted(recipes, key=lambda r: r.pair_id))


def _derived_evidence(event: DerivedRecipeEvent, candidate: SimEventReceipt) -> DerivedEventEvidence:
    digest = _fingerprint(("MFX:SIM:DERIVED:RECIPES:V1", _canonical_recipes(event)))
    evidence = _fingerprint(("MFX:SIM:DERIVED:EVIDENCE:V1", digest, candidate.receipt_sha256))
    return DerivedEventEvidence(digest, candidate, evidence)


def compute_derived_event_evidence(mode: MfxMode, event: DerivedRecipeEvent) -> DerivedEventEvidence:
    recipes = _canonical_recipes(event)
    candidate = compute_derived_event_receipt(mode, event.packet, recipes).candidate
    return _derived_evidence(event, candidate)


def verify_derived_event_evidence(receipt: object, event: DerivedRecipeEvent) -> DerivedEventEvidence:
    expected = compute_derived_event_evidence(MfxMode.VALIDATION, event)
    if not _same_typed_receipt(receipt, expected):
        raise ValueError("P578_EXACT_DERIVED_EVIDENCE_REBUILD")
    return expected


@dataclass(frozen=True, slots=True)
class DerivedEventReplay:
    events: tuple[DerivedEventEvidence, ...] = field(repr=False)
    prefix_sha256: tuple[str, ...]
    action: str = "NO_SIGNAL"
    market_oos_verified: bool = False
    release_ready: bool = False


def replay_derived_events(events: tuple[DerivedRecipeEvent, ...]) -> DerivedEventReplay:
    """Derive every family input then reuse common-event causal inventory replay."""
    if type(events) is not tuple or not 1 <= len(events) <= 64:
        raise ValueError("P579_BOUNDED_DERIVED_REPLAY")
    inputs = tuple((e.packet, tuple(derive_event_scenario(e.packet, r) for r in _canonical_recipes(e)))
                   for e in events)
    raw = replay_sim_events(inputs)
    receipts = tuple(_derived_evidence(e, c) for e, c in zip(events, raw.receipts))
    prefix: list[str] = []
    for evidence, common in zip(receipts, raw.prefix_sha256):
        previous = prefix[-1] if prefix else "GENESIS"
        prefix.append(_fingerprint(("MFX:SIM:DERIVED:REPLAY:V1", previous,
                                    common, evidence.evidence_sha256)))
    return DerivedEventReplay(receipts, tuple(prefix))


@dataclass(frozen=True, slots=True)
class DerivedCoverageProfile:
    required_pairs: tuple[str, ...]

    def __post_init__(self) -> None:
        pairs = self.required_pairs
        if (type(pairs) is not tuple or not 2 <= len(pairs) <= 11
                or any(type(p) is not str or p not in (_ENTRY | _NONENTRY) for p in pairs)
                or tuple(sorted(set(pairs))) != pairs):
            raise ValueError("P580_EXACT_CANONICAL_COVERAGE")


def require_derived_coverage(event: DerivedRecipeEvent, profile: DerivedCoverageProfile) -> None:
    if type(profile) is not DerivedCoverageProfile:
        raise TypeError("P580_EXACT_COVERAGE_PROFILE")
    if tuple(r.pair_id for r in _canonical_recipes(event)) != profile.required_pairs:
        raise ValueError("P580_MISSING_OR_UNEXPECTED_FAMILY")


def compute_profiled_derived_event(mode: MfxMode, event: DerivedRecipeEvent,
                                    profile: DerivedCoverageProfile) -> DerivedEventEvidence:
    require_derived_coverage(event, profile)
    return compute_derived_event_evidence(mode, event)
