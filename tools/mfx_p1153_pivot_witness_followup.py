"""P1153 uninterrupted observed follow-up of original D1 pivot support.

An exact label and row SHA must remain visible across consecutive active
vintages. No future witness, maturity threshold or source authority.
"""
from collections import Counter
from datetime import timedelta

from mfx_research.p232_delayed_middle_pairs import (
    MAX_FULL_HOURS, middle_pair_clock_census, decision_clock_coverage,
)
from mfx_research.unified_modes import MfxMode, require_candidate_mode
from tools.mfx_p890_d1_live_evidence import active_history
from tools.mfx_p940_full_d1_joint import M15, d1_state, vintage_pairs
from tools.mfx_p1152_pivot_support_revision import _support


def pivot_witness_followup(commits, history, *, mode=MfxMode.RESEARCH):
    require_candidate_mode(mode)
    pairs = vintage_pairs(commits, history)
    census = middle_pair_clock_census(commits, max_hours=MAX_FULL_HOURS)
    decisions = decision_clock_coverage(commits, max_hours=MAX_FULL_HOURS)
    joint = {i for i in census.private_eligible_indices if decisions[i].complete}
    active = active_history(history, cutoff=commits[-1][1] - 3 * M15) if commits else ()
    states = ("NO_ORIGINAL_CAPACITY", "ALL_WITH_FOLLOWUP",
              "PARTIAL_FOLLOWUP", "NO_SUPPORT_FOLLOWUP")
    totals = {w: Counter() for w in (1, 2)}
    subset = {w: Counter() for w in (1, 2)}
    spans = {w: [] for w in (1, 2)}
    for i, ((_, end), (selected, _)) in enumerate(zip(commits, pairs)):
        cutoff = end - 3 * M15
        prefix = tuple((clock, s) for clock, s in active if clock <= cutoff)
        for width in (1, 2):
            support = (_support(selected, width)
                       if d1_state(selected, cutoff=cutoff)
                       == "VINTAGE_PRESENT_CALENDAR_UNQUALIFIED" else set())
            if not support:
                state = "NO_ORIGINAL_CAPACITY"
            else:
                if not prefix or prefix[-1][1] != selected:
                    raise ValueError("P948_ACTIVE_SELECTION_DRIFT")
                rows = {r.native_open_label: r.sha256() for r in selected.rows}
                witness_spans = []
                for label in support:
                    last = first = prefix[-1][0]
                    for clock, snap in reversed(prefix[:-1]):
                        if not any(r.native_open_label == label and r.sha256() == rows[label]
                                   for r in snap.rows):
                            break
                        first = clock
                    witness_spans.append((last - first) // timedelta(seconds=1))
                minimum = min(witness_spans)
                spans[width].append(minimum)
                state = ("ALL_WITH_FOLLOWUP" if minimum else
                         "PARTIAL_FOLLOWUP" if any(witness_spans) else "NO_SUPPORT_FOLLOWUP")
            totals[width][state] += 1
            if i in joint:
                subset[width][state] += 1
    return {"schema": "MFX_P1153_PIVOT_WITNESS_FOLLOWUP_V1",
            "setups": len(commits), "joint_setups": len(joint),
            "widths": {str(w): {
                "full": {k: totals[w][k] for k in states},
                "joint": {k: subset[w][k] for k in states},
                "max_minimum_witness_seconds": max(spans[w], default=0),
            } for w in (1, 2)},
            "maturity_policy_selected": False, "publisher_first_known_verified": False,
            "source_admission": False, "historical_oos_qualified": False,
            "may_publish_buy_sell": False, "may_trade": False, "action": "NO_SIGNAL"}
