"""B3/S4 predeclared range and sequential phase research, SIM-only.

Explicit research hypotheses, not source-approved numerical detectors.
No real source/cache/broker access or actionable signal publication.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from hashlib import sha256
import json

from forex_trading.market_data import MarketBar, Timeframe
from forex_trading.quotes import ensure_utc
from mfx_research.causal_multitf_context import _validate_closed_synthetic
from mfx_research.p044_sim_range_rejection import (
    SimRangeResearchParameters, _id, _multiple,
)

from mfx_research.p043_remaining_entry_source_gaps import P029_BLOB, read_remaining_entry_gap_report

from mfx_research.p035_owner_proposal_intake import _same_typed_receipt

VERSION = "MFX_P392_SIM_B3S4_SEQUENTIAL_RANGE_RESEARCH_V1"


@dataclass(frozen=True, slots=True)
class RangeStagePolicy:
    version: str
    h1: SimRangeResearchParameters
    h4_lookback: int
    h4_min_edge_touches: int
    h4_touch_tr_multiple: Decimal
    agreement_tr_multiple: Decimal
    watch_tr_multiple: Decimal

    def __post_init__(self) -> None:
        _id(self.version, "stage_policy")
        if type(self.h1) is not SimRangeResearchParameters:
            raise TypeError("P392_EXACT_H1_RESEARCH_POLICY")
        if type(self.h4_lookback) is not int or not 2 <= self.h4_lookback <= 12:
            raise ValueError("P392_EXPLICIT_H4_LOOKBACK_2_TO_12")
        if (type(self.h4_min_edge_touches) is not int
                or not 2 <= self.h4_min_edge_touches <= self.h4_lookback):
            raise ValueError("P392_EXPLICIT_H4_TOUCH_COUNT")
        for name in ("h4_touch_tr_multiple", "agreement_tr_multiple", "watch_tr_multiple"):
            _multiple(getattr(self, name), name)


@dataclass(frozen=True, slots=True)
class RangeStageBars:
    four_hour: tuple[MarketBar, ...]
    hourly: tuple[MarketBar, ...]
    trigger_m15: tuple[MarketBar, MarketBar, MarketBar]


def validate_range_stage_inputs(data: RangeStageBars, policy: RangeStagePolicy,
                                decision_utc: datetime) -> datetime:
    """Freeze both predeclared context windows before any M15 trigger opens."""
    if type(data) is not RangeStageBars or type(policy) is not RangeStagePolicy:
        raise TypeError("P392_EXACT_STAGE_INPUTS")
    ensure_utc(decision_utc, "decision_utc")
    for bars, count in ((data.four_hour, policy.h4_lookback + 1),
                        (data.hourly, policy.h1.h1_lookback + 1),
                        (data.trigger_m15, 3)):
        if (type(bars) is not tuple or len(bars) != count
                or any(type(bar) is not MarketBar for bar in bars)):
            raise ValueError("P392_EXACT_CLOSED_STAGE_WINDOW")
    first = data.trigger_m15[0]
    cutoff = first.key.bar_start_utc
    pair, provider, calendar = (first.key.instrument_version,
                                first.observation.provider_id, first.key.calendar_version)
    if calendar != "SIM:UTC-CLOSED":
        raise ValueError("P392_EXPLICIT_SIM_UTC_CLOSED_GRID")
    for bars, tf, asof in ((data.four_hour, Timeframe.H4, cutoff),
                           (data.hourly, Timeframe.H1, cutoff),
                           (data.trigger_m15, Timeframe.M15, decision_utc)):
        _validate_closed_synthetic(bars, tf, asof, pair, provider, calendar)
    if (data.hourly[-1].key.bar_end_utc != cutoff
            or not timedelta(0) <= cutoff - data.four_hour[-1].key.bar_end_utc < timedelta(hours=4)):
        raise ValueError("P392_H1_H4_CONTEXT_NOT_CURRENT_AT_TRIGGER")
    return cutoff


@dataclass(frozen=True, slots=True)
class RangeBounds:
    low: Decimal
    high: Decimal
    mean_tr: Decimal
    lower_touches: int
    upper_touches: int


def _predeclared_bounds(bars: tuple[MarketBar, ...], tolerance: Decimal) -> RangeBounds:
    past = bars[1:]
    mean = sum((max(b.high - b.low, abs(b.high - a.close),
                    abs(b.low - a.close)) for a, b in zip(bars, past)),
               Decimal(0)) / Decimal(len(past))
    low = min(b.low for b in past)
    high = max(b.high for b in past)
    if not mean.is_finite() or mean <= 0 or high <= low:
        raise ValueError("P393_DEGENERATE_PREDECLARED_RANGE")
    margin = mean * tolerance
    return RangeBounds(low, high, mean,
                       sum(abs(b.low - low) <= margin for b in past),
                       sum(abs(b.high - high) <= margin for b in past))


def compute_range_bounds(data: RangeStageBars, policy: RangeStagePolicy,
                         decision_utc: datetime) -> tuple[RangeBounds, RangeBounds]:
    validate_range_stage_inputs(data, policy, decision_utc)
    return (_predeclared_bounds(data.four_hour, policy.h4_touch_tr_multiple),
            _predeclared_bounds(data.hourly, policy.h1.touch_tolerance_true_range_multiple))


@dataclass(frozen=True, slots=True)
class RangeContext:
    h4: RangeBounds
    h1: RangeBounds
    h4_supported: bool
    h1_supported: bool
    edges_agree: bool
    r0: bool


def compute_range_context(data: RangeStageBars, policy: RangeStagePolicy,
                          decision_utc: datetime) -> RangeContext:
    h4, h1 = compute_range_bounds(data, policy, decision_utc)
    h4_ok = min(h4.lower_touches, h4.upper_touches) >= policy.h4_min_edge_touches
    h1_ok = min(h1.lower_touches, h1.upper_touches) >= policy.h1.min_edge_touches
    tol = h4.mean_tr * policy.agreement_tr_multiple
    agree = max(abs(h4.low - h1.low), abs(h4.high - h1.high)) <= tol
    return RangeContext(h4, h1, h4_ok, h1_ok, agree, h4_ok and h1_ok and agree)


def _require_rule(rule: str) -> None:
    if type(rule) is not str or rule not in ("B3", "S4"):
        raise ValueError("P395_ONLY_B3_S4_RESEARCH")


def observe_range_watch(rule: str, data: RangeStageBars, policy: RangeStagePolicy,
                        decision_utc: datetime) -> bool:
    _require_rule(rule)
    ctx = compute_range_context(data, policy, decision_utc)
    price = data.hourly[-1].close
    edge = ctx.h1.low if rule == "B3" else ctx.h1.high
    return (ctx.r0 and ctx.h1.low <= price <= ctx.h1.high
            and abs(price - edge) <= ctx.h1.mean_tr * policy.watch_tr_multiple)


def _available(bar: MarketBar, cutoff: datetime) -> bool:
    return (bar.key.bar_end_utc <= cutoff and bar.first_known_utc <= cutoff
            and bar.observation.retrieved_at_utc <= cutoff)


def _early_pattern(rule: str, first: MarketBar, second: MarketBar,
                   h1: RangeBounds, policy: SimRangeResearchParameters) -> bool:
    if not _available(first, second.key.bar_start_utc):
        return False
    margin = h1.mean_tr * policy.reclaim_margin_true_range_multiple
    depth = h1.mean_tr * policy.max_sweep_true_range_multiple
    if rule == "B3":
        return (first.close < h1.low and first.low < h1.low
                and h1.low - first.low <= depth
                and h1.low + margin < second.close <= h1.high)
    return (first.close > h1.high and first.high > h1.high
            and first.high - h1.high <= depth
            and h1.low <= second.close < h1.high - margin)


def observe_range_early(rule: str, data: RangeStageBars, policy: RangeStagePolicy,
                        decision_utc: datetime) -> bool:
    if not observe_range_watch(rule, data, policy, decision_utc):
        return False
    _, h1 = compute_range_bounds(data, policy, decision_utc)
    first, second, _ = data.trigger_m15
    return _early_pattern(rule, first, second, h1, policy.h1)


def observe_range_confirm(rule: str, data: RangeStageBars, policy: RangeStagePolicy,
                          decision_utc: datetime) -> bool:
    if not observe_range_early(rule, data, policy, decision_utc):
        return False
    _, h1 = compute_range_bounds(data, policy, decision_utc)
    a, b, c = data.trigger_m15
    if not _available(b, c.key.bar_start_utc):
        return False
    if rule == "B3":
        return max(a.high, b.high) < c.close <= h1.high
    return h1.low <= c.close < min(a.low, b.low)


@dataclass(frozen=True, slots=True)
class RangeStageReceipt:
    rule: str
    version: str
    source_blob: str
    phase_anchors: tuple[int, ...]
    input_sha256: str
    decision_utc: datetime
    context: RangeContext
    phase_flags: tuple[bool, bool, bool, bool]
    phase_known_at: tuple[datetime | None, ...]
    source_numeric_approved: bool = False
    release_ready: bool = False
    action: str = "NO_SIGNAL"


def _source_phase_anchors(rule: str) -> tuple[int, ...]:
    row = next(x for x in read_remaining_entry_gap_report().rules if x.label == rule)
    expected = (40, 41, 42, 43) if rule == "B3" else (139, 140, 141, 142)
    if (row.pair_id != "E03" or row.source_numeric_approval
            or row.eligible_for_confirmed_signal
            or tuple(s.original_source_paragraph_index for s in row.phases) != expected
            or tuple(s.phase for s in row.phases) != ("R0", "R_C", "R_E", "R_F")):
        raise ValueError("P398_EXACT_UNAPPROVED_SOURCE_PHASES")
    return expected


def _stage_digest(rule: str, data: RangeStageBars, policy: RangeStagePolicy,
                  decision_utc: datetime) -> str:
    payload = (VERSION, P029_BLOB, rule, asdict(data), asdict(policy), decision_utc.isoformat())
    return sha256(json.dumps(payload, sort_keys=True, separators=(",", ":"),
                             default=str).encode("utf-8")).hexdigest()


def compute_range_stage_receipt(rule: str, data: RangeStageBars, policy: RangeStagePolicy,
                                decision_utc: datetime) -> RangeStageReceipt:
    _require_rule(rule)
    cutoff = validate_range_stage_inputs(data, policy, decision_utc)
    ctx = compute_range_context(data, policy, decision_utc)
    flags = (ctx.r0, observe_range_watch(rule, data, policy, decision_utc),
             observe_range_early(rule, data, policy, decision_utc),
             observe_range_confirm(rule, data, policy, decision_utc))
    a, b, c = data.trigger_m15
    early_known = max(a.observation.retrieved_at_utc, b.observation.retrieved_at_utc)
    confirm_known = max(early_known, c.observation.retrieved_at_utc)
    known = tuple(t if flag else None for t, flag in
                  zip((cutoff, cutoff, early_known, confirm_known), flags))
    return RangeStageReceipt(rule, VERSION, P029_BLOB, _source_phase_anchors(rule),
                             _stage_digest(rule, data, policy, decision_utc),
                             decision_utc, ctx, flags, known)


def verify_range_stage_receipt(receipt: object, rule: str, data: RangeStageBars,
                               policy: RangeStagePolicy, decision_utc: datetime) -> RangeStageReceipt:
    if type(receipt) is not RangeStageReceipt:
        raise TypeError("P399_EXACT_STAGE_RECEIPT_REQUIRED")
    expected = compute_range_stage_receipt(rule, data, policy, decision_utc)
    if not _same_typed_receipt(receipt, expected):
        raise ValueError("P399_STAGE_RECEIPT_REBUILD_MISMATCH")
    return expected


def summarize_range_stage_research(receipt: object, rule: str, data: RangeStageBars,
                                    policy: RangeStagePolicy, decision_utc: datetime) -> dict[str, object]:
    verified = verify_range_stage_receipt(receipt, rule, data, policy, decision_utc)
    return {"rule": verified.rule, "observed_phase_count": sum(verified.phase_flags),
            "research_only": True, "source_numeric_approved": False,
            "release_ready": False, "action": "NO_SIGNAL"}


@dataclass(frozen=True, slots=True)
class PairedRangeStageResearch:
    buy: RangeStageReceipt
    sell: RangeStageReceipt
    dual_confirm_conflict: bool
    action: str = "NO_SIGNAL"
    release_ready: bool = False


def compute_paired_range_stage_research(data: RangeStageBars, policy: RangeStagePolicy,
                                        decision_utc: datetime) -> PairedRangeStageResearch:
    buy = compute_range_stage_receipt("B3", data, policy, decision_utc)
    sell = compute_range_stage_receipt("S4", data, policy, decision_utc)
    return PairedRangeStageResearch(buy, sell, buy.phase_flags[-1] and sell.phase_flags[-1])


@dataclass(frozen=True, slots=True)
class RangeReplayWindow:
    data: RangeStageBars
    decision_utc: datetime


def _stream_identity(bar: MarketBar) -> tuple[object, ...]:
    return (bar.key.instrument_version, bar.key.calendar_version, bar.key.timeframe,
            bar.key.side, bar.key.aggregation_version, bar.observation.provider_id,
            bar.observation.stream_id)


def _record_history(data: RangeStageBars, history: dict[object, MarketBar],
                    streams: dict[Timeframe, tuple[object, ...]]) -> None:
    for bar in data.four_hour + data.hourly + data.trigger_m15:
        identity = _stream_identity(bar)
        if streams.setdefault(bar.key.timeframe, identity) != identity:
            raise ValueError("P401_REPLAY_STREAM_DRIFT")
        key = bar.key
        if key in history and not _same_typed_receipt(history[key], bar):
            raise ValueError("P401_REPLAY_SHARED_HISTORY_REWRITE")
        history[key] = bar


def replay_range_stage_research(windows: tuple[RangeReplayWindow, ...],
                                policy: RangeStagePolicy) -> tuple[PairedRangeStageResearch, ...]:
    if type(windows) is not tuple or not 1 <= len(windows) <= 128:
        raise ValueError("P401_BOUNDED_IMMUTABLE_WINDOWS")
    history: dict[object, MarketBar] = {}
    streams: dict[Timeframe, tuple[object, ...]] = {}
    results: list[PairedRangeStageResearch] = []
    prior_decision: datetime | None = None
    for window in windows:
        if type(window) is not RangeReplayWindow:
            raise TypeError("P401_EXACT_REPLAY_WINDOW")
        cutoff = validate_range_stage_inputs(window.data, policy, window.decision_utc)
        if prior_decision is not None and cutoff <= prior_decision:
            raise ValueError("P401_REPLAY_NONCAUSAL_OR_OVERLAPPING_WINDOW")
        _record_history(window.data, history, streams)
        results.append(compute_paired_range_stage_research(window.data, policy, window.decision_utc))
        prior_decision = window.decision_utc
    return tuple(results)


def verify_paired_range_stage_research(receipt: object, data: RangeStageBars,
                                       policy: RangeStagePolicy,
                                       decision_utc: datetime) -> PairedRangeStageResearch:
    if type(receipt) is not PairedRangeStageResearch:
        raise TypeError("P402_EXACT_PAIRED_RECEIPT_REQUIRED")
    expected = compute_paired_range_stage_research(data, policy, decision_utc)
    if not _same_typed_receipt(receipt, expected):
        raise ValueError("P402_PAIRED_RECEIPT_REBUILD_MISMATCH")
    return expected
