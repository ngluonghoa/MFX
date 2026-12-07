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
    for (lh, ll), (h, l), (rh, rl) in zip(prices, prices[1:], prices[2:]):
        high = h >= lh and h >= rh and (h == lh or h == rh)
        low = l <= ll and l <= rl and (l == ll or l == rl)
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
    both = sum(h > lh and h > rh and l < ll and l < rl
               for (lh, ll), (h, l), (rh, rl) in zip(prices, prices[1:], prices[2:]))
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
