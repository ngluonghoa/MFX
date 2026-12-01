"""B7/FX-S11 countertrend research watch; never an entry or exit instruction."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from mfx_research.p030_approved_nonentry_design import read_22_zone_design_manifest
from mfx_research.p044_sim_range_rejection import _id
from mfx_research.p471_sim_major_reversal_research import (
    MajorReversalBars, MajorReversalPolicy, MajorTrend, observe_major_trends,
    validate_major_reversal_inputs,
)

VERSION = "MFX_P485_SIM_COUNTERTREND_WATCH_V1"


@dataclass(frozen=True, slots=True)
class CountertrendWatchPolicy:
    version: str
    structure: MajorReversalPolicy

    def __post_init__(self) -> None:
        _id(self.version,"countertrend_watch")
        if type(self.structure) is not MajorReversalPolicy:
            raise TypeError("P485_EXACT_STRUCTURE_POLICY")


def _watch_role(label: str) -> None:
    if type(label) is not str or label not in ("B7","FX-S11"):
        raise ValueError("P485_ONLY_COUNTERTREND_WATCH_LABELS")
    receipt = read_22_zone_design_manifest()
    zone = next(z for z in receipt.zones if z.label == label)
    if (zone.purpose != "WATCH_ONLY" or zone.can_open_new_position
            or zone.requires_verified_open_short or receipt.release_ready):
        raise ValueError("P485_EXACT_WATCH_ONLY_ROLE")


def validate_countertrend_inputs(label: str, data: MajorReversalBars,
                                 policy: CountertrendWatchPolicy, decision: datetime) -> datetime:
    _watch_role(label)
    if type(policy) is not CountertrendWatchPolicy:
        raise TypeError("P485_TYPED_WATCH_POLICY")
    cutoff = validate_major_reversal_inputs(data,policy.structure,decision)
    if data.confirm_h4 or data.confirm_d1:
        raise ValueError("P485_NO_ENTRY_CONFIRMATION_WINDOWS")
    return cutoff


@dataclass(frozen=True, slots=True)
class CountertrendRegime:
    label: str
    cutoff: datetime
    daily: MajorTrend
    four_hour: MajorTrend
    watch_only: bool = True


def observe_countertrend_regime(label: str, data: MajorReversalBars,
                                  policy: CountertrendWatchPolicy,
                                  decision: datetime) -> CountertrendRegime | None:
    cutoff = validate_countertrend_inputs(label,data,policy,decision)
    daily,four = observe_major_trends(data,policy.structure,decision)
    required = "DOWN" if label == "B7" else "UP"
    if daily.direction != required or four.direction != required:
        return None
    return CountertrendRegime(label,cutoff,daily,four)
