"""Cutoff-by-cutoff synthetic holdout progress, not survival or fill estimates."""
from __future__ import annotations

import hashlib
import json

from mfx_research import p847_sim_holdout_maturity as maturity


def _stock(paths: dict, position: int, positions: int) -> dict:
    if type(position) is not int or not 0 <= position < positions:
        raise ValueError("P857_POSITION")
    selected = complete = 0
    for first, done in paths.values():
        if type(first) is not int or not 0 <= first < positions:
            raise ValueError("P857_SELECTION_POSITION")
        if done is not None and (type(done) is not int or not first <= done < positions):
            raise ValueError("P857_COMPLETION_POSITION")
        selected += first <= position
        complete += done is not None and done <= position
    return {"selected": selected, "complete": complete, "pending": selected - complete}

