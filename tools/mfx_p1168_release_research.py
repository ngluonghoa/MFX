"""Release-first private observed MID research. No signal or execution authority."""
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import Decimal

from mfx_research.unified_modes import MfxMode, require_candidate_mode
from tools.mfx_p1167_full_delayed_replay import full_delayed_rows


def private_dataset(raw, commits, native, history, *, mode=MfxMode.RESEARCH):
    """Return internally bound source receipts; never serialize raw data."""
    require_candidate_mode(mode)
    joint, rows = full_delayed_rows(raw, commits, native, history, full_scope=True)
    selected = joint[-len(rows):] if rows else ()
    if len(selected) != len(rows):
        raise ValueError("P1168_DATASET_DENOMINATOR")
    for i, row in zip(selected, rows):
        known, end = commits[i]
        if row.archive_decision_utc != known or row.trigger_end_utc != end-timedelta(minutes=15):
            raise ValueError("P1168_ORIGINAL_CLOCK_DRIFT")
    return len(joint), tuple(zip(selected, rows))


@dataclass(frozen=True, slots=True)
class ResearchProfile:
    width: int
    buffer: Decimal

    def __post_init__(self):
        allowed = (Decimal("0"), Decimal("0.00005"), Decimal("0.0001"))
        if (type(self.width) is not int or self.width not in (1, 2)
                or type(self.buffer) is not Decimal or not self.buffer.is_finite()
                or self.buffer not in allowed):
            raise ValueError("P1169_FIXED_RESEARCH_PROFILE")
        # Equal Decimal values must not acquire distinct profile identifiers.
        object.__setattr__(self, "buffer", allowed[allowed.index(self.buffer)])

    @property
    def key(self):
        return f"{self.width}:{self.buffer}"


# Reuse the already investigated width and buffer grids. Fixed before any
# outcome inspection; this is a research hypothesis, not a production policy.
PROFILES = tuple(ResearchProfile(w, b) for w in (1, 2)
                 for b in (Decimal("0"), Decimal("0.00005"), Decimal("0.0001")))
HORIZON = 12  # one hour of whole, subsequent M5 bars
ROUND_TRIP_COSTS = (Decimal("0"), Decimal("0.0001"))
TARGET_R = Decimal("2")
MIN_CALIBRATION_EVENTS = 20  # conservative provisional research screen


def research_policy_fingerprint():
    """Bind exact preregistered parameters and both reused numeric drafts."""
    from mfx_cache.td_m5_codec import digest
    from mfx_research.mfx_b2s2_confirmed_policy_v2 import (
        _p160_still_pinned, read_mfx_confirmed_b2s2_v2,
    )
    from mfx_research.mfx_b2s2_independent_policy_draft import (
        read_independent_mfx_policy_draft,
    )

    _p160_still_pinned()
    return digest({
        "schema": "MFX_RELEASE_RESEARCH_POLICY_V1",
        "grid": [p.key for p in PROFILES],
        "horizon_m5": HORIZON, "target_r": str(TARGET_R),
        "cost_stresses": [str(c) for c in ROUND_TRIP_COSTS],
        "min_resolved": MIN_CALIBRATION_EVENTS,
        "selection": "ALL_NONOVERLAPPING_RESOLVED_POSITIVE_BOTH_MAXIMIN_FIXED_TIE",
        "confirmed_draft": read_mfx_confirmed_b2s2_v2().fingerprint_sha256,
        "independent_draft": read_independent_mfx_policy_draft().canonical_sha256,
        "execution_basis": "PRIVATE_MID_HYPOTHESIS_NO_AUTHORITY",
    })


def _require_utc(clock):
    if (type(clock) is not datetime or clock.tzinfo is None
            or clock.utcoffset() != timedelta(0)):
        raise ValueError("P1184_EXACT_UTC_FREEZE_CLOCK")


def m5_prefix_fingerprint(raw, commits, *, asof):
    """Bind complete original M5 source prefix, excluding later arrivals."""
    from mfx_cache.td_m5_codec import digest
    from tools.mfx_p910_full_m5_readiness import _validate_raw

    _require_utc(asof)
    _validate_raw(raw, commits)
    blocks = [
        [known.isoformat(), end.isoformat(), [b.digest() for b in raw[i*12:(i+1)*12]]]
        for i, (known, end) in enumerate(commits) if known <= asof
    ]
    return len(blocks), digest({"schema":"MFX_M5_FREEZE_PREFIX_V1","blocks":blocks})


def archive_prefix_fingerprint(raw, commits, native, history, *, asof):
    """Bind the M5 prefix and exact observed H4/D1 vintage payload identities."""
    from mfx_cache.td_m5_codec import digest
    from mfx_cache.native_fx_htf import NativeFXBar
    from mfx_research.p254_d1_research_vintage import select_private_d1_research_vintage

    # Drive creation is the availability clock, distinct from first runner
    # observation. Reuse P254's whole-vintage clock validation; never backdate.
    select_private_d1_research_vintage(history, cutoff=asof)
    count, m5 = m5_prefix_fingerprint(raw, commits, asof=asof)
    h4, d1 = [], []
    for clock, bars in native:
        _require_utc(clock)
        if type(bars) is not tuple or any(type(b) is not NativeFXBar for b in bars):
            raise ValueError("P1185_TYPED_H4_SOURCE")
        if clock <= asof:
            h4.append([clock.isoformat(), [b.sha256() for b in bars]])
    for clock, snapshot in history:
        _require_utc(clock)
        if clock <= asof:
            d1.append([clock.isoformat(), snapshot.observed.isoformat(), snapshot.identity,
                       [b.sha256() for b in snapshot.rows]])
    return count, digest({"schema":"MFX_SIX_TF_FREEZE_PREFIX_V1",
                          "m5":m5, "h4":h4, "d1":d1})


@dataclass(frozen=True, slots=True, repr=False)
class Candidate:
    rule: str
    decision: datetime = field(repr=False)
    slot: str = field(repr=False)
    anchor: Decimal = field(repr=False)
    buffer: Decimal


def _require_original_d1_context(native, snapshot):
    """Bind the exact P228 whole-vintage digest before any ordinal evaluation."""
    from mfx_cache.td_m5_codec import digest
    from tools.mfx_p940_full_d1_joint import d1_state

    cutoff = native.cutoff_utc
    if snapshot is not None and snapshot.observed > cutoff:
        raise ValueError("P1179_FUTURE_D1_VINTAGE")
    state = d1_state(snapshot, cutoff=cutoff)
    available = state == "VINTAGE_PRESENT_CALENDAR_UNQUALIFIED"
    if not available:
        if native.d1_context_sha256 is not None or native.d1_status == "PRETRIGGER_D1_VINTAGE_PRESENT_CALENDAR_UNQUALIFIED":
            raise ValueError("P1179_D1_CONTEXT_DRIFT")
        return False
    expected = digest({"schema":"P237_D1_PRIVATE_VINTAGE_V1",
                       "cutoff":cutoff.isoformat(),"snapshot":snapshot.identity,
                       "observed":snapshot.observed.isoformat(),
                       "source":[b.sha256() for b in snapshot.rows]})
    if (native.d1_status != "PRETRIGGER_D1_VINTAGE_PRESENT_CALENDAR_UNQUALIFIED"
            or native.d1_context_sha256 != expected or native.d1_calendar_qualified
            or native.publisher_first_known_verified or native.numeric_policy_approved
            or native.action != "NO_SIGNAL" or native.may_publish_buy_sell or native.may_trade):
        raise ValueError("P1179_D1_CONTEXT_DRIFT")
    return True


def candidate_at_original_clock(row, snapshot, profile, *, mode=MfxMode.RESEARCH):
    """Use the shared engine on a private ordinal D1 hypothesis, not admission."""
    from mfx_cache.td_m5_codec import digest
    from mfx_research.p230_private_boundary_path import evaluate_private_buffered_invalidation
    from mfx_research.shared_b2s2_decision import decide_b2s2
    from tools.mfx_p1144_option_b_ordinal_research import _ordinal_profile

    require_candidate_mode(mode)
    if type(profile) is not ResearchProfile:
        raise TypeError("P1170_TYPED_PROFILE")
    if row.h1.cutoff_utc != row.native.cutoff_utc:
        raise ValueError("P1179_SETUP_CUTOFF_DRIFT")
    if not _require_original_d1_context(row.native, snapshot):
        return "D1_UNAVAILABLE", ()
    capacity, trend = _ordinal_profile(snapshot, profile.width)
    if not capacity:
        return "D1_NO_ORDINAL_CAPACITY", ()
    if (row.setup_context_identity is None or not row.delayed_decision.closed_grid_complete
            or row.native.h4_status != "PRETRIGGER_H4_DRAFT_STRUCTURE_COMPUTED"):
        return "CONTEXT_UNAVAILABLE", ()
    invalidation = dict(evaluate_private_buffered_invalidation(
        row.boundary, buffer=profile.buffer, mode=mode))
    chase = {s.rule_id: s.within_draft_chase_window for s in row.delayed_decision.sides}
    slot = digest([s.slot_sha256 for s in row.trigger_identity.private_slots])
    candidates = []
    for side in row.m15.sides:
        result = decide_b2s2(side.rule_id, trend, row.native.h4_trend,
                            invalidation[side.rule_id],
                            lambda: (side.near, side.crossed,
                                     side.anti_chase and chase.get(side.rule_id, False)))
        if result.action == "NO_SIGNAL":
            continue
        zone = row.h1.support_zone if side.rule_id == "B2" else row.h1.resistance_zone
        if zone is None:
            raise ValueError("P1170_MISSING_ANCHOR")
        anchor = zone[0] if side.rule_id == "B2" else zone[1]
        candidates.append(Candidate(side.rule_id, row.archive_decision_utc,
                                    slot, anchor, profile.buffer))
    return ("RESEARCH_CANDIDATE" if candidates else "SHARED_ENGINE_REJECTED",
            tuple(candidates))


@dataclass(frozen=True, slots=True, repr=False)
class ForwardPath:
    start: datetime = field(repr=False)
    bars: tuple = field(repr=False)
    complete: bool


def subsequent_mid_path(raw, commits, decision, *, asof):
    """First whole M5 bar after decision; never fill a gap or predecision bar."""
    from tools.mfx_p910_full_m5_readiness import _validate_raw
    from mfx_cache.v2_engine import validate_m5

    _validate_raw(raw, commits)
    if any(type(t) is not datetime or t.utcoffset() != timedelta(0)
           for t in (decision, asof)) or asof < decision:
        raise ValueError("P1171_EXACT_CAUSAL_CLOCK")
    step = timedelta(minutes=5)
    start = decision.replace(second=0, microsecond=0, minute=decision.minute//5*5)
    if start < decision:
        start += step
    visible = {}
    for i, (known, _) in enumerate(commits):
        if known <= asof:
            for bar in raw[i*12:(i+1)*12]:
                clock = datetime.fromisoformat(bar.start_utc)
                if start <= clock < start + HORIZON*step and known > decision:
                    visible[clock] = bar
    rows = []
    for i in range(HORIZON):
        bar = visible.get(start+i*step)
        if bar is None:
            break
        rows.append(bar)
    if rows:
        validate_m5(tuple(rows), asof_utc=asof)
    return ForwardPath(start, tuple(rows), len(rows) == HORIZON)


@dataclass(frozen=True, slots=True, repr=False)
class MidPlan:
    rule: str
    entry: Decimal = field(repr=False)
    stop: Decimal = field(repr=False)
    target: Decimal = field(repr=False)
    risk: Decimal = field(repr=False)


def structural_mid_plan(candidate, path):
    """Hypothetical next-whole-bar MID open, frozen zone anchor and fixed 2R."""
    if type(candidate) is not Candidate or type(path) is not ForwardPath:
        raise TypeError("P1172_TYPED_PLAN_INPUT")
    if candidate.rule not in ("B2", "S2") or path.start < candidate.decision:
        raise ValueError("P1172_CAUSAL_SIDE")
    if not path.bars:
        return None
    entry = Decimal(path.bars[0].open)
    direction = Decimal(1) if candidate.rule == "B2" else Decimal(-1)
    stop = candidate.anchor-direction*candidate.buffer
    risk = direction*(entry-stop)
    target = entry+direction*TARGET_R*risk
    if not all(x.is_finite() and x > 0 for x in (entry, stop, risk, target)):
        return None
    return MidPlan(candidate.rule, entry, stop, target, risk)


@dataclass(frozen=True, slots=True, repr=False)
class MidOutcome:
    status: str
    gross_r: Decimal | None = field(repr=False)
    net_r: tuple = field(repr=False)


def replay_mid_lifecycle(plan, path):
    """No assumed intrabar ordering or executable fill. Cost stress is hypothetical."""
    if type(path) is not ForwardPath or (plan is not None and type(plan) is not MidPlan):
        raise TypeError("P1173_TYPED_MID_REPLAY")
    if plan is None:
        return MidOutcome("NO_PLAN", None, ())
    direction = Decimal(1) if plan.rule == "B2" else Decimal(-1)
    exit_price = None
    status = "CENSORED"
    for bar in path.bars:
        opening, high, low = map(Decimal, (bar.open, bar.high, bar.low))
        # Gap beyond either level is not a known fill; never reward an
        # unobserved jump, nor replace a missing open with the target.
        if direction*(opening-plan.stop) <= 0 or direction*(opening-plan.target) >= 0:
            return MidOutcome("GAP_AT_LEVEL", None, ())
        sl = low <= plan.stop if direction == 1 else high >= plan.stop
        tp = high >= plan.target if direction == 1 else low <= plan.target
        if sl and tp:
            return MidOutcome("AMBIGUOUS_INTRABAR", None, ())
        if sl or tp:
            status, exit_price = ("SL", plan.stop) if sl else ("TP", plan.target)
            break
    if exit_price is None and path.complete and path.bars:
        status, exit_price = "TIME_EXIT", Decimal(path.bars[-1].close)
    if exit_price is None:
        return MidOutcome(status, None, ())
    gross = direction*(exit_price-plan.entry)/plan.risk
    return MidOutcome(status, gross, tuple(gross-cost/plan.risk for cost in ROUND_TRIP_COSTS))


def score_mid_events(events):
    """Deduplicate slots and reserve whole horizons, independent of outcomes.

    Nonoverlapping price windows do not establish independent D1 context.
    No resolved-only selection when censored events remain.
    """
    from collections import Counter

    seen, outcomes = {}, []
    blocked_until = None
    states = Counter()
    for candidate, path, result in sorted(events, key=lambda e: (e[0].decision,e[0].slot,e[0].rule)):
        if (type(candidate) is not Candidate or type(path) is not ForwardPath
                or type(result) is not MidOutcome or path.start < candidate.decision):
            raise ValueError("P1174_TYPED_EVENT")
        if result.status in ("SL", "TP", "TIME_EXIT"):
            if (type(result.gross_r) is not Decimal or not result.gross_r.is_finite()
                    or type(result.net_r) is not tuple
                    or len(result.net_r) != len(ROUND_TRIP_COSTS)
                    or any(type(v) is not Decimal or not v.is_finite() for v in result.net_r)
                    or result.net_r[0] != result.gross_r
                    or result.net_r[1] > result.net_r[0]):
                raise ValueError("P1183_INVALID_RESOLVED_OUTCOME")
            # The fixed MID lifecycle has exact stop/target returns. A time
            # exit is strictly between them; a hit at either level is not TIME_EXIT.
            if ((result.status == "SL" and result.gross_r != -1)
                    or (result.status == "TP" and result.gross_r != TARGET_R)
                    or (result.status == "TIME_EXIT" and not -1 < result.gross_r < TARGET_R)):
                raise ValueError("P1198_OUTCOME_LEVEL_DRIFT")
        elif (result.status not in ("NO_PLAN", "CENSORED", "GAP_AT_LEVEL", "AMBIGUOUS_INTRABAR")
                or result.gross_r is not None or result.net_r != ()):
            raise ValueError("P1183_INVALID_UNRESOLVED_OUTCOME")
        key = (candidate.slot, candidate.rule)
        if key in seen:
            if seen[key] != (candidate, path, result):
                raise ValueError("P1174_CONFLICTING_SLOT")
            states["DUPLICATE"] += 1
            continue
        seen[key] = (candidate, path, result)
        if blocked_until is not None and path.start < blocked_until:
            states["OVERLAP"] += 1
            continue
        blocked_until = path.start+timedelta(minutes=5*HORIZON)
        states[result.status] += 1
        outcomes.append(result)
    resolved = tuple(o for o in outcomes if o.gross_r is not None)
    totals, drawdowns = [], []
    for i in range(len(ROUND_TRIP_COSTS)):
        equity = peak = drawdown = Decimal(0)
        for o in resolved:
            equity += o.net_r[i]
            peak = max(peak, equity)
            drawdown = max(drawdown, peak-equity)
        totals.append(equity)
        drawdowns.append(drawdown)
    return {"input_events":len(events),"nonoverlapping_events":len(outcomes),
            "resolved":len(resolved),"states":dict(sorted(states.items())),
            "net_r_total":[str(x) for x in totals],
            "max_drawdown_r":[str(x) for x in drawdowns],
            "mean_net_r":[str(x/len(resolved)) for x in totals] if resolved else None,
            "independent_samples_proven":False}


def retrospective_partition(commits):
    """Fixed clock-block 2/3 split; never split a simultaneous catch-up block."""
    from mfx_research.p232_delayed_middle_pairs import middle_pair_clock_census, MAX_FULL_HOURS
    middle_pair_clock_census(commits, max_hours=MAX_FULL_HOURS)
    clocks = tuple(dict.fromkeys(known for known, _ in commits))
    count = max(1,2*len(clocks)//3) if clocks else 0
    boundary = clocks[count] if count < len(clocks) else None
    return count, len(clocks)-count, boundary


def calibration_path_allowed(path, boundary):
    """Embargo the whole proposed holding window at the split."""
    if type(path) is not ForwardPath:
        raise TypeError("P1175_TYPED_PATH")
    return boundary is None or path.start+timedelta(minutes=5*HORIZON) < boundary


def select_research_profile(calibration):
    """Provisional screen: adequate resolved nonoverlapping events and positive
    mean net R under both fixed stress scenarios. No evaluation inputs.
    """
    if set(calibration) != {p.key for p in PROFILES}:
        raise ValueError("P1176_EXACT_PROFILE_GRID")
    ranked = []
    for profile in PROFILES:
        score = calibration[profile.key]
        means = score["mean_net_r"]
        resolved, total = score["resolved"], score["nonoverlapping_events"]
        if (type(resolved) is not int or type(total) is not int
                or not 0 <= resolved <= total
                or (resolved == 0) != (means is None)
                or (means is not None and (
                    type(means) is not list or len(means) != len(ROUND_TRIP_COSTS)
                    or any(type(v) is not str for v in means)))):
            raise ValueError("P1182_CALIBRATION_SCORE_DENOMINATOR")
        if means is None:
            continue
        try:
            values = tuple(map(Decimal, means))
        except ArithmeticError as exc:
            raise ValueError("P1196_INVALID_CALIBRATION_STRESS") from exc
        if (not all(v.is_finite() for v in values) or values[1] > values[0]):
            raise ValueError("P1196_INVALID_CALIBRATION_STRESS")
        if (resolved < MIN_CALIBRATION_EVENTS or resolved != total
                or not all(v > 0 for v in values)):
            continue
        # Higher worst-case mean, then fixed profile order, no evaluation fit.
        ranked.append((min(values), -PROFILES.index(profile), profile))
    return max(ranked,key=lambda x:(x[0],x[1]))[2] if ranked else None


@dataclass(frozen=True, slots=True, repr=False)
class PrivateProfileFreeze:
    profile: ResearchProfile
    frozen_at: datetime = field(repr=False)
    rooted_hours: int
    archive_sha256: str = field(repr=False)
    policy_sha256: str = field(repr=False)
    calibration_sha256: str = field(repr=False)
    freeze_sha256: str = field(repr=False)


def _freeze_digest(profile, asof, count, archive, policy, calibration):
    from mfx_cache.td_m5_codec import digest

    return digest({"schema":"MFX_PRIVATE_PROFILE_FREEZE_V1","profile":profile.key,
                   "frozen_at":asof.isoformat(),"rooted_hours":count,
                   "archive":archive,"policy":policy,"calibration":calibration})


def freeze_research_profile(calibration, raw, commits, native, history, *, asof,
                            mode=MfxMode.RESEARCH):
    """Private reproducible freeze proposal; not persisted or independently timed."""
    from mfx_cache.td_m5_codec import digest

    require_candidate_mode(mode)
    _require_utc(asof)
    selected = select_research_profile(calibration)
    if selected is None:
        return None
    count, archive = archive_prefix_fingerprint(raw, commits, native, history, asof=asof)
    if count != len(commits) or not count:
        raise ValueError("P1186_FREEZE_REQUIRES_FULL_OBSERVED_ROOT")
    _require_replayed_calibration(calibration, raw, commits, native, history,
                                  asof=asof, count=count, mode=mode)
    policy = research_policy_fingerprint()
    scores = digest(calibration)
    return PrivateProfileFreeze(selected,asof,count,archive,policy,scores,
                                _freeze_digest(selected,asof,count,archive,policy,scores))


def verify_profile_freeze(frozen, calibration, raw, commits, native, history, *,
                          now, mode=MfxMode.VALIDATION):
    """Recheck the proposed freeze against the original data and fixed policy."""
    from mfx_cache.td_m5_codec import digest

    require_candidate_mode(mode)
    _require_utc(now)
    if type(frozen) is not PrivateProfileFreeze:
        raise TypeError("P1187_TYPED_FREEZE_REQUIRED")
    _require_utc(frozen.frozen_at)
    if now < frozen.frozen_at or type(frozen.profile) is not ResearchProfile:
        raise ValueError("P1187_FREEZE_CLOCK_OR_PROFILE")
    count, archive = archive_prefix_fingerprint(
        raw,commits,native,history,asof=frozen.frozen_at)
    policy, scores = research_policy_fingerprint(), digest(calibration)
    if (type(frozen.rooted_hours) is not int or count < 1
            or (count,archive,policy,scores) != (
                frozen.rooted_hours,frozen.archive_sha256,
                frozen.policy_sha256,frozen.calibration_sha256)
            or select_research_profile(calibration) != frozen.profile
            or frozen.freeze_sha256 != _freeze_digest(
                frozen.profile,frozen.frozen_at,count,archive,policy,scores)):
        raise ValueError("P1187_FREEZE_CUSTODY_DRIFT")
    _require_replayed_calibration(calibration, raw, commits, native, history,
                                  asof=frozen.frozen_at, count=count, mode=mode)
    return frozen


def prospective_research_rows(frozen, calibration, raw, commits, native, history, *,
                              now, mode=MfxMode.VALIDATION):
    """Require a new original decision AND pretrigger cutoff after the freeze.

    This excludes all already observed decisions, including retrospective
    holdout. Shared source dependencies and independent timing are not proven.
    """
    verify_profile_freeze(frozen,calibration,raw,commits,native,history,now=now,mode=mode)
    if commits and commits[-1][0] > now:
        raise ValueError("P1188_FUTURE_ARCHIVE_DECISION")
    _, dataset = private_dataset(raw,commits,native,history,mode=mode)
    return tuple((i,row) for i,row in dataset
                 if i >= frozen.rooted_hours
                 and row.h1.cutoff_utc > frozen.frozen_at
                 and row.trigger_end_utc > frozen.frozen_at
                 and row.archive_decision_utc > frozen.frozen_at)


def _evaluate_research_rows(profile, rows, raw, commits, pairs, *, now,
                            boundary=None, training=False, mode=MfxMode.RESEARCH):
    from collections import Counter

    events, states = [], Counter()
    asof = min(now,boundary-timedelta(microseconds=1)) if training and boundary is not None else now
    for index,row in rows:
        reason,candidates = candidate_at_original_clock(row,pairs[index][0],profile,mode=mode)
        states[reason] += 1
        for candidate in candidates:
            path = subsequent_mid_path(raw,commits,candidate.decision,asof=asof)
            if training and not calibration_path_allowed(path,boundary):
                states["EMBARGOED_CANDIDATE"] += 1
                continue
            plan = structural_mid_plan(candidate,path)
            events.append((candidate,path,replay_mid_lifecycle(plan,path)))
    score = score_mid_events(tuple(events))
    return {**score,"setup_states":dict(sorted(states.items())),"setups":len(rows)}


def _calibration_scores(train, raw, commits, pairs, *, now, boundary, mode):
    return {p.key: _evaluate_research_rows(
        p, train, raw, commits, pairs, now=now, boundary=boundary,
        training=True, mode=mode) for p in PROFILES}


def _replay_calibration_at_freeze(raw, commits, native, history, *, asof, count, mode):
    """Recreate the exact observed training cohort, not a later enlarged one."""
    from tools.mfx_p940_full_d1_joint import vintage_pairs

    prefix = commits[:count]
    bars = raw[:12 * count]
    h4 = tuple((clock, rows) for clock, rows in native if clock <= asof)
    d1 = tuple((clock, snap) for clock, snap in history if clock <= asof)
    joint, dataset = private_dataset(bars, prefix, h4, d1, mode=mode)
    if joint != len(dataset):
        raise ValueError("P1178_FULL_COHORT_DENOMINATOR")
    _, _, boundary = retrospective_partition(prefix)
    train = tuple((i, row) for i, row in dataset
                  if boundary is None or row.archive_decision_utc < boundary)
    return _calibration_scores(train, bars, prefix, vintage_pairs(prefix, d1),
                               now=asof, boundary=boundary, mode=mode)


def _require_replayed_calibration(calibration, raw, commits, native, history, *,
                                  asof, count, mode):
    from mfx_cache.td_m5_codec import digest

    replayed = _replay_calibration_at_freeze(raw, commits, native, history,
                                            asof=asof, count=count, mode=mode)
    if digest(calibration) != digest(replayed):
        raise ValueError("P1200_CALIBRATION_REPLAY_DRIFT")


def evaluate_frozen_prospective(frozen, calibration, raw, commits, native, history, *,
                                now, mode=MfxMode.VALIDATION):
    """Use only the frozen profile and the existing decision/lifecycle scorer.

    The receipt is private and not independently timestamped. These results
    cannot establish untouched OOS, executable economics or market authority.
    """
    from tools.mfx_p940_full_d1_joint import vintage_pairs

    rows = prospective_research_rows(
        frozen,calibration,raw,commits,native,history,now=now,mode=mode)
    score = _evaluate_research_rows(
        frozen.profile,rows,raw,commits,vintage_pairs(commits,history),now=now,mode=mode)
    return {"schema":"MFX_PROSPECTIVE_FROZEN_RESEARCH_V1",
            "status":"PROSPECTIVE_RESEARCH_ONLY_NOT_QUALIFIED" if rows else "NO_NEW_ELIGIBLE_SETUP",
            "profile":frozen.profile.key,"score":score,
            "freeze_independent_time_verified":False,"source_dependency_independence_proven":False,
            "untouched_oos_claimed":False,"historical_oos_qualified":False,
            "source_admission":False,"may_publish_buy_sell":False,"may_trade":False,"action":"NO_SIGNAL"}


def release_research_with_technical(raw, commits, native, history, *, now,
                                    mode=MfxMode.RESEARCH):
    """Actual private archive research; only aggregate results leave P979.

    Fit on calibration only. Later retrospective evaluation is not untouched
    OOS, even if a candidate is selected. No actual executable price or cost.
    """
    from tools.mfx_p1167_full_delayed_replay import _full_delayed_summary
    from mfx_research.p232_delayed_middle_pairs import MAX_SAMPLE
    from tools.mfx_p940_full_d1_joint import vintage_pairs

    require_candidate_mode(mode)
    if (type(now) is not datetime or now.utcoffset() != timedelta(0)
            or (commits and commits[-1][0] > now)):
        raise ValueError("P1177_ASOF_ROOT_CLOCK")
    archive_count, archive_sha = archive_prefix_fingerprint(
        raw, commits, native, history, asof=now)
    if archive_count != len(commits):
        raise ValueError("P1194_RESEARCH_ARCHIVE_PREFIX_DRIFT")
    joint_count, dataset = private_dataset(raw, commits, native, history, mode=mode)
    technical = _full_delayed_summary(len(commits), joint_count,
                                      tuple(row for _,row in dataset[-MAX_SAMPLE:]))
    if joint_count != len(dataset):
        raise ValueError("P1178_FULL_COHORT_DENOMINATOR")
    train_blocks, eval_blocks, boundary = retrospective_partition(commits)
    pairs = vintage_pairs(commits, history)
    train = tuple((i,row) for i,row in dataset if boundary is None or row.archive_decision_utc < boundary)
    evaluation = tuple((i,row) for i,row in dataset if boundary is not None and row.archive_decision_utc >= boundary)

    calibration = _calibration_scores(train,raw,commits,pairs,now=now,
                                      boundary=boundary,mode=mode)
    frozen = freeze_research_profile(calibration,raw,commits,native,history,asof=now,mode=mode)
    selected = frozen.profile if frozen is not None else None
    holdout = _evaluate_research_rows(
        selected,evaluation,raw,commits,pairs,now=now,mode=mode) if selected is not None else None
    report = {
        "schema":"MFX_RELEASE_FIRST_PRIVATE_MID_RESEARCH_V1",
        "research_policy_sha256":research_policy_fingerprint(),
        "archive_prefix_sha256":archive_sha,
        "rooted_hours":len(commits),"joint_clock_setups":joint_count,
        "sampled_setups":len(dataset),"not_sampled":joint_count-len(dataset),
        "calibration_clock_blocks":train_blocks,"evaluation_clock_blocks":eval_blocks,
        "calibration_setups":len(train),"evaluation_setups":len(evaluation),
        "fixed_horizon_m5":HORIZON,"fixed_target_r":str(TARGET_R),
        "hypothetical_round_trip_costs":[str(c) for c in ROUND_TRIP_COSTS],
        "provisional_min_resolved":MIN_CALIBRATION_EVENTS,
        "calibration":calibration,"selected_research_profile":selected.key if selected else None,
        "retrospective_evaluation":holdout,
        "private_profile_freeze_proposed":frozen is not None,
        "profile_freeze_persisted":False,
        "profile_freeze_independent_time_verified":False,
        "status":"RESEARCH_PROFILE_SELECTED_UNQUALIFIED" if selected else "INSUFFICIENT_OR_UNQUALIFIED_CALIBRATION",
        "untouched_oos_claimed":False,"historical_oos_qualified":False,
        "executable_quote_or_cost_verified":False,"source_admission":False,
        "numeric_policy_approved":False,"may_publish_buy_sell":False,
        "may_trade":False,"action":"NO_SIGNAL",
    }
    return technical,report
