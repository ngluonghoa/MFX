"""B4/S5 first pullback pivot after a structural reversal: SIM only.

Explicit unapproved research hypotheses, not original numerical parity.
No provider, cache, trade, release or publication authority.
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
from mfx_research.confirmed_swings import SyntheticPivotParameters
from mfx_research.p044_sim_range_rejection import _id

from mfx_research.shared_pivot_selection import strict_pivot_indices

from mfx_research.shared_pivot_trend import trend_from_pivot_prices
from mfx_research.p043_remaining_entry_source_gaps import P029_BLOB, read_remaining_entry_gap_report
from mfx_research.p035_owner_proposal_intake import _same_typed_receipt

VERSION = "MFX_P403_SIM_FIRST_HL_LH_AFTER_REVERSAL_V1"


@dataclass(frozen=True, slots=True)
class FirstPivotPolicy:
    version: str
    structural: SyntheticPivotParameters
    pullback: SyntheticPivotParameters

    def __post_init__(self) -> None:
        _id(self.version, "first_pivot_policy")
        if (type(self.structural) is not SyntheticPivotParameters
                or type(self.pullback) is not SyntheticPivotParameters):
            raise TypeError("P403_EXACT_SIM_PIVOT_POLICIES")


@dataclass(frozen=True, slots=True)
class FirstPivotBars:
    four_hour: tuple[MarketBar, ...]
    hourly: tuple[MarketBar, ...]
    pullback_m15: tuple[MarketBar, ...]


def _validate_windows(data: FirstPivotBars, policy: FirstPivotPolicy,
                      decision_utc: datetime) -> datetime:
    if type(data) is not FirstPivotBars or type(policy) is not FirstPivotPolicy:
        raise TypeError("P403_EXACT_RESEARCH_INPUTS")
    ensure_utc(decision_utc, "decision_utc")
    for bars, p in ((data.four_hour, policy.structural), (data.hourly, policy.structural),
                    (data.pullback_m15, policy.pullback)):
        if (type(bars) is not tuple or not p.left_bars + p.right_bars + 2 <= len(bars) <= 128
                or any(type(b) is not MarketBar for b in bars)):
            raise ValueError("P403_BOUNDED_COMPLETE_WINDOWS")
    first = data.pullback_m15[0]
    cutoff = first.key.bar_start_utc
    pair, provider, calendar = (first.key.instrument_version, first.observation.provider_id,
                                first.key.calendar_version)
    if calendar != "SIM:UTC-CLOSED":
        raise ValueError("P403_SIM_UTC_CLOSED_REQUIRED")
    for bars, tf, asof in ((data.four_hour, Timeframe.H4, cutoff),
                           (data.hourly, Timeframe.H1, cutoff),
                           (data.pullback_m15, Timeframe.M15, decision_utc)):
        _validate_closed_synthetic(bars, tf, asof, pair, provider, calendar)
    if (data.hourly[-1].key.bar_end_utc != cutoff
            or not timedelta(0) <= cutoff - data.four_hour[-1].key.bar_end_utc < timedelta(hours=4)):
        raise ValueError("P403_PREKNOWN_CURRENT_STRUCTURAL_CONTEXT")
    return cutoff


@dataclass(frozen=True, slots=True)
class PivotWitness:
    kind: str
    index: int
    price: Decimal
    candidate_end: datetime
    known_at: datetime


def _prefix_pivots(bars: tuple[MarketBar, ...],
                   policy: SyntheticPivotParameters) -> tuple[PivotWitness, ...]:
    prices = tuple((bar.high, bar.low) for bar in bars)
    result = []
    for i, kind in strict_pivot_indices(prices, policy.left_bars, policy.right_bars):
        candidate = bars[i]
        local = bars[i-policy.left_bars:i+policy.right_bars+1]
        known = max(max(b.first_known_utc, b.observation.retrieved_at_utc) for b in local)
        result.append(PivotWitness(kind, i, candidate.high if kind == "HIGH" else candidate.low,
                                   candidate.key.bar_end_utc, known))
    return tuple(result)


def preknown_structure_pivots(data: FirstPivotBars, policy: FirstPivotPolicy,
                              decision_utc: datetime) -> tuple[tuple[PivotWitness, ...], ...]:
    _validate_windows(data, policy, decision_utc)
    return tuple(tuple(p for p in _prefix_pivots(bars[:-1], policy.structural)
                       if p.known_at <= bars[-1].key.bar_start_utc)
                 for bars in (data.four_hour, data.hourly))


@dataclass(frozen=True, slots=True)
class ReversalWitness:
    timeframe: Timeframe
    break_level: Decimal
    invalidation_level: Decimal
    known_at: datetime
    event_end: datetime


def _rule(rule: str) -> None:
    if type(rule) is not str or rule not in ("B4", "S5"):
        raise ValueError("P405_ONLY_B4_S5")


def _closed_reversal(rule: str, bars: tuple[MarketBar, ...],
                     pivots: tuple[PivotWitness, ...]) -> ReversalWitness | None:
    highs = tuple(p.price for p in pivots if p.kind == "HIGH")
    lows = tuple(p.price for p in pivots if p.kind == "LOW")
    trend = trend_from_pivot_prices(highs, lows)
    last, prior = bars[-1], bars[-2]
    if rule == "B4" and trend == "DOWN" and prior.close <= highs[-1] < last.close:
        level, stop = highs[-1], lows[-1]
    elif rule == "S5" and trend == "UP" and prior.close >= lows[-1] > last.close:
        level, stop = lows[-1], highs[-1]
    else:
        return None
    known = max(last.first_known_utc, last.observation.retrieved_at_utc)
    return ReversalWitness(last.key.timeframe, level, stop, known, last.key.bar_end_utc)


def observe_reversal_context(rule: str, data: FirstPivotBars, policy: FirstPivotPolicy,
                             decision_utc: datetime) -> tuple[ReversalWitness | None, ...]:
    _rule(rule)
    scans = preknown_structure_pivots(data, policy, decision_utc)
    return tuple(_closed_reversal(rule, bars, scan)
                 for bars, scan in zip((data.four_hour, data.hourly), scans))

@dataclass(frozen=True, slots=True)
class AgreedReversal:
    h4: ReversalWitness
    h1: ReversalWitness
    invalidation_level: Decimal
    known_at: datetime


def agreed_reversal_context(rule: str, data: FirstPivotBars, policy: FirstPivotPolicy,
                            decision_utc: datetime) -> AgreedReversal | None:
    h4, h1 = observe_reversal_context(rule, data, policy, decision_utc)
    if h4 is None or h1 is None:
        return None
    levels = (h4.invalidation_level, h1.invalidation_level)
    level = max(levels) if rule == "B4" else min(levels)
    return AgreedReversal(h4, h1, level, max(h4.known_at, h1.known_at))

@dataclass(frozen=True, slots=True)
class PullbackWatch:
    index: int
    known_at: datetime


def _known(bar: MarketBar) -> datetime:
    return max(bar.first_known_utc, bar.observation.retrieved_at_utc)


def _preserves_structure(rule: str, bar: MarketBar, level: Decimal) -> bool:
    return bar.low > level if rule == "B4" else bar.high < level


def observe_first_pullback(rule: str, data: FirstPivotBars, policy: FirstPivotPolicy,
                           decision_utc: datetime) -> PullbackWatch | None:
    context = agreed_reversal_context(rule, data, policy, decision_utc)
    if context is None:
        return None
    prior = data.hourly[-1]
    for index, bar in enumerate(data.pullback_m15):
        if _known(prior) > bar.key.bar_start_utc:
            return None
        if not _preserves_structure(rule, bar, context.invalidation_level):
            return None
        adverse = bar.close < prior.close if rule == "B4" else bar.close > prior.close
        if adverse:
            return PullbackWatch(index, _known(bar))
        prior = bar
    return None

def first_confirmed_pullback_pivot(rule: str, data: FirstPivotBars, policy: FirstPivotPolicy,
                                   decision_utc: datetime) -> PivotWitness | None:
    context = agreed_reversal_context(rule, data, policy, decision_utc)
    watch = observe_first_pullback(rule, data, policy, decision_utc)
    if context is None or watch is None:
        return None
    bars = data.pullback_m15
    kind = "LOW" if rule == "B4" else "HIGH"
    for pivot in _prefix_pivots(bars, policy.pullback):
        if pivot.kind != kind or pivot.index < watch.index:
            continue
        prefix = bars[:pivot.index + policy.pullback.right_bars + 1]
        if not all(_preserves_structure(rule, b, context.invalidation_level) for b in prefix):
            return None
        return pivot
    return None

@dataclass(frozen=True, slots=True)
class FirstPivotEarly:
    pivot: PivotWitness
    confirmation_index: int
    micro_level: Decimal
    known_at: datetime


def observe_first_pivot_early(rule: str, data: FirstPivotBars, policy: FirstPivotPolicy,
                              decision_utc: datetime) -> FirstPivotEarly | None:
    pivot = first_confirmed_pullback_pivot(rule, data, policy, decision_utc)
    if pivot is None:
        return None
    bars = data.pullback_m15
    end = pivot.index + policy.pullback.right_bars
    candidate, confirmation = bars[pivot.index], bars[end]
    reclaimed = confirmation.close > candidate.close if rule == "B4" else confirmation.close < candidate.close
    if not reclaimed:
        return None
    prefix = bars[:end + 1]
    level = max(b.high for b in prefix) if rule == "B4" else min(b.low for b in prefix)
    return FirstPivotEarly(pivot, end, level, max(_known(b) for b in prefix))

def observe_first_pivot_confirm(rule: str, data: FirstPivotBars, policy: FirstPivotPolicy,
                                decision_utc: datetime) -> datetime | None:
    context = agreed_reversal_context(rule, data, policy, decision_utc)
    early = observe_first_pivot_early(rule, data, policy, decision_utc)
    if context is None or early is None:
        return None
    bars = data.pullback_m15
    for index in range(early.confirmation_index + 1, len(bars)):
        prior, bar = bars[index - 1], bars[index]
        if not _preserves_structure(rule, bar, context.invalidation_level):
            return None
        if max(early.known_at, _known(prior)) > bar.key.bar_start_utc:
            continue
        crossed = (prior.close <= early.micro_level < bar.close if rule == "B4"
                   else prior.close >= early.micro_level > bar.close)
        if crossed:
            return _known(bar)
    return None

@dataclass(frozen=True, slots=True)
class FirstPivotReceipt:
    rule: str
    version: str
    source_blob: str
    phase_anchors: tuple[int, ...]
    input_sha256: str
    decision_utc: datetime
    context: AgreedReversal | None
    watch: PullbackWatch | None
    early: FirstPivotEarly | None
    confirm_known_at: datetime | None
    phase_flags: tuple[bool, bool, bool, bool]
    source_numeric_approved: bool = False
    release_ready: bool = False
    action: str = "NO_SIGNAL"


def _first_pivot_anchors(rule: str) -> tuple[int, ...]:
    _rule(rule)
    row = next(r for r in read_remaining_entry_gap_report().rules if r.label == rule)
    anchors = (51, 52, 53, 54) if rule == "B4" else (150, 151, 152, 153)
    if (row.pair_id != "E04" or row.source_numeric_approval
            or row.eligible_for_confirmed_signal
            or tuple(p.original_source_paragraph_index for p in row.phases) != anchors
            or tuple(p.phase for p in row.phases) != ("R0", "R_C", "R_E", "R_F")):
        raise ValueError("P411_UNAPPROVED_E04_PHASE_ANCHORS_REQUIRED")
    return anchors


def _first_pivot_digest(rule: str, data: FirstPivotBars, policy: FirstPivotPolicy,
                        decision_utc: datetime) -> str:
    record = {"version": VERSION, "source": P029_BLOB, "rule": rule,
              "bars": asdict(data), "policy": asdict(policy), "asof": decision_utc.isoformat()}
    return sha256(json.dumps(record, sort_keys=True, separators=(",", ":"),
                             default=str).encode("utf-8")).hexdigest()


def compute_first_pivot_receipt(rule: str, data: FirstPivotBars, policy: FirstPivotPolicy,
                                decision_utc: datetime) -> FirstPivotReceipt:
    anchors = _first_pivot_anchors(rule)
    context = agreed_reversal_context(rule, data, policy, decision_utc)
    watch = observe_first_pullback(rule, data, policy, decision_utc)
    early = observe_first_pivot_early(rule, data, policy, decision_utc)
    confirmed = observe_first_pivot_confirm(rule, data, policy, decision_utc)
    flags = (context is not None, watch is not None, early is not None, confirmed is not None)
    return FirstPivotReceipt(rule, VERSION, P029_BLOB, anchors,
                             _first_pivot_digest(rule, data, policy, decision_utc),
                             decision_utc, context, watch, early, confirmed, flags)

def verify_first_pivot_receipt(receipt: object, rule: str, data: FirstPivotBars,
                               policy: FirstPivotPolicy, decision_utc: datetime) -> FirstPivotReceipt:
    if type(receipt) is not FirstPivotReceipt:
        raise TypeError("P412_TYPED_FIRST_PIVOT_RECEIPT_REQUIRED")
    rebuilt = compute_first_pivot_receipt(rule, data, policy, decision_utc)
    if not _same_typed_receipt(receipt, rebuilt):
        raise ValueError("P412_FIRST_PIVOT_RECEIPT_MISMATCH")
    return rebuilt


def summarize_first_pivot_research(receipt: object, rule: str, data: FirstPivotBars,
                                   policy: FirstPivotPolicy, decision_utc: datetime) -> dict[str, object]:
    checked = verify_first_pivot_receipt(receipt, rule, data, policy, decision_utc)
    return {"rule": checked.rule, "observed_phase_count": sum(checked.phase_flags),
            "research_only": True, "source_numeric_approved": False,
            "release_ready": False, "action": "NO_SIGNAL"}

@dataclass(frozen=True, slots=True)
class PairedFirstPivotResearch:
    long: FirstPivotReceipt
    short: FirstPivotReceipt
    dual_confirm_conflict: bool
    action: str = "NO_SIGNAL"
    release_ready: bool = False


def compute_paired_first_pivot_research(data: FirstPivotBars, policy: FirstPivotPolicy,
                                        decision_utc: datetime) -> PairedFirstPivotResearch:
    long = compute_first_pivot_receipt("B4", data, policy, decision_utc)
    short = compute_first_pivot_receipt("S5", data, policy, decision_utc)
    conflict = long.confirm_known_at is not None and short.confirm_known_at is not None
    return PairedFirstPivotResearch(long, short, conflict)

def verify_paired_first_pivot_research(receipt: object, data: FirstPivotBars,
                                       policy: FirstPivotPolicy,
                                       decision_utc: datetime) -> PairedFirstPivotResearch:
    if type(receipt) is not PairedFirstPivotResearch:
        raise TypeError("P414_TYPED_PAIRED_FIRST_PIVOT_REQUIRED")
    fresh = compute_paired_first_pivot_research(data, policy, decision_utc)
    if not _same_typed_receipt(receipt, fresh):
        raise ValueError("P414_PAIRED_FIRST_PIVOT_MISMATCH")
    return fresh

@dataclass(frozen=True, slots=True)
class FirstPivotReplayWindow:
    data: FirstPivotBars
    decision_utc: datetime


def _verify_expanding_pullback(previous: FirstPivotReplayWindow,
                               current: FirstPivotReplayWindow) -> None:
    old, new = previous.data, current.data
    count = len(old.pullback_m15)
    if (current.decision_utc <= previous.decision_utc
            or len(new.pullback_m15) <= count):
        raise ValueError("P415_STRICTLY_EXPANDING_REPLAY_REQUIRED")
    if (not _same_typed_receipt(old.four_hour, new.four_hour)
            or not _same_typed_receipt(old.hourly, new.hourly)
            or not _same_typed_receipt(old.pullback_m15, new.pullback_m15[:count])):
        raise ValueError("P415_REPLAY_HISTORY_REWRITE")
    if new.pullback_m15[count].key.bar_start_utc < previous.decision_utc:
        raise ValueError("P415_REPLAY_NEW_BAR_ALREADY_OPEN")


def replay_first_pivot_research(windows: tuple[FirstPivotReplayWindow, ...],
                                 policy: FirstPivotPolicy) -> tuple[PairedFirstPivotResearch, ...]:
    if type(windows) is not tuple or not 1 <= len(windows) <= 128:
        raise ValueError("P415_BOUNDED_REPLAY_WINDOWS_REQUIRED")
    results = []
    previous = None
    for window in windows:
        if type(window) is not FirstPivotReplayWindow:
            raise TypeError("P415_TYPED_REPLAY_WINDOW_REQUIRED")
        _validate_windows(window.data, policy, window.decision_utc)
        if previous is not None:
            _verify_expanding_pullback(previous, window)
        results.append(compute_paired_first_pivot_research(window.data, policy, window.decision_utc))
        previous = window
    return tuple(results)
