"""Causal history of the common-event derived recipe engine; SIM only."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from mfx_research.p035_owner_proposal_intake import _same_typed_receipt
from mfx_research.p527_sim_catalog_suite import _ENTRY, _NONENTRY, _fingerprint
from mfx_research.p547_sim_common_event import SimEventPacket, SimEventReceipt
from mfx_research.p567_sim_event_adapters import SimEventRecipe, compute_derived_event_receipt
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
