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
