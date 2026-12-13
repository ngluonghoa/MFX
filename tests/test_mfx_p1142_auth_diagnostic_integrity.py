"""Fixed, redacted authentication diagnostics for the existing read-only audit."""
import os
from unittest import TestCase
from unittest.mock import patch

from tools.mfx_p970_civil_day_evidence import _safe_failure
from tools.run_a04_p45_cloud_twelve_data_cache import (
    _drive_auth_info, _require_env, _require_oauth_cache_folders,
)


class P1142Tests(TestCase):
    def test_auth_configuration_failures_keep_exact_safe_codes_without_values(self):
        cases = (
            ({}, _drive_auth_info,
             "P045_MISSING_PRIVATE_CLOUD_CONFIGURATION:MFX_GDRIVE_SERVICE_ACCOUNT_JSON"),
            ({"MFX_GDRIVE_OAUTH_CLIENT_ID": "private-value"}, _drive_auth_info,
             "P045_INCOMPLETE_GMAIL_OAUTH_TRIO"),
            ({"MFX_GDRIVE_SERVICE_ACCOUNT_JSON": "private-invalid-json"}, _drive_auth_info,
             "P045_SERVICE_ACCOUNT_JSON_REQUIRED"),
            ({"MFX_GDRIVE_SERVICE_ACCOUNT_JSON": '{"type":"private-value"}'}, _drive_auth_info,
             "P045_INVALID_GDRIVE_SERVICE_ACCOUNT"),
            ({}, lambda: _require_oauth_cache_folders({"type": "authorized_user"}),
             "P045_OAUTH_APP_CREATED_FOLDER_ID_REQUIRED:MFX_CACHE_CHUNK_FOLDER_ID"),
            ({"MFX_CACHE_CHUNK_FOLDER_ID": "synthetic-folder-id"},
             lambda: _require_oauth_cache_folders({"type": "authorized_user"}),
             "P045_OAUTH_APP_CREATED_FOLDER_ID_REQUIRED:MFX_CACHE_MANIFEST_FOLDER_ID"),
        )
        for env, call, code in cases:
            with self.subTest(code=code), patch.dict(os.environ, env, clear=True):
                with self.assertRaises(ValueError) as caught:
                    call()
                self.assertEqual(_safe_failure(caught.exception, "AUTH"),
                                 "P979_CIVIL_DAY_AUDIT_FAILED_CLOSED:AUTH:" + code)
        for key in ("MFX_GDRIVE_OAUTH_CLIENT_ID", "MFX_GDRIVE_OAUTH_CLIENT_SECRET",
                    "MFX_GDRIVE_OAUTH_REFRESH_TOKEN"):
            with self.subTest(key=key), patch.dict(os.environ, {}, clear=True):
                with self.assertRaises(ValueError) as caught:
                    _require_env(key)
                self.assertEqual(_safe_failure(caught.exception, "AUTH"),
                                 "P979_CIVIL_DAY_AUDIT_FAILED_CLOSED:AUTH:"
                                 "P045_MISSING_PRIVATE_CLOUD_CONFIGURATION:" + key)
        self.assertEqual(_safe_failure(ValueError("P045_UNSUPPORTED_DRIVE_AUTH_KIND"), "AUTH"),
                         "P979_CIVIL_DAY_AUDIT_FAILED_CLOSED:AUTH:P045_UNSUPPORTED_DRIVE_AUTH_KIND")
        for unsafe in ("P045_MISSING_PRIVATE_CLOUD_CONFIGURATION:private-value",
                       "P045_MISSING_PRIVATE_CLOUD_CONFIGURATION:MFX_TWELVE_DATA_API_KEY",
                       "P045_OAUTH_APP_CREATED_FOLDER_ID_REQUIRED:private-value",
                       "P045_INCOMPLETE_GMAIL_OAUTH_TRIO:private-value"):
            self.assertEqual(_safe_failure(ValueError(unsafe), "AUTH"),
                             "P979_CIVIL_DAY_AUDIT_FAILED_CLOSED:AUTH:UNCLASSIFIED")
