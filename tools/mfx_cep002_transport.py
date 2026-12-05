"""Bounded read-only transport retry, never an evidence waiver."""
from http.client import IncompleteRead, RemoteDisconnected
import time

# Only known transient failures of idempotent GET transport. HTTP status,
# malformed JSON and verification errors are not retried or converted to success.
TRANSIENT = (RemoteDisconnected, IncompleteRead, ConnectionResetError,
             ConnectionAbortedError, BrokenPipeError, TimeoutError)
DELAYS = (0.25, 0.5)


def retry_get(get, path, *, sleep=time.sleep):
    for delay in (*DELAYS, None):
        try:
            return get(path)
        except TRANSIENT:
            if delay is None:
                raise
            sleep(delay)
