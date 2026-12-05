import unittest
from tools import mfx_ci_v2_rebalance as r


class RebalanceTests(unittest.TestCase):
    def setUp(self):
        self.groups = {r.MODULE: [f"h{i}" for i in range(20)],
                       **{f"module{i}": [f"x{i}", f"y{i}"] for i in range(10)}}
        self.inventory = [k for v in self.groups.values() for k in v]
        self.weights = dict.fromkeys(self.inventory, 1000)

    def make(self, **kwargs):
        args = dict(inventory=self.inventory, groups=self.groups, timings=self.weights,
                    module_blob=r.MODULE_BLOB, fixture_verified=True)
        return r.plan(**{**args, **kwargs})

    def test_exact_partition_and_module_fixtures(self):
        p = self.make()
        self.assertEqual(sorted(k for ids in p["outer"].values() for k in ids), sorted(self.inventory))
        self.assertEqual(len(p["outer"]), 4)
        self.assertEqual(len(p["lanes"]), 5)
        self.assertTrue(set(self.groups[r.MODULE]) <= set(p["outer"]["0"]))
        for m, ids in self.groups.items():
            if m != r.MODULE:
                self.assertTrue(any(set(ids) <= set(keys) for keys in p["lanes"].values()))
        self.assertEqual(p, self.make())
        self.assertFalse(p["dispatch_authority"])

    def test_refuse_unverified_fixture_and_stale_weight(self):
        for opts, reason in (({"fixture_verified": 1}, "FIXTURE_GUARD"),
                             ({"module_blob": "bad"}, "FIXTURE_GUARD"),
                             ({"timings": {}}, "WEIGHTS"),
                             ({"inventory": self.inventory + [self.inventory[0]]}, "INVENTORY")):
            with self.assertRaisesRegex(ValueError, reason):
                self.make(**opts)

    def test_penalty_is_explicit_and_bounded(self):
        for penalty in (True, 9999, 20001):
            with self.assertRaisesRegex(ValueError, "PENALTY"):
                self.make(inner_penalty_bps=penalty)
        self.assertEqual(self.make(inner_penalty_bps=12000)["inner_penalty_bps"], 12000)

    def test_history_rejects_wrong_version_and_zip(self):
        from tempfile import TemporaryDirectory
        from pathlib import Path
        with TemporaryDirectory() as d:
            with self.assertRaisesRegex(ValueError, "VERSION"):
                r.read_history(d, "3.13")
            Path(d, "mfx-v2-baseline-311-0.zip").write_bytes(b"bad")
            with self.assertRaisesRegex(ValueError, "ZIP_PIN"):
                r.read_history(d, "3.11")
