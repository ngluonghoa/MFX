"""S3/FX-B10 synthetic position protection research; never actual exit authority."""
from __future__ import annotations

from dataclasses import asdict, dataclass
from hashlib import sha256
import json
from datetime import datetime, timedelta
from decimal import Decimal

from forex_trading.market_data import MarketBar, Timeframe
from forex_trading.quotes import Quote, QuoteQuality, ensure_utc
from mfx_research.causal_multitf_context import _validate_closed_synthetic
from mfx_research.p030_approved_nonentry_design import CONTRACT_SHA, P029_AUDIT_SHA, read_22_zone_design_manifest
from mfx_research.p027_signal_source_audit import read_source_evidence_matrix
from mfx_research.p035_owner_proposal_intake import _same_typed_receipt
from mfx_research.p044_sim_range_rejection import _id, _multiple
from mfx_research.shared_h1_features import mean_true_range
from mfx_research.confirmed_swings import SyntheticPivotParameters
from mfx_research.p471_sim_major_reversal_research import MajorTrend, _major_trend

VERSION = "MFX_P495_SIM_POSITION_PROTECTION_V1"


@dataclass(frozen=True, slots=True)
class SimOpenProtectionPosition:
    position_id: str
    instrument: str
    side: str
    opened_at: datetime
    known_at: datetime
    entry_price: Decimal
    planned_target: Decimal

    def __post_init__(self) -> None:
        _id(self.position_id,"protection_position")
        if self.instrument != "SIM:EURUSD" or self.side not in ("LONG","SHORT"):
            raise ValueError("P495_SIM_POSITION_SCOPE")
        ensure_utc(self.opened_at,"opened_at")
        ensure_utc(self.known_at,"known_at")
        if self.opened_at > self.known_at:
            raise ValueError("P495_POSITION_TIME_ORDER")
        for v in (self.entry_price,self.planned_target):
            if type(v) is not Decimal or not v.is_finite() or v <= 0:
                raise ValueError("P495_POSITIVE_POSITION_PRICES")
        if (self.side == "LONG" and self.planned_target <= self.entry_price
                or self.side == "SHORT" and self.planned_target >= self.entry_price):
            raise ValueError("P495_TARGET_SIDE")


@dataclass(frozen=True, slots=True)
class SimProtectionRole:
    label: str
    protects: str
    simulated_position: SimOpenProtectionPosition | None
    research_position_present: bool
    action: str = "NO_SIGNAL"
    may_open_position: bool = False
    may_auto_exit: bool = False
    verified_real_position: bool = False


def observe_sim_protection_role(label: str, position: SimOpenProtectionPosition | None,
                                 decision: datetime) -> SimProtectionRole:
    if type(label) is not str or label not in ("S3","FX-B10"):
        raise ValueError("P495_ONLY_PROTECTION_PAIR")
    ensure_utc(decision,"decision")
    role = read_22_zone_design_manifest()
    side = "LONG" if label == "S3" else "SHORT"
    zone = next(z for z in role.zones if z.label == label)
    if zone.purpose != "EXIT_"+side+"_WARNING_ONLY" or zone.can_open_new_position:
        raise ValueError("P495_SEALED_PROTECTION_ROLE")
    if position is None:
        return SimProtectionRole(label,side,None,False)
    if type(position) is not SimOpenProtectionPosition:
        raise TypeError("P495_TYPED_SIM_POSITION")
    if position.side != side or position.known_at > decision:
        raise ValueError("P495_CAUSAL_POSITION_SIDE")
    return SimProtectionRole(label,side,position,True)


@dataclass(frozen=True, slots=True)
class SimProtectionBars:
    h4: tuple[MarketBar, ...]
    h1: tuple[MarketBar, ...]
    m15: tuple[MarketBar, ...]


def _protection_exact_bars(rows: tuple[MarketBar,...], lo: int, hi: int) -> None:
    if type(rows) is not tuple or not lo <= len(rows) <= hi:
        raise ValueError("P496_EXACT_BOUNDED_WINDOW")
    if any(type(b) is not MarketBar for b in rows):
        raise TypeError("P496_EXACT_MARKET_BAR")


def validate_sim_protection_context(data: SimProtectionBars, decision: datetime) -> datetime:
    if type(data) is not SimProtectionBars:
        raise TypeError("P496_TYPED_CONTEXT")
    ensure_utc(decision,"decision")
    _protection_exact_bars(data.h4,7,64)
    _protection_exact_bars(data.h1,7,64)
    _protection_exact_bars(data.m15,1,96)
    first=data.m15[0]
    cutoff=first.key.bar_start_utc
    if any(rows[-1].key.bar_end_utc != cutoff for rows in (data.h4,data.h1)):
        raise ValueError("P496_PRIOR_CONTEXT_CUTOFF")
    if first.key.instrument_version != "SIM:EURUSD" or first.key.calendar_version != "SIM:UTC-CLOSED":
        raise ValueError("P496_EXACT_SIM_IDENTITY")
    provider=first.observation.provider_id
    for rows,tf,asof in ((data.h4,Timeframe.H4,cutoff),(data.h1,Timeframe.H1,cutoff),
                         (data.m15,Timeframe.M15,decision)):
        _validate_closed_synthetic(rows,tf,asof,"SIM:EURUSD",provider,"SIM:UTC-CLOSED")
    return cutoff


@dataclass(frozen=True, slots=True)
class SimProtectionRegime:
    label: str
    cutoff: datetime
    h4: MajorTrend
    h1: MajorTrend


def observe_sim_protection_regime(label: str, data: SimProtectionBars,
                                   pivot: SyntheticPivotParameters,
                                   decision: datetime) -> SimProtectionRegime | None:
    role=observe_sim_protection_role(label,None,decision)
    cutoff=validate_sim_protection_context(data,decision)
    if type(pivot) is not SyntheticPivotParameters:
        raise TypeError("P497_TYPED_PIVOT")
    h4,h1=(_major_trend(rows,pivot,cutoff) for rows in (data.h4,data.h1))
    wanted="UP" if role.protects=="LONG" else "DOWN"
    if h4.direction!=wanted or h1.direction!=wanted:
        return None
    return SimProtectionRegime(label,cutoff,h4,h1)


@dataclass(frozen=True, slots=True)
class SimProtectionLevelPolicy:
    version: str
    h1_tr_period: int
    near_tr: Decimal

    def __post_init__(self) -> None:
        _id(self.version,"protection_level")
        if type(self.h1_tr_period) is not int or not 2<=self.h1_tr_period<=24:
            raise ValueError("P498_TR_PERIOD")
        _multiple(self.near_tr,"near_tr")


@dataclass(frozen=True, slots=True)
class SimProtectionLevel:
    regime: SimProtectionRegime
    role: SimProtectionRole
    structural_level: Decimal
    research_target: Decimal
    mean_tr: Decimal


def observe_sim_protection_level(label: str, data: SimProtectionBars,
                                  pivot: SyntheticPivotParameters, decision: datetime,
                                  levels: SimProtectionLevelPolicy,
                                  position: SimOpenProtectionPosition | None) -> SimProtectionLevel | None:
    if type(levels) is not SimProtectionLevelPolicy:
        raise TypeError("P498_TYPED_LEVEL_POLICY")
    regime=observe_sim_protection_regime(label,data,pivot,decision)
    role=observe_sim_protection_role(label,position,decision)
    if regime is None:
        return None
    if position is not None and position.known_at>regime.cutoff:
        raise ValueError("P498_POSITION_MUST_PREDATE_TRIGGER")
    if len(data.h1)<=levels.h1_tr_period:
        raise ValueError("P498_PRIOR_TR_WINDOW")
    tr=mean_true_range(data.h1[-levels.h1_tr_period-1:],levels.h1_tr_period)
    if tr<=0:
        raise ValueError("P498_POSITIVE_PRIOR_TR")
    kind="HIGH" if role.protects=="LONG" else "LOW"
    level=next(p.price for p in reversed(regime.h4.pivots) if p.kind==kind)
    target=position.planned_target if position is not None else level
    if abs(target-level)>levels.near_tr*tr:
        return None
    return SimProtectionLevel(regime,role,level,target,tr)


@dataclass(frozen=True, slots=True)
class SimProtectionApproach:
    level: SimProtectionLevel
    index: int
    extreme: Decimal
    micro_level: Decimal
    wick_fraction: Decimal
    known_at: datetime


def observe_sim_protection_approach(label: str, data: SimProtectionBars,
                                     pivot: SyntheticPivotParameters, decision: datetime,
                                     levels: SimProtectionLevelPolicy,
                                     position: SimOpenProtectionPosition | None) -> SimProtectionApproach | None:
    c=observe_sim_protection_level(label,data,pivot,decision,levels,position)
    if c is None:
        return None
    near=c.mean_tr*levels.near_tr
    for i,b in enumerate(data.m15):
        extreme,micro=(b.high,b.low) if c.role.protects=="LONG" else (b.low,b.high)
        if abs(extreme-c.research_target)>near:
            continue
        width=b.high-b.low
        if width<=0:
            continue
        wick=b.high-b.close if c.role.protects=="LONG" else b.close-b.low
        return SimProtectionApproach(c,i,extreme,micro,wick/width,
                                      max(b.first_known_utc,b.observation.retrieved_at_utc))
    return None


@dataclass(frozen=True, slots=True)
class SimProtectionMicro:
    approach: SimProtectionApproach
    index: int
    close: Decimal
    known_at: datetime


def observe_sim_protection_micro(label: str, data: SimProtectionBars,
                                  pivot: SyntheticPivotParameters, decision: datetime,
                                  levels: SimProtectionLevelPolicy,
                                  position: SimOpenProtectionPosition | None) -> SimProtectionMicro | None:
    a=observe_sim_protection_approach(label,data,pivot,decision,levels,position)
    if a is None:
        return None
    for i in range(a.index+1,len(data.m15)):
        b,prior=data.m15[i],data.m15[i-1]
        if a.known_at>b.key.bar_start_utc:
            continue
        if a.level.role.protects=="LONG":
            if b.high>a.extreme:
                return None
            crossed=prior.close>=a.micro_level>b.close
        else:
            if b.low<a.extreme:
                return None
            crossed=prior.close<=a.micro_level<b.close
        if crossed:
            return SimProtectionMicro(a,i,b.close,max(b.first_known_utc,b.observation.retrieved_at_utc))
    return None


@dataclass(frozen=True, slots=True)
class SimProtectionQuotePolicy:
    version: str
    max_age: timedelta
    max_spread_tr: Decimal

    def __post_init__(self) -> None:
        _id(self.version,"protection_quote")
        if type(self.max_age) is not timedelta or self.max_age<=timedelta(0):
            raise ValueError("P501_POSITIVE_AGE")
        _multiple(self.max_spread_tr,"max_spread_tr")


@dataclass(frozen=True, slots=True)
class SimProtectionQuoteObservation:
    approach: SimProtectionApproach
    quote: Quote
    exit_side: str
    indicative_exit_price: Decimal
    target_reached_by_quote: bool
    actual_fill_verified: bool = False


def observe_sim_protection_quote(label: str, data: SimProtectionBars,
                                  pivot: SyntheticPivotParameters, decision: datetime,
                                  levels: SimProtectionLevelPolicy,
                                  position: SimOpenProtectionPosition | None,
                                  qp: SimProtectionQuotePolicy, quote: Quote) -> SimProtectionQuoteObservation | None:
    if type(qp) is not SimProtectionQuotePolicy or type(quote) is not Quote:
        raise TypeError("P501_TYPED_SIM_QUOTE")
    a=observe_sim_protection_approach(label,data,pivot,decision,levels,position)
    _id(quote.provider,"protection_provider")
    _id(quote.source_revision,"protection_revision")
    if quote.provider!=data.m15[0].observation.provider_id:
        raise ValueError("P501_SIM_QUOTE_PROVIDER")
    if a is None or quote.quality is not QuoteQuality.VERIFIED:
        return None
    if not a.known_at<=quote.event_time_utc<=quote.first_known_utc<=decision:
        return None
    if decision-quote.event_time_utc>qp.max_age:
        return None
    if quote.ask-quote.bid>a.level.mean_tr*qp.max_spread_tr:
        return None
    long=a.level.role.protects=="LONG"
    price=quote.bid if long else quote.ask
    reached=price>=a.level.research_target if long else price<=a.level.research_target
    return SimProtectionQuoteObservation(a,quote,"BID" if long else "ASK",price,reached)


@dataclass(frozen=True, slots=True)
class SimProtectionWarning:
    role: SimProtectionRole
    micro: SimProtectionMicro | None
    observed_quote: SimProtectionQuoteObservation | None
    research_protective_warning: bool
    watch_only: bool
    actual_fill_verified: bool = False
    action: str = "NO_SIGNAL"
    may_publish: bool = False
    may_auto_exit: bool = False
    may_open_position: bool = False


def observe_sim_protection_warning(label: str, data: SimProtectionBars,
                                    pivot: SyntheticPivotParameters, decision: datetime,
                                    levels: SimProtectionLevelPolicy,
                                    position: SimOpenProtectionPosition | None,
                                    qp: SimProtectionQuotePolicy, quote: Quote) -> SimProtectionWarning:
    role=observe_sim_protection_role(label,position,decision)
    micro=observe_sim_protection_micro(label,data,pivot,decision,levels,position)
    q=observe_sim_protection_quote(label,data,pivot,decision,levels,position,qp,quote)
    causal_micro=(micro is not None and q is not None and micro.known_at<=q.quote.event_time_utc)
    target=(q is not None and q.target_reached_by_quote)
    warning=role.research_position_present and (causal_micro or target)
    return SimProtectionWarning(role,micro,q,warning,not role.research_position_present)


@dataclass(frozen=True, slots=True)
class SimProtectionReceipt:
    label: str
    version: str
    original_anchors: tuple[int,int] | None
    design_blob: str
    mirror_blob: str
    input_sha256: str
    decision: datetime
    warning: SimProtectionWarning
    source_numeric_approved: bool = False
    actual_position_verified: bool = False
    release_ready: bool = False
    action: str = "NO_SIGNAL"


def _protection_anchors(label: str) -> tuple[int,int] | None:
    row=next(x for x in read_source_evidence_matrix().entries if x.label=="S3")
    anchors=(row.source_heading_paragraph_index,row.source_status_paragraph_index)
    if anchors!=(127,137) or row.source_numeric_approved or row.may_publish:
        raise ValueError("P503_SEALED_S3_SOURCE")
    return anchors if label=="S3" else None


def compute_sim_protection_receipt(label: str, data: SimProtectionBars,
                                    pivot: SyntheticPivotParameters, decision: datetime,
                                    levels: SimProtectionLevelPolicy,
                                    position: SimOpenProtectionPosition | None,
                                    qp: SimProtectionQuotePolicy, quote: Quote) -> SimProtectionReceipt:
    warning=observe_sim_protection_warning(label,data,pivot,decision,levels,position,qp,quote)
    values=[asdict(x) for x in (data,pivot,levels,qp,quote)]
    values.append(None if position is None else asdict(position))
    raw=json.dumps(values,sort_keys=True,separators=(",",":"),default=str)
    return SimProtectionReceipt(label,VERSION,_protection_anchors(label),CONTRACT_SHA,P029_AUDIT_SHA,
                                sha256(raw.encode("utf-8")).hexdigest(),decision,warning)


def verify_sim_protection_receipt(receipt: SimProtectionReceipt, label: str,
                                   data: SimProtectionBars, pivot: SyntheticPivotParameters,
                                   decision: datetime, levels: SimProtectionLevelPolicy,
                                   position: SimOpenProtectionPosition | None,
                                   qp: SimProtectionQuotePolicy, quote: Quote) -> SimProtectionReceipt:
    expected=compute_sim_protection_receipt(label,data,pivot,decision,levels,position,qp,quote)
    if not _same_typed_receipt(receipt,expected):
        raise ValueError("P503_PROTECTION_RECEIPT_DRIFT")
    return expected


@dataclass(frozen=True, slots=True)
class PairedSimProtection:
    long: SimProtectionReceipt
    short: SimProtectionReceipt
    numeric_mirror_authorized: bool = False
    action: str = "NO_SIGNAL"


def compute_paired_sim_protection(data: SimProtectionBars, pivot: SyntheticPivotParameters,
                                   decision: datetime, levels: SimProtectionLevelPolicy,
                                   long: SimOpenProtectionPosition | None,
                                   short: SimOpenProtectionPosition | None,
                                   qp: SimProtectionQuotePolicy, quote: Quote) -> PairedSimProtection:
    a=compute_sim_protection_receipt("S3",data,pivot,decision,levels,long,qp,quote)
    b=compute_sim_protection_receipt("FX-B10",data,pivot,decision,levels,short,qp,quote)
    return PairedSimProtection(a,b)


def verify_paired_sim_protection(receipt: PairedSimProtection,
                                  data: SimProtectionBars, pivot: SyntheticPivotParameters,
                                  decision: datetime, levels: SimProtectionLevelPolicy,
                                  long: SimOpenProtectionPosition | None,
                                  short: SimOpenProtectionPosition | None,
                                  qp: SimProtectionQuotePolicy, quote: Quote) -> PairedSimProtection:
    checked=compute_paired_sim_protection(data,pivot,decision,levels,long,short,qp,quote)
    if not _same_typed_receipt(receipt,checked):
        raise ValueError("P504_PAIRED_PROTECTION_DRIFT")
    return checked


@dataclass(frozen=True, slots=True)
class ProtectionReplayWindow:
    data: SimProtectionBars
    decision: datetime
    quote: Quote


def _protection_replay_transition(old: ProtectionReplayWindow, new: ProtectionReplayWindow) -> None:
    if new.decision<=old.decision:
        raise ValueError("P505_DECISION_ORDER")
    a,b=old.data,new.data
    if not _same_typed_receipt((a.h4,a.h1),(b.h4,b.h1)):
        raise ValueError("P505_PRIOR_CONTEXT_REWRITE")
    if len(b.m15)<=len(a.m15) or not _same_typed_receipt(a.m15,b.m15[:len(a.m15)]):
        raise ValueError("P505_TRIGGER_PREFIX")
    if any(x.key.bar_end_utc<=old.decision or max(x.first_known_utc,x.observation.retrieved_at_utc)<=old.decision
           for x in b.m15[len(a.m15):]):
        raise ValueError("P505_RETROACTIVE_TRIGGER")


def replay_sim_protection(windows: tuple[ProtectionReplayWindow,...],
                            pivot: SyntheticPivotParameters, levels: SimProtectionLevelPolicy,
                            long: SimOpenProtectionPosition | None, short: SimOpenProtectionPosition | None,
                            qp: SimProtectionQuotePolicy) -> tuple[PairedSimProtection,...]:
    if type(windows) is not tuple or not 1<=len(windows)<=96:
        raise ValueError("P505_BOUNDED_REPLAY")
    result=[]
    for i,w in enumerate(windows):
        if type(w) is not ProtectionReplayWindow:
            raise TypeError("P505_TYPED_WINDOW")
        validate_sim_protection_context(w.data,w.decision)
        if i:
            _protection_replay_transition(windows[i-1],w)
        result.append(compute_paired_sim_protection(w.data,pivot,w.decision,levels,long,short,qp,w.quote))
    return tuple(result)
