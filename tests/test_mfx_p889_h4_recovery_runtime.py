"""P889 hermetic runtime authority and manual workflow regression."""
from contextlib import redirect_stdout
from io import StringIO
import os
from pathlib import Path
import unittest
from unittest.mock import Mock, patch

from tools import run_mfx_p889_h4_orphan_recovery as runtime

ENV = {
    "MFX_REAL_CACHE_ENABLED": "true",
    "MFX_V2_BATCH_CACHE_ACCEPTED": "true",
    "MFX_NATIVE_HTF_DRIVE_WRITE_ACCEPTED": "true",
    "GITHUB_REPOSITORY": "ngluonghoa/MFX",
    "GITHUB_EVENT_NAME": "workflow_dispatch",
    "GITHUB_REF": "refs/heads/main",
    "GITHUB_ACTOR": "ngluonghoa",
    "GITHUB_TRIGGERING_ACTOR": "ngluonghoa",
    "GITHUB_RUN_ATTEMPT": "1",
    "MFX_P889_CONFIRMATION": runtime.CONFIRMATION,
    "MFX_P889_FINGERPRINT": runtime.INCIDENT_FINGERPRINT,
}


class P889Tests(unittest.TestCase):
    def test_p889_every_gate_required_before_oauth(self) -> None:
        for key in ENV:
            with self.subTest(key=key), patch.dict(
                os.environ, {**ENV, key: "wrong"}, clear=True
            ), patch.object(runtime, "_drive_auth_info") as auth:
                with self.assertRaisesRegex(ValueError, "P889_EXACT_MANUAL"):
                    runtime.main()
                auth.assert_not_called()

    def test_p889_exact_invocation_and_no_retry(self) -> None:
        with patch.dict(os.environ, ENV, clear=True), patch.object(
            runtime, "_drive_auth_info", return_value={}
        ), patch.object(runtime, "_require_oauth_cache_folders"), patch.object(
            runtime, "_single_post_session"
        ), patch.object(runtime, "PrivateNativeDriveStore") as store, patch.object(
            runtime, "recover_exact_incident", return_value={"source_admitted": False}
        ) as recover, redirect_stdout(StringIO()) as out:
            runtime.main()
            store.assert_called_once()
            self.assertEqual(store.call_args.kwargs,
                             {"symbol": "EUR/USD", "interval": "4h"})
            recover.assert_called_once()
            self.assertEqual(recover.call_args.kwargs["confirmation"], runtime.CONFIRMATION)
            self.assertEqual(recover.call_args.kwargs["approved_fingerprint"],
                             runtime.INCIDENT_FINGERPRINT)
            self.assertIn("MFX_P889_H4_RECOVERY", out.getvalue())
            recover.reset_mock()
            recover.side_effect = OSError("ambiguous")
            with self.assertRaises(OSError):
                runtime.main()
            recover.assert_called_once()

    def test_p889_manual_only_shared_lock_and_no_provider_key(self) -> None:
        text = (Path(__file__).resolve().parents[1] / ".github/workflows/"
                "mfx-p889-h4-orphan-recovery.yml").read_text(encoding="utf-8")
        self.assertIn("workflow_dispatch:", text)
        self.assertNotIn("\n  schedule:", text)
        self.assertNotIn("\n  push:", text)
        self.assertNotIn("TWELVE_DATA_API_KEY", text)
        self.assertIn("group: mfx-twelvedata-private-cache", text)
        self.assertIn("queue: max", text)
        self.assertIn("github.run_attempt == 1", text)
        self.assertIn("github.triggering_actor == 'ngluonghoa'", text)
        self.assertIn(runtime.INCIDENT_FINGERPRINT, text)
        self.assertIn(runtime.CONFIRMATION, text)
        self.assertIn("max_refresh_attempts=0", Path(runtime.__file__).read_text())

    def test_p889_transport_denies_second_post_and_redirect(self) -> None:
        session = Mock()
        session.post.side_effect = OSError("ambiguous")
        transport = runtime._SinglePostTransport(session)
        with self.assertRaises(OSError):
            transport.post("https://example.invalid")
        with self.assertRaisesRegex(ValueError, "P889_SECOND_POST"):
            transport.post("https://example.invalid")
        session.post.assert_called_once_with("https://example.invalid",
                                             allow_redirects=False)
        session = Mock()
        session.post.return_value.is_redirect = True
        transport = runtime._SinglePostTransport(session)
        with self.assertRaisesRegex(ValueError, "P889_REDIRECTED"):
            transport.post("https://example.invalid")
        with self.assertRaisesRegex(ValueError, "P889_SECOND_POST"):
            transport.post("https://example.invalid")
        session.post.assert_called_once()
