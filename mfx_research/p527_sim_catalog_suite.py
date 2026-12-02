"""Offline SIM catalog family computation, never a live signal or release."""
from __future__ import annotations

from dataclasses import dataclass, field, fields, is_dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from enum import Enum
from hashlib import sha256
import json
from re import fullmatch
from typing import Callable

from forex_trading.market_data import MarketBar
from mfx_research.causal_multitf_context import SyntheticMultiTfBars
from mfx_research.mfx_b2s2_confirmed_policy_v2 import (
    MfxB2S2V2ClosedResearch, MfxConfirmedB2S2V2Policy,
    compute_mfx_b2s2_v2_closed_candidate,
)
from mfx_research.offline_ema_signals import CandidateAction
from mfx_research.p035_owner_proposal_intake import _same_typed_receipt
from mfx_research.p517_sim_family_composition import (
    SimEntryFamilyEvidence, compute_major_family, compute_range_family,
    compute_first_pivot_family, compute_break_retest_family, compute_compression_family,
    compute_momentum_family, compute_false_break_family,
    SimNonEntryFamilyEvidence, compute_countertrend_family, compute_protection_family,
    compute_exhaustion_family,
)


@dataclass(frozen=True, slots=True)
class SimB2S2FamilyEvidence:
    """Two actual Option-B draft evaluations of one identical SIM packet."""

    long: MfxB2S2V2ClosedResearch = field(repr=False)
    short: MfxB2S2V2ClosedResearch = field(repr=False)
    decision: datetime
    conflict: bool
    input_sha256: str
    pair_id: str = "E02"
    original_source_obligations_pending: int = 36
    source_numeric_approved: bool = False
    action: str = "NO_SIGNAL"
    may_publish: bool = False
    release_ready: bool = False


def compute_b2s2_family(
    bars: SyntheticMultiTfBars, history: tuple[MarketBar, ...],
    policy: MfxConfirmedB2S2V2Policy, decision: datetime,
) -> SimB2S2FamilyEvidence:
    """Do not use a reflected price scenario as the opposite real input."""
    long = compute_mfx_b2s2_v2_closed_candidate("B2", bars, history, policy, decision)
    short = compute_mfx_b2s2_v2_closed_candidate("S2", bars, history, policy, decision)
    return SimB2S2FamilyEvidence(
        long, short, decision,
        long.experimental_action is CandidateAction.BUY
        and short.experimental_action is CandidateAction.SELL,
        _fingerprint((bars, history, policy, decision)),
    )


def _canonical(value: object) -> object:
    """Typed canonical SIM input; never serialize unknown object repr."""
    tag = type(value).__module__ + "." + type(value).__qualname__
    if is_dataclass(value) and not isinstance(value, type):
        return [tag, [[f.name, _canonical(getattr(value, f.name))] for f in fields(value)]]
    if isinstance(value, Enum):
        return [tag, _canonical(value.value)]
    if type(value) is tuple:
        return [tag, [_canonical(item) for item in value]]
    if type(value) is datetime:
        return [tag, value.isoformat(), value.fold]
    if type(value) is timedelta:
        return [tag, value.days, value.seconds, value.microseconds]
    if type(value) is Decimal:
        return [tag, str(value)]
    if value is None or type(value) in (str, int, bool):
        return [tag, value]
    raise TypeError("P528_UNSUPPORTED_TYPED_SIM_VALUE:" + tag)


def _fingerprint(value: object) -> str:
    return sha256(json.dumps(_canonical(value), separators=(",", ":"),
                             ensure_ascii=True).encode("utf-8")).hexdigest()


def verify_b2s2_family(
    receipt: object, bars: SyntheticMultiTfBars, history: tuple[MarketBar, ...],
    policy: MfxConfirmedB2S2V2Policy, decision: datetime,
) -> SimB2S2FamilyEvidence:
    expected = compute_b2s2_family(bars, history, policy, decision)
    if not _same_typed_receipt(receipt, expected):
        raise ValueError("P528_E02_EXACT_REBUILD_MISMATCH")
    return expected


@dataclass(frozen=True, slots=True)
class SimFamilyScenario:
    """One independent offline case, not a shared market-event assertion."""

    pair_id: str
    case_id: str
    args: tuple[object, ...] = field(repr=False)


EntryEvidence = SimEntryFamilyEvidence | SimB2S2FamilyEvidence
_ENTRY: dict[str, tuple[int, int, Callable[..., EntryEvidence]]] = {
    "E01": (8, 2, compute_major_family),
    "E02": (4, 3, compute_b2s2_family),
    "E03": (3, 2, compute_range_family),
    "E04": (3, 2, compute_first_pivot_family),
    "E05": (4, 2, compute_break_retest_family),
    "E06": (6, 2, compute_compression_family),
    "E07": (7, 2, compute_momentum_family),
    "E08": (7, 2, compute_false_break_family),
}


def _scenario_shape(scenario: SimFamilyScenario, count: int, clock_index: int) -> datetime:
    if type(scenario) is not SimFamilyScenario:
        raise TypeError("P529_EXACT_SCENARIO_REQUIRED")
    if type(scenario.case_id) is not str or fullmatch(r"SIM:[A-Za-z0-9_.:-]{1,124}", scenario.case_id) is None:
        raise ValueError("P529_SYNTHETIC_CASE_ID_REQUIRED")
    if type(scenario.args) is not tuple or len(scenario.args) != count:
        raise ValueError("P529_EXACT_ARGUMENT_PACKET_REQUIRED")
    clock = scenario.args[clock_index]
    if type(clock) is not datetime or clock.utcoffset() != timedelta(0):
        raise ValueError("P529_EXACT_UTC_CASE_CLOCK_REQUIRED")
    return clock


def compute_entry_scenario(scenario: SimFamilyScenario) -> EntryEvidence:
    if type(scenario) is not SimFamilyScenario or type(scenario.pair_id) is not str or scenario.pair_id not in _ENTRY:
        raise ValueError("P529_ENTRY_FAMILY_REQUIRED")
    count, clock_index, compute = _ENTRY[scenario.pair_id]
    _scenario_shape(scenario, count, clock_index)
    result = compute(*scenario.args)
    if result.pair_id != scenario.pair_id:
        raise ValueError("P529_COMPUTED_PAIR_ID_DRIFT")
    return result


_NONENTRY: dict[str, tuple[int, int, Callable[..., SimNonEntryFamilyEvidence]]] = {
    "P01": (6, 2, compute_countertrend_family),
    "P02": (8, 2, compute_protection_family),
    "P03": (8, 2, compute_exhaustion_family),
}
_NONENTRY_LABELS = {
    "P01": ("B7", "FX-S11"), "P02": ("S3", "FX-B10"), "P03": ("S8", "FX-B11"),
}


def compute_nonentry_scenario(scenario: SimFamilyScenario) -> SimNonEntryFamilyEvidence:
    if type(scenario) is not SimFamilyScenario or type(scenario.pair_id) is not str or scenario.pair_id not in _NONENTRY:
        raise ValueError("P530_NONENTRY_FAMILY_REQUIRED")
    count, clock_index, compute = _NONENTRY[scenario.pair_id]
    _scenario_shape(scenario, count, clock_index)
    result = compute(*scenario.args)
    if (result.long.label, result.short.label) != _NONENTRY_LABELS[scenario.pair_id]:
        raise ValueError("P530_COMPUTED_NONENTRY_LABEL_DRIFT")
    return result


FamilyEvidence = EntryEvidence | SimNonEntryFamilyEvidence


def _market_bars(value: object) -> tuple[MarketBar, ...]:
    if type(value) is MarketBar:
        return (value,)
    if type(value) is tuple:
        return tuple(bar for item in value for bar in _market_bars(item))
    if is_dataclass(value) and not isinstance(value, type):
        return tuple(bar for f in fields(value) for bar in _market_bars(getattr(value, f.name)))
    return ()


def _source_identity(bars: tuple[MarketBar, ...]) -> tuple[str, str, str, tuple[str, ...]]:
    if not bars:
        raise ValueError("P531_CASE_HAS_NO_COMPUTED_MARKET_BARS")
    first = bars[0]
    key = (first.key.instrument_version, first.key.calendar_version, first.observation.provider_id)
    seen: dict[object, MarketBar] = {}
    streams: set[str] = set()
    for bar in bars:
        if (bar.key.instrument_version, bar.key.calendar_version, bar.observation.provider_id) != key:
            raise ValueError("P531_MIXED_CASE_SOURCE_IDENTITY")
        stream = bar.observation.stream_id
        identity = (bar.key, stream)
        if identity in seen and not _same_typed_receipt(bar, seen[identity]):
            raise ValueError("P531_CONFLICTING_SAME_CASE_SOURCE_BAR")
        seen[identity] = bar
        streams.add(stream)
    return (*key, tuple(sorted(streams)))


@dataclass(frozen=True, slots=True)
class SimCaseEvidence:
    pair_id: str
    case_id: str
    decision: datetime
    instrument_version: str
    calendar_version: str
    provider_id: str
    stream_ids: tuple[str, ...]
    input_sha256: str
    computed: FamilyEvidence = field(repr=False)
    action: str = "NO_SIGNAL"


def compute_case_evidence(scenario: SimFamilyScenario) -> SimCaseEvidence:
    if type(scenario) is not SimFamilyScenario or type(scenario.pair_id) is not str:
        raise ValueError("P531_EXACT_CASE_REQUIRED")
    if scenario.pair_id in _ENTRY:
        result: FamilyEvidence = compute_entry_scenario(scenario)
        count, clock_index, _ = _ENTRY[scenario.pair_id]
    elif scenario.pair_id in _NONENTRY:
        result = compute_nonentry_scenario(scenario)
        count, clock_index, _ = _NONENTRY[scenario.pair_id]
    else:
        raise ValueError("P531_UNKNOWN_FAMILY")
    clock = _scenario_shape(scenario, count, clock_index)
    identity = _source_identity(_market_bars(scenario.args))
    return SimCaseEvidence(scenario.pair_id, scenario.case_id, clock, *identity,
                           _fingerprint(scenario.args), result)


@dataclass(frozen=True, slots=True)
class SimCatalogSuite:
    cases: tuple[SimCaseEvidence, ...]
    scope: str = "INDEPENDENT_SIM_CASES_NOT_ONE_MARKET_EVENT"
    action: str = "NO_SIGNAL"
    may_trade: bool = False
    may_publish: bool = False
    release_ready: bool = False


def compute_sim_catalog(scenarios: tuple[SimFamilyScenario, ...]) -> SimCatalogSuite:
    expected = set(_ENTRY) | set(_NONENTRY)
    if type(scenarios) is not tuple or len(scenarios) != len(expected):
        raise ValueError("P532_EXACT_ELEVEN_FAMILY_SUITE_REQUIRED")
    if any(type(s) is not SimFamilyScenario or type(s.pair_id) is not str or type(s.case_id) is not str for s in scenarios):
        raise ValueError("P532_EXACT_TYPED_CASE_SUITE_REQUIRED")
    if {s.pair_id for s in scenarios} != expected:
        raise ValueError("P532_MISSING_OR_DUPLICATE_FAMILY")
    if len({s.case_id for s in scenarios}) != len(scenarios):
        raise ValueError("P532_INDEPENDENT_CASE_IDENTITIES_REQUIRED")
    return SimCatalogSuite(tuple(compute_case_evidence(s) for s in sorted(scenarios, key=lambda s: s.pair_id)))
