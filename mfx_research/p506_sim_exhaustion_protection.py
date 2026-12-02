"""S8/FX-B11 exhaustion protection on explicit offline synthetic evidence only."""
from __future__ import annotations

from dataclasses import asdict, dataclass
from hashlib import sha256
import json
from datetime import datetime
from decimal import Decimal

from forex_trading.market_data import MarketBar, Timeframe
from mfx_research.causal_multitf_context import _validate_closed_synthetic
from mfx_research.p471_sim_major_reversal_research import MajorReversalBars, MajorReversalPolicy, validate_major_reversal_inputs, _major_continuing_stream

from forex_trading.quotes import Quote, QuoteQuality, ensure_utc
from mfx_research.p044_sim_range_rejection import _id, _multiple
from mfx_research.shared_h1_features import mean_true_range
from mfx_research.p030_approved_nonentry_design import CONTRACT_SHA, P029_AUDIT_SHA, read_22_zone_design_manifest
from mfx_research.p495_sim_position_protection import SimOpenProtectionPosition, SimProtectionRole, SimProtectionQuotePolicy

from mfx_research.p027_signal_source_audit import read_source_evidence_matrix
from mfx_research.p035_owner_proposal_intake import _same_typed_receipt

VERSION = "MFX_P506_SIM_EXHAUSTION_PROTECTION_V1"


def observe_sim_exhaustion_role(label: str, position: SimOpenProtectionPosition | None,
                                 decision: datetime) -> SimProtectionRole:
    if type(label) is not str or label not in ("S8","FX-B11"):
        raise ValueError("P506_ONLY_EXHAUSTION_PAIR")
    ensure_utc(decision,"decision")
    role=read_22_zone_design_manifest()
    side="LONG" if label=="S8" else "SHORT"
    zone=next(z for z in role.zones if z.label==label)
    if zone.purpose!="EXIT_"+side+"_WARNING_ONLY" or zone.can_open_new_position:
        raise ValueError("P506_SEALED_EXHAUSTION_ROLE")
    if position is None:
        return SimProtectionRole(label,side,None,False)
    if type(position) is not SimOpenProtectionPosition:
        raise TypeError("P506_TYPED_SIM_POSITION")
    if position.side!=side or position.known_at>decision:
        raise ValueError("P506_CAUSAL_POSITION_SIDE")
    return SimProtectionRole(label,side,position,True)


@dataclass(frozen=True, slots=True)
class SimExhaustionBars:
    major: MajorReversalBars
    confirm_h1: tuple[MarketBar,...]


def validate_sim_exhaustion_context(data: SimExhaustionBars, policy: MajorReversalPolicy,
                                     decision: datetime) -> datetime:
    if type(data) is not SimExhaustionBars:
        raise TypeError("P507_TYPED_EXHAUSTION_CONTEXT")
    cutoff=validate_major_reversal_inputs(data.major,policy,decision)
    if data.major.confirm_d1:
        raise ValueError("P507_NO_D1_CONFIRMATION")
    if type(data.confirm_h1) is not tuple or len(data.confirm_h1)>96:
        raise ValueError("P507_BOUNDED_H1_CONFIRMATION")
    first=data.major.m15[0]
    if first.key.instrument_version!="SIM:EURUSD":
        raise ValueError("P507_SIM_EURUSD_ONLY")
    if data.confirm_h1:
        _validate_closed_synthetic(data.confirm_h1,Timeframe.H1,decision,
                  first.key.instrument_version,first.observation.provider_id,first.key.calendar_version)
        _major_continuing_stream(data.major.h1,data.confirm_h1)
    return cutoff


@dataclass(frozen=True, slots=True)
class SimExhaustionPolicy:
    version: str
    min_return_multiple: Decimal
    min_tr_multiple: Decimal
    min_wick_fraction: Decimal
    max_extension_tr: Decimal

    def __post_init__(self) -> None:
        _id(self.version,"exhaustion")
        for name in ("min_return_multiple","min_tr_multiple","min_wick_fraction","max_extension_tr"):
            _multiple(getattr(self,name),name)
        if self.min_wick_fraction>1:
            raise ValueError("P508_WICK_FRACTION")


@dataclass(frozen=True, slots=True)
class SimFrameAcceleration:
    timeframe: Timeframe
    directional_move: Decimal
    prior_mean_move: Decimal
    prior_mean_tr: Decimal
    known_at: datetime


def _exhaustion_acceleration(rows: tuple[MarketBar,...], long: bool,
                             limits: SimExhaustionPolicy) -> SimFrameAcceleration | None:
    prior=rows[:-1]
    moves=tuple(abs(b.close-a.close) for a,b in zip(prior,prior[1:]))
    baseline=sum(moves,Decimal(0))/len(moves)
    tr=mean_true_range(prior,len(prior)-1)
    move=rows[-1].close-rows[-2].close
    directional=move if long else -move
    if baseline<=0 or tr<=0:
        return None
    if directional<limits.min_return_multiple*baseline or directional<limits.min_tr_multiple*tr:
        return None
    return SimFrameAcceleration(rows[-1].key.timeframe,directional,baseline,tr,
                 max(max(b.first_known_utc,b.observation.retrieved_at_utc) for b in rows))


@dataclass(frozen=True, slots=True)
class SimExhaustionRegime:
    role: SimProtectionRole
    cutoff: datetime
    d1: SimFrameAcceleration
    h4: SimFrameAcceleration
    h1_mean_tr: Decimal


def observe_sim_exhaustion_regime(label: str, data: SimExhaustionBars,
                                   policy: MajorReversalPolicy, decision: datetime,
                                   limits: SimExhaustionPolicy,
                                   position: SimOpenProtectionPosition | None) -> SimExhaustionRegime | None:
    if type(limits) is not SimExhaustionPolicy:
        raise TypeError("P508_TYPED_LIMITS")
    cutoff=validate_sim_exhaustion_context(data,policy,decision)
    role=observe_sim_exhaustion_role(label,position,decision)
    if position is not None and position.known_at>cutoff:
        raise ValueError("P508_POSITION_MUST_PREDATE_TRIGGER")
    long=role.protects=="LONG"
    daily=_exhaustion_acceleration(data.major.d1,long,limits)
    four=_exhaustion_acceleration(data.major.h4,long,limits)
    tr=mean_true_range(data.major.h1,policy.h1_tr_period)
    if daily is None or four is None or tr<=0:
        return None
    return SimExhaustionRegime(role,cutoff,daily,four,tr)


@dataclass(frozen=True, slots=True)
class SimExhaustionReaction:
    regime: SimExhaustionRegime
    index: int
    extreme: Decimal
    micro: Decimal
    wick_fraction: Decimal
    known_at: datetime


def observe_sim_exhaustion_reaction(label: str, data: SimExhaustionBars,
                                     policy: MajorReversalPolicy, decision: datetime,
                                     limits: SimExhaustionPolicy,
                                     position: SimOpenProtectionPosition | None) -> SimExhaustionReaction | None:
    regime=observe_sim_exhaustion_regime(label,data,policy,decision,limits,position)
    if regime is None:
        return None
    long=regime.role.protects=="LONG"
    anchor=data.major.h4[-1].high if long else data.major.h4[-1].low
    for i,b in enumerate(data.major.m15):
        extreme,micro=(b.high,b.low) if long else (b.low,b.high)
        extension=extreme-anchor if long else anchor-extreme
        if extension>regime.h1_mean_tr*limits.max_extension_tr:
            return None
        width=b.high-b.low
        if extension<=0 or width<=0:
            continue
        wick=(b.high-b.close if long else b.close-b.low)/width
        if wick>=limits.min_wick_fraction:
            return SimExhaustionReaction(regime,i,extreme,micro,wick,
                     max(b.first_known_utc,b.observation.retrieved_at_utc))
    return None


@dataclass(frozen=True, slots=True)
class SimExhaustionMicro:
    reaction: SimExhaustionReaction
    index: int
    close: Decimal
    known_at: datetime


def observe_sim_exhaustion_micro(label: str, data: SimExhaustionBars,
                                  policy: MajorReversalPolicy, decision: datetime,
                                  limits: SimExhaustionPolicy,
                                  position: SimOpenProtectionPosition | None) -> SimExhaustionMicro | None:
    a=observe_sim_exhaustion_reaction(label,data,policy,decision,limits,position)
    if a is None:
        return None
    for i in range(a.index+1,len(data.major.m15)):
        b,prior=data.major.m15[i],data.major.m15[i-1]
        long=a.regime.role.protects=="LONG"
        if (b.high>a.extreme if long else b.low<a.extreme):
            return None
        crossed=prior.close>=a.micro>b.close if long else prior.close<=a.micro<b.close
        if crossed:
            if a.known_at>b.key.bar_start_utc:
                return None
            return SimExhaustionMicro(a,i,b.close,max(b.first_known_utc,b.observation.retrieved_at_utc))
    return None


@dataclass(frozen=True, slots=True)
class SimExhaustionConfirmation:
    micro: SimExhaustionMicro
    h1_index: int
    h4_index: int
    known_at: datetime


def _later_exhaustion_cross(rows: tuple[MarketBar,...], a: SimExhaustionMicro) -> tuple[int,datetime] | None:
    long=a.reaction.regime.role.protects=="LONG"
    for i,b in enumerate(rows):
        if b.high>a.reaction.extreme if long else b.low<a.reaction.extreme:
            return None
        if b.key.bar_start_utc<a.known_at:
            continue
        crossed=b.close<a.reaction.micro if long else b.close>a.reaction.micro
        if crossed:
            return i,max(b.first_known_utc,b.observation.retrieved_at_utc)
    return None


def observe_sim_exhaustion_confirmation(label: str, data: SimExhaustionBars,
                                         policy: MajorReversalPolicy, decision: datetime,
                                         limits: SimExhaustionPolicy,
                                         position: SimOpenProtectionPosition | None) -> SimExhaustionConfirmation | None:
    a=observe_sim_exhaustion_micro(label,data,policy,decision,limits,position)
    if a is None:
        return None
    one=_later_exhaustion_cross(data.confirm_h1,a)
    four=_later_exhaustion_cross(data.major.confirm_h4,a)
    if one is None or four is None:
        return None
    return SimExhaustionConfirmation(a,one[0],four[0],max(one[1],four[1]))


@dataclass(frozen=True, slots=True)
class SimExhaustionQuote:
    confirmation: SimExhaustionConfirmation
    quote: Quote
    exit_side: str
    indicative_price: Decimal
    actual_fill_verified: bool = False


def _validate_exhaustion_quote(data: SimExhaustionBars, qp: SimProtectionQuotePolicy,
                                quote: Quote, decision: datetime) -> None:
    if type(qp) is not SimProtectionQuotePolicy or type(quote) is not Quote:
        raise TypeError("P512_TYPED_QUOTE")
    _id(quote.provider,"exhaustion_provider")
    _id(quote.source_revision,"exhaustion_revision")
    if quote.provider!=data.major.m15[0].observation.provider_id:
        raise ValueError("P512_SIM_QUOTE_PROVIDER")
    if quote.first_known_utc>decision:
        raise ValueError("P512_FUTURE_QUOTE")


def observe_sim_exhaustion_quote(label: str, data: SimExhaustionBars,
                                  policy: MajorReversalPolicy, decision: datetime,
                                  limits: SimExhaustionPolicy, position: SimOpenProtectionPosition | None,
                                  qp: SimProtectionQuotePolicy, quote: Quote) -> SimExhaustionQuote | None:
    c=observe_sim_exhaustion_confirmation(label,data,policy,decision,limits,position)
    _validate_exhaustion_quote(data,qp,quote,decision)
    if c is None or quote.quality is not QuoteQuality.VERIFIED:
        return None
    if not c.known_at<=quote.event_time_utc<=quote.first_known_utc<=decision:
        return None
    if decision-quote.event_time_utc>qp.max_age:
        return None
    if quote.ask-quote.bid>c.micro.reaction.regime.h1_mean_tr*qp.max_spread_tr:
        return None
    long=c.micro.reaction.regime.role.protects=="LONG"
    return SimExhaustionQuote(c,quote,"BID" if long else "ASK",quote.bid if long else quote.ask)


@dataclass(frozen=True, slots=True)
class SimExhaustionWarning:
    role: SimProtectionRole
    confirmation: SimExhaustionConfirmation | None
    observed_quote: SimExhaustionQuote | None
    research_protective_warning: bool
    watch_only: bool
    actual_fill_verified: bool = False
    action: str = "NO_SIGNAL"
    may_publish: bool = False
    may_auto_exit: bool = False
    may_open_position: bool = False


def observe_sim_exhaustion_warning(label: str, data: SimExhaustionBars,
                                    policy: MajorReversalPolicy, decision: datetime,
                                    limits: SimExhaustionPolicy, position: SimOpenProtectionPosition | None,
                                    qp: SimProtectionQuotePolicy, quote: Quote) -> SimExhaustionWarning:
    role=observe_sim_exhaustion_role(label,position,decision)
    confirmation=observe_sim_exhaustion_confirmation(label,data,policy,decision,limits,position)
    observed=observe_sim_exhaustion_quote(label,data,policy,decision,limits,position,qp,quote)
    return SimExhaustionWarning(role,confirmation,observed,
                                 role.research_position_present and observed is not None,
                                 not role.research_position_present)


@dataclass(frozen=True, slots=True)
class SimExhaustionReceipt:
    label: str
    version: str
    original_anchors: tuple[int,int] | None
    design_blob: str
    mirror_blob: str
    input_sha256: str
    decision: datetime
    warning: SimExhaustionWarning
    source_numeric_approved: bool = False
    actual_position_verified: bool = False
    release_ready: bool = False
    action: str = "NO_SIGNAL"


def _exhaustion_anchors(label: str) -> tuple[int,int] | None:
    row=next(x for x in read_source_evidence_matrix().entries if x.label=="S8")
    anchors=(row.source_heading_paragraph_index,row.source_status_paragraph_index)
    if anchors!=(182,192) or row.source_numeric_approved or row.may_publish:
        raise ValueError("P514_SEALED_S8_SOURCE")
    return anchors if label=="S8" else None


def compute_sim_exhaustion_receipt(label: str, data: SimExhaustionBars,
                                    policy: MajorReversalPolicy, decision: datetime,
                                    limits: SimExhaustionPolicy, position: SimOpenProtectionPosition | None,
                                    qp: SimProtectionQuotePolicy, quote: Quote) -> SimExhaustionReceipt:
    warning=observe_sim_exhaustion_warning(label,data,policy,decision,limits,position,qp,quote)
    values=[asdict(x) for x in (data,policy,limits,qp,quote)]
    values.append(None if position is None else asdict(position))
    raw=json.dumps(values,sort_keys=True,separators=(",",":"),default=str)
    return SimExhaustionReceipt(label,VERSION,_exhaustion_anchors(label),CONTRACT_SHA,P029_AUDIT_SHA,
                               sha256(raw.encode("utf-8")).hexdigest(),decision,warning)


def verify_sim_exhaustion_receipt(receipt: SimExhaustionReceipt, label: str, data: SimExhaustionBars,
                                   policy: MajorReversalPolicy, decision: datetime,
                                   limits: SimExhaustionPolicy, position: SimOpenProtectionPosition | None,
                                   qp: SimProtectionQuotePolicy, quote: Quote) -> SimExhaustionReceipt:
    expected=compute_sim_exhaustion_receipt(label,data,policy,decision,limits,position,qp,quote)
    if not _same_typed_receipt(receipt,expected):
        raise ValueError("P514_EXHAUSTION_RECEIPT_DRIFT")
    return expected


@dataclass(frozen=True, slots=True)
class PairedSimExhaustion:
    long: SimExhaustionReceipt
    short: SimExhaustionReceipt
    numeric_mirror_authorized: bool = False
    action: str = "NO_SIGNAL"


def compute_paired_sim_exhaustion(data: SimExhaustionBars, policy: MajorReversalPolicy,
                                   decision: datetime, limits: SimExhaustionPolicy,
                                   long: SimOpenProtectionPosition | None,
                                   short: SimOpenProtectionPosition | None,
                                   qp: SimProtectionQuotePolicy, quote: Quote) -> PairedSimExhaustion:
    a=compute_sim_exhaustion_receipt("S8",data,policy,decision,limits,long,qp,quote)
    b=compute_sim_exhaustion_receipt("FX-B11",data,policy,decision,limits,short,qp,quote)
    return PairedSimExhaustion(a,b)


def verify_paired_sim_exhaustion(receipt: PairedSimExhaustion,
                                  data: SimExhaustionBars, policy: MajorReversalPolicy,
                                  decision: datetime, limits: SimExhaustionPolicy,
                                  long: SimOpenProtectionPosition | None,
                                  short: SimOpenProtectionPosition | None,
                                  qp: SimProtectionQuotePolicy, quote: Quote) -> PairedSimExhaustion:
    checked=compute_paired_sim_exhaustion(data,policy,decision,limits,long,short,qp,quote)
    if not _same_typed_receipt(receipt,checked):
        raise ValueError("P515_PAIRED_EXHAUSTION_DRIFT")
    return checked


@dataclass(frozen=True, slots=True)
class ExhaustionReplayWindow:
    data: SimExhaustionBars
    decision: datetime
    quote: Quote


def _exhaustion_prefix(old: tuple[MarketBar,...], new: tuple[MarketBar,...],
                       cutoff: datetime) -> None:
    if len(new)<len(old) or not _same_typed_receipt(old,new[:len(old)]):
        raise ValueError("P516_PREFIX_REWRITE")
    if any(b.key.bar_end_utc<=cutoff or max(b.first_known_utc,b.observation.retrieved_at_utc)<=cutoff
           for b in new[len(old):]):
        raise ValueError("P516_RETROACTIVE_OBSERVATION")


def _exhaustion_transition(old: ExhaustionReplayWindow, new: ExhaustionReplayWindow) -> None:
    if new.decision<=old.decision:
        raise ValueError("P516_DECISION_ORDER")
    a,b=old.data.major,new.data.major
    if not _same_typed_receipt((a.d1,a.h4,a.h1),(b.d1,b.h4,b.h1)):
        raise ValueError("P516_PRIOR_CONTEXT_REWRITE")
    for x,y in ((a.m15,b.m15),(a.confirm_h4,b.confirm_h4),(old.data.confirm_h1,new.data.confirm_h1)):
        _exhaustion_prefix(x,y,old.decision)
    if (len(a.m15),len(a.confirm_h4),len(old.data.confirm_h1))==(len(b.m15),len(b.confirm_h4),len(new.data.confirm_h1)):
        raise ValueError("P516_NO_NEW_CLOSED_EVIDENCE")


def replay_sim_exhaustion(windows: tuple[ExhaustionReplayWindow,...],
                            policy: MajorReversalPolicy, limits: SimExhaustionPolicy,
                            long: SimOpenProtectionPosition | None, short: SimOpenProtectionPosition | None,
                            qp: SimProtectionQuotePolicy) -> tuple[PairedSimExhaustion,...]:
    if type(windows) is not tuple or not 1<=len(windows)<=96:
        raise ValueError("P516_BOUNDED_REPLAY")
    result=[]
    for i,w in enumerate(windows):
        if type(w) is not ExhaustionReplayWindow:
            raise TypeError("P516_TYPED_WINDOW")
        validate_sim_exhaustion_context(w.data,policy,w.decision)
        if i:
            _exhaustion_transition(windows[i-1],w)
        result.append(compute_paired_sim_exhaustion(w.data,policy,w.decision,limits,long,short,qp,w.quote))
    return tuple(result)
