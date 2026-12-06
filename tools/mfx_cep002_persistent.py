"""Read-only persistent HTTPS candidate; no evidence caching or waiver."""
from http.client import HTTPSConnection
import json
import os

from tools.mfx_cep002_batch import REPO, require


class PersistentGitHubRead:
    """One foreground reader; each invocation still makes a new live GET.

    Reuse only the fixed-host connection, never any previous response. Close
    on any failure so the existing bounded retry can open a fresh connection.
    Not thread-safe; no concurrent or asynchronous calls.
    """

    def __init__(self, connection_factory=HTTPSConnection):
        self._factory = connection_factory
        self._connection = None

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback):
        self.close()

    def close(self):
        connection = self._connection
        self._connection = None
        if connection is not None:
            connection.close()

    def __call__(self, path):
        require(isinstance(path, str) and path.startswith("/") and not path.startswith("//")
                and not any(ch in path for ch in "\r\n"), "CEP002_API_PATH")
        headers = {"Accept": "application/vnd.github+json", "User-Agent": "MFX-CEP-002"}
        token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
        if token:
            headers["Authorization"] = "Bearer " + token
        try:
            if self._connection is None:
                self._connection = self._factory("api.github.com", timeout=30)
            self._connection.request("GET", "/repos/" + REPO + path, headers=headers)
            response = self._connection.getresponse()
            require(response.status == 200, "CEP002_GITHUB_HTTP_" + str(response.status))
            # json.load consumes the complete body before the next request.
            return json.load(response)
        except Exception:
            self.close()
            raise
