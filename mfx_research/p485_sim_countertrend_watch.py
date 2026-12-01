"""B7/FX-S11 countertrend research watch; never an entry or exit instruction."""
from __future__ import annotations

from dataclasses import asdict, dataclass
from hashlib import sha256
import json
from datetime import datetime, timedelta
from decimal import Decimal

from forex_trading.quotes import Quote, QuoteQuality

from mfx_research.p030_approved_nonentry_design import CONTRACT_SHA, P029_AUDIT_SHA, read_22_zone_design_manifest
from mfx_research.p035_owner_proposal_intake import _same_typed_receipt
from mfx_research.p027_signal_source_audit import read_source_evidence_matrix
from mfx_research.p044_sim_range_rejection import _id, _multiple
from mfx_research.shared_h1_features import mean_true_range
from mfx_research.p471_sim_major_reversal_research import (
    MajorReversalBars, MajorReversalPolicy, MajorTrend, observe_major_trends,
    validate_major_reversal_inputs, _require_major_sim_quote,
)

VERSION = "MFX_P485_SIM_COUNTERTREND_WATCH_V1"


@dataclass(frozen=True, slots=True)
class CountertrendWatchPolicy:
    version: str
    structure: MajorReversalPolicy

    def __post_init__(self) -> None:
        _id(self.version,"countertrend_watch")
        if type(self.structure) is not MajorReversalPolicy:
            raise TypeError("P485_EXACT_STRUCTURE_POLICY")


def _watch_role(label: str) -> None:
    if type(label) is not str or label not in ("B7","FX-S11"):
        raise ValueError("P485_ONLY_COUNTERTREND_WATCH_LABELS")
    receipt = read_22_zone_design_manifest()
    zone = next(z for z in receipt.zones if z.label == label)
    if (zone.purpose != "WATCH_ONLY" or zone.can_open_new_position
            or zone.requires_verified_open_short or receipt.release_ready):
        raise ValueError("P485_EXACT_WATCH_ONLY_ROLE")


def validate_countertrend_inputs(label: str, data: MajorReversalBars,
                                 policy: CountertrendWatchPolicy, decision: datetime) -> datetime:
    _watch_role(label)
    if type(policy) is not CountertrendWatchPolicy:
        raise TypeError("P485_TYPED_WATCH_POLICY")
    cutoff = validate_major_reversal_inputs(data,policy.structure,decision)
    if data.confirm_h4 or data.confirm_d1:
        raise ValueError("P485_NO_ENTRY_CONFIRMATION_WINDOWS")
    return cutoff


@dataclass(frozen=True, slots=True)
class CountertrendRegime:
    label: str
    cutoff: datetime
    daily: MajorTrend
    four_hour: MajorTrend
    watch_only: bool = True


def observe_countertrend_regime(label: str, data: MajorReversalBars,
                                  policy: CountertrendWatchPolicy,
                                  decision: datetime) -> CountertrendRegime | None:
    cutoff = validate_countertrend_inputs(label,data,policy,decision)
    daily,four = observe_major_trends(data,policy.structure,decision)
    required = "DOWN" if label == "B7" else "UP"
    if daily.direction != required or four.direction != required:
        return None
    return CountertrendRegime(label,cutoff,daily,four)


@dataclass(frozen=True, slots=True)
class CountertrendLevelPolicy:
    version: str
    min_extension_tr: Decimal
    max_near_tr: Decimal

    def __post_init__(self) -> None:
        _id(self.version,"countertrend_level")
        _multiple(self.min_extension_tr,"min_extension_tr")
        _multiple(self.max_near_tr,"max_near_tr")


@dataclass(frozen=True, slots=True)
class CountertrendLevel:
    regime: CountertrendRegime
    level: Decimal
    prior_close: Decimal
    mean_tr: Decimal
    extension: Decimal


def observe_countertrend_level(label: str, data: MajorReversalBars,
                                 policy: CountertrendWatchPolicy, decision: datetime,
                                 levels: CountertrendLevelPolicy) -> CountertrendLevel | None:
    if type(levels) is not CountertrendLevelPolicy:
        raise TypeError("P487_TYPED_LEVEL_POLICY")
    regime = observe_countertrend_regime(label,data,policy,decision)
    if regime is None:
        return None
    kind = "LOW" if label == "B7" else "HIGH"
    level = next(p.price for p in reversed(regime.four_hour.pivots) if p.kind == kind)
    tr = mean_true_range(data.h1,policy.structure.h1_tr_period)
    if tr <= 0:
        raise ValueError("P487_POSITIVE_PRIOR_TR")
    prior = data.h1[-1].close
    extension = (prior-level if label == "B7" else level-prior)
    if extension < tr*levels.min_extension_tr:
        return None
    return CountertrendLevel(regime,level,prior,tr,extension)


@dataclass(frozen=True, slots=True)
class CountertrendReaction:
    level: CountertrendLevel
    index: int
    extreme: Decimal
    micro_level: Decimal
    known_at: datetime


def observe_countertrend_reaction(label: str, data: MajorReversalBars,
                                    policy: CountertrendWatchPolicy, decision: datetime,
                                    levels: CountertrendLevelPolicy) -> CountertrendReaction | None:
    c = observe_countertrend_level(label,data,policy,decision,levels)
    if c is None:
        return None
    near = c.mean_tr*levels.max_near_tr
    for i,b in enumerate(data.m15):
        extreme,micro = (b.low,b.high) if label == "B7" else (b.high,b.low)
        distance = extreme-c.level if label == "B7" else c.level-extreme
        if distance < -near:
            return None
        if distance <= near:
            return CountertrendReaction(c,i,extreme,micro,
                                        max(b.first_known_utc,b.observation.retrieved_at_utc))
    return None


@dataclass(frozen=True, slots=True)
class CountertrendReclaim:
    reaction: CountertrendReaction
    index: int
    close: Decimal
    known_at: datetime
    watch_only: bool = True


def observe_countertrend_reclaim(label: str, data: MajorReversalBars,
                                   policy: CountertrendWatchPolicy, decision: datetime,
                                   levels: CountertrendLevelPolicy) -> CountertrendReclaim | None:
    reaction = observe_countertrend_reaction(label,data,policy,decision,levels)
    if reaction is None:
        return None
    for i in range(reaction.index+1,len(data.m15)):
        b,prior = data.m15[i],data.m15[i-1]
        if reaction.known_at > b.key.bar_start_utc:
            continue
        if label == "B7":
            if b.low < reaction.extreme:
                return None
            crossed = prior.close <= reaction.micro_level < b.close
        else:
            if b.high > reaction.extreme:
                return None
            crossed = prior.close >= reaction.micro_level > b.close
        if crossed:
            return CountertrendReclaim(reaction,i,b.close,
                                       max(b.first_known_utc,b.observation.retrieved_at_utc))
    return None


@dataclass(frozen=True, slots=True)
class CountertrendQuotePolicy:
    version: str
    max_age: timedelta
    max_spread_tr: Decimal

    def __post_init__(self) -> None:
        _id(self.version,"countertrend_quote")
        if type(self.max_age) is not timedelta or self.max_age <= timedelta(0):
            raise ValueError("P490_EXPLICIT_POSITIVE_AGE")
        _multiple(self.max_spread_tr,"max_spread_tr")


@dataclass(frozen=True, slots=True)
class CountertrendQuality:
    reclaim: CountertrendReclaim
    quote: Quote
    spread: Decimal
    watch_only: bool = True


def observe_countertrend_quality(label: str, data: MajorReversalBars,
                                   policy: CountertrendWatchPolicy, decision: datetime,
                                   levels: CountertrendLevelPolicy, quote_policy: CountertrendQuotePolicy,
                                   quote: Quote) -> CountertrendQuality | None:
    if type(quote_policy) is not CountertrendQuotePolicy:
        raise TypeError("P490_TYPED_QUOTE_POLICY")
    reclaim = observe_countertrend_reclaim(label,data,policy,decision,levels)
    _require_major_sim_quote(data,quote)
    if reclaim is None or quote.quality is not QuoteQuality.VERIFIED:
        return None
    if not reclaim.known_at <= quote.event_time_utc <= quote.first_known_utc <= decision:
        return None
    if decision-quote.event_time_utc > quote_policy.max_age:
        return None
    spread = quote.ask-quote.bid
    if spread > reclaim.reaction.level.mean_tr*quote_policy.max_spread_tr:
        return None
    return CountertrendQuality(reclaim,quote,spread)


@dataclass(frozen=True, slots=True)
class CountertrendReceipt:
    label: str
    version: str
    original_anchors: tuple[int, int] | None
    design_contract_blob: str
    mirror_audit_blob: str
    input_sha256: str
    decision: datetime
    regime: CountertrendRegime | None
    level: CountertrendLevel | None
    reaction: CountertrendReaction | None
    reclaim: CountertrendReclaim | None
    quality: CountertrendQuality | None
    watch_only: bool = True
    source_numeric_approved: bool = False
    may_open_position: bool = False
    may_auto_exit: bool = False
    may_publish: bool = False
    release_ready: bool = False
    action: str = "NO_SIGNAL"


def _countertrend_original_anchors(label: str) -> tuple[int,int] | None:
    source = read_source_evidence_matrix()
    original = next(x for x in source.entries if x.label == "B7")
    if original.source_numeric_approved or original.may_publish:
        raise ValueError("P491_SOURCE_AUTHORITY_DRIFT")
    anchors = (original.source_heading_paragraph_index,original.source_status_paragraph_index)
    if anchors != (83,93):
        raise ValueError("P491_B7_SOURCE_ANCHOR_DRIFT")
    return anchors if label == "B7" else None


def observe_countertrend_receipt(label: str, data: MajorReversalBars,
                                 policy: CountertrendWatchPolicy, decision: datetime,
                                 levels: CountertrendLevelPolicy, quote_policy: CountertrendQuotePolicy,
                                 quote: Quote) -> CountertrendReceipt:
    validate_countertrend_inputs(label,data,policy,decision)
    anchors = _countertrend_original_anchors(label)
    raw = json.dumps([asdict(x) for x in (data,policy,levels,quote_policy,quote)],
                     sort_keys=True,separators=(",",":"),default=str)
    digest = sha256(raw.encode("utf-8")).hexdigest()
    return CountertrendReceipt(label,VERSION,anchors,CONTRACT_SHA,P029_AUDIT_SHA,digest,decision,
             observe_countertrend_regime(label,data,policy,decision),
             observe_countertrend_level(label,data,policy,decision,levels),
             observe_countertrend_reaction(label,data,policy,decision,levels),
             observe_countertrend_reclaim(label,data,policy,decision,levels),
             observe_countertrend_quality(label,data,policy,decision,levels,quote_policy,quote))


def rebuild_countertrend_receipt(receipt: CountertrendReceipt, label: str,
                                  data: MajorReversalBars, policy: CountertrendWatchPolicy,
                                  decision: datetime, levels: CountertrendLevelPolicy,
                                  quote_policy: CountertrendQuotePolicy, quote: Quote) -> CountertrendReceipt:
    expected = observe_countertrend_receipt(label,data,policy,decision,levels,quote_policy,quote)
    if not _same_typed_receipt(receipt,expected):
        raise ValueError("P492_COUNTERTREND_RECEIPT_DRIFT")
    return expected


@dataclass(frozen=True, slots=True)
class PairedCountertrendWatch:
    long_watch: CountertrendReceipt
    short_watch: CountertrendReceipt
    conflict: bool
    numeric_mirror_authorized: bool = False
    may_open_position: bool = False
    action: str = "NO_SIGNAL"


def compute_paired_countertrend_watch(data: MajorReversalBars,
                                       policy: CountertrendWatchPolicy, decision: datetime,
                                       levels: CountertrendLevelPolicy, quote_policy: CountertrendQuotePolicy,
                                       quote: Quote) -> PairedCountertrendWatch:
    a = observe_countertrend_receipt("B7",data,policy,decision,levels,quote_policy,quote)
    b = observe_countertrend_receipt("FX-S11",data,policy,decision,levels,quote_policy,quote)
    return PairedCountertrendWatch(a,b,a.quality is not None and b.quality is not None)


def verify_paired_countertrend_watch(receipt: PairedCountertrendWatch,
                                      data: MajorReversalBars, policy: CountertrendWatchPolicy,
                                      decision: datetime, levels: CountertrendLevelPolicy,
                                      quote_policy: CountertrendQuotePolicy, quote: Quote) -> PairedCountertrendWatch:
    expected = compute_paired_countertrend_watch(data,policy,decision,levels,quote_policy,quote)
    if not _same_typed_receipt(receipt,expected):
        raise ValueError("P493_PAIRED_WATCH_DRIFT")
    return expected


@dataclass(frozen=True, slots=True)
class CountertrendReplayWindow:
    data: MajorReversalBars
    decision: datetime
    quote: Quote


def _countertrend_transition(old: CountertrendReplayWindow, new: CountertrendReplayWindow) -> None:
    if new.decision <= old.decision:
        raise ValueError("P494_DECISION_ORDER")
    a,b = old.data,new.data
    if not _same_typed_receipt((a.d1,a.h4,a.h1),(b.d1,b.h4,b.h1)):
        raise ValueError("P494_PRIOR_CONTEXT_REWRITE")
    if len(b.m15) <= len(a.m15) or not _same_typed_receipt(a.m15,b.m15[:len(a.m15)]):
        raise ValueError("P494_EXPANDING_TRIGGER_PREFIX")
    if any(x.key.bar_end_utc <= old.decision or max(x.first_known_utc,x.observation.retrieved_at_utc) <= old.decision
           for x in b.m15[len(a.m15):]):
        raise ValueError("P494_RETROACTIVE_TRIGGER_ADMISSION")


def replay_countertrend_watch(windows: tuple[CountertrendReplayWindow, ...],
                               policy: CountertrendWatchPolicy, levels: CountertrendLevelPolicy,
                               quote_policy: CountertrendQuotePolicy) -> tuple[PairedCountertrendWatch, ...]:
    if type(windows) is not tuple or not 1 <= len(windows) <= 96:
        raise ValueError("P494_BOUNDED_WATCH_REPLAY")
    result = []
    for i,w in enumerate(windows):
        if type(w) is not CountertrendReplayWindow:
            raise TypeError("P494_TYPED_REPLAY_WINDOW")
        validate_countertrend_inputs("B7",w.data,policy,w.decision)
        if i:
            _countertrend_transition(windows[i-1],w)
        result.append(compute_paired_countertrend_watch(w.data,policy,w.decision,levels,quote_policy,w.quote))
    return tuple(result)
