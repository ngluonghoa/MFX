"""Single-rebuild SIM validation comparison with reconciled report views."""
from __future__ import annotations

from mfx_research.p787_sim_validation_key_transition import _verified_run
from mfx_research.p767_sim_validation_artifact import _manifest


def _verified_pair(mode, previous: bytes, current: bytes,
                   previous_args: tuple, current_args: tuple) -> tuple:
    """One independently verified integrated report for each side."""
    left = _verified_run(mode, previous, previous_args)
    right = _verified_run(mode, current, current_args)
    return left, right, _manifest(left), _manifest(right)

 
from mfx_research.p777_sim_validation_transition import _compare_verified_artifacts


def _aggregate_view(left: dict, right: dict, same: bool) -> dict:
    return _compare_verified_artifacts(left, right, same)


from mfx_research.p787_sim_validation_key_transition import _compare_verified_keys


def _key_view(left, right, previous_args: tuple, current_args: tuple) -> dict:
    return _compare_verified_keys(left, right, previous_args, current_args)


from mfx_research.p797_sim_validation_cohort_transition import _compare_verified_cohorts


def _cohort_view(left, right, previous_args: tuple, current_args: tuple) -> dict:
    return _compare_verified_cohorts(left, right, previous_args, current_args)


def _check_views(aggregate: dict, keys: dict, cohorts: dict) -> None:
    for view in (aggregate, keys, cohorts):
        if (view["action"] != "NO_SIGNAL" or view["market_oos_verified"] is not False
                or view["release_ready"] is not False or view["parameter_selection_authorized"] is not False):
            raise ValueError("P811_VIEW_AUTHORITY")
    for side in ("previous", "current"):
        identity = aggregate["identities"]["integrated"][side]
        if keys[side+"_integrated"] != identity or cohorts[side+"_integrated"] != identity:
            raise ValueError("P811_VIEW_IDENTITY_DRIFT")


def _check_support(aggregate: dict, keys: dict) -> None:
    from collections import Counter
    for period, inventory in aggregate["support_changes"].items():
        for side in ("previous", "current"):
            counts = Counter(row["support"][period][side] for row in keys["rows"])
            counts.pop("NOT_IN_RUN", None)
            if set(counts)-set(inventory) or any(counts[k] != v[side] for k, v in inventory.items()):
                raise ValueError("P812_SUPPORT_CENSUS_DRIFT")


def _check_opportunities(aggregate: dict, cohorts: dict) -> None:
    for period, inventory in aggregate["opportunity_changes"].items():
        cohort = cohorts["periods"][period]
        for side in ("previous", "current"):
            if cohort[side+"_members"] != inventory["selected_members"][side]:
                raise ValueError("P813_MEMBER_CENSUS_DRIFT")
        changed = cohort["changed_unique_opportunities"]
        if changed is not None and not 0 <= changed <= (
                inventory["unique_selected"]["previous"]+inventory["unique_selected"]["current"]):
            raise ValueError("P813_UNIQUE_CHANGE_BOUND")


def _check_caveats(aggregate: dict, keys: dict) -> None:
    from collections import Counter
    inventory = aggregate["caveat_changes"]
    for side in ("previous", "current"):
        counts = Counter(flag for row in keys["rows"]
                         for flag in (row["caveats"][side] or ()))
        if set(counts)-set(inventory) or any(counts[k] != v[side] for k, v in inventory.items()):
            raise ValueError("P814_CAVEAT_CENSUS_DRIFT")


def compare_validation_bundle(mode, previous: bytes, current: bytes,
                              previous_args: tuple, current_args: tuple) -> dict:
    left, right, old_manifest, new_manifest = _verified_pair(
        mode, previous, current, previous_args, current_args)
    aggregate = _aggregate_view(old_manifest, new_manifest, previous == current)
    keys = _key_view(left, right, previous_args, current_args)
    cohorts = _cohort_view(left, right, previous_args, current_args)
    _check_views(aggregate, keys, cohorts)
    _check_support(aggregate, keys)
    _check_opportunities(aggregate, cohorts)
    _check_caveats(aggregate, keys)
    return {
        "schema": "mfx.sim.validation-comparison-bundle.v1",
        "aggregate": aggregate, "keys": keys, "cohorts": cohorts,
        "interpretation": "SYNTHETIC_DESCRIPTIVE_ONLY_NO_PAIRED_PERFORMANCE",
        "action": "NO_SIGNAL", "market_oos_verified": False, "release_ready": False,
        "parameter_selection_authorized": False,
    }
