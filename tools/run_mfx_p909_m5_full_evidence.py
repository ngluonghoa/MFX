"""P909 hosted independent full M5 read-only evidence. No provider or signal."""
from datetime import datetime, timezone
import json
import os
from tools.mfx_p901_m5_full_evidence import read_full_evidence
from tools.run_a04_p45_cloud_twelve_data_cache import (
    _drive_auth_info, _require_oauth_cache_folders, _session,
)
from tools.run_mfx_v1_manual_drive_six_tf import GetOnlyDriveSession


def authorized(settings: dict[str, str]) -> bool:
    return (settings.get("GITHUB_REPOSITORY") == "ngluonghoa/MFX"
            and settings.get("GITHUB_REF") == "refs/heads/main"
            and settings.get("GITHUB_EVENT_NAME") in ("push", "workflow_dispatch")
            and settings.get("MFX_REAL_CACHE_ENABLED") == "true"
            and settings.get("MFX_V2_BATCH_CACHE_ACCEPTED") == "true")


def main() -> None:
    if not authorized(dict(os.environ)):
        raise SystemExit("P909_HOSTED_READONLY_GATE_DENIED")
    try:
        auth = _drive_auth_info()
        _require_oauth_cache_folders(auth)
        session = GetOnlyDriveSession(_session(auth))
        result = read_full_evidence(session, now=datetime.now(timezone.utc))
        result["drive_gets"] = session.get_count
        encoded = json.dumps(result, sort_keys=True)
    except Exception:
        raise RuntimeError("P909_M5_FULL_SOURCE_AUDIT_FAILED_CLOSED") from None
    print("MFX_P909_FULL_M5_RAW_SHA_READONLY_RESULT")
    print(encoded)


if __name__ == "__main__":
    main()
