"""P889: manually authorized hosted execution of the exact P888 incident.

No new chunk, provider access, schedule, D1/M5 operation or signal authority.
The protected workflow holds the existing cooperative shared cache lock.
"""
from __future__ import annotations

from datetime import datetime, timezone
import json
import os
from typing import Any

from tools.mfx_native_htf_drive_seal import PrivateNativeDriveStore
from tools.mfx_p887_h4_incident_review import INCIDENT_FINGERPRINT, INTERVAL, SYMBOL
from tools.mfx_p888_h4_manifest_candidate import CONFIRMATION, recover_exact_incident
from tools.run_a04_p45_cloud_twelve_data_cache import (
    _drive_auth_info, _require_oauth_cache_folders, _session,
)


class _SinglePostTransport:
    """Do not permit OAuth refresh replay or a redirected create request."""

    def __init__(self, session: Any) -> None:
        self._session = session
        self._post_attempted = False

    def get(self, *args: Any, **kwargs: Any) -> Any:
        return self._session.get(*args, **kwargs)

    def post(self, *args: Any, **kwargs: Any) -> Any:
        if self._post_attempted:
            raise ValueError("P889_SECOND_POST_DENIED")
        self._post_attempted = True
        kwargs["allow_redirects"] = False
        response = self._session.post(*args, **kwargs)
        if response.is_redirect:
            raise ValueError("P889_REDIRECTED_CREATE_DENIED")
        return response


def _single_post_session(auth: dict[str, Any]) -> _SinglePostTransport:
    # AuthorizedSession defaults to replaying requests after auth failures.
    # Disable that for this incident only; never modify the shared writer.
    from google.auth.transport.requests import AuthorizedSession

    with _session(auth) as original:
        session = AuthorizedSession(original.credentials, max_refresh_attempts=0)
    return _SinglePostTransport(session)


def main() -> None:
    gates = ("MFX_REAL_CACHE_ENABLED", "MFX_V2_BATCH_CACHE_ACCEPTED",
             "MFX_NATIVE_HTF_DRIVE_WRITE_ACCEPTED")
    confirmation = os.environ.get("MFX_P889_CONFIRMATION")
    fingerprint = os.environ.get("MFX_P889_FINGERPRINT")
    if (any(os.environ.get(k) != "true" for k in gates)
            or os.environ.get("GITHUB_REPOSITORY") != "ngluonghoa/MFX"
            or os.environ.get("GITHUB_EVENT_NAME") != "workflow_dispatch"
            or os.environ.get("GITHUB_REF") != "refs/heads/main"
            or os.environ.get("GITHUB_ACTOR") != "ngluonghoa"
            or os.environ.get("GITHUB_TRIGGERING_ACTOR") != "ngluonghoa"
            or os.environ.get("GITHUB_RUN_ATTEMPT") != "1"
            or confirmation != CONFIRMATION
            or fingerprint != INCIDENT_FINGERPRINT):
        raise ValueError("P889_EXACT_MANUAL_AUTHORIZATION_REQUIRED")
    auth = _drive_auth_info()
    _require_oauth_cache_folders(auth)
    store = PrivateNativeDriveStore(_single_post_session(auth), symbol=SYMBOL, interval=INTERVAL)
    result = recover_exact_incident(
        store, now_utc=datetime.now(timezone.utc), confirmation=confirmation,
        approved_fingerprint=fingerprint)
    print("MFX_P889_H4_RECOVERY " + json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
