"""Private observed partial-grid price evidence, never reconstructed OHLC or trading authority."""
from tools.mfx_p980_civil_day_deficit import HOUR, H4, DAY


def m5_hour_prices(raw, commits):
    from tools.mfx_p910_full_m5_readiness import _validate_raw
    from tools.mfx_p970_civil_day_evidence import _ohlc
    from tools.mfx_p980_civil_day_deficit import m5_slot_clocks
    clocks=m5_slot_clocks(raw,commits)
    _validate_raw(raw,commits)
    result={}
    for i,(known,end) in enumerate(commits):
        start=end-HOUR
        if start not in clocks:
            continue
        bars=tuple(_ohlc(b) for b in raw[12*i:12*(i+1)])
        result[start]=(known,(bars[0][0],max(b[1] for b in bars),
                              min(b[2] for b in bars),bars[-1][3]))
    if {k:v[0] for k,v in result.items()}!=clocks:
        raise ValueError("P1030_M5_CLOCK_DRIFT")
    return result
