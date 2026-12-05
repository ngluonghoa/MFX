"""Bounded read-only transport retry, never an evidence waiver."""
from http.client import IncompleteRead, RemoteDisconnected
import time

# Only known transient failures of idempotent GET transport. Exact gateway
# errors may be retried; other HTTP, malformed JSON and validation errors may not.
TRANSIENT = (RemoteDisconnected, IncompleteRead, ConnectionResetError,
             ConnectionAbortedError, BrokenPipeError, TimeoutError)
TRANSIENT_HTTP = frozenset(("CEP002_GITHUB_HTTP_502", "CEP002_GITHUB_HTTP_503",
                            "CEP002_GITHUB_HTTP_504"))
DELAYS = (0.25, 0.5)


def retry_get(get, path, *, sleep=time.sleep):
    for delay in (*DELAYS, None):
        try:
            return get(path)
        except TRANSIENT:
            if delay is None:
                raise
            sleep(delay)
        except ValueError as error:
            if (len(error.args) != 1 or not isinstance(error.args[0], str)
                    or error.args[0] not in TRANSIENT_HTTP or delay is None):
                raise
            sleep(delay)
