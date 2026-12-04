"""Strict nested synthetic holdout extension, not proof of human non-exposure."""
from __future__ import annotations

from collections import Counter
from hashlib import sha256
import json

from mfx_research.p035_owner_proposal_intake import _same_typed_receipt
from mfx_research.p627_sim_m5_archive_replay import _seal_archive, _require_archive_extension
from mfx_research import p827_sim_validation_series as series

_FIXED = ("development_archive_sha256", "development_report_sha256",
          "development_design_sha256", "development_plan_sha256", "template_sha256", "first_index")


def _fixed_scope(left: tuple, right: tuple) -> None:
    old, new = left[2], right[2]
    if (old.frozen_at != new.frozen_at or old.start != new.start
            or new.end <= old.end):
        raise ValueError("P837_STRICT_NESTED_HOLDOUT_CLOCK")
    if (any(getattr(left[1], name) != getattr(right[1], name) for name in _FIXED)
            or not _same_typed_receipt(left[3:12], right[3:12])):
        raise ValueError("P837_FIXED_DEVELOPMENT_SCOPE")
