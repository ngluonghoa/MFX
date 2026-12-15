"""Full-rooted civil-day proxy evidence, never native D1."""
from datetime import datetime, timedelta
from dataclasses import dataclass
from decimal import Decimal
from typing import Any
from mfx_cache.td_m5_codec import _price
from mfx_research.p277_civil_day_research import START
from tools.mfx_p910_full_m5_readiness import _validate_raw
from tools.mfx_p901_m5_full_evidence import visible_hours

DAY = timedelta(days=1)
HOUR = timedelta(hours=1)


@dataclass(frozen=True, slots=True)
class DayEvidence:
    day: datetime
    known: datetime
    prices: tuple[Decimal, Decimal, Decimal, Decimal]


def _ohlc(bar):
    o, h, low, c = (_price(v, "civil_day") for v in
                    (bar.open, bar.high, bar.low, bar.close))
    if low > min(o, c) or h < max(o, c) or low > h:
        raise ValueError("P970_INVALID_OHLC")
    return o, h, low, c


def m5_days(raw, commits):
    """All verified hours, not the legacy 256-hour suffix; no partial day."""
    _validate_raw(raw, commits)
    if commits:
        visible_hours(commits, cutoff=commits[-1][0])
    groups = {}
    for i, (known, end) in enumerate(commits):
        start = end - HOUR
        if start.date() < START:
            continue
        day = start.replace(hour=0)
        groups.setdefault(day, []).append(
            (start, known, tuple(_ohlc(b) for b in raw[12*i:12*(i+1)])))
    days = []
    for day, hours in sorted(groups.items()):
        if tuple(x[0] for x in hours) != tuple(day+i*HOUR for i in range(24)):
            continue
        rows = tuple(row for _, _, bars in hours for row in bars)
        days.append(DayEvidence(day, max(x[1] for x in hours),
                                (rows[0][0], max(x[1] for x in rows),
                                 min(x[2] for x in rows), rows[-1][3])))
    return tuple(days)


def h4_days(history):
    from tools.mfx_p920_full_h4_readiness import native_visibility
    from tools.mfx_h4_source_coverage import _native_label
    clocks = native_visibility(history)
    groups = {}
    for _, bars in history:
        for bar in bars:
            start = _native_label(bar.native_open_label)
            if start.date() < START:
                continue
            groups.setdefault(start.replace(hour=0), []).append(
                (start, clocks[start], _ohlc(bar)))
    days = []
    for day, rows in sorted(groups.items()):
        if tuple(x[0] for x in rows) != tuple(day+4*i*HOUR for i in range(6)):
            continue
        prices = tuple(x[2] for x in rows)
        days.append(DayEvidence(day, max(x[1] for x in rows),
                                (prices[0][0], max(x[1] for x in prices),
                                 min(x[2] for x in prices), prices[-1][3])))
    return tuple(days)


def daily_parity(m5, h4):
    a, b = day_index(m5), day_index(h4)
    common = a.keys() & b.keys()
    fields = ("open", "high", "low", "close")
    return {"m5_only": len(a.keys()-b.keys()), "h4_only": len(b.keys()-a.keys()),
            "common": len(common),
            "exact": sum(a[d].prices == b[d].prices for d in common),
            "mismatch": sum(a[d].prices != b[d].prices for d in common),
            "differing_fields": {f: sum(a[d].prices[i] != b[d].prices[i] for d in common)
                                 for i, f in enumerate(fields)},
            "native_d1_comparable": False}


def day_index(days):
    from mfx_research.p277_civil_day_research import _utc
    if type(days) is not tuple:
        raise ValueError("P973_DAY_TUPLE")
    result = {}
    previous = None
    for row in days:
        if type(row) is not DayEvidence:
            raise ValueError("P973_DAY_TYPE")
        _utc(row.day)
        _utc(row.known)
        if (row.day != row.day.replace(hour=0, minute=0, second=0, microsecond=0)
                or row.known < row.day+DAY or (previous is not None and row.day <= previous)
                or type(row.prices) is not tuple or len(row.prices) != 4
                or any(type(x) is not Decimal or not x.is_finite() or x <= 0
                       for x in row.prices)):
            raise ValueError("P973_DAY_IDENTITY_CLOCK")
        o, hi, lo, c = row.prices
        if lo > min(o, c) or hi < max(o, c) or lo > hi:
            raise ValueError("P973_DAY_OHLC")
        result[row.day] = row
        previous = row.day
    return result


def paired_day_clocks(m5, h4):
    a, b = day_index(m5), day_index(h4)
    common = sorted(a.keys() & b.keys())
    return tuple((day, max(a[day].known, b[day].known), a[day].prices == b[day].prices)
                 for day in common)


def visible_day_suffix(days, *, cutoff):
    from mfx_research.p277_civil_day_research import _utc
    _utc(cutoff)
    indexed = day_index(days)
    day = cutoff.replace(hour=0, minute=0, second=0, microsecond=0)-DAY
    rows = []
    while day in indexed and indexed[day].known <= cutoff:
        rows.append(indexed[day])
        day -= DAY
    return tuple(reversed(rows))


def suffix_capacity(rows):
    from mfx_research.p277_civil_day_research import _capacity
    prices = tuple((r.prices[1],r.prices[2]) for r in rows)
    return {"days": len(rows), "one_one": _capacity(prices,1),
            "two_two": _capacity(prices,2)}


def independent_capacity(commits, m5, h4):
    from tools.mfx_p940_full_d1_joint import M15
    if commits:
        visible_hours(commits, cutoff=commits[-1][0])
    return tuple((suffix_capacity(visible_day_suffix(m5, cutoff=end-3*M15)),
                  suffix_capacity(visible_day_suffix(h4, cutoff=end-3*M15)))
                 for _, end in commits)


def agreed_days(m5, h4):
    a, b = day_index(m5), day_index(h4)
    return tuple(DayEvidence(d, max(a[d].known,b[d].known),a[d].prices)
                 for d in sorted(a.keys() & b.keys()) if a[d].prices == b[d].prices)


def agreed_capacity(commits, m5, h4):
    from tools.mfx_p940_full_d1_joint import M15
    if commits:
        visible_hours(commits, cutoff=commits[-1][0])
    days = agreed_days(m5,h4)
    return tuple(suffix_capacity(visible_day_suffix(days, cutoff=end-3*M15))
                 for _,end in commits)


def native_proxy_exposure(commits, history, m5, h4):
    from collections import Counter
    from tools.mfx_p940_full_d1_joint import vintage_pairs, d1_state, M15
    from mfx_research.p278_d1_vintage_research import _prices, _capacity
    pairs = vintage_pairs(commits, history)
    independent = independent_capacity(commits,m5,h4)
    agreed = agreed_capacity(commits,m5,h4)
    counts = Counter()
    for (_,end),(native,_),(a,b),both in zip(commits,pairs,independent,agreed):
        state = d1_state(native,cutoff=end-3*M15)
        capacity = native is not None and _capacity(_prices(native),1)
        key = "|".join((state, "D1_CAPACITY" if capacity else "D1_NO_CAPACITY",
                        "M5_CAPACITY" if a["one_one"] else "M5_NO_CAPACITY",
                        "H4_CAPACITY" if b["one_one"] else "H4_NO_CAPACITY",
                        "AGREED_CAPACITY" if both["one_one"] else "AGREED_NO_CAPACITY"))
        counts[key] += 1
    if sum(counts.values()) != len(commits):
        raise ValueError("P977_DENOMINATOR")
    return {"setups":len(commits),"joint_states":dict(sorted(counts.items())),
            "native_d1_replacement_authorized":False}


def proxy_decision_cohorts(commits, m5, h4):
    from collections import Counter
    from mfx_research.p232_delayed_middle_pairs import (
        MAX_FULL_HOURS, middle_pair_clock_census, decision_clock_coverage,
    )
    census = middle_pair_clock_census(commits,max_hours=MAX_FULL_HOURS)
    decisions = decision_clock_coverage(commits,max_hours=MAX_FULL_HOURS)
    eligible = {i for i in census.private_eligible_indices if decisions[i].complete}
    days = agreed_days(m5,h4)
    original = agreed_capacity(commits,m5,h4)

    def summarize(indices):
        counts = Counter()
        for i in indices:
            before = original[i]["one_one"]
            after = suffix_capacity(visible_day_suffix(days,cutoff=commits[i][0]))["one_one"]
            counts["retained" if before and after else "original_only" if before
                   else "decision_only" if after else "neither"] += 1
        keys = ("retained","original_only","decision_only","neither")
        if sum(counts[k] for k in keys) != len(indices):
            raise ValueError("P978_DENOMINATOR")
        return {"setups":len(indices),**{k:counts[k] for k in keys}}
    return {"full":summarize(range(len(commits))),"m5_joint":summarize(eligible),
            "original_setup_reclassified":False}


def full_buffer_research(raw, commits, native, history):
    """Replay P1145 buffers for the latest 32 full-rooted joint-clock setups.

    No selection by prices or outcomes. Keep the P227 bounded pretrigger
    context and reconstruct only the H1 path after the frozen anchor clock.
    The full H4 and D1 histories remain private and as-observed.
    """
    from mfx_research.p227_pretrigger_h1 import _calculate_archive_h1_at_cutoff
    from mfx_research.p228_pretrigger_native import calculate_pretrigger_native
    from mfx_research.p230_private_boundary_path import (
        inspect_private_setup_boundaries, summarize_private_buffer_research,
    )
    from mfx_research.p232_delayed_middle_pairs import (
        MAX_FULL_HOURS, MAX_HOURS, MAX_SAMPLE, M15,
        middle_pair_clock_census, decision_clock_coverage,
    )
    from mfx_research.unified_modes import MfxMode
    _validate_raw(raw, commits)
    census = middle_pair_clock_census(commits, max_hours=MAX_FULL_HOURS)
    decisions = decision_clock_coverage(commits, max_hours=MAX_FULL_HOURS)
    joint = tuple(i for i in census.private_eligible_indices if decisions[i].complete)
    selected = joint[-MAX_SAMPLE:]
    boundaries = []
    native_contexts = []
    for i in selected:
        decision, end = commits[i]
        cutoff = end - 3 * M15
        lo = max(0, i + 1 - MAX_HOURS)
        visible = sum(known <= decision for known, _ in commits)
        # H1 path starts at the preceding closed H1 endpoint (the start of
        # source hour i); retain every later hour visible at decision.
        if not i < visible or visible - i > MAX_HOURS:
            raise ValueError("P1146_BOUNDARY_PATH_WINDOW")
        h1 = _calculate_archive_h1_at_cutoff(
            raw[12*lo:12*(i+1)], commits[lo:i+1],
            cutoff=cutoff, decision_utc=decision)
        h4 = tuple((known, bars) for known, bars in native if known <= decision)
        d1 = tuple((known, snap) for known, snap in history if known <= decision)
        context = calculate_pretrigger_native(h4, d1, cutoff=cutoff, decision=decision)
        boundary = inspect_private_setup_boundaries(
            raw[12*i:12*visible], tuple(b for _, bars in h4 for b in bars),
            h1, context, decision=decision)
        if boundary.cutoff_utc != cutoff:
            raise ValueError("P1146_BOUNDARY_CLOCK_DRIFT")
        boundaries.append(boundary)
        native_contexts.append(context)
    report = summarize_private_buffer_research(tuple(boundaries), mode=MfxMode.VALIDATION)
    if report["setups"] != len(selected):
        raise ValueError("P1146_BUFFER_DENOMINATOR")
    from tools.mfx_p1157_buffer_transition import buffer_transitions
    transitions = buffer_transitions(tuple(boundaries), mode=MfxMode.VALIDATION)
    from tools.mfx_p1158_buffer_frame_attribution import frame_attribution
    attribution = frame_attribution(tuple(boundaries), mode=MfxMode.VALIDATION)
    from tools.mfx_p1159_paired_side_census import paired_side_census
    paired = paired_side_census(tuple(boundaries), mode=MfxMode.VALIDATION)
    from tools.mfx_p1160_buffer_d1_joint import buffer_d1_joint
    d1_joint = buffer_d1_joint(tuple(boundaries), commits, history, selected, mode=MfxMode.VALIDATION)
    from tools.mfx_p1161_boundary_grid_custody import boundary_grid_custody
    grid_custody = boundary_grid_custody(tuple(boundaries), mode=MfxMode.VALIDATION)
    from tools.mfx_p1162_buffer_sample_custody import buffer_sample_custody
    sample_custody = buffer_sample_custody(commits, history, selected, mode=MfxMode.VALIDATION)
    from tools.mfx_p1163_aligned_boundary_evidence import aligned_boundary_evidence
    aligned = aligned_boundary_evidence(tuple(boundaries), commits, history, selected,
                                        tuple(native_contexts), mode=MfxMode.VALIDATION)
    from tools.mfx_p1164_archive_lag_outcomes import archive_lag_outcomes
    lag_outcomes = archive_lag_outcomes(tuple(boundaries), commits, selected, mode=MfxMode.VALIDATION)
    from tools.mfx_p1165_vintage_outcome_concentration import vintage_outcome_concentration
    concentration = vintage_outcome_concentration(tuple(boundaries), commits, history, selected,
                                                  mode=MfxMode.VALIDATION)
    from tools.mfx_p1166_chronological_buffer_custody import chronological_buffer_custody
    chronology = chronological_buffer_custody(tuple(boundaries), commits, selected,
                                               mode=MfxMode.VALIDATION)
    return {"p1166_chronological_buffer_custody": chronology, "p1165_vintage_outcome_concentration": concentration, "p1164_archive_lag_outcomes": lag_outcomes, "p1163_aligned_boundary_evidence": aligned, "p1162_buffer_sample_custody": sample_custody, "p1161_boundary_grid_custody": grid_custody, "p1160_buffer_d1_joint": d1_joint, "p1159_paired_side_census": paired, "p1158_frame_attribution": attribution, "p1157_buffer_transitions": transitions, "rooted_hours": len(commits), "joint_clock_setups": len(joint),
            "not_replayed_due_to_limit": len(joint) - len(selected),
            "selection_uses_prices_or_outcomes": False,
            "source_admission": False, **report}


def evidence(raw, commits, native, history, *, now):
    from mfx_research.p277_civil_day_research import study_civil_days
    from tools.mfx_p940_full_d1_joint import setup_capacity_exposure
    m5, h4 = m5_days(raw,commits), h4_days(native)
    tail = m5_days(raw[-3072:],commits[-256:])
    old = study_civil_days(raw[-3072:],commits[-256:],cutoff=now)
    suffix = suffix_capacity(visible_day_suffix(tail,cutoff=now))
    full_index = day_index(m5)
    if (len([d for d in tail if d.known <= now]) != old.complete_days
            or suffix != {"days":old.latest_contiguous_days,
                          "one_one":old.one_one_structure_capacity,
                          "two_two":old.two_two_structure_capacity}
            or any(full_index.get(d.day) != d for d in tail)):
        raise ValueError("P979_P277_RECONCILIATION")
    exposure = native_proxy_exposure(commits,history,m5,h4)
    baseline = setup_capacity_exposure(commits,history)
    if sum(v for k,v in exposure["joint_states"].items() if k.split("|")[1] == "D1_CAPACITY") != baseline["one_one_full"]:
        raise ValueError("P979_NATIVE_CAPACITY_RECONCILIATION")
    if any(d.known > now for d in m5+h4):
        raise ValueError("P979_FUTURE_ARCHIVE")
    clocks = paired_day_clocks(m5,h4)
    parity = daily_parity(m5,h4)
    if len(clocks) != parity["common"]:
        raise ValueError("P979_DAILY_PAIR_RECONCILIATION")
    from tools.mfx_p980_civil_day_deficit import daily_deficit_evidence
    deficit = daily_deficit_evidence(raw,commits,native,m5,h4,now=now)
    from tools.mfx_p990_daily_pivot_deficit import daily_pivot_deficit_evidence
    pivot_deficit = daily_pivot_deficit_evidence(commits,m5,h4,prior=deficit)
    from tools.mfx_p1000_pivot_witness_census import pivot_witness_evidence
    witness_census = pivot_witness_evidence(commits,m5,h4,prior=pivot_deficit)
    from tools.mfx_p1010_source_witness_obstruction import source_obstruction_evidence
    obstruction = source_obstruction_evidence(raw,commits,native,m5,h4,prior=witness_census)
    from tools.mfx_p1020_blocking_grid import blocking_grid_evidence
    blocking = blocking_grid_evidence(raw,commits,native,m5,h4,prior=obstruction)
    from tools.mfx_p1030_partial_price_evidence import partial_price_evidence
    partial = partial_price_evidence(raw,commits,native,m5,h4,prior=blocking)
    from tools.mfx_p1040_partial_window_constraints import partial_window_evidence
    constraints = partial_window_evidence(raw,commits,native,m5,h4,prior=partial)
    from tools.mfx_p1050_suffix_dependencies import suffix_dependency_evidence
    dependencies = suffix_dependency_evidence(raw,commits,native,m5,h4,prior=constraints)
    from tools.mfx_p1060_dependency_seal_burden import dependency_seal_evidence
    burden = dependency_seal_evidence(raw,commits,native,m5,h4,prior=dependencies)
    from tools.mfx_p1070_dependency_slot_incidence import slot_incidence_evidence
    incidence = slot_incidence_evidence(raw,commits,native,m5,h4,prior=burden)
    from tools.mfx_p1080_dependency_topology import topology_evidence
    topology = topology_evidence(raw,commits,native,m5,h4,prior=incidence)
    from tools.mfx_p1090_cohort_topology import cohort_topology_evidence
    comparison = cohort_topology_evidence(raw,commits,native,m5,h4,
                                          incidence=incidence,topology=topology)
    from tools.mfx_p1100_graph_resilience import resilience_evidence
    resilience = resilience_evidence(raw,commits,native,m5,h4,incidence=incidence,topology=topology)
    from tools.mfx_p1110_graph_quotient import quotient_evidence
    quotient = quotient_evidence(raw,commits,native,m5,h4,incidence=incidence,topology=topology)
    from tools.mfx_p1120_cross_width_coupling import coupling_evidence
    coupling = coupling_evidence(raw,commits,native,m5,h4,incidence=incidence,
                                 topology=topology,comparison=comparison)
    from tools.mfx_p1130_bridge_blocks import bridge_block_evidence
    blocks = bridge_block_evidence(raw,commits,native,m5,h4,incidence=incidence,
                                   resilience=resilience)
    from tools.mfx_p1144_option_b_ordinal_research import observed_ordinal_trend_research
    option_b = observed_ordinal_trend_research(commits, native, history)
    buffers = full_buffer_research(raw, commits, native, history)
    if buffers["joint_clock_setups"] != option_b["m5_joint_setups"]:
        raise ValueError("P1146_ORDINAL_JOINT_DENOMINATOR")
    from tools.mfx_p1148_chronological_vintage_custody import (
        chronological_vintage_custody, reconcile_ordinal_capacity,
    )
    partition = chronological_vintage_custody(commits, history)
    reconcile_ordinal_capacity(partition, option_b)
    from tools.mfx_p1149_clock_window_custody import clock_window_custody
    clock_custody = clock_window_custody(commits)
    from tools.mfx_p1150_ordinal_terminal_sensitivity import ordinal_terminal_sensitivity
    terminal_sensitivity = ordinal_terminal_sensitivity(commits, history)
    from tools.mfx_p1151_ordinal_clock_stability import ordinal_clock_stability
    clock_stability = ordinal_clock_stability(commits, history)
    from tools.mfx_p1152_pivot_support_revision import pivot_support_revision
    pivot_revision = pivot_support_revision(commits, history)
    from tools.mfx_p1153_pivot_witness_followup import pivot_witness_followup
    pivot_followup = pivot_witness_followup(commits, history)
    from tools.mfx_p1154_cross_width_direction import cross_width_direction
    width_direction = cross_width_direction(commits, history)
    from tools.mfx_p1155_frozen_h4_agreement import frozen_h4_agreement
    frozen_h4 = frozen_h4_agreement(commits, native, history)
    from tools.mfx_p1156_frozen_d1_probe_agreement import frozen_d1_probe_agreement
    frozen_d1 = frozen_d1_probe_agreement(commits, native, history)
    from tools.mfx_p1168_release_research import release_research_with_technical
    delayed, release_research = release_research_with_technical(raw, commits, native, history, now=now)
    if (delayed["joint_clock_setups"] != buffers["joint_clock_setups"]
            or any(buffers[key] != value for key, value in delayed["buffer_research"].items())):
        raise ValueError("P1167_BUFFER_RECONCILIATION_DRIFT")
    return {"release_signal_output":release_signal_from_research(release_research),
            "release_first_private_mid_research":release_research,"p1167_full_delayed_replay":delayed,"p1156_frozen_d1_probe_agreement": frozen_d1, "p1155_frozen_h4_agreement": frozen_h4, "p1154_cross_width_direction":width_direction,"p1153_pivot_witness_followup":pivot_followup,"p1152_pivot_support_revision":pivot_revision,"p1151_ordinal_clock_stability":clock_stability,"p1150_ordinal_terminal_sensitivity":terminal_sensitivity,"p1149_clock_window_custody":clock_custody,"option_b_chronological_vintage_custody":partition,"option_b_buffered_invalidation_research":buffers,"option_b_ordinal_trend_research":option_b,"dependency_bridge_blocks":blocks,"cross_width_coupling":coupling,"dependency_graph_quotient":quotient,"dependency_graph_resilience":resilience,"cohort_dependency_topology":comparison,"dependency_topology":topology,"dependency_slot_incidence":incidence,"dependency_seal_burden":burden,
            "suffix_dependencies":dependencies,
            "partial_window_constraints":constraints,
            "partial_price_evidence":partial,"blocking_grid":blocking,
            "source_witness_obstruction":obstruction,
            "pivot_witness_census":witness_census,
            "daily_pivot_deficit":pivot_deficit,"daily_deficit":deficit,
            "m5_complete_days":len(m5),"h4_complete_days":len(h4),
            "daily_parity":parity,"original_exposure":exposure,
            "decision_cohorts":proxy_decision_cohorts(commits,m5,h4),
            "legacy_tail_reconciled":True,
            "native_d1_calendar_qualified":False,"publisher_first_known_verified":False,
            "native_d1_replacement_authorized":False,"historical_oos_qualified":False}


def _require_release_score_cohort(score, setups):
    """An aggregate cannot claim more candidate events than its actual setups."""
    if type(score) is not dict or type(score.get("setups")) is not int or score["setups"] != setups:
        raise ValueError("P1197_SCORE_COHORT_DRIFT")
    setup_states, states = score.get("setup_states"), score.get("states")
    reasons = {"D1_UNAVAILABLE", "D1_NO_ORDINAL_CAPACITY", "CONTEXT_UNAVAILABLE",
               "SHARED_ENGINE_REJECTED", "RESEARCH_CANDIDATE", "EMBARGOED_CANDIDATE"}
    outcomes = {"SL", "TP", "TIME_EXIT", "NO_PLAN", "CENSORED", "GAP_AT_LEVEL",
                "AMBIGUOUS_INTRABAR", "DUPLICATE", "OVERLAP"}
    if any(type(values) is not dict or any(k not in allowed or type(v) is not int or v < 0
                                          for k, v in values.items())
           for values, allowed in ((setup_states, reasons), (states, outcomes))):
        raise ValueError("P1197_SCORE_COHORT_DRIFT")
    embargo = setup_states.get("EMBARGOED_CANDIDATE", 0)
    candidates = setup_states.get("RESEARCH_CANDIDATE", 0)
    inputs, total, resolved = (score.get(k) for k in
                               ("input_events", "nonoverlapping_events", "resolved"))
    if (any(type(n) is not int or n < 0 for n in (inputs, total, resolved))
            or sum(setup_states.values()) - embargo != setups
            or not candidates <= inputs + embargo <= 2 * candidates
            or inputs != sum(states.values())
            or total != inputs - states.get("DUPLICATE", 0) - states.get("OVERLAP", 0)
            or resolved != sum(states.get(k, 0) for k in ("SL", "TP", "TIME_EXIT"))):
        raise ValueError("P1197_SCORE_COHORT_DRIFT")


def release_signal_from_research(report):
    """Project the actual aggregate replay result without exporting private scores."""
    from mfx_research.signal_only_six_tf_response import (
        CalibrationDisposition, ReleaseEvidenceScope, unqualified_release_output,
    )
    from mfx_research.unified_modes import MfxMode
    from tools.mfx_p1168_release_research import (
        research_policy_fingerprint, select_research_profile,
    )
    from re import fullmatch

    flags = ("untouched_oos_claimed", "historical_oos_qualified",
             "executable_quote_or_cost_verified", "source_admission",
             "numeric_policy_approved", "may_publish_buy_sell", "may_trade",
             "profile_freeze_persisted", "profile_freeze_independent_time_verified")
    if (type(report) is not dict
            or report.get("schema") != "MFX_RELEASE_FIRST_PRIVATE_MID_RESEARCH_V1"
            or report.get("action") != "NO_SIGNAL"
            or any(report.get(flag) is not False for flag in flags)
            or type(report.get("calibration")) is not dict):
        raise ValueError("P1192_UNQUALIFIED_RESEARCH_RECEIPT_REQUIRED")
    root = report.get("archive_prefix_sha256")
    counts = tuple(report.get(k) for k in (
        "rooted_hours", "joint_clock_setups", "sampled_setups", "not_sampled",
        "calibration_clock_blocks", "evaluation_clock_blocks",
        "calibration_setups", "evaluation_setups",
    ))
    if (type(root) is not str or fullmatch(r"[0-9a-f]{64}", root) is None
            or report.get("research_policy_sha256") != research_policy_fingerprint()
            or any(type(n) is not int or n < 0 for n in counts)):
        raise ValueError("P1195_RESEARCH_CUSTODY_DRIFT")
    rooted, joint, sampled, omitted, train_blocks, eval_blocks, train, evaluation = counts
    if (joint != sampled or omitted != 0 or train + evaluation != sampled
            or joint > rooted or train_blocks + eval_blocks > rooted
            or any(type(score) is not dict or type(score.get("setups")) is not int
                   or score["setups"] != train for score in report["calibration"].values())):
        raise ValueError("P1195_RESEARCH_DENOMINATOR_DRIFT")
    for score in report["calibration"].values():
        _require_release_score_cohort(score, train)
    selected = select_research_profile(report["calibration"])
    key = selected.key if selected is not None else None
    status = ("RESEARCH_PROFILE_SELECTED_UNQUALIFIED" if selected is not None
              else "INSUFFICIENT_OR_UNQUALIFIED_CALIBRATION")
    if (report.get("selected_research_profile") != key or report.get("status") != status
            or report.get("private_profile_freeze_proposed") is not (selected is not None)):
        raise ValueError("P1192_RESEARCH_SELECTION_DRIFT")
    holdout = report.get("retrospective_evaluation")
    if selected is None:
        if holdout is not None:
            raise ValueError("P1199_RETROSPECTIVE_SELECTION_DRIFT")
    else:
        _require_release_score_cohort(holdout, evaluation)
        if holdout["setup_states"].get("EMBARGOED_CANDIDATE", 0):
            raise ValueError("P1199_RETROSPECTIVE_SELECTION_DRIFT")
    disposition = (CalibrationDisposition.PRIVATE_PROFILE if selected is not None
                   else CalibrationDisposition.NO_PROFILE)
    return unqualified_release_output(
        mode=MfxMode.RESEARCH, scope=ReleaseEvidenceScope.ORIGINAL_CLOCK_REPLAY,
        calibration=disposition)


def legacy_buffer_runtime_evidence(raw, commits, native, history):
    """Exercise the already merged P1145 P232 path on the exact audited suffix.

    This is runtime evidence for P1145 only, not the full-root P1146 census.
    Do not reclassify earlier clocks or export private setup/price identities.
    """
    from mfx_research.p232_delayed_middle_pairs import (
        MAX_HOURS, replay_delayed_middle_pairs,
    )
    _validate_raw(raw, commits)
    tail = commits[-MAX_HOURS:]
    replay = replay_delayed_middle_pairs(raw[-12*MAX_HOURS:], tail, native, history)
    buffers = replay.public_summary()["option_b_buffered_invalidation_research"]
    if (replay.verified_hours != len(tail)
            or buffers["schema"] != "MFX_P1145_PRIVATE_BUFFER_RESEARCH_V1"
            or buffers["setups"] != len(replay.joint_clock_samples)
            or buffers["side_observations_per_profile"] != 2 * buffers["setups"]
            or buffers["parameter_selected"] is not False
            or buffers["may_publish_buy_sell"] is not False
            or buffers["may_trade"] is not False
            or buffers["action"] != "NO_SIGNAL"):
        raise ValueError("P1145_RUNTIME_RECEIPT_DRIFT")
    return {"rooted_hours": len(commits), "replayed_hours": len(tail),
            "older_hours_excluded": len(commits) - len(tail),
            "full_root_census": False, "source_admission": False,
            "buffer_research": buffers}


def read_civil_day_evidence(session, *, now: datetime, m5_pins=None, h4_pin=None) -> dict[str, Any]:
    """Independently reconstruct all three private archives and recheck custody."""
    from tools.mfx_private_observed_replay_drive import _metadata
    from tools.mfx_p901_m5_full_evidence import (
        MetadataBoundStore, full_pinned_archive, commit_clocks, OBSERVED_PINS,
    )
    from tools.mfx_p920_full_h4_readiness import (
        H4MetadataStore, H4_ROLLBACK_PIN, full_native_history,
    )
    from tools.mfx_p890_d1_live_evidence import read_history
    from tools.mfx_p940_full_d1_joint import _original_root, RevisedD1MetadataStore
    scopes = ("m5_manifests", "m5_chunks", "h4_manifests", "h4_chunks", "revised_d1_times")

    def capture():
        return {key: _metadata(session, key) for key in scopes}

    before = capture()
    ids = [ident for items in before.values() for ident, _ in items]
    if len(ids) != len(set(ids)):
        raise ValueError("P979_CROSS_SCOPE_ID_DRIFT")
    m5 = MetadataBoundStore(session, {"manifest": before["m5_manifests"],
                                     "chunk": before["m5_chunks"]})
    h4 = H4MetadataStore(session, {"manifest": before["h4_manifests"],
                                 "chunk": before["h4_chunks"]})
    root = _original_root(session)
    raw, proof = full_pinned_archive(m5, now=now,
                                     pins=OBSERVED_PINS if m5_pins is None else m5_pins)
    commits = commit_clocks(m5, now=now)
    _validate_raw(raw, commits)
    native = full_native_history(h4, now=now,
                                 pin=H4_ROLLBACK_PIN if h4_pin is None else h4_pin)
    d1 = read_history(RevisedD1MetadataStore(session, before["revised_d1_times"]),
                      original=root[1], now=now, metadata=lambda: _metadata(session, "revised_d1_times"))
    report = {"status":"FULL_ROOTED_CIVIL_DAY_PROXY_RESEARCH_NO_SOURCE_ADMISSION",
              "m5_pairs":proof["m5_manifest_chunk_pairs_full_sha_verified"],
              "m5_rows":len(raw),"native_h4_pairs":len(native),
              "d1_snapshot_objects":len(d1),**evidence(raw,commits,native,d1,now=now),
              "source_admission":False,"numeric_policy_approved":False,
              "canonical_d1_revision_approved":False,"may_publish_buy_sell":False,
              "may_trade":False,"action":"NO_SIGNAL","provider_price_requests":0,
              "drive_writes":0,"broker_orders":0}
    from tools.mfx_p890_d1_live_evidence import current_evidence
    report["p1147_revision_episode_runtime"] = current_evidence(d1, cutoff=now)["revision_episode_followup"]
    report["p1145_legacy_buffer_runtime"] = legacy_buffer_runtime_evidence(raw, commits, native, d1)
    if _original_root(session) != root or capture() != before:
        raise ValueError("P979_LIVE_CUSTODY_CHANGED")
    return report


# Only exact, reviewed constants can cross the private archive boundary.
_DIAGNOSTIC_CODES = frozenset((
    "P1146_BOUNDARY_PATH_WINDOW",
    "P1146_BOUNDARY_CLOCK_DRIFT",
    "P1146_BUFFER_DENOMINATOR",
    "P1146_ORDINAL_JOINT_DENOMINATOR",
    "P1167_JOINT_RAW_CLOCK_DRIFT", "P1167_DISTINCT_TRIGGER_CLOCK_DRIFT",
    "P1167_BUFFER_RECONCILIATION_DRIFT",
    "MFX_V1_READONLY_INVALID_GET_SESSION",
    "MFX_V1_READONLY_GET_ARGUMENTS_DENIED",
    "MFX_V1_READONLY_GOOGLE_DRIVE_HOST_REQUIRED",
    "MFX_V1_READONLY_DRIVE_LIST_SCOPE_DENIED",
    "MFX_V1_READONLY_LIST_EXTRA_ARGUMENT_DENIED",
    "MFX_V1_READONLY_FILE_SCOPE_DENIED",
    "MFX_V1_READONLY_NON_DRIVE_API_DENIED",
    "MFX_V1_READONLY_GET_REQUEST_LIMIT",
    "P045_INCOMPLETE_GMAIL_OAUTH_TRIO",
    "P045_SERVICE_ACCOUNT_JSON_REQUIRED",
    "P045_INVALID_GDRIVE_SERVICE_ACCOUNT",
    "P045_UNSUPPORTED_DRIVE_AUTH_KIND",
    "P045_MISSING_PRIVATE_CLOUD_CONFIGURATION:MFX_GDRIVE_SERVICE_ACCOUNT_JSON",
    "P045_MISSING_PRIVATE_CLOUD_CONFIGURATION:MFX_GDRIVE_OAUTH_CLIENT_ID",
    "P045_MISSING_PRIVATE_CLOUD_CONFIGURATION:MFX_GDRIVE_OAUTH_CLIENT_SECRET",
    "P045_MISSING_PRIVATE_CLOUD_CONFIGURATION:MFX_GDRIVE_OAUTH_REFRESH_TOKEN",
    "P045_OAUTH_APP_CREATED_FOLDER_ID_REQUIRED:MFX_CACHE_CHUNK_FOLDER_ID",
    "P045_OAUTH_APP_CREATED_FOLDER_ID_REQUIRED:MFX_CACHE_MANIFEST_FOLDER_ID",
    "P221_BOUNDED_METADATA_LIST",
    "P221_CANONICAL_ARCHIVE_TIP_DRIFT",
    "P221_DRIVE_UTC_TIMESTAMP_REQUIRED",
    "P221_DUPLICATE_METADATA_OBJECT",
    "P221_FIXED_METADATA_SCOPE_REQUIRED",
    "P221_INCOMPLETE_METADATA_LIST",
    "P221_METADATA_PAGE_LIMIT",
    "P221_METADATA_SCOPE_DRIFT",
    "P221_OWNER_SELECTED_PRIVATE_EPOCH_REQUIRED",
    "P221_PAGINATION_TOKEN_INVALID",
    "P221_REAL_METADATA_CLOCK_REQUIRED",
    "P221_REPLAY_SCOPE_OR_METADATA_DRIFT",
    "P224_PREAUDIT_METADATA_REQUIRED",
    "P890_METADATA_DRIFT",
    "P891_VISIBLE_VINTAGE_REQUIRED",
    "P898_BOUNDED_CALENDAR_SPAN_REQUIRED",
    "P899_INDEPENDENT_VINTAGE_RECONCILIATION_FAILED",
    "P1147_EPISODE_CLOCK",
    "P1147_EPISODE_DENOMINATOR",
    "P901_EXACT_BOUNDED_ARCHIVE_REQUIRED",
    "P901_FULL_ARCHIVE_RECONCILIATION_FAILED",
    "P901_PIN_CHANGED_DURING_SCAN",
    "P901_PIN_CONTENT_DRIFT",
    "P901_PIN_OR_ROLLBACK_DRIFT",
    "P901_THREE_EXACT_PINS_REQUIRED",
    "P901_TIP_CHANGED_DURING_SCAN",
    "P902_BOUNDED_METADATA_REQUIRED",
    "P902_BUCKET_DENIED",
    "P902_EXACT_METADATA_PAIR_REQUIRED",
    "P902_EXACT_METADATA_SCOPES_REQUIRED",
    "P902_METADATA_ID_OR_SCOPE_DRIFT",
    "P902_METADATA_NAME_DRIFT",
    "P902_OBJECT_NOT_ENUMERATED",
    "P902_REPEATED_MANIFEST_DRIFT",
    "P903_ARCHIVE_COMMIT_CLOCK_DRIFT",
    "P903_EXACT_UTC_REQUIRED",
    "P903_FULL_MANIFEST_READ_REQUIRED",
    "P903_METADATA_CHUNK_JOIN_DRIFT",
    "P903_UNJOINED_CHUNK_METADATA",
    "P904_BOUNDED_COMMIT_CLOCKS_REQUIRED",
    "P904_EXACT_COMMIT_PAIR_REQUIRED",
    "P904_INVALID_COMMIT_CLOCK",
    "P905_BOUNDED_VISIBLE_HOURS_REQUIRED",
    "P905_GAP_ACCOUNTING_DRIFT",
    "P905_HOUR_GRID_REQUIRED",
    "P905_ORDERED_VISIBLE_HOURS_REQUIRED",
    "P906_BOUNDED_CALENDAR_WINDOW_SPAN",
    "P906_EXACT_WINDOW_WIDTH_REQUIRED",
    "P906_FUTURE_HOUR_DENIED",
    "P908_GAP_MANIFEST_RECONCILIATION_FAILED",
    "P908_LIVE_METADATA_CHANGED_DURING_AUDIT",
    "P908_RAW_CLOCK_RECONCILIATION_FAILED",
    "P912_SAME_SUFFIX_RECONCILIATION_FAILED",
    "P913_PINNED_SEED_WIDTH_REQUIRED",
    "P913_SEED_STATE_DRIFT",
    "P914_LONG_WITHOUT_SHORT",
    "P915_LATE_SEED_CLOCK_DRIFT",
    "P915_LATE_SEED_PARTITION_DRIFT",
    "P916_NESTED_CLOCK_COVERAGE_DRIFT",
    "P917_DRAFT_H1_AUTHORITY_DRIFT",
    "P917_RAW_HOUR_JOIN_DRIFT",
    "P918_EMA_COVERAGE_DRIFT",
    "P918_FULL_SEED_RECONCILIATION_FAILED",
    "P920_H4_BODY",
    "P920_H4_BOUND",
    "P920_H4_BUCKET",
    "P920_H4_COUNT",
    "P920_H4_METADATA",
    "P920_H4_NAMES",
    "P920_H4_OBJECT",
    "P920_H4_ROLLBACK",
    "P920_H4_SCOPE",
    "P921_FULL_M5_BOUND",
    "P921_ORDERED_M5",
    "P921_PARITY_RECONCILIATION",
    "P921_TYPED_M5",
    "P922_CALENDAR_SPAN",
    "P922_GRID_ACCOUNTING",
    "P922_ORDERED_GRID",
    "P923_COMMON_WINDOW_DRIFT",
    "P924_M5_CLOCK_JOIN",
    "P924_NATIVE_BAR_CLOCK",
    "P924_NATIVE_CLOCK_JOIN",
    "P924_NATIVE_COMMIT_CLOCK",
    "P924_NATIVE_HISTORY_BOUND",
    "P925_BEFORE_CLOSE",
    "P925_MISSING_NATIVE_DRIFT",
    "P925_PAIR_STATUS",
    "P925_PARTITION",
    "P927_AUTHORITY_DRIFT",
    "P927_H4_FRESHNESS_RECONCILIATION",
    "P928_STRUCTURE_PARTITION",
    "P929_CROSS_SCOPE_ID_DRIFT",
    "P929_FULL_H4_SOURCE_AUDIT_FAILED_CLOSED",
    "P929_LIVE_METADATA_CHANGED",
    "P929_PARITY_GRID_DRIFT",
    "P944_ACTIVE_VINTAGE_REGRESSION",
    "P944_TRANSITION_DENOMINATOR",
    "P945_REVISION_PARTITION",
    "P946_PROBE_DENOMINATOR",
    "P946_VINTAGE_ORDER",
    "P947_JOINT_DENOMINATOR",
    "P947_NESTING",
    "P947_PARTITION",
    "P948_ACTIVE_SELECTION_DRIFT",
    "P948_WITNESS_PARTITION",
    "P949_BASELINE_RECONCILIATION",
    "P949_CROSS_SCOPE_ID_DRIFT",
    "P949_D1_BODY",
    "P949_D1_BUCKET",
    "P949_D1_METADATA_BOUND",
    "P949_D1_METADATA_ID",
    "P949_D1_METADATA_ORDER",
    "P949_D1_OBJECT",
    "P949_FULL_JOINT_D1_AUDIT_FAILED_CLOSED",
    "P949_LEGACY_D1_ROOT",
    "P949_LIVE_CUSTODY_CHANGED",
    "P970_INVALID_OHLC",
    "P973_DAY_IDENTITY_CLOCK",
    "P973_DAY_OHLC",
    "P973_DAY_TUPLE",
    "P973_DAY_TYPE",
    "P977_DENOMINATOR",
    "P978_DENOMINATOR",
    "P979_CROSS_SCOPE_ID_DRIFT",
    "P979_DAILY_PAIR_RECONCILIATION",
    "P979_FUTURE_ARCHIVE",
    "P979_LIVE_CUSTODY_CHANGED",
    "P979_NATIVE_CAPACITY_RECONCILIATION",
    "P979_P277_RECONCILIATION",
    "P980_CLOSED_DAY_GRID_REQUIRED",
    "P980_PREMATURE_SEAL",
    "P982_DAILY_GRID_RECONCILIATION",
    "P982_SLOT_CLOCK",
    "P982_STEP",
    "P984_BOUNDARY_DRIFT",
    "P984_DENOMINATOR",
    "P985_JOINT_BOUNDARY_DRIFT",
    "P987_CAPACITY_DRIFT",
    "P987_DENOMINATOR",
    "P987_WIDTH",
    "P988_DENOMINATOR",
    "P989_COHORT_DRIFT",
    "P989_PAIR_DRIFT",
    "P990_GAP",
    "P990_SELECTION_DRIFT",
    "P990_WIDTH",
    "P991_FUTURE_WITNESS",
    "P992_CAUSAL_GRID_DRIFT",
    "P993_MONOTONE_SUFFIX_CAPACITY",
    "P994_INTERIOR_DENOMINATOR",
    "P996_PREMATURE_WITNESS",
    "P997_CLOCK_ORDER",
    "P997_IMMUTABLE_WITNESS_DRIFT",
    "P998_DENOMINATOR",
    "P999_BASELINE_DRIFT",
    "P999_SOURCE_IDENTITY_DRIFT",
    "P999_WITNESS_CENSUS_DRIFT",
    "P1001_WITNESS_DRIFT",
    "P1002_WINDOW",
    "P1003_LOW_REASON_DRIFT",
    "P1004_WITNESS_KEY",
    "P1005_RELATION_DRIFT",
    "P1006_PREMATURE_WITNESS",
    "P1007_CLOCK_ORDER",
    "P1007_WITNESS_DRIFT",
    "P1009_CANDIDATE_DRIFT",
    "P1009_SOURCE_DRIFT",
    "P1009_DELAY_DRIFT",
    "P1009_TRANSITION_DRIFT",
    "P1010_GRID_DRIFT",
    "P1011_WINDOW",
    "P1012_LOCAL_DRIFT",
    "P1013_BOUNDARY_DRIFT",
    "P1014_MATCHED_WITNESS",
    "P1016_CLOCK_ORDER",
    "P1016_WITNESS_DRIFT",
    "P1018_DENOMINATOR",
    "P1019_SOURCE_DRIFT",
    "P1019_UNIQUE_DRIFT",
    "P1019_COHORT_DRIFT",
    "P1020_GRID_DRIFT",
    "P1021_STATES",
    "P1027_CLOCK_ORDER",
    "P1027_SLOT_DRIFT",
    "P1028_DENOMINATOR",
    "P1029_SOURCE_DRIFT",
    "P1030_M5_CLOCK_DRIFT",
    "P1031_H4_CLOCK_DRIFT",
    "P1032_CLOSED_GRID",
    "P1036_REASON",
    "P1037_GRID_DRIFT",
    "P1038_CLOCK_ORDER",
    "P1038_DENOMINATOR",
    "P1039_BLOCKER_DRIFT",
    "P1039_STATE_DRIFT",
    "P1040_COUNT_DRIFT",
    "P1041_REASON",
    "P1042_EMPTY_FLANK",
    "P1043_WINDOW",
    "P1045_WINDOW",
    "P1046_LOCAL_DRIFT",
    "P1046_REASON_DRIFT",
    "P1047_CLOCK_ORDER",
    "P1047_BOUND_DRIFT",
    "P1049_CENSUS_DRIFT",
    "P1050_WINDOW",
    "P1051_SEAL_DRIFT",
    "P1054_LOCAL_REQUIRED",
    "P1055_CLOCK_ORDER",
    "P1055_DEPENDENCY_DRIFT",
    "P1056_VISIBILITY_DRIFT",
    "P1057_REASON",
    "P1057_FIXED_STATE",
    "P1057_VISIBILITY_DRIFT",
    "P1058_DENOMINATOR",
    "P1059_CENSUS_DRIFT",
    "P1059_TRANSITION_DRIFT",
    "P1060_SLOT_DRIFT",
    "P1061_DEPENDENCY_GRID",
    "P1063_CLOCK_ORDER",
    "P1063_SEAL_DRIFT",
    "P1064_CLOCK_ORDER",
    "P1065_IDENTITY_DRIFT",
    "P1065_SLOT_DRIFT",
    "P1066_COHORT_DRIFT",
    "P1068_DENOMINATOR",
    "P1069_CENSUS_DRIFT",
    "P1069_PROFILE_DRIFT",
    "P1070_DUPLICATE_SLOT",
    "P1070_PARTITION_DRIFT",
    "P1071_SLOT_IDENTITY_DRIFT",
    "P1071_SLOT_TRANSITION_DRIFT",
    "P1072_CLOCK_ORDER",
    "P1072_ROLE_OVERLAP",
    "P1073_INCIDENCE_COUNT",
    "P1074_ROLE_GRID",
    "P1074_ROLE_DRIFT",
    "P1075_CLOCK_STATE_DRIFT",
    "P1075_TRAJECTORY_DRIFT",
    "P1076_EMPTY_WITNESS_SET",
    "P1077_CLOCK_ORDER",
    "P1078_STEP",
    "P1078_BURDEN_DRIFT",
    "P1078_SLOT_DENOMINATOR",
    "P1080_KIND_GRID",
    "P1080_EMPTY_NEIGHBORHOOD",
    "P1088_STEP",
    "P1088_INCIDENCE_DRIFT",
    "P1090_COHORT_EDGE_DRIFT",
    "P1097_KIND_GRID",
    "P1098_TOPOLOGY_GRID",
    "P1098_TOPOLOGY_DRIFT",
    "P1105_NEGATIVE_CYCLE_RANK",
    "P1107_KIND_GRID",
    "P1108_TOPOLOGY_DRIFT",
    "P1111_INCOMPLETE_BLOCK",
    "P1115_CYCLE_RANK",
    "P1116_KIND_GRID",
    "P1117_TYPED_BLOCK_DRIFT",
    "P1118_TOPOLOGY_DRIFT",
    "P1118_COMPONENT_DRIFT",
    "P1125_COMPONENT_DRIFT",
    "P1127_COHORT_DRIFT",
    "P1128_COHORT_TOPOLOGY_DRIFT",
    "P1132_BLOCK_RANK",
    "P1133_BRIDGE_FOREST_DRIFT",
    "P1134_CUT_DRIFT",
    "P1137_KIND_GRID",
    "P1138_COHORT_DRIFT",
    "P1138_RESILIENCE_DRIFT",
    "P1145_RUNTIME_RECEIPT_DRIFT",
    "P1148_CHRONOLOGICAL_DENOMINATOR",
    "P1148_ORDINAL_CAPACITY_DRIFT",
))

_DIAGNOSTIC_STAGES = {
    "tools.mfx_private_observed_replay_drive": "METADATA",
    "tools.mfx_p901_m5_full_evidence": "M5_ARCHIVE",
    "tools.mfx_p910_full_m5_readiness": "M5_VALIDATION",
    "tools.mfx_p920_full_h4_readiness": "H4_ARCHIVE",
    "tools.mfx_p890_d1_live_evidence": "D1_HISTORY",
    "tools.mfx_p940_full_d1_joint": "D1_RECONCILIATION",
    "tools.mfx_p980_civil_day_deficit": "DAILY_DEFICIT",
    "tools.mfx_p990_daily_pivot_deficit": "DAILY_PIVOT_DEFICIT",
    "tools.mfx_p1000_pivot_witness_census": "PIVOT_WITNESS_CENSUS",
    "tools.mfx_p1010_source_witness_obstruction": "SOURCE_WITNESS_OBSTRUCTION",
    "tools.mfx_p1020_blocking_grid": "BLOCKING_GRID",
    "tools.mfx_p1030_partial_price_evidence": "PARTIAL_PRICE_EVIDENCE",
    "tools.mfx_p1040_partial_window_constraints": "PARTIAL_WINDOW_CONSTRAINTS",
    "tools.mfx_p1050_suffix_dependencies": "SUFFIX_DEPENDENCIES",
    "tools.mfx_p1060_dependency_seal_burden": "DEPENDENCY_SEAL_BURDEN",
    "tools.mfx_p1070_dependency_slot_incidence": "DEPENDENCY_SLOT_INCIDENCE",
    "tools.mfx_p1080_dependency_topology": "DEPENDENCY_TOPOLOGY",
    "tools.mfx_p1090_cohort_topology": "COHORT_TOPOLOGY",
    "tools.mfx_p1100_graph_resilience": "GRAPH_RESILIENCE",
    "tools.mfx_p1110_graph_quotient": "GRAPH_QUOTIENT",
    "tools.mfx_p1120_cross_width_coupling": "CROSS_WIDTH_COUPLING",
    "tools.mfx_p1130_bridge_blocks": "BRIDGE_BLOCKS",
    "tools.mfx_p1148_chronological_vintage_custody": "CHRONOLOGICAL_CUSTODY",
}


def _safe_failure(exc, stage):
    """Return only fixed diagnostic tokens, never arbitrary exception text."""
    if stage not in ("AUTH", "ARCHIVE", "ENCODE"):
        stage = "UNKNOWN"
    trace = exc.__traceback__
    while trace is not None:
        module = trace.tb_frame.f_globals.get("__name__")
        if type(module) is str and module in _DIAGNOSTIC_STAGES:
            stage = _DIAGNOSTIC_STAGES[module]
        trace = trace.tb_next
    code = "UNCLASSIFIED"
    if type(exc) in (ValueError, RuntimeError) and len(exc.args) == 1:
        candidate = exc.args[0]
        if type(candidate) is str and candidate in _DIAGNOSTIC_CODES:
            code = candidate
    return f"P979_CIVIL_DAY_AUDIT_FAILED_CLOSED:{stage}:{code}"


def main():
    import json
    import os
    from datetime import datetime, timezone
    from tools.mfx_p940_full_d1_joint import authorized
    from tools.run_a04_p45_cloud_twelve_data_cache import (
        _drive_auth_info, _require_oauth_cache_folders, _session,
    )
    from tools.run_mfx_v1_manual_drive_six_tf import GetOnlyDriveSession
    if not authorized(dict(os.environ)):
        raise SystemExit("P979_HOSTED_READONLY_GATE_DENIED")
    stage = "AUTH"
    try:
        auth = _drive_auth_info()
        _require_oauth_cache_folders(auth)
        session = GetOnlyDriveSession(_session(auth))
        stage = "ARCHIVE"
        report = read_civil_day_evidence(session, now=datetime.now(timezone.utc))
        stage = "ENCODE"
        report["drive_gets"] = session.get_count
        encoded = json.dumps(report, sort_keys=True)
    except Exception as exc:
        raise RuntimeError(_safe_failure(exc, stage)) from None
    print("MFX_P979_CIVIL_DAY_READONLY_RESULT")
    print(encoded)


if __name__ == "__main__":
    # The -m launcher is __main__, not the canonical imported module.
    # Deficit helpers import the canonical DayEvidence and require exact types.
    # Run the whole pipeline through that same module; never relax day_index.
    from tools.mfx_p970_civil_day_evidence import main as canonical_main
    canonical_main()
