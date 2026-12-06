"""Independent full raw M5 source evidence; no market or release authority."""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any
from mfx_cache.td_m5_codec import digest, ClosedM5Bar
from mfx_cache.v2_batch_commit import _name, _validate_manifest
from tools.mfx_m5_rolling_manifest_audit import (
    ROOT_UTC, ROOT_MANIFEST_SHA256, MAX_ROOTED_MANIFESTS,
)
from tools.mfx_m5_full_sha_two_anchor_audit import (
    REVIEWED_CHECKPOINT_UTC, REVIEWED_CHECKPOINT_SHA256, REVIEWED_CHECKPOINT_PAIRS,
)
from tools.run_mfx_m5_h4_live_parity_audit import _m5_archive

# 602nd pair observed by independent native P50 tail audit 47607250144,
# job145948577991, 2026-12-06. A rollback floor, NOT old raw SHA proof.
OBSERVED_PINS = (
    (1, ROOT_UTC, ROOT_MANIFEST_SHA256),
    (REVIEWED_CHECKPOINT_PAIRS, REVIEWED_CHECKPOINT_UTC, REVIEWED_CHECKPOINT_SHA256),
    (602, "2026-12-05T22:00:00+00:00",
     "6eab88db73936d46ec686ffd5dfddeba7bdff7eaed623b6450f035bbdd8d0c1f"),
)


def full_pinned_archive(store: Any, *, now: datetime,
                        pins=OBSERVED_PINS) -> tuple[tuple[ClosedM5Bar, ...], dict[str, Any]]:
    """Fixture pins exist only for offline tests; hosted entrypoint fixes defaults."""
    names = store.list_names("manifest")
    chunks = store.list_names("chunk")
    if (type(names) is not tuple or type(chunks) is not tuple
            or names != tuple(sorted(set(names)))
            or chunks != tuple(sorted(set(chunks)))
            or not 1 <= len(names) == len(chunks) <= MAX_ROOTED_MANIFESTS):
        raise ValueError("P901_EXACT_BOUNDED_ARCHIVE_REQUIRED")
    if (type(pins) is not tuple or len(pins) != 3
            or pins[0][0] != 1
            or not all(type(i) is int and 1 <= i <= len(names)
                       and type(sha) is str and len(sha) == 64
                       and all(c in "0123456789abcdef" for c in sha)
                       for i, _, sha in pins)
            or not pins[0][0] < pins[1][0] < pins[2][0]):
        raise ValueError("P901_THREE_EXACT_PINS_REQUIRED")
    for i, label, sha in pins:
        name = names[i-1]
        if name != _name("manifest", label, sha):
            raise ValueError("P901_PIN_OR_ROLLBACK_DRIFT")
        body = store.read("manifest", name)
        if (_validate_manifest(name, body) != label or digest(body) != sha
                or body["total_batches"] != i):
            raise ValueError("P901_PIN_CONTENT_DRIFT")
    raw, receipt = _m5_archive(store, now_utc=now, max_hours=MAX_ROOTED_MANIFESTS)
    if (len(raw) != 12*len(names)
            or receipt["m5_manifest_chunk_pairs_full_sha_verified"] != len(names)
            or not receipt["m5_full_bounded_chain_verified"]
            or store.list_names("manifest") != names
            or store.list_names("chunk") != chunks):
        raise ValueError("P901_FULL_ARCHIVE_RECONCILIATION_FAILED")
    for i, _, sha in pins:
        if digest(store.read("manifest", names[i-1])) != sha:
            raise ValueError("P901_PIN_CHANGED_DURING_SCAN")
    if digest(store.read("manifest", names[-1])) != receipt["m5_latest_manifest_sha256"]:
        raise ValueError("P901_TIP_CHANGED_DURING_SCAN")
    return raw, receipt


class MetadataBoundStore:
    """GET-only read by exact enumerated object ID; no live writer interface."""

    def __init__(self, session: Any, before: dict[str, tuple[Any, ...]]) -> None:
        from mfx_cache.v2_batch_commit import CHUNK_PREFIX, MANIFEST_PREFIX
        from mfx_research.p219_m5_archive_time_prefixes import ObservedObjectTime
        if type(before) is not dict or set(before) != {"manifest", "chunk"}:
            raise ValueError("P902_EXACT_METADATA_SCOPES_REQUIRED")
        self._session = session
        self.metadata = before.copy()
        self._ids: dict[tuple[str, str], str] = {}
        self.manifests: dict[str, dict[str, Any]] = {}
        all_ids: set[str] = set()
        for bucket, prefix in (("manifest", MANIFEST_PREFIX), ("chunk", CHUNK_PREFIX)):
            entries = before[bucket]
            if type(entries) is not tuple or len(entries) > MAX_ROOTED_MANIFESTS:
                raise ValueError("P902_BOUNDED_METADATA_REQUIRED")
            names: list[str] = []
            for item in entries:
                if type(item) is not tuple or len(item) != 2:
                    raise ValueError("P902_EXACT_METADATA_PAIR_REQUIRED")
                ident, meta = item
                if (type(ident) is not str or not ident
                        or ident in all_ids or type(meta) is not ObservedObjectTime
                        or not meta.name.startswith(prefix)):
                    raise ValueError("P902_METADATA_ID_OR_SCOPE_DRIFT")
                all_ids.add(ident)
                names.append(meta.name)
                self._ids[(bucket, meta.name)] = ident
            if names != sorted(set(names)):
                raise ValueError("P902_METADATA_NAME_DRIFT")

    def list_names(self, bucket: str) -> tuple[str, ...]:
        if bucket not in self.metadata:
            raise ValueError("P902_BUCKET_DENIED")
        return tuple(meta.name for _, meta in self.metadata[bucket])

    def read(self, bucket: str, name: str) -> dict[str, Any]:
        from tools.run_a04_p45_cloud_twelve_data_cache import _drive_get
        if (bucket, name) not in self._ids:
            raise ValueError("P902_OBJECT_NOT_ENUMERATED")
        value = _drive_get(self._session, self._ids[(bucket, name)])
        if bucket == "manifest":
            previous = self.manifests.get(name)
            if previous is not None and digest(previous) != digest(value):
                raise ValueError("P902_REPEATED_MANIFEST_DRIFT")
            self.manifests[name] = value
        return value


def _utc(value: datetime) -> None:
    if type(value) is not datetime or value.utcoffset() != timedelta(0):
        raise ValueError("P903_EXACT_UTC_REQUIRED")


def commit_clocks(store: MetadataBoundStore, *, now: datetime) -> tuple[tuple[datetime, datetime], ...]:
    """Current metadata proxy for sealed hour availability, not first-known."""
    _utc(now)
    from mfx_research.p219_m5_archive_time_prefixes import _metadata_index
    manifests = store.list_names("manifest")
    chunks = store.list_names("chunk")
    mt = _metadata_index(tuple(x[1] for x in store.metadata["manifest"]), manifests, now)
    ct = _metadata_index(tuple(x[1] for x in store.metadata["chunk"]), chunks, now)
    if set(store.manifests) != set(manifests):
        raise ValueError("P903_FULL_MANIFEST_READ_REQUIRED")
    seen: set[str] = set()
    output: list[tuple[datetime, datetime]] = []
    for name in manifests:
        body = store.manifests[name]
        hour = _validate_manifest(name, body)
        end = datetime.fromisoformat(hour) + timedelta(hours=1)
        ref = body["chunk_name"]
        if ref not in ct or ref in seen:
            raise ValueError("P903_METADATA_CHUNK_JOIN_DRIFT")
        seen.add(ref)
        created, sealed = ct[ref].created_utc, mt[name].created_utc
        if (created < end or sealed < created or sealed > now
                or (output and (end <= output[-1][1] or sealed < output[-1][0]))):
            raise ValueError("P903_ARCHIVE_COMMIT_CLOCK_DRIFT")
        output.append((sealed, end))
    if seen != set(chunks):
        raise ValueError("P903_UNJOINED_CHUNK_METADATA")
    return tuple(output)


def visible_hours(commits: tuple[tuple[datetime, datetime], ...],
                  *, cutoff: datetime) -> tuple[datetime, ...]:
    """Strict current metadata as-of projection; no earlier implied access."""
    _utc(cutoff)
    if type(commits) is not tuple or len(commits) > MAX_ROOTED_MANIFESTS:
        raise ValueError("P904_BOUNDED_COMMIT_CLOCKS_REQUIRED")
    prior: tuple[datetime, datetime] | None = None
    result: list[datetime] = []
    for pair in commits:
        if type(pair) is not tuple or len(pair) != 2:
            raise ValueError("P904_EXACT_COMMIT_PAIR_REQUIRED")
        known, end = pair
        _utc(known)
        _utc(end)
        if (end > known or end.minute or end.second or end.microsecond
                or (prior is not None and (known < prior[0] or end <= prior[1]))):
            raise ValueError("P904_INVALID_COMMIT_CLOCK")
        if known <= cutoff:
            result.append(end-timedelta(hours=1))
        prior = pair
    return tuple(result)


def visibility_summary(commits: tuple[tuple[datetime, datetime], ...],
                       *, cutoff: datetime) -> dict[str, int | bool]:
    hours = visible_hours(commits, cutoff=cutoff)
    return {"archive_hours_visible_by_cutoff": len(hours),
            "archive_hours_not_yet_visible": len(commits)-len(hours),
            "closed_m5_rows_visible_by_cutoff": len(hours)*12,
            "publisher_first_known_verified": False}


def gap_coverage(hours: tuple[datetime, ...]) -> dict[str, int]:
    """Calendar-hour exposure only; no market-session or missing-data waiver."""
    if type(hours) is not tuple or len(hours) > MAX_ROOTED_MANIFESTS:
        raise ValueError("P905_BOUNDED_VISIBLE_HOURS_REQUIRED")
    for hour in hours:
        _utc(hour)
        if hour.minute or hour.second or hour.microsecond:
            raise ValueError("P905_HOUR_GRID_REQUIRED")
    if any(a >= b for a, b in zip(hours, hours[1:])):
        raise ValueError("P905_ORDERED_VISIBLE_HOURS_REQUIRED")
    if not hours:
        return {"observed_hours": 0, "calendar_hours_spanned": 0,
                "missing_calendar_hours": 0, "gap_count": 0,
                "longest_gap_hours": 0, "contiguous_segments": 0,
                "longest_contiguous_hours": 0, "latest_contiguous_hours": 0}
    step = timedelta(hours=1)
    gaps: list[int] = []
    segments: list[int] = []
    length = 1
    for a, b in zip(hours, hours[1:]):
        missing = (b-a)//step-1
        if missing:
            gaps.append(missing)
            segments.append(length)
            length = 1
        else:
            length += 1
    segments.append(length)
    span = (hours[-1]-hours[0])//step+1
    if sum(segments)+sum(gaps) != span or sum(segments) != len(hours):
        raise ValueError("P905_GAP_ACCOUNTING_DRIFT")
    return {"observed_hours": len(hours), "calendar_hours_spanned": span,
            "missing_calendar_hours": sum(gaps), "gap_count": len(gaps),
            "longest_gap_hours": max(gaps, default=0),
            "contiguous_segments": len(segments),
            "longest_contiguous_hours": max(segments),
            "latest_contiguous_hours": segments[-1]}


def calendar_windows(hours: tuple[datetime, ...], *, width: int,
                     cutoff: datetime) -> dict[str, int | bool]:
    """Only UTC calendar grids. Civil days are not native D1; H4 not replacement."""
    _utc(cutoff)
    if type(width) is not int or width not in (4, 24):
        raise ValueError("P906_EXACT_WINDOW_WIDTH_REQUIRED")
    gap_coverage(hours)
    if any(hour+timedelta(hours=1) > cutoff for hour in hours):
        raise ValueError("P906_FUTURE_HOUR_DENIED")
    step = timedelta(hours=width)
    def anchor(h: datetime) -> datetime:
        return h.replace(hour=h.hour-h.hour%width)
    if not hours:
        return {"complete_closed_windows": 0, "partial_closed_windows": 0,
                "absent_closed_windows": 0, "complete_weekend_start_windows": 0,
                "market_session_calendar_verified": False}
    counts: dict[datetime, int] = {}
    for hour in hours:
        a = anchor(hour)
        counts[a] = counts.get(a, 0)+1
    first, last = anchor(hours[0]), anchor(hours[-1])
    span = (last-first)//step+1
    if span > 3660*24//width:
        raise ValueError("P906_BOUNDED_CALENDAR_WINDOW_SPAN")
    closed = tuple(first+i*step for i in range(span) if first+(i+1)*step <= cutoff)
    complete = tuple(a for a in closed if counts.get(a, 0) == width)
    return {"complete_closed_windows": len(complete),
            "partial_closed_windows": sum(0 < counts.get(a,0) < width for a in closed),
            "absent_closed_windows": sum(a not in counts for a in closed),
            "complete_weekend_start_windows": sum(a.weekday() >= 5 for a in complete),
            "market_session_calendar_verified": False}


def archive_latency(commits: tuple[tuple[datetime, datetime], ...],
                    *, cutoff: datetime) -> dict[str, int | None | bool]:
    """Closed hour to observed archive commit, not provider publication latency."""
    visible_hours(commits, cutoff=cutoff)
    delays = [(known-end)//timedelta(seconds=1)
              for known, end in commits if known <= cutoff]
    ordered = sorted(delays)
    return {"visible_hour_delay_samples": len(delays),
            "minimum_seconds": ordered[0] if ordered else None,
            "median_lower_seconds": ordered[(len(ordered)-1)//2] if ordered else None,
            "maximum_seconds": ordered[-1] if ordered else None,
            "last_visible_hour_delay_seconds": delays[-1] if delays else None,
            "at_least_one_hour": sum(d >= 3600 for d in delays),
            "at_least_one_day": sum(d >= 86400 for d in delays),
            "provider_publication_latency_verified": False}


def read_full_evidence(session: Any, *, now: datetime, pins=OBSERVED_PINS) -> dict[str, Any]:
    """Only the two M5 namespaces; no H4/D1 access or raw/log export."""
    from tools.mfx_private_observed_replay_drive import _metadata
    def capture() -> dict[str, tuple[Any, ...]]:
        return {"manifest": _metadata(session, "m5_manifests"),
                "chunk": _metadata(session, "m5_chunks")}
    before = capture()
    store = MetadataBoundStore(session, before)
    raw, receipt = full_pinned_archive(store, now=now, pins=pins)
    clocks = commit_clocks(store, now=now)
    hours = visible_hours(clocks, cutoff=now)
    if (len(hours) != len(clocks) or len(raw) != len(hours)*12
            or receipt["m5_closed_bars"] != len(raw)
            or receipt["m5_manifest_chunk_pairs_full_sha_verified"] != len(hours)
            or any(raw[12*i+j].start_utc !=
                   (hour+timedelta(minutes=5*j)).isoformat()
                   for i, hour in enumerate(hours) for j in range(12))):
        raise ValueError("P908_RAW_CLOCK_RECONCILIATION_FAILED")
    gaps = gap_coverage(hours)
    if gaps["missing_calendar_hours"] != sum(
            m["gap_prior_hours_unverified"] for m in store.manifests.values()):
        raise ValueError("P908_GAP_MANIFEST_RECONCILIATION_FAILED")
    from tools.mfx_p910_full_m5_readiness import full_readiness
    readiness = full_readiness(raw, clocks)
    if capture() != before:
        raise ValueError("P908_LIVE_METADATA_CHANGED_DURING_AUDIT")
    return {
        "status": "M5_FULL_ROOTED_RAW_SHA_CURRENT_METADATA_RESEARCH_ONLY",
        "verified_manifest_chunk_pairs": len(hours),
        "verified_closed_m5_rows": len(raw),
        "full_current_archive_raw_sha_verified": True,
        "pinned_archive_checkpoints_verified": len(pins),
        "source_before_root_verified": False,
        "visibility": visibility_summary(clocks, cutoff=now),
        "calendar_gaps": gaps,
        "utc_h4_windows": calendar_windows(hours, width=4, cutoff=now),
        "utc_civil_day_windows": calendar_windows(hours, width=24, cutoff=now),
        "archive_latency": archive_latency(clocks, cutoff=now),
        "p919_full_readiness": readiness,
        "current_metadata_proxy_only": True,
        "publisher_first_known_verified": False,
        "vendor_retention_rights_verified": False,
        "historical_oos_qualified": False,
        "native_h4_or_d1_replacement_authorized": False,
        "source_admission": False,
        "may_publish_buy_sell": False,
        "action": "NO_SIGNAL",
        "provider_price_requests": 0, "drive_writes": 0, "broker_orders": 0,
    }
