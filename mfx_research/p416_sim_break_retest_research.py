"""E05 B5/S7 breakout/retest, offline explicit SIM hypotheses only.

No frozen source numerical approval, provider, cache, broker or signal authority.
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
from mfx_research.shared_pivot_selection import strict_pivot_indices
from mfx_research.shared_h1_features import mean_true_range
from mfx_research.p044_sim_range_rejection import _id, _multiple
from mfx_research.p043_remaining_entry_source_gaps import P029_BLOB, read_remaining_entry_gap_report
from mfx_research.p035_owner_proposal_intake import _same_typed_receipt

VERSION = "MFX_P416_SIM_E05_BREAK_RETEST_V1"


@dataclass(frozen=True, slots=True)
class BreakRetestPolicy:
    version: str
    pivot: SyntheticPivotParameters
    h1_tr_period: int
    max_retest_bars: int
    retest_tr_multiple: Decimal
    chase_tr_multiple: Decimal

    def __post_init__(self) -> None:
        _id(self.version, "break_retest_policy")
        if type(self.pivot) is not SyntheticPivotParameters:
            raise TypeError("P416_EXACT_SIM_PIVOT_POLICY")
        if type(self.h1_tr_period) is not int or not 1 <= self.h1_tr_period <= 64:
            raise ValueError("P416_EXPLICIT_PREBREAK_TR_PERIOD")
        if type(self.max_retest_bars) is not int or not 2 <= self.max_retest_bars <= 128:
            raise ValueError("P416_EXPLICIT_BOUNDED_RETEST_WINDOW")
        _multiple(self.retest_tr_multiple, "retest_tr_multiple")
        _multiple(self.chase_tr_multiple, "chase_tr_multiple")


@dataclass(frozen=True, slots=True)
class BreakRetestBars:
    h4: tuple[MarketBar, ...]
    h1: tuple[MarketBar, ...]
    retest: tuple[MarketBar, ...]


def validate_break_retest_windows(bars: BreakRetestBars, policy: BreakRetestPolicy,
                                  decision_utc: datetime) -> datetime:
    if type(bars) is not BreakRetestBars or type(policy) is not BreakRetestPolicy:
        raise TypeError("P416_EXACT_RETEST_INPUTS")
    ensure_utc(decision_utc, "decision_utc")
    width = policy.pivot.left_bars + policy.pivot.right_bars + 2
    for rows, minimum, maximum in ((bars.h4, width, 128),
                                    (bars.h1, max(width, policy.h1_tr_period+2), 128),
                                    (bars.retest, 1, policy.max_retest_bars)):
        if (type(rows) is not tuple or not minimum <= len(rows) <= maximum
                or any(type(b) is not MarketBar for b in rows)):
            raise ValueError("P416_EXACT_BOUNDED_RETEST_HISTORY")
    start = bars.retest[0]
    cutoff = start.key.bar_start_utc
    pair, provider, calendar = (start.key.instrument_version, start.observation.provider_id,
                                start.key.calendar_version)
    if calendar != "SIM:UTC-CLOSED":
        raise ValueError("P416_EXPLICIT_SIM_UTC_GRID")
    for rows, tf, asof in ((bars.h4, Timeframe.H4, cutoff), (bars.h1, Timeframe.H1, cutoff),
                           (bars.retest, Timeframe.M15, decision_utc)):
        _validate_closed_synthetic(rows, tf, asof, pair, provider, calendar)
    if (bars.h1[-1].key.bar_end_utc != cutoff
            or not timedelta(0) <= cutoff - bars.h4[-1].key.bar_end_utc < timedelta(hours=4)):
        raise ValueError("P416_CURRENT_PREKNOWN_BREAKOUT_CONTEXT")
    return cutoff

@dataclass(frozen=True, slots=True)
class BreakPivot:
    timeframe: Timeframe
    index: int
    price: Decimal
    known_at: datetime


def _require_retest_side(rule: str) -> None:
    if type(rule) is not str or rule not in ("B5", "S7"):
        raise ValueError("P417_ONLY_E05_B5_S7")


def _bar_available_at(bar: MarketBar) -> datetime:
    return max(bar.first_known_utc, bar.observation.retrieved_at_utc)


def _latest_break_pivot(rule: str, rows: tuple[MarketBar, ...],
                         policy: SyntheticPivotParameters) -> BreakPivot | None:
    prefix = rows[:-1]
    cutoff = rows[-1].key.bar_start_utc
    prices = tuple((b.high, b.low) for b in prefix)
    expected = "HIGH" if rule == "B5" else "LOW"
    candidates = strict_pivot_indices(prices, policy.left_bars, policy.right_bars)
    for index, kind in reversed(candidates):
        if kind != expected:
            continue
        local = prefix[index-policy.left_bars:index+policy.right_bars+1]
        known = max(_bar_available_at(b) for b in local)
        if known <= cutoff:
            price = prefix[index].high if kind == "HIGH" else prefix[index].low
            return BreakPivot(rows[-1].key.timeframe, index, price, known)
    return None


def preknown_breakout_pivots(rule: str, bars: BreakRetestBars, policy: BreakRetestPolicy,
                              decision_utc: datetime) -> tuple[BreakPivot | None, BreakPivot | None]:
    _require_retest_side(rule)
    validate_break_retest_windows(bars, policy, decision_utc)
    return (_latest_break_pivot(rule, bars.h4, policy.pivot),
            _latest_break_pivot(rule, bars.h1, policy.pivot))

@dataclass(frozen=True, slots=True)
class BreakoutEvent:
    pivot: BreakPivot
    event_end: datetime
    known_at: datetime
    event_id: str


def _breakout_identity(rule: str, rows: tuple[MarketBar, ...], pivot: BreakPivot) -> str:
    payload = {"rule": rule, "pivot": asdict(pivot),
               "context": [asdict(b) for b in rows], "version": VERSION}
    return "SIM:E05:" + sha256(json.dumps(payload, sort_keys=True, separators=(",", ":"),
                                         default=str).encode("utf-8")).hexdigest()


def _closed_breakout(rule: str, rows: tuple[MarketBar, ...],
                      pivot: BreakPivot | None) -> BreakoutEvent | None:
    if pivot is None:
        return None
    prior, last = rows[-2:]
    if _bar_available_at(prior) > last.key.bar_start_utc:
        return None
    crossed = (prior.close <= pivot.price < last.close if rule == "B5"
               else prior.close >= pivot.price > last.close)
    if not crossed:
        return None
    return BreakoutEvent(pivot, last.key.bar_end_utc, _bar_available_at(last),
                         _breakout_identity(rule, rows, pivot))


def observe_breakout_events(rule: str, bars: BreakRetestBars, policy: BreakRetestPolicy,
                             decision_utc: datetime) -> tuple[BreakoutEvent | None, BreakoutEvent | None]:
    h4, h1 = preknown_breakout_pivots(rule, bars, policy, decision_utc)
    return (_closed_breakout(rule, bars.h4, h4), _closed_breakout(rule, bars.h1, h1))

@dataclass(frozen=True, slots=True)
class BreakRetestContext:
    h4: BreakoutEvent
    h1: BreakoutEvent
    prebreak_mean_tr: Decimal
    known_at: datetime


def compute_break_retest_context(rule: str, bars: BreakRetestBars, policy: BreakRetestPolicy,
                                  decision_utc: datetime) -> BreakRetestContext | None:
    h4, h1 = observe_breakout_events(rule, bars, policy, decision_utc)
    if h4 is None or h1 is None:
        return None
    mean = mean_true_range(bars.h1[:-1], policy.h1_tr_period)
    if not mean.is_finite() or mean <= 0:
        raise ValueError("P419_POSITIVE_PREBREAK_TRUE_RANGE_REQUIRED")
    return BreakRetestContext(h4, h1, mean, max(h4.known_at, h1.known_at))

@dataclass(frozen=True, slots=True)
class RetestWatch:
    index: int
    level: Decimal
    tolerance: Decimal
    known_at: datetime


def _inside_retest_risk(rule: str, bar: MarketBar, level: Decimal,
                        tolerance: Decimal) -> bool:
    return bar.low >= level-tolerance if rule == "B5" else bar.high <= level+tolerance


def _first_retest_touch(rule: str, previous: MarketBar, bar: MarketBar,
                         level: Decimal, tolerance: Decimal) -> bool:
    if rule == "B5":
        return previous.close > level and bar.low <= level+tolerance
    return previous.close < level and bar.high >= level-tolerance


def observe_retest_watch(rule: str, bars: BreakRetestBars, policy: BreakRetestPolicy,
                          decision_utc: datetime) -> RetestWatch | None:
    ctx = compute_break_retest_context(rule, bars, policy, decision_utc)
    if ctx is None:
        return None
    level = ctx.h1.pivot.price
    tolerance = ctx.prebreak_mean_tr * policy.retest_tr_multiple
    previous = bars.h1[-1]
    for index, bar in enumerate(bars.retest):
        if max(ctx.known_at, _bar_available_at(previous)) > bar.key.bar_start_utc:
            return None
        if not _inside_retest_risk(rule, bar, level, tolerance):
            return None
        if _first_retest_touch(rule, previous, bar, level, tolerance):
            return RetestWatch(index, level, tolerance, _bar_available_at(bar))
        previous = bar
    return None

@dataclass(frozen=True, slots=True)
class RetestEarly:
    watch: RetestWatch
    index: int
    micro_level: Decimal
    known_at: datetime


def _retest_reclaimed(rule: str, bar: MarketBar, level: Decimal) -> bool:
    return bar.close > level if rule == "B5" else bar.close < level


def observe_retest_early(rule: str, bars: BreakRetestBars, policy: BreakRetestPolicy,
                          decision_utc: datetime) -> RetestEarly | None:
    watch = observe_retest_watch(rule, bars, policy, decision_utc)
    if watch is None:
        return None
    for index in range(watch.index, min(len(bars.retest), watch.index+2)):
        bar = bars.retest[index]
        if not _inside_retest_risk(rule, bar, watch.level, watch.tolerance):
            return None
        if index > watch.index and watch.known_at > bar.key.bar_start_utc:
            return None
        if _retest_reclaimed(rule, bar, watch.level):
            prefix = bars.retest[watch.index:index+1]
            level = max(b.high for b in prefix) if rule == "B5" else min(b.low for b in prefix)
            return RetestEarly(watch, index, level, max(_bar_available_at(b) for b in prefix))
    return None

@dataclass(frozen=True, slots=True)
class RetestGeometryConfirm:
    index: int
    close: Decimal
    distance_from_pivot: Decimal
    known_at: datetime


def _crosses_retest_micro(rule: str, prior: MarketBar, current: MarketBar,
                           level: Decimal) -> bool:
    return prior.close <= level < current.close if rule == "B5" else prior.close >= level > current.close


def observe_retest_geometry_confirm(rule: str, bars: BreakRetestBars,
                                     policy: BreakRetestPolicy,
                                     decision_utc: datetime) -> RetestGeometryConfirm | None:
    ctx = compute_break_retest_context(rule, bars, policy, decision_utc)
    early = observe_retest_early(rule, bars, policy, decision_utc)
    if ctx is None or early is None:
        return None
    for index in range(early.index+1, len(bars.retest)):
        prior, bar = bars.retest[index-1:index+1]
        if not _inside_retest_risk(rule, bar, early.watch.level, early.watch.tolerance):
            return None
        if max(early.known_at, _bar_available_at(prior)) > bar.key.bar_start_utc:
            continue
        if _crosses_retest_micro(rule, prior, bar, early.micro_level):
            distance = abs(bar.close-early.watch.level)
            if distance > ctx.prebreak_mean_tr*policy.chase_tr_multiple:
                return None
            return RetestGeometryConfirm(index, bar.close, distance, _bar_available_at(bar))
    return None

@dataclass(frozen=True, slots=True)
class RetestRiskPolicy:
    version: str
    round_trip_cost: Decimal
    max_cost_to_risk: Decimal
    short_risk_allowed: bool

    def __post_init__(self) -> None:
        _id(self.version, "retest_risk_policy")
        if (type(self.round_trip_cost) is not Decimal or not self.round_trip_cost.is_finite()
                or self.round_trip_cost < 0):
            raise ValueError("P423_EXPLICIT_NONNEGATIVE_SIM_COST")
        if (type(self.max_cost_to_risk) is not Decimal or not self.max_cost_to_risk.is_finite()
                or not 0 < self.max_cost_to_risk <= 1):
            raise ValueError("P423_EXPLICIT_SIM_COST_RISK_FRACTION")
        if type(self.short_risk_allowed) is not bool:
            raise TypeError("P423_EXACT_SHORT_RISK_FLAG")


@dataclass(frozen=True, slots=True)
class RetestRiskWitness:
    geometry: RetestGeometryConfirm
    invalidation_level: Decimal
    risk_distance: Decimal
    cost_to_risk: Decimal


def evaluate_retest_sim_risk(rule: str, bars: BreakRetestBars, policy: BreakRetestPolicy,
                             decision_utc: datetime, risk: RetestRiskPolicy) -> RetestRiskWitness | None:
    _require_retest_side(rule)
    if type(risk) is not RetestRiskPolicy:
        raise TypeError("P423_EXACT_SIM_RISK_POLICY_REQUIRED")
    if rule == "S7" and not risk.short_risk_allowed:
        return None
    geometry = observe_retest_geometry_confirm(rule, bars, policy, decision_utc)
    watch = observe_retest_watch(rule, bars, policy, decision_utc)
    if geometry is None or watch is None:
        return None
    stop = watch.level-watch.tolerance if rule == "B5" else watch.level+watch.tolerance
    distance = geometry.close-stop if rule == "B5" else stop-geometry.close
    if stop <= 0 or distance <= 0 or risk.round_trip_cost > distance*risk.max_cost_to_risk:
        return None
    return RetestRiskWitness(geometry, stop, distance, risk.round_trip_cost/distance)

@dataclass(frozen=True, slots=True)
class BreakRetestReceipt:
    rule: str
    version: str
    source_blob: str
    phase_anchors: tuple[int, ...]
    input_sha256: str
    decision_utc: datetime
    context: BreakRetestContext | None
    watch: RetestWatch | None
    early: RetestEarly | None
    geometry: RetestGeometryConfirm | None
    risk: RetestRiskWitness | None
    phase_flags: tuple[bool, bool, bool, bool]
    source_numeric_approved: bool = False
    release_ready: bool = False
    action: str = "NO_SIGNAL"


def _retest_source_anchors(rule: str) -> tuple[int, ...]:
    _require_retest_side(rule)
    row = next(r for r in read_remaining_entry_gap_report().rules if r.label == rule)
    anchors = (62, 63, 64, 65) if rule == "B5" else (172, 173, 174, 175)
    if (row.pair_id != "E05" or row.source_numeric_approval or row.eligible_for_confirmed_signal
            or tuple(p.original_source_paragraph_index for p in row.phases) != anchors
            or tuple(p.phase for p in row.phases) != ("R0", "R_C", "R_E", "R_F")):
        raise ValueError("P424_UNAPPROVED_E05_PHASE_ANCHORS_REQUIRED")
    return anchors


def _retest_digest(rule: str, bars: BreakRetestBars, policy: BreakRetestPolicy,
                   decision_utc: datetime, risk: RetestRiskPolicy) -> str:
    record = {"version": VERSION, "source": P029_BLOB, "rule": rule,
              "bars": asdict(bars), "policy": asdict(policy), "risk": asdict(risk),
              "asof": decision_utc.isoformat()}
    return sha256(json.dumps(record, sort_keys=True, separators=(",", ":"),
                             default=str).encode("utf-8")).hexdigest()


def compute_break_retest_receipt(rule: str, bars: BreakRetestBars, policy: BreakRetestPolicy,
                                 decision_utc: datetime, risk: RetestRiskPolicy) -> BreakRetestReceipt:
    anchors = _retest_source_anchors(rule)
    context = compute_break_retest_context(rule, bars, policy, decision_utc)
    watch = observe_retest_watch(rule, bars, policy, decision_utc)
    early = observe_retest_early(rule, bars, policy, decision_utc)
    geometry = observe_retest_geometry_confirm(rule, bars, policy, decision_utc)
    risk_witness = evaluate_retest_sim_risk(rule, bars, policy, decision_utc, risk)
    flags = (context is not None, watch is not None, early is not None, risk_witness is not None)
    return BreakRetestReceipt(rule, VERSION, P029_BLOB, anchors,
                              _retest_digest(rule, bars, policy, decision_utc, risk),
                              decision_utc, context, watch, early, geometry, risk_witness, flags)

def verify_break_retest_receipt(receipt: object, rule: str, bars: BreakRetestBars,
                                policy: BreakRetestPolicy, decision_utc: datetime,
                                risk: RetestRiskPolicy) -> BreakRetestReceipt:
    if type(receipt) is not BreakRetestReceipt:
        raise TypeError("P425_TYPED_E05_RECEIPT_REQUIRED")
    rebuilt = compute_break_retest_receipt(rule, bars, policy, decision_utc, risk)
    if not _same_typed_receipt(receipt, rebuilt):
        raise ValueError("P425_E05_RECEIPT_MISMATCH")
    return rebuilt


def summarize_break_retest_research(receipt: object, rule: str, bars: BreakRetestBars,
                                    policy: BreakRetestPolicy, decision_utc: datetime,
                                    risk: RetestRiskPolicy) -> dict[str, object]:
    checked = verify_break_retest_receipt(receipt, rule, bars, policy, decision_utc, risk)
    return {"rule": checked.rule, "observed_phase_count": sum(checked.phase_flags),
            "research_only": True, "source_numeric_approved": False,
            "release_ready": False, "action": "NO_SIGNAL"}

@dataclass(frozen=True, slots=True)
class PairedBreakRetestResearch:
    long: BreakRetestReceipt
    short: BreakRetestReceipt
    dual_confirm_conflict: bool
    release_ready: bool = False
    action: str = "NO_SIGNAL"


def compute_paired_break_retest_research(bars: BreakRetestBars, policy: BreakRetestPolicy,
                                         decision_utc: datetime,
                                         risk: RetestRiskPolicy) -> PairedBreakRetestResearch:
    long = compute_break_retest_receipt("B5", bars, policy, decision_utc, risk)
    short = compute_break_retest_receipt("S7", bars, policy, decision_utc, risk)
    conflict = long.risk is not None and short.risk is not None
    return PairedBreakRetestResearch(long, short, conflict)

def verify_paired_break_retest_research(receipt: object, bars: BreakRetestBars,
                                        policy: BreakRetestPolicy, decision_utc: datetime,
                                        risk: RetestRiskPolicy) -> PairedBreakRetestResearch:
    if type(receipt) is not PairedBreakRetestResearch:
        raise TypeError("P427_TYPED_PAIRED_E05_REQUIRED")
    fresh = compute_paired_break_retest_research(bars, policy, decision_utc, risk)
    if not _same_typed_receipt(receipt, fresh):
        raise ValueError("P427_PAIRED_E05_MISMATCH")
    return fresh

@dataclass(frozen=True, slots=True)
class BreakRetestReplayWindow:
    bars: BreakRetestBars
    decision_utc: datetime


def _validate_retest_expansion(previous: BreakRetestReplayWindow,
                               current: BreakRetestReplayWindow) -> None:
    old, new = previous.bars, current.bars
    count = len(old.retest)
    if current.decision_utc <= previous.decision_utc or len(new.retest) <= count:
        raise ValueError("P428_STRICTLY_EXPANDING_REPLAY_REQUIRED")
    if (not _same_typed_receipt(old.h4, new.h4) or not _same_typed_receipt(old.h1, new.h1)
            or not _same_typed_receipt(old.retest, new.retest[:count])):
        raise ValueError("P428_REPLAY_HISTORY_REWRITE")
    if new.retest[count].key.bar_start_utc < previous.decision_utc:
        raise ValueError("P428_REPLAY_NEW_BAR_ALREADY_OPEN")


def replay_break_retest_research(windows: tuple[BreakRetestReplayWindow, ...],
                                  policy: BreakRetestPolicy,
                                  risk: RetestRiskPolicy) -> tuple[PairedBreakRetestResearch, ...]:
    if type(windows) is not tuple or not 1 <= len(windows) <= 128:
        raise ValueError("P428_BOUNDED_REPLAY_WINDOWS_REQUIRED")
    results = []
    previous = None
    for window in windows:
        if type(window) is not BreakRetestReplayWindow:
            raise TypeError("P428_TYPED_REPLAY_WINDOW_REQUIRED")
        validate_break_retest_windows(window.bars, policy, window.decision_utc)
        if previous is not None:
            _validate_retest_expansion(previous, window)
        results.append(compute_paired_break_retest_research(window.bars, policy, window.decision_utc, risk))
        previous = window
    return tuple(results)
