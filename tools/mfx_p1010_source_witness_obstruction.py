"""Read-only source-specific pivot obstruction evidence; no source promotion."""
from tools.mfx_p970_civil_day_evidence import day_index
from tools.mfx_p980_civil_day_deficit import day_state


def counterpart_day_states(window, rows, clocks, *, cutoff, step):
    """Classify every required counterpart day, checking full-row custody."""
    indexed = day_index(rows)
    result = []
    for witness in window:
        state = day_state(clocks, witness.day, cutoff, step)
        row = indexed.get(witness.day)
        if state in ("COMPLETE_VISIBLE", "FULL_GRID_NOT_YET_SEALED"):
            if row is None or (row.known <= cutoff) != (state == "COMPLETE_VISIBLE"):
                raise ValueError("P1010_GRID_DRIFT")
        elif row is not None:
            raise ValueError("P1010_GRID_DRIFT")
        result.append(state)
    return tuple(result)


def eventual_window(window, rows, width):
    """Only exact required days, no bridging or substituting neighboring bars."""
    from tools.mfx_p990_daily_pivot_deficit import candidate_reasons
    indexed = day_index(rows)
    if type(width) is not int or width not in (1, 2) or len(window) != 2*width+1:
        raise ValueError("P1011_WINDOW")
    if any(r.day not in indexed for r in window):
        return "INCOMPLETE", None
    counterpart = tuple(indexed[r.day] for r in window)
    reason = candidate_reasons(counterpart, width)[width]
    relation = ("EXACT" if tuple(r.prices for r in window) ==
                tuple(r.prices for r in counterpart) else "OHLC_DIFF")
    return relation, reason
