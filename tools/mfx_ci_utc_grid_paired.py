"""Isolated paired UTC diagnostic; no acceptance or dispatch authority."""
import hashlib
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
import subprocess
import sys
import time

BASE = "3caced1ccdb402c1e3c45ff792cae5ba42c91964"
CANDIDATE = "26a4385d61894a7532f35b52693310a203b1e753"


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def git(*args):
    return subprocess.check_output(["git", *args], text=True).strip()


def sample(mode, dest):
    expected = {"baseline": BASE, "candidate": CANDIDATE}[mode]
    require(git("rev-parse", "HEAD") == expected, "UTC_PROOF_CHECKOUT")
    require(git("hash-object", "mfx_research/p557_sim_event_windows.py") ==
            {"baseline": "c87f6bac94df4a5c10d186988d34bc233d5cffb2",
             "candidate": "b387c194ea890be62f63afd8f878beda765a72d8"}[mode], "UTC_PROOF_BLOB")
    from mfx_research import p557_sim_event_windows as grid
    from mfx_research.p527_sim_catalog_suite import _canonical_bytes
    from mfx_research.p637_sim_rolling_recipe_schedule import (
        seal_rolling_recipe_template, point_from_archive_case,
    )
    from mfx_research.p647_sim_rolling_schedule_plan import (
        plan_rolling_windows, SimRollingEventInputs, replay_planned_rolling_schedule,
    )
    from mfx_research.p657_sim_forward_observations import SimForwardHorizon
    from mfx_research.p667_sim_multi_horizon_study import (
        SimFixedHorizonProfile, evaluate_fixed_horizons,
    )
    from test_mfx_p627_sim_m5_archive_replay import archive_fixture

    require(Path(grid.__file__).resolve() ==
            Path.cwd() / "mfx_research/p557_sim_event_windows.py", "UTC_PROOF_IMPORT")
    start = time.perf_counter()
    archive, cases, coverage = archive_fixture()
    template = seal_rolling_recipe_template(archive, cases[0], coverage)
    plan = plan_rolling_windows(archive, template, 0, 1, timedelta(hours=1))
    point = point_from_archive_case(cases[0])
    inputs = (SimRollingEventInputs(point.window.event_id, point.window.decision,
                                    point.window.quote, point.terms),)
    replay = replay_planned_rolling_schedule(archive, template, plan, inputs)
    profile = SimFixedHorizonProfile((SimForwardHorizon(3), SimForwardHorizon(12)))
    result = evaluate_fixed_horizons(replay, archive, template, plan, inputs,
                                     profile, archive.decision)
    replay_seconds = time.perf_counter() - start
    require(result.action == "NO_SIGNAL" and not result.release_ready
            and not result.market_oos_verified, "UTC_PROOF_AUTHORITY")
    payload = _canonical_bytes(result)
    span = timedelta(minutes=5)
    stamp = datetime(2026, 1, 1, tzinfo=timezone.utc)
    start = time.perf_counter()
    for _ in range(200000):
        grid._grid(stamp, span)
    grid_seconds = time.perf_counter() - start
    require(not git("status", "--porcelain", "--untracked-files=no"), "UTC_PROOF_DRIFT")
    dest = Path(dest)
    dest.with_suffix(".bin").write_bytes(payload)
    dest.with_suffix(".json").write_text(json.dumps({
        "mode": mode, "sha": expected, "tree": git("rev-parse", "HEAD^{tree}"),
        "python": f"{sys.version_info.major}.{sys.version_info.minor}",
        "replay_seconds": replay_seconds, "grid_seconds": grid_seconds,
        "output_sha256": hashlib.sha256(payload).hexdigest(),
        "acceptance_authority": False,
    }, sort_keys=True))


def compare(root):
    rows = []
    payloads = []
    for i, mode in enumerate(("baseline", "candidate", "candidate", "baseline")):
        p = Path(root) / str(i)
        data = p.with_suffix(".bin").read_bytes()
        row = json.loads(p.with_suffix(".json").read_text())
        require(row["mode"] == mode and row["sha"] ==
                {"baseline": BASE, "candidate": CANDIDATE}[mode]
                and row["acceptance_authority"] is False
                and row["output_sha256"] == hashlib.sha256(data).hexdigest(),
                "UTC_PROOF_IDENTITY")
        require(all(0 < row[k] < float("inf") for k in ("grid_seconds", "replay_seconds")),
                "UTC_PROOF_TIME")
        rows.append(row)
        payloads.append(data)
    require(all(data == payloads[0] for data in payloads), "UTC_PROOF_OUTPUT_BYTES")
    require(len({row["python"] for row in rows}) == 1, "UTC_PROOF_PYTHON")
    print("MFX_UTC_PAIRED " + json.dumps({"samples": rows, "exact_bytes_equal": True,
                                        "acceptance_authority": False}, sort_keys=True))


if __name__ == "__main__":
    if sys.argv[1] == "sample":
        sample(*sys.argv[2:])
    elif sys.argv[1] == "compare":
        compare(sys.argv[2])
    else:
        raise ValueError("UTC_PROOF_MODE")
