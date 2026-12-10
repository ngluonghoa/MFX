"""Causal fixed-horizon suffix dependency evidence; no pivot/source admission."""
from collections import Counter
from tools.mfx_p980_civil_day_deficit import DAY, HOUR, H4, day_state, day_occupancy, previous_day
from tools.mfx_p970_civil_day_evidence import day_index


def bridge_days(window, cutoff):
    """Only closed days strictly newer than the original exact witness."""
    if len(window) not in (3, 5):
        raise ValueError("P1050_WINDOW")
    day_index(window)
    last = previous_day(cutoff)
    if window[-1].day > last or any(b.day-a.day != DAY for a,b in zip(window,window[1:])):
        raise ValueError("P1050_WINDOW")
    start = window[-1].day+DAY
    return tuple(start+i*DAY for i in range((last-start)//DAY+1))

