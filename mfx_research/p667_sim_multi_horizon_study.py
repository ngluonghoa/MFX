"""Fixed multi-horizon synthetic observation design, not parameter selection or live trading."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from mfx_research.p527_sim_catalog_suite import _fingerprint
from mfx_research.p657_sim_forward_observations import SimForwardHorizon


@dataclass(frozen=True, slots=True)
class SimFixedHorizonProfile:
    horizons: tuple[SimForwardHorizon, ...]

    def __post_init__(self) -> None:
        if type(self.horizons) is not tuple or not 2 <= len(self.horizons) <= 8:
            raise ValueError("P667_BOUNDED_FIXED_HORIZONS")
        if any(type(h) is not SimForwardHorizon for h in self.horizons):
            raise TypeError("P667_EXACT_HORIZON")
        counts = tuple(h.m5_count for h in self.horizons)
        if counts != tuple(sorted(set(counts))):
            raise ValueError("P667_CANONICAL_DISTINCT_HORIZONS")

    @property
    def profile_sha256(self) -> str:
        return _fingerprint(("MFX:SIM:FIXED:HORIZONS:V1",self.horizons))
