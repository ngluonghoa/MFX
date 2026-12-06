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
    shadow=derive_h4_shadow(raw,asof_utc=now)
    report=compare_shadow_to_native(shadow,native)
    if (report.fully_verified or report.source_numeric_strategy_approved
            or report.matches+report.mismatches+report.missing_native != len(shadow.candles)):
        raise ValueError("P921_PARITY_RECONCILIATION")
    return shadow,report
