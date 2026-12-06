"""Full-rooted native H4 / M5 research evidence; not source admission."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from mfx_cache.native_htf_archive import _scope
from mfx_cache.native_fx_htf import NativeFXBar
from mfx_cache.td_m5_codec import ClosedM5Bar
from mfx_research.p219_m5_archive_time_prefixes import ObservedObjectTime
from mfx_research.p220_private_observed_six_tf import _native_h4_history
from tools.mfx_native_htf_drive_seal import MAX_NATIVE_FILES

HOUR = timedelta(hours=1)
H4 = 4*HOUR
UTC = timezone.utc
# Independently observed P066 47654731505, 95 full native SHA pairs.
H4_ROLLBACK_PIN = (95, "10264d4d1e54159140e58d09781b735978ae5bbd82646085486c83118604db8c")


class H4MetadataStore:
    """Bind exact enumerated IDs; read-only, no writer surface."""
    def __init__(self, session: Any, metadata: dict[str, tuple[Any, ...]]) -> None:
        if type(metadata) is not dict or set(metadata) != {"manifest", "chunk"}:
            raise ValueError("P920_H4_SCOPE")
        self._session = session
        self._metadata = metadata.copy()
        self._ids = {}
        seen = set()
        for bucket in ("manifest", "chunk"):
            entries = metadata[bucket]
            if type(entries) is not tuple or len(entries) > MAX_NATIVE_FILES:
                raise ValueError("P920_H4_BOUND")
            names = []
            for ident, item in entries:
                if (type(ident) is not str or not ident or ident in seen
                        or type(item) is not ObservedObjectTime
                        or not item.name.startswith(_scope("EUR/USD", "4h")+"_"+bucket+"_")):
                    raise ValueError("P920_H4_METADATA")
                seen.add(ident)
                names.append(item.name)
                self._ids[bucket,item.name] = ident
            if names != sorted(set(names)):
                raise ValueError("P920_H4_NAMES")

    def list_names(self, bucket: str) -> tuple[str, ...]:
        if bucket not in self._metadata:
            raise ValueError("P920_H4_BUCKET")
        return tuple(item.name for _,item in self._metadata[bucket])

    def read(self, bucket: str, name: str) -> dict[str, Any]:
        from tools.run_a04_p45_cloud_twelve_data_cache import _drive_get
        if (bucket,name) not in self._ids:
            raise ValueError("P920_H4_OBJECT")
        body = _drive_get(self._session,self._ids[bucket,name])
        if type(body) is not dict:
            raise ValueError("P920_H4_BODY")
        return body


def full_native_history(store: H4MetadataStore, *, now: datetime,
                        pin=H4_ROLLBACK_PIN):
    """Rebuild every native manifest/chunk chain, retaining actual archive clocks."""
    from mfx_cache.td_m5_codec import digest
    names = store.list_names("manifest")
    index,sha = pin
    if (type(index) is not int or not 1 <= index <= len(names)
            or type(sha) is not str or len(sha) != 64
            or not names[index-1].endswith("_"+sha+".json")
            or digest(store.read("manifest",names[index-1])) != sha):
        raise ValueError("P920_H4_ROLLBACK")
    history = _native_h4_history(
        store, tuple(x[1] for x in store._metadata["manifest"]),
        tuple(x[1] for x in store._metadata["chunk"]),now)
    if len(history) != len(names):
        raise ValueError("P920_H4_COUNT")
    return history


def full_parity(raw: tuple[ClosedM5Bar, ...], history, *, now: datetime):
    """Reuse exact P065 decimal comparison across the entire rooted M5 archive."""
    from mfx_cache.h4_shadow import derive_h4_shadow, compare_shadow_to_native
    from tools.mfx_m5_rolling_manifest_audit import MAX_ROOTED_MANIFESTS
    if type(raw) is not tuple or not 0 < len(raw) <= 12*MAX_ROOTED_MANIFESTS:
        raise ValueError("P921_FULL_M5_BOUND")
    native=tuple(b for _,bars in history for b in bars)
    # P046's generic maximum is 10,000 rows, below the rooted archive
    # ceiling of 12,288. Partition only at UTC H4 boundaries, validate
    # global strict order first, and run unchanged P065 per exact window.
    from mfx_cache.v2_engine import DerivationReport
    windows: dict[datetime, list[ClosedM5Bar]]={}
    previous=None
    for bar in raw:
        if type(bar) is not ClosedM5Bar:
            raise ValueError("P921_TYPED_M5")
        stamp=datetime.fromisoformat(bar.start_utc)
        if (stamp.utcoffset()!=timedelta(0) or stamp.isoformat()!=bar.start_utc
                or previous is not None and stamp<=previous):
            raise ValueError("P921_ORDERED_M5")
        anchor=stamp.replace(hour=stamp.hour-stamp.hour%4,minute=0,second=0,microsecond=0)
        windows.setdefault(anchor,[]).append(bar)
        previous=stamp
    parts=tuple(derive_h4_shadow(tuple(rows),asof_utc=now)
                for rows in windows.values())
    shadow=DerivationReport("H4",tuple(c for p in parts for c in p.candles),
        tuple(v for p in parts for v in p.skipped_incomplete_windows),len(raw))
    report=compare_shadow_to_native(shadow,native)
    if (report.fully_verified or report.source_numeric_strategy_approved
            or report.matches+report.mismatches+report.missing_native != len(shadow.candles)):
        raise ValueError("P921_PARITY_RECONCILIATION")
    return shadow,report


def full_grid(shadow, history) -> dict[str, int | bool]:
    """Classify only the span of complete M5-derived H4; no market waiver."""
    from tools.mfx_h4_source_coverage import _shadow_label, _native_label
    shadow_starts=tuple(_shadow_label(c.start_utc) for c in shadow.candles)
    native=tuple(_native_label(b.native_open_label) for _,bars in history for b in bars)
    if any(a>=b for a,b in zip(shadow_starts,shadow_starts[1:])) or any(
            a>=b for a,b in zip(native,native[1:])):
        raise ValueError("P922_ORDERED_GRID")
    left,right=set(shadow_starts),set(native)
    if shadow_starts:
        span=(shadow_starts[-1]-shadow_starts[0])//H4+1
        if span > 3660*6:
            raise ValueError("P922_CALENDAR_SPAN")
        grid=tuple(shadow_starts[0]+i*H4 for i in range(span))
    else:
        grid=()
    both=sum(x in left and x in right for x in grid)
    native_only=sum(x in right and x not in left for x in grid)
    m5_only=sum(x in left and x not in right for x in grid)
    neither=tuple(x for x in grid if x not in left and x not in right)
    if both+m5_only != len(left) or both+native_only+m5_only+len(neither)!=len(grid):
        raise ValueError("P922_GRID_ACCOUNTING")
    return {"slots":len(grid),"both":both,"native_only":native_only,
            "m5_only":m5_only,"neither":len(neither),
            "dual_absent_weekend_candidates":sum(x.weekday()>=5 for x in neither),
            "native_outside_comparison_span":len(right-set(grid)),
            "market_session_calendar_verified":False,"weekend_gaps_waived":False}


def tail_comparison(raw, history, full_report, *, now: datetime) -> dict[str,int|bool]:
    """Reconcile exact common windows; do not substitute tail boundary partials."""
    _,tail=full_parity(raw[-256*12:],history,now=now)
    indexed={r.start_utc:r for r in full_report.rows}
    if len(indexed)!=len(full_report.rows) or any(indexed.get(r.start_utc)!=r for r in tail.rows):
        raise ValueError("P923_COMMON_WINDOW_DRIFT")
    shared={r.start_utc for r in tail.rows}
    older=tuple(r for r in full_report.rows if r.start_utc not in shared)
    return {"tail_windows":len(tail.rows),"full_windows":len(full_report.rows),
            "additional_windows":len(older),"additional_matches":sum(r.status=="MATCH" for r in older),
            "additional_mismatches":sum(r.status=="MISMATCH" for r in older),
            "additional_native_missing":sum(r.status=="NATIVE_MISSING" for r in older),
            "common_window_exact_equal":True}


def native_visibility(history) -> dict[datetime, datetime]:
    """Every bar inherits the commit clock of its own native immutable batch."""
    from tools.mfx_h4_source_coverage import _native_label
    from mfx_cache.h4_shadow import _native_index
    if type(history) is not tuple or len(history)>MAX_NATIVE_FILES:
        raise ValueError("P924_NATIVE_HISTORY_BOUND")
    index={}
    previous=None
    for known,bars in history:
        if (type(known) is not datetime or known.utcoffset()!=timedelta(0)
                or type(bars) is not tuple or not bars
                or previous is not None and known<previous):
            raise ValueError("P924_NATIVE_COMMIT_CLOCK")
        for b in bars:
            stamp=_native_label(b.native_open_label)
            if stamp+H4>known or stamp in index:
                raise ValueError("P924_NATIVE_BAR_CLOCK")
            index[stamp]=known
        previous=known
    _native_index(tuple(b for _,bars in history for b in bars))
    return index


def paired_availability(commits, history, report):
    """Join each matched or mismatched H4 to four exact M5 hour seals."""
    from tools.mfx_p901_m5_full_evidence import visible_hours
    from tools.mfx_h4_source_coverage import _shadow_label
    if not commits:
        if report.rows:
            raise ValueError("P924_M5_CLOCK_JOIN")
        return ()
    visible_hours(commits,cutoff=commits[-1][0])
    m5={end:known for known,end in commits}
    native=native_visibility(history)
    result=[]
    for row in report.rows:
        start=_shadow_label(row.start_utc)
        targets=tuple(start+(i+1)*HOUR for i in range(4))
        if any(t not in m5 for t in targets):
            raise ValueError("P924_M5_CLOCK_JOIN")
        n=native.get(start)
        if (n is None)!=(row.status=="NATIVE_MISSING"):
            raise ValueError("P924_NATIVE_CLOCK_JOIN")
        result.append((start,max(m5[t] for t in targets),n,row.status))
    return tuple(result)


def availability_order(rows) -> dict[str,int|bool]:
    """Only joint archive availability; no publication delay or hypothetical timing."""
    before=same=after=missing=0
    delays=[]
    for start,m5,native,status in rows:
        if m5<start+H4 or (native is not None and native<start+H4):
            raise ValueError("P925_BEFORE_CLOSE")
        if native is None:
            if status!="NATIVE_MISSING":
                raise ValueError("P925_MISSING_NATIVE_DRIFT")
            missing+=1
            continue
        if status not in ("MATCH","MISMATCH"):
            raise ValueError("P925_PAIR_STATUS")
        before+=int(native<m5)
        same+=int(native==m5)
        after+=int(native>m5)
        delays.append((max(native,m5)-start-H4)//timedelta(seconds=1))
    if before+same+after+missing!=len(rows):
        raise ValueError("P925_PARTITION")
    return {"native_before_m5":before,"same_commit_clock":same,"native_after_m5":after,
            "native_missing":missing,"joint_delay_at_least_one_hour":sum(d>=3600 for d in delays),
            "maximum_joint_delay_seconds":max(delays,default=0),
            "publisher_first_known_verified":False}


def pretrigger_freshness(commits, history) -> tuple[str,...]:
    """Causal H4 coverage on each original P232 setup clock, not today's archive."""
    from mfx_research.p232_delayed_middle_pairs import middle_pair_clock_census,MAX_FULL_HOURS
    from mfx_research.six_tf_readonly_context import GRACE,MAX_H4_AGE
    middle_pair_clock_census(commits,max_hours=MAX_FULL_HOURS)
    native=native_visibility(history)
    output=[]
    for _,end in commits:
        cutoff=end-timedelta(minutes=45)
        visible=tuple(t+H4 for t,known in native.items()
                      if known<=cutoff and t+H4<=cutoff-GRACE)
        if not visible:
            output.append("NO_ARCHIVE")
        elif cutoff-max(visible)>MAX_H4_AGE:
            output.append("STALE")
        else:
            output.append("FRESH")
    return tuple(output)


def pretrigger_structure(commits, history) -> tuple[str,...]:
    """Use pinned P228 native pivot arithmetic; export availability only."""
    from mfx_research.p228_pretrigger_native import calculate_pretrigger_native
    freshness=pretrigger_freshness(commits,history)
    results=[]
    for (decision,end),state in zip(commits,freshness):
        if state!="FRESH":
            results.append(state)
            continue
        cutoff=end-timedelta(minutes=45)
        visible=tuple((known,bars) for known,bars in history if known<=cutoff)
        r=calculate_pretrigger_native(visible,(),cutoff=cutoff,decision=decision)
        if (r.action!="NO_SIGNAL" or r.may_publish_buy_sell or r.may_trade
                or r.numeric_policy_approved or r.publisher_first_known_verified):
            raise ValueError("P927_AUTHORITY_DRIFT")
        if r.h4_status=="PRETRIGGER_H4_PIVOTS_INSUFFICIENT":
            results.append("PIVOTS_INSUFFICIENT")
        elif r.h4_status=="PRETRIGGER_H4_DRAFT_STRUCTURE_COMPUTED" and r.h4_context_sha256:
            results.append("DRAFT_STRUCTURE")
        else:
            raise ValueError("P927_H4_FRESHNESS_RECONCILIATION")
    return tuple(results)


def joint_structure_coverage(commits, history) -> dict[str,int|bool]:
    """Intersect exact setup identities with P919 clock prerequisites."""
    from mfx_research.p232_delayed_middle_pairs import (
        middle_pair_clock_census,decision_clock_coverage,MAX_FULL_HOURS)
    from tools.mfx_p910_full_m5_readiness import seed_states
    precursor=set(middle_pair_clock_census(commits,max_hours=MAX_FULL_HOURS).private_eligible_indices)
    decision={i for i,row in enumerate(decision_clock_coverage(
        commits,max_hours=MAX_FULL_HOURS)) if row.complete}
    seed={i for i,state in enumerate(seed_states(commits)) if state=="COMPLETE"}
    states=pretrigger_structure(commits,history)
    partition=("NO_ARCHIVE","STALE","PIVOTS_INSUFFICIENT","DRAFT_STRUCTURE")
    if len(states)!=len(commits) or any(s not in partition for s in states):
        raise ValueError("P928_STRUCTURE_PARTITION")
    structure={i for i,state in enumerate(states) if state=="DRAFT_STRUCTURE"}
    joint=precursor&decision
    return {"setups":len(states),"h4_no_archive":states.count("NO_ARCHIVE"),
            "h4_stale":states.count("STALE"),
            "h4_pivots_insufficient":states.count("PIVOTS_INSUFFICIENT"),
            "h4_draft_structure":len(structure),
            "m5_precursor_decision":len(joint),
            "m5_joint_and_h4_structure":len(joint&structure),
            "m5_joint_without_h4_structure":len(joint-structure),
            "m5_joint_h4_structure_and_ema_seed":len(joint&structure&seed),
            "d1_qualified":False,"signal_eligibility_assessed":False}


def read_full_h4_evidence(session: Any, *, now: datetime, m5_pins=None,
                          h4_pin=H4_ROLLBACK_PIN) -> dict[str,Any]:
    """Independent GET-only full M5 + H4 evidence; no D1 or provider request."""
    from tools.mfx_private_observed_replay_drive import _metadata
    from tools.mfx_p901_m5_full_evidence import (
        MetadataBoundStore,full_pinned_archive,commit_clocks,OBSERVED_PINS)
    from tools.mfx_p910_full_m5_readiness import _validate_raw
    scopes=("m5_manifests","m5_chunks","h4_manifests","h4_chunks")
    def capture():
        return {key:_metadata(session,key) for key in scopes}
    before=capture()
    ids=[ident for items in before.values() for ident,_ in items]
    if len(ids)!=len(set(ids)):
        raise ValueError("P929_CROSS_SCOPE_ID_DRIFT")
    m5=MetadataBoundStore(session,{"manifest":before["m5_manifests"],"chunk":before["m5_chunks"]})
    h4=H4MetadataStore(session,{"manifest":before["h4_manifests"],"chunk":before["h4_chunks"]})
    raw,proof=full_pinned_archive(m5,now=now,pins=OBSERVED_PINS if m5_pins is None else m5_pins)
    clocks=commit_clocks(m5,now=now)
    _validate_raw(raw,clocks)
    history=full_native_history(h4,now=now,pin=h4_pin)
    shadow,parity=full_parity(raw,history,now=now)
    grid=full_grid(shadow,history)
    if grid["both"]!=parity.matches+parity.mismatches or grid["m5_only"]!=parity.missing_native:
        raise ValueError("P929_PARITY_GRID_DRIFT")
    report={"status":"FULL_ROOTED_H4_M5_RESEARCH_NO_SOURCE_ADMISSION",
            "m5_pairs":proof["m5_manifest_chunk_pairs_full_sha_verified"],
            "m5_closed_rows":len(raw),"native_h4_pairs":len(history),
            "native_h4_rows":sum(len(bars) for _,bars in history),
            "matches":parity.matches,"mismatches":parity.mismatches,
            "native_missing":parity.missing_native,"grid":grid,
            "tail_comparison":tail_comparison(raw,history,parity,now=now),
            "availability_order":availability_order(paired_availability(clocks,history,parity)),
            "joint_structure":joint_structure_coverage(clocks,history),
            "full_current_m5_raw_sha_verified":True,
            "full_current_native_h4_raw_sha_verified":True,
            "publisher_first_known_verified":False,"source_admission":False,
            "native_h4_replacement_authorized":False,"historical_oos_qualified":False,
            "may_publish_buy_sell":False,"may_trade":False,"action":"NO_SIGNAL",
            "provider_price_requests":0,"drive_writes":0,"broker_orders":0}
    if capture()!=before:
        raise ValueError("P929_LIVE_METADATA_CHANGED")
    return report


def authorized(settings: dict[str,str]) -> bool:
    from tools.run_mfx_p909_m5_full_evidence import authorized as m5_gate
    return m5_gate(settings) and settings.get("MFX_NATIVE_HTF_DRIVE_WRITE_ACCEPTED")=="true"


def main() -> None:
    import json
    import os
    from tools.run_a04_p45_cloud_twelve_data_cache import (
        _drive_auth_info,_require_oauth_cache_folders,_session)
    from tools.run_mfx_v1_manual_drive_six_tf import GetOnlyDriveSession
    if not authorized(dict(os.environ)):
        raise SystemExit("P929_HOSTED_READONLY_GATE_DENIED")
    try:
        auth=_drive_auth_info()
        _require_oauth_cache_folders(auth)
        session=GetOnlyDriveSession(_session(auth))
        report=read_full_h4_evidence(session,now=datetime.now(UTC))
        report["drive_gets"]=session.get_count
        encoded=json.dumps(report,sort_keys=True)
    except Exception:
        raise RuntimeError("P929_FULL_H4_SOURCE_AUDIT_FAILED_CLOSED") from None
    print("MFX_P929_FULL_NATIVE_H4_M5_READONLY_RESULT")
    print(encoded)


if __name__=="__main__":
    main()
