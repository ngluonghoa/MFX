"""Read-only persistent HTTPS candidate; no evidence caching or waiver."""
from http.client import HTTPSConnection
import json
import os
import re
import time

from tools.mfx_cep002_batch import REPO, require

_GATEWAY_STATUSES = frozenset((502, 503, 504))
_GATEWAY_DELAYS = (2.0, 4.0)
# Only fixed repository API routes may appear in diagnostics; never headers,
# arbitrary query values, response bodies, credentials, or unknown paths.
_SAFE_ROUTE = re.compile(
    r"/(?:branches/main|issues/[1-9][0-9]*(?:/comments)?|"
    r"pulls(?:/[1-9][0-9]*(?:/commits)?)?|"
    r"actions/(?:runs/[1-9][0-9]*(?:/jobs|/artifacts)?|"
    r"artifacts/[1-9][0-9]*)|"
    r"commits/[0-9a-f]{40}(?:/check-runs|/status)?|"
    r"compare/[0-9a-f]{40}\.\.\.[0-9a-f]{40}|"
    r"contents/\.github/workflows/ci\.yml)"
)


class PersistentGitHubRead:
    """One foreground reader; each invocation still makes a new live GET.

    Reuse only the fixed-host connection, never any previous response. Close
    on any failure so the existing bounded retry can open a fresh connection.
    On consecutive gateway failures, space the existing retries farther apart
    without issuing any additional GET, changing evidence, or caching a result.
    Not thread-safe; no concurrent or asynchronous calls.
    """

    def __init__(self, connection_factory=HTTPSConnection, *, sleep=time.sleep):
        self._factory = connection_factory
        self._sleep = sleep
        self._connection = None
        self._gateway_path = None
        self._gateway_status = None
        self._gateway_attempts = 0

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback):
        self.close()

    def close(self):
        connection = self._connection
        self._connection = None
        if connection is not None:
            connection.close()

    def _clear_gateway(self):
        self._gateway_path = None
        self._gateway_status = None
        self._gateway_attempts = 0

    @property
    def gateway_diagnostic(self):
        if self._gateway_status is None:
            return None
        route = self._gateway_path.split("?", 1)[0]
        return {"endpoint": route if _SAFE_ROUTE.fullmatch(route) else "UNKNOWN",
                "http_status": self._gateway_status,
                "consecutive_attempts": self._gateway_attempts}

    def __call__(self, path):
        require(isinstance(path, str) and path.startswith("/") and not path.startswith("//")
                and not any(ch in path for ch in "\r\n"), "CEP002_API_PATH")
        if path != self._gateway_path:
            self._clear_gateway()
        elif self._gateway_attempts:
            self._sleep(_GATEWAY_DELAYS[min(self._gateway_attempts - 1,
                                           len(_GATEWAY_DELAYS) - 1)])
        headers = {"Accept": "application/vnd.github+json", "User-Agent": "MFX-CEP-002"}
        token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
        if token:
            headers["Authorization"] = "Bearer " + token
        gateway_failure = False
        try:
            if self._connection is None:
                self._connection = self._factory("api.github.com", timeout=30)
            self._connection.request("GET", "/repos/" + REPO + path, headers=headers)
            response = self._connection.getresponse()
            if response.status in _GATEWAY_STATUSES:
                gateway_failure = True
                self._gateway_path = path
                self._gateway_status = response.status
                self._gateway_attempts += 1
            require(response.status == 200, "CEP002_GITHUB_HTTP_" + str(response.status))
            # json.load consumes the complete body before the next request.
            result = json.load(response)
            self._clear_gateway()
            return result
        except Exception:
            if not gateway_failure:
                self._clear_gateway()
            self.close()
            raise
