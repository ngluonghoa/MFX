"""Deterministic human review of independently rebuilt SIM Validation evidence."""
from __future__ import annotations

import json
from hashlib import sha256
from re import fullmatch

from mfx_research.p807_sim_validation_bundle import verify_validation_bundle


def _verified_bundle(candidate: bytes, mode, previous: bytes, current: bytes,
                     previous_args: tuple, current_args: tuple) -> dict:
    exact = verify_validation_bundle(candidate, mode, previous, current,
                                     previous_args, current_args)
    report = json.loads(exact)
    if (report["schema"] != "mfx.sim.validation-comparison-bundle.v1"
            or report["action"] != "NO_SIGNAL"
            or report["market_oos_verified"] is not False
            or report["release_ready"] is not False
            or report["parameter_selection_authorized"] is not False):
        raise ValueError("P817_REVIEW_AUTHORITY")
    return report


def _token(value: str) -> str:
    if type(value) is not str or not fullmatch(r"[A-Za-z0-9_.:-]{1,128}", value):
        raise ValueError("P818_UNSAFE_REVIEW_TOKEN")
    return value


def _table(headers: tuple, rows: tuple) -> list[str]:
    return ["| " + " | ".join(headers) + " |",
            "| " + " | ".join("---" for _ in headers) + " |",
            *("| " + " | ".join(str(v) for v in row) + " |" for row in rows)]


def _identity_section(aggregate: dict, keys: dict) -> list[str]:
    rows = []
    for group, entries in (("evidence", aggregate["identities"]),
                           ("scope", keys["scope_changes"])):
        for name, row in sorted(entries.items()):
            changed = row["changed"] if group == "evidence" else not row["same"]
            rows.append((group, _token(name), _token(row["previous"]),
                         _token(row["current"]), "CHANGED" if changed else "UNCHANGED"))
    return ["## Evidence and scope", *_table(
        ("Group", "Identity", "Previous", "Current", "Status"), tuple(rows))]


def _count_section(title: str, periods: dict) -> list[str]:
    rows = tuple((_token(period), _token(name), item["previous"], item["current"], item["delta"])
                 for period, values in sorted(periods.items())
                 for name, item in sorted(values.items()))
    return [title, *_table(("Period", "Measure", "Previous", "Current", "Delta"), rows)]


def _support_section(aggregate: dict) -> list[str]:
    return _count_section("## Key support census", aggregate["support_changes"])


def _opportunity_section(aggregate: dict) -> list[str]:
    return [*_count_section("## Opportunity census", aggregate["opportunity_changes"]),
            "Label memberships and overlapping windows are not independent sample sizes."]


def _ratio(value) -> str:
    if value is None:
        return "N/A"
    numerator, denominator = value
    if type(numerator) is not int or type(denominator) is not int or denominator <= 0:
        raise ValueError("P821_EXACT_RATIO")
    return f"{numerator}/{denominator}"


def _rate_section(aggregate: dict) -> list[str]:
    rows = []
    for period, support in sorted(aggregate["support_rates"].items()):
        rows.append((period, "matched_keys", _ratio(support["previous"]), _ratio(support["current"])))
        overlap = aggregate["overlap_rates"][period]
        for name, value in sorted(overlap["previous"].items()):
            rows.append((period, _token(name), _ratio(value), _ratio(overlap["current"][name])))
    return ["## Exact rates", *_table(("Period", "Measure", "Previous", "Current"), tuple(rows)),
            "N/A is undefined; 0/n is observed zero with a nonzero denominator."]


def _caveat_section(aggregate: dict) -> list[str]:
    rows = tuple((_token(flag), item["previous"], item["current"], item["delta"],
                  "ABSENT_NOW" if item["status"] == "RESOLVED" else _token(item["status"]))
                 for flag, item in sorted(aggregate["caveat_changes"].items()))
    return ["## Support caveats", *_table(("Flag", "Previous", "Current", "Delta", "Status"), rows),
            "An absent flag is not proof that a previously affected cohort or source risk is resolved."]


def _count_value(value, name: str) -> str:
    return "N/A" if value is None else str(value[name])


def _key_section(keys: dict) -> list[str]:
    rows = []
    for row in keys["rows"]:
        label, role, horizon = row["key"]
        for period, counts in sorted(row["counts"].items()):
            support = row["support"][period]
            rows.append((_token(label), _token(role), horizon, period,
                         _token(support["previous"]), _token(support["current"]),
                         _count_value(counts["previous"], "selected"),
                         _count_value(counts["current"], "selected"),
                         _count_value(counts["previous"], "matched"),
                         _count_value(counts["current"], "matched")))
    contrasts = tuple((_token(r["key"][0]), _token(r["key"][1]), r["key"][2],
                       _ratio(r["frequency"]["previous"]), _ratio(r["frequency"]["current"]),
                       _ratio(r["magnitude"]["mean_delta"]["previous"]),
                       _ratio(r["magnitude"]["mean_delta"]["current"]),
                       _ratio(r["magnitude"]["median_delta"]["previous"]),
                       _ratio(r["magnitude"]["median_delta"]["current"])) for r in keys["rows"])
    return ["## Key support detail", *_table(("Label", "Role", "M5 horizon", "Period",
            "Old support", "New support", "Old selected", "New selected", "Old matched",
            "New matched"), tuple(rows)), "", "## Key contrasts",
            *_table(("Label", "Role", "M5 horizon", "Old frequency contrast",
                     "New frequency contrast", "Old mean MID contrast", "New mean MID contrast",
                     "Old median MID contrast", "New median MID contrast"), contrasts),
            "Contrasts are descriptive, not paired performance, PnL or strategy ranking."]


def _cohort_section(cohorts: dict) -> list[str]:
    comparable = cohorts["same_schedule_namespace"]
    lines = ["## Cohort transitions",
             "Same schedule namespace: " + ("YES" if comparable else "NO - identity matching disabled.")]
    for period, row in sorted(cohorts["periods"].items()):
        lines.extend(["", "### " + _token(period), *_table(("Measure", "Previous", "Current"),
                      (("Events", row["previous_events"], row["current_events"]),
                       ("Selected members", row["previous_members"], row["current_members"])))])
        if not comparable:
            lines.append("Identity transition counts: N/A (incompatible namespace).")
            continue
        lines.append("Changed unique opportunities: " + str(row["changed_unique_opportunities"]))
        lines.append("Transition SHA256: " + _token(row["transition_sha256"]))
        for name in ("event_counts", "member_counts"):
            lines.extend(_table(("Inventory", "Status", "Count"), tuple(
                (name, _token(status), count) for status, count in sorted(row[name].items()))))
        lines.extend(_table(("Label", "Role", "Status", "Count"), tuple(
            (_token(r["label"]), _token(r["role"]), _token(status), count)
            for r in row["label_counts"] for status, count in sorted(r["counts"].items()))))
    return lines + ["Identity overlap is not proof of identical raw market data."]


def render_validation_review(candidate: bytes, mode, previous: bytes, current: bytes,
                             previous_args: tuple, current_args: tuple) -> bytes:
    report = _verified_bundle(candidate, mode, previous, current, previous_args, current_args)
    aggregate, keys, cohorts = report["aggregate"], report["keys"], report["cohorts"]
    sections = (
        ["# MFX SIM Validation review", "Action: NO_SIGNAL",
         "Synthetic descriptive evidence only. Real OOS, parameter selection and release are NOT approved.",
         "Verified bundle SHA256: " + sha256(candidate).hexdigest()],
        _identity_section(aggregate, keys), _support_section(aggregate),
        _opportunity_section(aggregate), _rate_section(aggregate), _caveat_section(aggregate),
        _key_section(keys), _cohort_section(cohorts))
    payload = ("\n\n".join("\n".join(section) for section in sections) + "\n").encode("ascii")
    if len(payload) > 786432:
        raise ValueError("P825_REVIEW_TOO_LARGE")
    return payload


def verify_validation_review(review_bytes: bytes, candidate: bytes, mode, previous: bytes,
                             current: bytes, previous_args: tuple, current_args: tuple) -> bytes:
    if type(review_bytes) is not bytes or not 0 < len(review_bytes) <= 786432:
        raise ValueError("P826_BOUNDED_REVIEW_BYTES")
    expected = render_validation_review(candidate, mode, previous, current, previous_args, current_args)
    if review_bytes != expected:
        raise ValueError("P826_EXACT_REVIEW_REBUILD")
    return expected
