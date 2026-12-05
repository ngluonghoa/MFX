"""Exact byte/error parity for the measured research fingerprint integration."""
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from enum import Enum, IntEnum
from hashlib import sha256
import json
import random
import unittest

from mfx_research import p527_sim_catalog_suite as suite


class Flavor(Enum):
    TEXT = "α"
    NESTED = (1, True, Decimal("1.00"))


class Number(IntEnum):
    ONE = 1


@dataclass
class Row:
    key: str
    payload: object


def reference(value):
    return json.dumps(suite._canonical(value), separators=(",", ":"), ensure_ascii=True).encode("utf-8")


class CanonicalStreamTests(unittest.TestCase):
    def assert_bytes(self, value):
        expected = reference(value)
        self.assertEqual(suite._canonical_bytes(value), expected)
        self.assertEqual(suite._fingerprint(value), sha256(expected).hexdigest())

    def test_exact_scalars_nested_enums_and_special_strings(self):
        values = (None, False, True, 0, -4, 10**80, "", "α\n\x00\ud800",
                  (), Decimal("-0.000"), Decimal("1.00"), Decimal("NaN"),
                  Decimal("Infinity"), datetime(2026, 1, 1, tzinfo=timezone.utc),
                  datetime(2026, 11, 1, fold=1), timedelta(days=-2, microseconds=7),
                  Flavor.TEXT, Flavor.NESTED, Number.ONE,
                  Row("nested", (Row("inner", (True, 2)), Decimal("2.0"))))
        for value in (*values, values):
            self.assert_bytes(value)

    def test_seeded_nested_byte_differential(self):
        rng = random.Random(686)
        leaves = (None, True, False, 7, -11, "a\tβ", Decimal("1.200"), Flavor.NESTED)
        def build(depth):
            if not depth or rng.randrange(3) == 0:
                return rng.choice(leaves)
            if rng.randrange(2):
                return Row(str(rng.randrange(100)), build(depth - 1))
            return tuple(build(depth - 1) for _ in range(rng.randrange(4)))
        for _ in range(200):
            self.assert_bytes(build(5))

    def test_dynamic_value_and_tag_no_cache(self):
        row = Row("x", 1)
        before = suite._fingerprint(row)
        row.payload = 2
        self.assertNotEqual(before, suite._fingerprint(row))
        old = Row.__qualname__
        try:
            Row.__qualname__ = "Renamed"
            self.assert_bytes(row)
        finally:
            Row.__qualname__ = old
        @dataclass
        class Mixed(Enum):
            ITEM = 1
        self.assert_bytes(Mixed.ITEM)

    def test_reject_unsupported_and_subclasses(self):
        class IntChild(int):
            pass
        class TupleChild(tuple):
            pass
        for value in (1.2, [], {}, b"x", object(), Row, IntChild(3), TupleChild((1,)), Row("x", [])):
            with self.assertRaises(TypeError) as old:
                reference(value)
            with self.assertRaises(TypeError) as new:
                suite._canonical_bytes(value)
            self.assertEqual(str(old.exception), str(new.exception))
            with self.assertRaises(TypeError) as actual:
                suite._fingerprint(value)
            self.assertEqual(str(old.exception), str(actual.exception))
