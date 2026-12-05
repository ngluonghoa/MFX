from http.client import IncompleteRead, RemoteDisconnected
import unittest
from unittest.mock import Mock

from tools.mfx_cep002_transport import retry_get


class TransportRetryTests(unittest.TestCase):
    def test_retry_same_live_path_after_disconnect(self):
        get = Mock(side_effect=[RemoteDisconnected("closed"), {"state": "fresh"}])
        sleep = Mock()
        self.assertEqual(retry_get(get, "/branches/main", sleep=sleep), {"state": "fresh"})
        self.assertEqual(get.call_count, 2)
        self.assertTrue(all(c.args == ("/branches/main",) for c in get.call_args_list))
        sleep.assert_called_once_with(0.25)

    def test_three_attempts_then_propagate_original_error(self):
        err = RemoteDisconnected("last")
        get = Mock(side_effect=[TimeoutError(), IncompleteRead(b"x"), err])
        sleep = Mock()
        with self.assertRaises(RemoteDisconnected) as caught:
            retry_get(get, "/commits/sha/status", sleep=sleep)
        self.assertIs(caught.exception, err)
        self.assertEqual(get.call_count, 3)
        self.assertEqual([c.args[0] for c in sleep.call_args_list], [0.25, 0.5])

    def test_verification_or_http_status_error_is_not_retried(self):
        for error in (ValueError("CEP002_GITHUB_HTTP_403"), ValueError("invalid JSON"), KeyError("sha")):
            get, sleep = Mock(side_effect=error), Mock()
            with self.assertRaises(type(error)):
                retry_get(get, "/pulls/1", sleep=sleep)
            get.assert_called_once()
            sleep.assert_not_called()

    def test_exact_gateway_errors_retry_same_live_path(self):
        for status in (502, 503, 504):
            with self.subTest(status=status):
                get = Mock(side_effect=[ValueError(f"CEP002_GITHUB_HTTP_{status}"), {"fresh": True}])
                sleep = Mock()
                self.assertEqual(retry_get(get, "/actions/runs/1", sleep=sleep), {"fresh": True})
                self.assertEqual(get.call_count, 2)
                self.assertTrue(all(c.args == ("/actions/runs/1",) for c in get.call_args_list))
                sleep.assert_called_once_with(0.25)

    def test_gateway_exhaustion_propagates_last_error(self):
        err = ValueError("CEP002_GITHUB_HTTP_504")
        get = Mock(side_effect=[ValueError("CEP002_GITHUB_HTTP_502"),
                                ValueError("CEP002_GITHUB_HTTP_503"), err])
        sleep = Mock()
        with self.assertRaises(ValueError) as caught:
            retry_get(get, "/actions/runs/1", sleep=sleep)
        self.assertIs(caught.exception, err)
        self.assertEqual(get.call_count, 3)
        self.assertEqual([c.args[0] for c in sleep.call_args_list], [0.25, 0.5])

    def test_other_status_and_similar_validation_errors_fail_closed(self):
        for error in [ValueError(f"CEP002_GITHUB_HTTP_{n}") for n in (400, 401, 403, 404, 429, 500)] + [
                ValueError("CEP002_GITHUB_HTTP_502 drift"), ValueError("CEP002_GITHUB_HTTP_502", "extra"),
                ValueError([]), ValueError("CEP002_LEDGER_CHANGED")]:
            with self.subTest(error=error):
                get, sleep = Mock(side_effect=error), Mock()
                with self.assertRaises(ValueError) as caught:
                    retry_get(get, "/actions/runs/1", sleep=sleep)
                self.assertIs(caught.exception, error)
                get.assert_called_once()
                sleep.assert_not_called()

    def test_hosted_reader_counts_attempts_and_reads_mutable_path_again(self):
        from tools.mfx_cep002_hosted import BulkCommitRead
        get = Mock(side_effect=[RemoteDisconnected("closed"), {"state": 1}, {"state": 2}])
        reader = BulkCommitRead(get)
        self.assertEqual(reader("/branches/main"), {"state": 1})
        self.assertEqual(reader("/branches/main"), {"state": 2})
        self.assertEqual(reader.calls, 3)
        self.assertEqual(reader.hits, 0)
