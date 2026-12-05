"""Offline SIM catalog family computation, never a live signal or release."""
from __future__ import annotations

from dataclasses import dataclass, field, fields, is_dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from enum import Enum
from hashlib import sha256
import json
from json.encoder import encode_basestring_ascii as quote
from re import fullmatch
from typing import Callable

from forex_trading.market_data import MarketBar
from mfx_research.causal_multitf_context import SyntheticMultiTfBars
from mfx_research.mfx_b2s2_confirmed_policy_v2 import (
    MfxB2S2V2ClosedResearch, MfxConfirmedB2S2V2Policy,
    compute_mfx_b2s2_v2_closed_candidate,
)
from mfx_research.offline_ema_signals import CandidateAction
from mfx_research.p030_approved_nonentry_design import MfxDesignZone, read_22_zone_design_manifest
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
    """Typed canonical SIM input; exact immutable builtins avoid reflection.

    Keep the original dataclass/Enum precedence for all other types.
    No object-value cache, no skipped validation, no fingerprint format change.
    """
    kind = type(value)
    if kind is str:
        return ["builtins.str", value]
    if kind is int:
        return ["builtins.int", value]
    if kind is bool:
        return ["builtins.bool", value]
    if value is None:
        return ["builtins.NoneType", None]
    if kind is tuple:
        return ["builtins.tuple", [_canonical(item) for item in value]]
    if kind is datetime:
        return ["datetime.datetime", value.isoformat(), value.fold]
    if kind is timedelta:
        return ["datetime.timedelta", value.days, value.seconds, value.microseconds]
    if kind is Decimal:
        return ["decimal.Decimal", str(value)]
    tag = kind.__module__ + "." + kind.__qualname__
    if is_dataclass(value) and not isinstance(value, type):
        return [tag, [[f.name, _canonical(getattr(value, f.name))] for f in fields(value)]]
    if isinstance(value, Enum):
        return [tag, _canonical(value.value)]
    raise TypeError("P528_UNSUPPORTED_TYPED_SIM_VALUE:" + tag)


def _scalar_json(value):
    if type(value) is str:
        return quote(value)
    return json.dumps(value, separators=(",", ":"), ensure_ascii=True)


def _canonical_bytes(value):
    """Construct the typed JSON bytes without an intermediate canonical tree."""
    out = []
    add = out.append

    def emit(item):
        kind = type(item)
        if kind is str:
            add('["builtins.str",' + quote(item) + ']')
        elif kind is int:
            add('["builtins.int",' + str(item) + ']')
        elif kind is bool:
            add('["builtins.bool",true]' if item else '["builtins.bool",false]')
        elif item is None:
            add('["builtins.NoneType",null]')
        elif kind is tuple:
            add('["builtins.tuple",[')
            for i, child in enumerate(item):
                if i:
                    add(',')
                emit(child)
            add(']]')
        elif kind is datetime:
            add('["datetime.datetime",' + quote(item.isoformat()) + ',' + str(item.fold) + ']')
        elif kind is timedelta:
            add('["datetime.timedelta",' + str(item.days) + ',' + str(item.seconds) +
                ',' + str(item.microseconds) + ']')
        elif kind is Decimal:
            add('["decimal.Decimal",' + quote(str(item)) + ']')
        else:
            tag = kind.__module__ + "." + kind.__qualname__
            if is_dataclass(item) and not isinstance(item, type):
                add('[' + _scalar_json(tag) + ',[')
                for i, field in enumerate(fields(item)):
                    if i:
                        add(',')
                    add('[' + _scalar_json(field.name) + ',')
                    emit(getattr(item, field.name))
                    add(']')
                add(']]')
            elif isinstance(item, Enum):
                add('[' + _scalar_json(tag) + ',')
                emit(item.value)
                add(']')
            else:
                raise TypeError("P528_UNSUPPORTED_TYPED_SIM_VALUE:" + tag)

    emit(value)
    return "".join(out).encode("utf-8")


def _fingerprint(value: object) -> str:
    return sha256(_canonical_bytes(value)).hexdigest()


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


_ENTRY_LABELS = {
    "E01": ("B1", "S1"), "E02": ("B2", "S2"), "E03": ("B3", "S4"),
    "E04": ("B4", "S5"), "E05": ("B5", "S7"), "E06": ("B6", "FX-S9"),
    "E07": ("B8", "FX-S10"), "E08": ("FX-B9", "S6"),
}


@dataclass(frozen=True, slots=True)
class SimCatalogLabel:
    pair_id: str
    case_id: str
    label: str
    design_role: str
    original_label: bool
    observed: bool
    phase_flags: tuple[bool, bool, bool, bool] | None
    anchor_scope: str
    anchors: tuple[int | None, ...] | None
    lineage_fingerprints: tuple[str, ...]
    input_sha256: str
    action: str = "NO_SIGNAL"
    source_numeric_approved: bool = False


def _label_row(case: SimCaseEvidence, zone: MfxDesignZone, originals: tuple[str, ...],
               observed: bool, phases: tuple[bool, bool, bool, bool] | None,
               scope: str, anchors: tuple[int | None, ...] | None,
               fingerprints: tuple[str, ...], digest: str) -> SimCatalogLabel:
    return SimCatalogLabel(case.pair_id, case.case_id, zone.label, zone.purpose,
                           zone.label in originals, observed, phases, scope,
                           anchors, fingerprints, digest)


def _project_pair(case: SimCaseEvidence, zones: dict[str, MfxDesignZone],
                  originals: tuple[str, ...]) -> tuple[SimCatalogLabel, SimCatalogLabel]:
    e = case.computed
    expected = (_ENTRY_LABELS | _NONENTRY_LABELS)[case.pair_id]
    if type(e) is SimB2S2FamilyEvidence:
        a, b = e.long, e.short
        labels = (a.rule_id, b.rule_id)
        rows = tuple(_label_row(case, zones[r.rule_id], originals, r.experimental_action is action,
                               None, "INDEPENDENT_P161_DRAFT_36_PENDING", None,
                               (r.policy_fingerprint_sha256,), e.input_sha256)
                     for r, action in ((a, CandidateAction.BUY), (b, CandidateAction.SELL)))
    elif type(e) is SimEntryFamilyEvidence:
        a, b = e.long, e.short
        labels = (a.label, b.label)
        rows = tuple(_label_row(case, zones[r.label], originals, r.phases[3], r.phases,
                               "SOURCE_PHASE_OR_MFX_EXTENSION", r.phase_anchors,
                               (r.source_blob,), r.input_sha256) for r in (a, b))
    elif type(e) is SimNonEntryFamilyEvidence:
        a, b = e.long, e.short
        labels = (a.label, b.label)
        rows = tuple(_label_row(case, zones[r.label], originals, r.observed, None,
                               "NONENTRY_ORIGINAL_RANGE_OR_MFX_OVERLAY", r.original_anchors,
                               (r.design_blob, r.mirror_blob), r.input_sha256) for r in (a, b))
    else:
        raise ValueError("P533_EXACT_COMPUTED_FAMILY_TYPE_REQUIRED")
    if labels != expected:
        raise ValueError("P533_COMPUTED_LABEL_PAIR_DRIFT")
    return rows[0], rows[1]


def _project_catalog(suite: SimCatalogSuite) -> tuple[SimCatalogLabel, ...]:
    manifest = read_22_zone_design_manifest()
    zones = {z.label: z for z in manifest.zones}
    rows = tuple(row for case in suite.cases for row in _project_pair(case, zones, manifest.original_labels))
    if len(rows) != 22 or {r.label for r in rows} != set(zones):
        raise ValueError("P533_EXACT_COMPUTED_22_DESIGN_LABELS_REQUIRED")
    return rows


def project_sim_catalog_labels(scenarios: tuple[SimFamilyScenario, ...]) -> tuple[SimCatalogLabel, ...]:
    return _project_catalog(compute_sim_catalog(scenarios))


_ROLE_COUNTS = (
    ("ENTRY_LONG_CANDIDATE", 8), ("ENTRY_SHORT_CANDIDATE", 8),
    ("WATCH_ONLY", 2), ("EXIT_LONG_WARNING_ONLY", 2), ("EXIT_SHORT_WARNING_ONLY", 2),
)


@dataclass(frozen=True, slots=True)
class SimCatalogSummary:
    role_counts: tuple[tuple[str, int, int], ...]
    within_case_conflicts: tuple[tuple[str, str], ...]
    case_count: int = 11
    design_label_count: int = 22
    scope: str = "INDEPENDENT_CASE_OBSERVATIONS_NOT_COMBINED_SIGNALS"
    action: str = "NO_SIGNAL"
    may_publish: bool = False
    may_trade: bool = False
    may_auto_exit: bool = False
    source_numeric_approved: bool = False


def _summarize_catalog(suite: SimCatalogSuite, rows: tuple[SimCatalogLabel, ...]) -> SimCatalogSummary:
    counts = []
    for role, expected in _ROLE_COUNTS:
        members = tuple(r for r in rows if r.design_role == role)
        if len(members) != expected:
            raise ValueError("P534_SEALED_ROLE_COUNTS_DRIFT")
        counts.append((role, len(members), sum(r.observed for r in members)))
    conflicts = []
    for case in suite.cases:
        result = case.computed
        if isinstance(result, (SimB2S2FamilyEvidence, SimEntryFamilyEvidence)) and result.conflict:
            conflicts.append((case.pair_id, case.case_id))
    return SimCatalogSummary(tuple(counts), tuple(conflicts))


def summarize_sim_catalog(scenarios: tuple[SimFamilyScenario, ...]) -> SimCatalogSummary:
    suite = compute_sim_catalog(scenarios)
    return _summarize_catalog(suite, _project_catalog(suite))


@dataclass(frozen=True, slots=True)
class SimCatalogReceipt:
    suite: SimCatalogSuite = field(repr=False)
    labels: tuple[SimCatalogLabel, ...]
    summary: SimCatalogSummary
    receipt_sha256: str
    action: str = "NO_SIGNAL"
    source_numeric_approved: bool = False
    may_publish: bool = False
    release_ready: bool = False


def compute_sim_catalog_receipt(scenarios: tuple[SimFamilyScenario, ...]) -> SimCatalogReceipt:
    suite = compute_sim_catalog(scenarios)
    rows = _project_catalog(suite)
    summary = _summarize_catalog(suite, rows)
    return SimCatalogReceipt(suite, rows, summary, _fingerprint((suite, rows, summary)))


def verify_sim_catalog_receipt(receipt: object,
                               scenarios: tuple[SimFamilyScenario, ...]) -> SimCatalogReceipt:
    expected = compute_sim_catalog_receipt(scenarios)
    if not _same_typed_receipt(receipt, expected):
        raise ValueError("P535_CATALOG_RECEIPT_EXACT_REBUILD_MISMATCH")
    return expected


@dataclass(frozen=True, slots=True)
class SimCatalogProgress:
    previous_receipt_sha256: str
    current_receipt_sha256: str
    retained_pairs: tuple[str, ...]
    new_case_pairs: tuple[str, ...]
    action: str = "NO_SIGNAL"
    scope: str = "INDEPENDENT_CASE_HISTORY_ONLY"
    source_numeric_approved: bool = False
    release_ready: bool = False


def compare_sim_catalog_progress(
    previous: tuple[SimFamilyScenario, ...], current: tuple[SimFamilyScenario, ...],
) -> SimCatalogProgress:
    """Reject retroactive edits to a named case; new cases have later clocks."""
    before = compute_sim_catalog_receipt(previous)
    after = compute_sim_catalog_receipt(current)
    prior_ids = {case.case_id: case.pair_id for case in before.suite.cases}
    retained, new = [], []
    for old, now in zip(before.suite.cases, after.suite.cases, strict=True):
        if now.case_id in prior_ids and prior_ids[now.case_id] != now.pair_id:
            raise ValueError("P536_CASE_ID_REUSED_FOR_DIFFERENT_FAMILY")
        if old.case_id == now.case_id:
            if not _same_typed_receipt(old, now) or old.input_sha256 != now.input_sha256:
                raise ValueError("P536_IMMUTABLE_CASE_REVISED")
            retained.append(now.pair_id)
        else:
            if now.decision <= old.decision:
                raise ValueError("P536_NEW_CASE_MUST_ADVANCE_DECISION_CLOCK")
            new.append(now.pair_id)
    return SimCatalogProgress(before.receipt_sha256, after.receipt_sha256,
                              tuple(retained), tuple(new))
