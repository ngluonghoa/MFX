"""Upstream archive failure taxonomy is complete, fixed, and redacted."""
import ast
import re
from pathlib import Path
from unittest import TestCase

from tools.mfx_p970_civil_day_evidence import _DIAGNOSTIC_CODES, _safe_failure


class P1141Tests(TestCase):
    def test_upstream_archive_stage_codes_are_exact_and_never_echo_payloads(self):
        root = Path(__file__).resolve().parents[1] / "tools"
        counts = {
            "mfx_private_observed_replay_drive": 13,
            "mfx_p901_m5_full_evidence": 33,
            "mfx_p910_full_m5_readiness": 11,
            "mfx_p920_full_h4_readiness": 33,
            "mfx_p890_d1_live_evidence": 4,
            "mfx_p940_full_d1_joint": 21,
        }
        for module, count in counts.items():
            syntax = ast.parse((root / (module + ".py")).read_text(encoding="utf-8"))
            codes = {
                node.exc.args[0].value for node in ast.walk(syntax)
                if isinstance(node, ast.Raise) and isinstance(node.exc, ast.Call)
                and isinstance(node.exc.func, ast.Name)
                and node.exc.func.id in ("ValueError", "RuntimeError")
                and len(node.exc.args) == 1
                and isinstance(node.exc.args[0], ast.Constant)
                and isinstance(node.exc.args[0].value, str)
                and re.fullmatch(r"P\d+_[A-Z0-9_]+", node.exc.args[0].value)
            }
            self.assertEqual(len(codes), count, module)
            self.assertLessEqual(codes, _DIAGNOSTIC_CODES)
            for code in codes:
                self.assertEqual(_safe_failure(ValueError(code), "ARCHIVE"),
                                 "P979_CIVIL_DAY_AUDIT_FAILED_CLOSED:ARCHIVE:" + code)
                self.assertEqual(_safe_failure(ValueError(code + ":private"), "ARCHIVE"),
                                 "P979_CIVIL_DAY_AUDIT_FAILED_CLOSED:ARCHIVE:UNCLASSIFIED")

        from tools.mfx_private_observed_replay_drive import _clock
        from tools.mfx_p910_full_m5_readiness import seed_states
        from tools.mfx_p920_full_h4_readiness import H4MetadataStore
        cases = (
            (lambda: _clock("private"), "METADATA", "P221_DRIVE_UTC_TIMESTAMP_REQUIRED"),
            (lambda: seed_states((), width=0), "M5_VALIDATION", "P913_PINNED_SEED_WIDTH_REQUIRED"),
            (lambda: H4MetadataStore(None, {}), "H4_ARCHIVE", "P920_H4_SCOPE"),
        )
        for call, stage, code in cases:
            with self.subTest(stage=stage):
                try:
                    call()
                except ValueError as exc:
                    self.assertEqual(_safe_failure(exc, "ARCHIVE"),
                                     f"P979_CIVIL_DAY_AUDIT_FAILED_CLOSED:{stage}:{code}")
                else:
                    self.fail("expected fail-closed error")
