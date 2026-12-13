"""Exact fixed GET-only guard diagnostics, without widening the read boundary."""
import ast
from pathlib import Path
from unittest import TestCase
from unittest.mock import Mock

from tools.mfx_p970_civil_day_evidence import _safe_failure
from tools.run_mfx_v1_manual_drive_six_tf import GetOnlyDriveSession, MAX_DRIVE_GETS


class P1143Tests(TestCase):
    def test_get_guard_failures_preserve_safe_codes_and_never_delegate(self):
        root = Path(__file__).resolve().parents[1]
        syntax = ast.parse((root / "tools/run_mfx_v1_manual_drive_six_tf.py").read_text())
        guard = next(n for n in syntax.body if isinstance(n, ast.ClassDef)
                     and n.name == "GetOnlyDriveSession")
        codes = {n.exc.args[0].value for n in ast.walk(guard)
                 if isinstance(n, ast.Raise) and isinstance(n.exc, ast.Call)
                 and isinstance(n.exc.func, ast.Name) and n.exc.func.id == "ValueError"
                 and len(n.exc.args) == 1 and isinstance(n.exc.args[0], ast.Constant)}
        self.assertEqual(codes, {
            "MFX_V1_READONLY_INVALID_GET_SESSION",
            "MFX_V1_READONLY_GET_ARGUMENTS_DENIED",
            "MFX_V1_READONLY_GOOGLE_DRIVE_HOST_REQUIRED",
            "MFX_V1_READONLY_DRIVE_LIST_SCOPE_DENIED",
            "MFX_V1_READONLY_LIST_EXTRA_ARGUMENT_DENIED",
            "MFX_V1_READONLY_FILE_SCOPE_DENIED",
            "MFX_V1_READONLY_NON_DRIVE_API_DENIED",
            "MFX_V1_READONLY_GET_REQUEST_LIMIT",
        })
        for code in codes:
            self.assertEqual(_safe_failure(ValueError(code), "ARCHIVE"),
                             "P979_CIVIL_DAY_AUDIT_FAILED_CLOSED:ARCHIVE:" + code)
            self.assertEqual(_safe_failure(ValueError(code + ":private-value"), "ARCHIVE"),
                             "P979_CIVIL_DAY_AUDIT_FAILED_CLOSED:ARCHIVE:UNCLASSIFIED")
        delegate = Mock()
        session = GetOnlyDriveSession(delegate)
        params = {"alt": "media", "supportsAllDrives": "true"}
        cases = (
            (lambda: GetOnlyDriveSession(None), "MFX_V1_READONLY_INVALID_GET_SESSION"),
            (lambda: session.get("https://www.googleapis.com/drive/v3/files", params={}, timeout=0),
             "MFX_V1_READONLY_GET_ARGUMENTS_DENIED"),
            (lambda: session.get("https://example.invalid/private-value", params={}, timeout=1),
             "MFX_V1_READONLY_GOOGLE_DRIVE_HOST_REQUIRED"),
            (lambda: session.get("https://www.googleapis.com/drive/v3/files", params={}, timeout=1),
             "MFX_V1_READONLY_DRIVE_LIST_SCOPE_DENIED"),
            (lambda: session.get("https://www.googleapis.com/drive/v3/files/x", params=params, timeout=1),
             "MFX_V1_READONLY_FILE_SCOPE_DENIED"),
            (lambda: session.get("https://www.googleapis.com/private-value", params={}, timeout=1),
             "MFX_V1_READONLY_NON_DRIVE_API_DENIED"),
        )
        for call, code in cases:
            with self.subTest(code=code):
                with self.assertRaises(ValueError) as caught:
                    call()
                self.assertEqual(_safe_failure(caught.exception, "ARCHIVE"),
                                 "P979_CIVIL_DAY_AUDIT_FAILED_CLOSED:ARCHIVE:" + code)
        self.assertEqual(session.get_count, 0)
        session.get_count = MAX_DRIVE_GETS
        with self.assertRaises(ValueError) as caught:
            session.get("https://www.googleapis.com/drive/v3/files/synthetic-id",
                        params=params, timeout=1)
        self.assertEqual(_safe_failure(caught.exception, "ARCHIVE"),
                         "P979_CIVIL_DAY_AUDIT_FAILED_CLOSED:ARCHIVE:"
                         "MFX_V1_READONLY_GET_REQUEST_LIMIT")
        self.assertEqual(session.get_count, MAX_DRIVE_GETS)
        delegate.get.assert_not_called()
