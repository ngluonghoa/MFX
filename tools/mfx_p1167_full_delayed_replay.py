"""Full-rooted joint-clock P232 replay, with bounded private setup receipts."""
from mfx_research.p227_pretrigger_h1 import _calculate_archive_h1_at_cutoff
from mfx_research.p228_pretrigger_native import calculate_pretrigger_native
from mfx_research.p229_pretrigger_m15 import _calculate_archive_geometry
from mfx_research.p230_private_boundary_path import (
    inspect_private_setup_boundaries, summarize_private_buffer_research,
)
from mfx_research.p231_private_trigger_identity import (
    _identify_closed_trigger_pair, summarize_private_trigger_slots,
)
from mfx_research.p232_delayed_middle_pairs import (
    MAX_FULL_HOURS, MAX_HOURS, MAX_SAMPLE, M15, PrivateDelayedMiddlePair,
    PrivateDelayedMiddleReplay, _inspect_delayed_decision,
    decision_clock_coverage, middle_pair_clock_census,
)
from mfx_research.p237_private_setup_context_identity import bind_private_setup_context
from mfx_research.p263_private_ema_watch import _observe_archive_ema
from mfx_research.unified_modes import MfxMode
from mfx_cache.v2_engine import derive_intraday
from tools.mfx_p910_full_m5_readiness import _validate_raw


def full_delayed_rows(raw, commits, native, history, *, full_scope=False):
    """Select only original joint clocks, not successful geometries or outcomes."""
    _validate_raw(raw, commits)
    census = middle_pair_clock_census(commits, max_hours=MAX_FULL_HOURS)
    decisions = decision_clock_coverage(commits, max_hours=MAX_FULL_HOURS)
    joint = tuple(i for i in census.private_eligible_indices if decisions[i].complete)
    if type(full_scope) is not bool:
        raise TypeError("P1178_EXACT_REPLAY_SCOPE")
    rows = []
    for i in (joint if full_scope else joint[-MAX_SAMPLE:]):
        known, end = commits[i]
        cutoff, latest_open, trigger_end = end-3*M15, end-2*M15, end-M15
        lo = max(0, i+1-MAX_HOURS)
        prefix = raw[12*lo:12*(i+1)]
        clocks = commits[lo:i+1]
        pair_raw = prefix[-9:-3]
        visible = sum(clock <= known for clock, _ in commits)
        if not i < visible or visible-i > MAX_HOURS:
            raise ValueError("P1146_BOUNDARY_PATH_WINDOW")
        h1 = _calculate_archive_h1_at_cutoff(
            prefix, clocks, cutoff=cutoff, decision_utc=known)
        h4 = tuple((clock, bars) for clock, bars in native if clock <= known)
        d1 = tuple((clock, snap) for clock, snap in history if clock <= known)
        context = calculate_pretrigger_native(h4, d1, cutoff=cutoff, decision=known)
        geometry = _calculate_archive_geometry(
            prefix, clocks, h1, trigger_raw=pair_raw,
            latest_m15_open=latest_open, decision=known)
        identity = _identify_closed_trigger_pair(
            pair_raw, latest_m15_open=latest_open, decision=known)
        boundary = inspect_private_setup_boundaries(
            raw[12*i:12*visible], tuple(b for _, bars in h4 for b in bars),
            h1, context, decision=known)
        delayed = _inspect_delayed_decision(
            raw[12*i:12*visible], h1, geometry, trigger_end=trigger_end, decision=known)
        if (not geometry.history_to_setup_complete or not delayed.closed_grid_complete
                or delayed.observed_closed_m15_bars != decisions[i].observed_slots):
            raise ValueError("P1167_JOINT_RAW_CLOCK_DRIFT")
        pair = derive_intraday(pair_raw, "M15", asof_utc=known).candles
        setup = bind_private_setup_context(h1, context, geometry, identity)
        ema = _observe_archive_ema(prefix, clocks, pair[0], cutoff=cutoff, decision=known)
        rows.append(PrivateDelayedMiddlePair(
            known, trigger_end, h1, context, geometry, boundary, identity,
            delayed, setup, ema))
    return joint, tuple(rows)


def full_delayed_replay(raw, commits, native, history):
    joint, receipts = full_delayed_rows(raw, commits, native, history)
    return _full_delayed_summary(len(commits), len(joint), receipts)


def _full_delayed_summary(rooted_hours, joint_count, receipts):
    summary = PrivateDelayedMiddleReplay._summary(receipts)
    slots = summarize_private_trigger_slots(tuple(row.trigger_identity for row in receipts))
    if slots["distinct_paired_trigger_slots"] != len(receipts):
        raise ValueError("P1167_DISTINCT_TRIGGER_CLOCK_DRIFT")
    buffers = summarize_private_buffer_research(
        tuple(row.boundary for row in receipts), mode=MfxMode.VALIDATION)
    return {"rooted_hours": rooted_hours, "joint_clock_setups": joint_count,
            "not_replayed_due_to_limit": joint_count-len(receipts),
            "technical_coverage": summary, "trigger_slot_accounting": slots,
            "buffer_research": buffers, "selection_uses_prices_or_outcomes": False,
            "source_admission": False, "historical_oos_qualified": False,
            "publisher_first_known_verified": False, "action": "NO_SIGNAL",
            "may_publish_buy_sell": False, "may_trade": False}
