"""Causal H4 pivot scarcity attribution on exact private P228 input; NO_SIGNAL."""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any

from mfx_cache.native_fx_htf import NativeFXBar
from mfx_research.sealed_multibar_private_features import _number
from mfx_research.shared_pivot_selection import strict_pivot_indices
from mfx_research.six_tf_readonly_context import GRACE, MAX_H4_AGE
from tools.mfx_h4_source_coverage import _native_label
from tools.mfx_p920_full_h4_readiness import pretrigger_structure

H4 = timedelta(hours=4)
M15 = timedelta(minutes=15)
UTC = timezone.utc


@dataclass(frozen=True, slots=True, repr=False)
class PrivatePivotInput:
    setup_index: int
    cutoff: datetime
    decision: datetime
    rows: tuple[tuple[datetime, NativeFXBar], ...] = field(repr=False)
    tail_count: int
    tail_has_gap: bool


def _tail_at(history, cutoff):
    """Exact settled visible P228 last 16, then latest contiguous UTC suffix."""
    raw = tuple((known, bar) for known, bars in history if known <= cutoff
                for bar in bars if _native_label(bar.native_open_label) + H4 <= cutoff - GRACE)[-16:]
    start = len(raw) - 1
    while start > 0:
        if (_native_label(raw[start][1].native_open_label)
                - _native_label(raw[start - 1][1].native_open_label)) != H4:
            break
        start -= 1
    rows = raw[max(0, start):]
    return rows, len(raw), len(rows) != len(raw)


def causal_deficit_inputs(commits, history):
    """Bind actual insufficient-pivot setups to original causal candle identities."""
    states = pretrigger_structure(commits, history)
    if len(states) != len(commits):
        raise ValueError("P950_SETUP_DENOMINATOR")
    result = []
    for i, ((decision, end), state) in enumerate(zip(commits, states)):
        if state != "PIVOTS_INSUFFICIENT":
            continue
        cutoff = end - 3 * M15
        rows, count, gap = _tail_at(history, cutoff)
        if not rows or cutoff - _native_label(rows[-1][1].native_open_label) - H4 > MAX_H4_AGE:
            raise ValueError("P950_FRESH_CAUSAL_INPUT_DRIFT")
        result.append(PrivatePivotInput(i, cutoff, decision, rows, count, gap))
    return tuple(result)


def _tail_prices(rows):
    prices = []
    for _, bar in rows:
        o, hi, lo, c = (_number(x) for x in (bar.open, bar.high, bar.low, bar.close))
        if not lo <= min(o, c) <= max(o, c) <= hi:
            raise ValueError("P951_INVALID_H4_OHLC")
        prices.append((hi, lo))
    return tuple(prices)


def _strict_counts(prices, width=1):
    counts = Counter(kind for _, kind in strict_pivot_indices(prices, width, width))
    return counts["HIGH"], counts["LOW"]


def strict_deficit_kind(prices):
    highs, lows = _strict_counts(prices)
    if highs >= 2 and lows >= 2:
        return "SUFFICIENT"
    return "BOTH_SHORT" if highs < 2 and lows < 2 else (
        "HIGH_SHORT" if highs < 2 else "LOW_SHORT")


def scarcity_partition(cohort):
    result = Counter(strict_deficit_kind(_tail_prices(row.rows)) for row in cohort)
    if result["SUFFICIENT"] or sum(result.values()) != len(cohort):
        raise ValueError("P951_PINNED_P228_PIVOT_COUNT_DRIFT")
    return {"setups": len(cohort), "states": dict(sorted(result.items()))}


def tie_obstruction(prices):
    """Count equality-blocked extrema only when neither neighbor is stronger."""
    result = dict.fromkeys(("high_tie_only", "low_tie_only", "both_tie_only"), 0)
    for (lh, ll), (h, center_low), (rh, rl) in zip(prices, prices[1:], prices[2:]):
        high = h >= lh and h >= rh and (h == lh or h == rh)
        low = center_low <= ll and center_low <= rl and (center_low == ll or center_low == rl)
        result["high_tie_only"] += int(high)
        result["low_tie_only"] += int(low)
        result["both_tie_only"] += int(high and low)
    return result


def tie_exposure(cohort):
    counts = Counter()
    affected = 0
    for row in cohort:
        x = tie_obstruction(_tail_prices(row.rows))
        counts.update(x)
        affected += int(bool(x["high_tie_only"] or x["low_tie_only"]))
    return {"setups": len(cohort), "affected_setups": affected,
            **{k: counts[k] for k in ("high_tie_only", "low_tie_only", "both_tie_only")},
            "equality_waiver_selected": False}


def outside_bar_obstruction(prices):
    """Shared P273 suppresses a candle which is simultaneously strict high and low."""
    both = sum(h > lh and h > rh and center_low < ll and center_low < rl
               for (lh, ll), (h, center_low), (rh, rl) in zip(prices, prices[1:], prices[2:]))
    highs, lows = _strict_counts(prices)
    return {"suppressed_outside": both,
            "actual_highs": highs, "actual_lows": lows,
            "hypothetical_dual_capacity_only": highs + both >= 2 and lows + both >= 2,
            "actual_capacity": highs >= 2 and lows >= 2}


def outside_exposure(cohort):
    n = affected = hypothetical = 0
    for row in cohort:
        x = outside_bar_obstruction(_tail_prices(row.rows))
        if x["actual_capacity"]:
            raise ValueError("P953_ORIGINAL_CAPACITY_DRIFT")
        n += x["suppressed_outside"]
        affected += int(x["suppressed_outside"] > 0)
        hypothetical += int(x["hypothetical_dual_capacity_only"])
    return {"setups": len(cohort), "outside_bar_exposures": n,
            "affected_setups": affected, "hypothetical_capacity_only": hypothetical,
            "dual_extremum_policy_selected": False}


def edge_obstruction(prices):
    """One-sided edge candidates are not confirmed pivots."""
    if len(prices) < 2:
        return {"first_high": False, "first_low": False, "last_high": False, "last_low": False}
    return {"first_high": prices[0][0] > prices[1][0],
            "first_low": prices[0][1] < prices[1][1],
            "last_high": prices[-1][0] > prices[-2][0],
            "last_low": prices[-1][1] < prices[-2][1]}


def edge_exposure(cohort):
    counts = Counter()
    for row in cohort:
        counts.update({k: int(v) for k, v in edge_obstruction(_tail_prices(row.rows)).items()})
    return {"setups": len(cohort),
            **{k: counts[k] for k in ("first_high", "first_low", "last_high", "last_low")},
            "boundary_pivots_promoted": False}


def pivot_witness_exposure(cohort):
    """Every selected pivot needs all three source seals visible at its setup."""
    counts = Counter()
    delays = []
    for row in cohort:
        for i, kind in strict_pivot_indices(_tail_prices(row.rows), 1, 1):
            neighbors = row.rows[i-1:i+2]
            confirmation_end = _native_label(neighbors[-1][1].native_open_label) + H4
            observed = max(known for known, _ in neighbors)
            if not confirmation_end <= observed <= row.cutoff:
                raise ValueError("P955_RIGHT_WITNESS_CLOCK_DRIFT")
            delay = (observed - confirmation_end) // timedelta(seconds=1)
            delays.append(delay)
            counts[kind] += 1
            counts["delayed_past_grace"] += int(observed > confirmation_end + GRACE)
    return {"setups": len(cohort), "confirmed_high_exposures": counts["HIGH"],
            "confirmed_low_exposures": counts["LOW"],
            "delayed_past_grace": counts["delayed_past_grace"],
            "maximum_archive_delay_seconds": max(delays, default=0),
            "publisher_first_known_verified": False}


def _window_identity(rows):
    return tuple((known, bar.sha256()) for known, bar in rows)


def repeated_window_exposure(cohort):
    """Repeated setups do not create independent candle histories."""
    counts = Counter(_window_identity(row.rows) for row in cohort)
    return {"setups": len(cohort), "distinct_input_windows": len(counts),
            "repeated_setup_exposures": len(cohort) - len(counts),
            "max_setups_per_window": max(counts.values(), default=0),
            "independent_samples_inferred": False}


def width_sensitivity(cohort):
    """Compare strict selections on the identical original input only."""
    counts = Counter()
    for row in cohort:
        p = _tail_prices(row.rows)
        h1, l1 = _strict_counts(p, 1)
        h2, l2 = _strict_counts(p, 2)
        # A wider rule can resolve a previously suppressed outside bar;
        # do not assume one strict-pivot set is a subset of the other.
        counts["one_one_highs"] += h1
        counts["one_one_lows"] += l1
        counts["two_two_highs"] += h2
        counts["two_two_lows"] += l2
        counts["two_two_capacity"] += int(h2 >= 2 and l2 >= 2)
        counts["high_count_changed"] += int(h1 != h2)
        counts["low_count_changed"] += int(l1 != l2)
    keys = ("one_one_highs", "one_one_lows", "two_two_highs", "two_two_lows",
            "two_two_capacity", "high_count_changed", "low_count_changed")
    return {"setups": len(cohort), **{k: counts[k] for k in keys},
            "alternative_numeric_policy_selected": False}


def _pivot_keys(rows):
    return frozenset((rows[i][1].native_open_label, kind)
                     for i, kind in strict_pivot_indices(_tail_prices(rows), 1, 1))


def decision_pivot_transition(cohort, history):
    """Compare exact input and strict pivot identities at actual archive decision."""
    counts = Counter()
    for row in cohort:
        if row.decision <= row.cutoff:
            raise ValueError("P958_DECISION_CLOCK_DRIFT")
        current, _, _ = _tail_at(history, row.decision)
        if not current or row.decision - _native_label(current[-1][1].native_open_label) - H4 > MAX_H4_AGE:
            counts["decision_stale_or_missing"] += 1
            continue
        prior = _pivot_keys(row.rows)
        after = _pivot_keys(current)
        counts["fresh_decision"] += 1
        counts["input_changed"] += int(_window_identity(row.rows) != _window_identity(current))
        counts["gained_pivot_exposures"] += len(after - prior)
        counts["lost_pivot_exposures"] += len(prior - after)
        counts["decision_capacity_only"] += int(strict_deficit_kind(_tail_prices(current)) == "SUFFICIENT")
    if counts["fresh_decision"] + counts["decision_stale_or_missing"] != len(cohort):
        raise ValueError("P958_DECISION_PARTITION")
    keys = ("fresh_decision", "decision_stale_or_missing", "input_changed",
            "gained_pivot_exposures", "lost_pivot_exposures", "decision_capacity_only")
    return {"setups": len(cohort), **{k: counts[k] for k in keys},
            "original_setup_reclassified": False}


def read_pivot_deficit(session: Any, *, now: datetime, m5_pins=None, h4_pin=None):
    """Independently verify exact rooted archives and aggregate private scarcity only."""
    from tools.mfx_private_observed_replay_drive import _metadata
    from tools.mfx_p901_m5_full_evidence import (
        MetadataBoundStore, full_pinned_archive, commit_clocks, OBSERVED_PINS,
    )
    from tools.mfx_p910_full_m5_readiness import _validate_raw
    from tools.mfx_p920_full_h4_readiness import (
        H4MetadataStore, H4_ROLLBACK_PIN, full_native_history,
    )
    from tools.mfx_p930_h4_deficit import pivot_input_deficit

    scopes = ("m5_manifests", "m5_chunks", "h4_manifests", "h4_chunks")

    def capture():
        return {key: _metadata(session, key) for key in scopes}

    before = capture()
    ids = [ident for entries in before.values() for ident, _ in entries]
    if len(ids) != len(set(ids)):
        raise ValueError("P959_CROSS_SCOPE_ID_DRIFT")
    m5 = MetadataBoundStore(session, {"manifest": before["m5_manifests"],
                                     "chunk": before["m5_chunks"]})
    h4 = H4MetadataStore(session, {"manifest": before["h4_manifests"],
                                 "chunk": before["h4_chunks"]})
    raw, proof = full_pinned_archive(m5, now=now,
                                     pins=OBSERVED_PINS if m5_pins is None else m5_pins)
    commits = commit_clocks(m5, now=now)
    _validate_raw(raw, commits)
    history = full_native_history(h4, now=now,
                                  pin=H4_ROLLBACK_PIN if h4_pin is None else h4_pin)
    baseline = pivot_input_deficit(commits, history)
    cohort = causal_deficit_inputs(commits, history)
    rebuilt = dict.fromkeys(("tail_has_gap", "short_contiguous_history",
                            "full_contiguous_input"), 0)
    for row in cohort:
        key = ("tail_has_gap" if row.tail_has_gap else
               "short_contiguous_history" if row.tail_count < 16 else
               "full_contiguous_input")
        rebuilt[key] += 1
    if rebuilt != baseline or sum(rebuilt.values()) != len(cohort):
        raise ValueError("P959_P933_COHORT_DRIFT")
    groups = {
        "scarcity": scarcity_partition(cohort),
        "ties": tie_exposure(cohort),
        "outside": outside_exposure(cohort),
        "boundaries": edge_exposure(cohort),
        "witnesses": pivot_witness_exposure(cohort),
        "repetition": repeated_window_exposure(cohort),
        "width_sensitivity": width_sensitivity(cohort),
        "decision_transition": decision_pivot_transition(cohort, history),
    }
    if (any(x["setups"] != len(cohort) for x in groups.values())
            or groups["witnesses"]["confirmed_high_exposures"] != groups["width_sensitivity"]["one_one_highs"]
            or groups["witnesses"]["confirmed_low_exposures"] != groups["width_sensitivity"]["one_one_lows"]):
        raise ValueError("P959_AGGREGATE_RECONCILIATION")
    if capture() != before:
        raise ValueError("P959_LIVE_METADATA_CHANGED")
    return {
        "status": "FULL_ROOTED_H4_PIVOT_SCARCITY_RESEARCH_NO_SOURCE_ADMISSION",
        "m5_pairs": proof["m5_manifest_chunk_pairs_full_sha_verified"],
        "m5_rows": len(raw), "native_h4_pairs": len(history),
        "native_h4_rows": sum(len(bars) for _, bars in history),
        "all_setups": len(commits), "insufficient_pivot_setups": len(cohort),
        "p933_input_partition": rebuilt, **groups,
        "publisher_first_known_verified": False, "source_admission": False,
        "native_h4_replacement_authorized": False, "numeric_policy_approved": False,
        "historical_oos_qualified": False, "may_publish_buy_sell": False,
        "may_trade": False, "action": "NO_SIGNAL",
        "provider_price_requests": 0, "drive_writes": 0, "broker_orders": 0,
    }


def main() -> None:
    import json
    import os
    from tools.mfx_p920_full_h4_readiness import authorized
    from tools.run_a04_p45_cloud_twelve_data_cache import (
        _drive_auth_info, _require_oauth_cache_folders, _session,
    )
    from tools.run_mfx_v1_manual_drive_six_tf import GetOnlyDriveSession
    if not authorized(dict(os.environ)):
        raise SystemExit("P959_HOSTED_READONLY_GATE_DENIED")
    try:
        auth = _drive_auth_info()
        _require_oauth_cache_folders(auth)
        session = GetOnlyDriveSession(_session(auth))
        report = read_pivot_deficit(session, now=datetime.now(UTC))
        report["drive_gets"] = session.get_count
        encoded = json.dumps(report, sort_keys=True)
    except Exception:
        raise RuntimeError("P959_H4_PIVOT_SCARCITY_AUDIT_FAILED_CLOSED") from None
    print("MFX_P959_FULL_H4_PIVOT_SCARCITY_READONLY_RESULT")
    print(encoded)


if __name__ == "__main__":
    main()
