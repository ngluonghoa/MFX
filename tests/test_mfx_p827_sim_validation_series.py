"""Regressions for ordered synthetic Validation series evidence."""
import unittest
from unittest.mock import patch

from mfx_research import p827_sim_validation_series as series
from mfx_research.unified_modes import MfxMode

ARGS = (None,) * 14


class TestValidationSeries(unittest.TestCase):
    def test_p827_exact_bounded_inventory_and_validation_only(self):
        mode = MfxMode.VALIDATION
        series._inventory(mode, (b"a", b"b"), (ARGS, ARGS))
        for artifacts, args in (((b"a",), (ARGS,)), ((b"a", b"b"), (ARGS,)),
                                ([b"a", b"b"], (ARGS, ARGS)),
                                ((b"a", bytearray(b"b")), (ARGS, ARGS)),
                                ((b"a", b""), (ARGS, ARGS)),
                                ((b"a", b"b"*16385), (ARGS, ARGS)),
                                ((b"a",)*9, (ARGS,)*9),
                                ((b"a", b"b"), (ARGS, ()))):
            with self.subTest(artifacts=type(artifacts)), self.assertRaisesRegex(ValueError, "P827"):
                series._inventory(mode, artifacts, args)
        with self.assertRaises(ValueError):
            series._inventory(MfxMode.RESEARCH, (b"a", b"b"), (ARGS, ARGS))


    def test_p828_each_position_is_rebuilt_even_for_repeated_bytes(self):
        mode = MfxMode.VALIDATION
        with patch.object(series, "_verified_run", side_effect=("one", "two", "three")) as verify, patch.object(
                series, "_manifest", side_effect=({"i": 1}, {"i": 2}, {"i": 3})):
            result = series._rebuild_series(mode, (b"a", b"b", b"a"), (ARGS, ARGS, ARGS))
        self.assertEqual(result, (("one", {"i": 1}), ("two", {"i": 2}), ("three", {"i": 3})))
        self.assertEqual([c.args for c in verify.call_args_list],
                         [(mode, b"a", ARGS), (mode, b"b", ARGS), (mode, b"a", ARGS)])


    def test_p829_nodes_bind_exact_order_scope_and_artifact_bytes(self):
        from hashlib import sha256
        args = (ARGS, ARGS)
        manifests = ((None, {"digests": {"integrated": "a"}, "key_count": 1}),
                     (None, {"digests": {"integrated": "b"}, "key_count": 2}))
        with patch.object(series, "_run_scope", side_effect=({"window": "first"}, {"window": "second"})):
            nodes = series._nodes((b"a", b"b"), args, manifests)
        self.assertEqual(nodes[1], {"position": 1, "artifact_sha256": sha256(b"b").hexdigest(),
                                    "digests": {"integrated": "b"}, "scope": {"window": "second"},
                                    "key_count": 2})
        with self.assertRaisesRegex(ValueError, "P829"):
            series._nodes((b"a",), args, manifests)


    def test_p830_nonadjacent_recurrence_not_independent_samples(self):
        nodes = tuple({"position": i, "artifact_sha256": d} for i, d in enumerate(("a", "b", "a", "a")))
        result = series._recurrences(nodes)
        self.assertEqual(result["distinct_artifacts"], 2)
        self.assertEqual(result["repeated_positions"], 2)
        self.assertEqual(result["repeated_artifacts"], ({"sha256": "a", "positions": (0, 2, 3)},))
        self.assertEqual(result["interpretation"], "DISTINCT_ARTIFACTS_NOT_INDEPENDENT_SAMPLES")
