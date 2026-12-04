"""Exact pre-optimization P528 reference and canonical byte parity."""
from dataclasses import dataclass, fields, is_dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from enum import Enum, IntEnum
from hashlib import sha256
import json
import unittest
from unittest.mock import patch

from mfx_research import p527_sim_catalog_suite as suite


def reference_canonical(value: object) -> object:
    """Typed canonical SIM input; never serialize unknown object repr."""
    tag = type(value).__module__ + "." + type(value).__qualname__
    if is_dataclass(value) and not isinstance(value, type):
        return [tag, [[f.name, reference_canonical(getattr(value, f.name))] for f in fields(value)]]
    if isinstance(value, Enum):
        return [tag, reference_canonical(value.value)]
    if type(value) is tuple:
        return [tag, [reference_canonical(item) for item in value]]
    if type(value) is datetime:
        return [tag, value.isoformat(), value.fold]
    if type(value) is timedelta:
        return [tag, value.days, value.seconds, value.microseconds]
    if type(value) is Decimal:
        return [tag, str(value)]
    if value is None or type(value) in (str, int, bool):
        return [tag, value]
    raise TypeError("P528_UNSUPPORTED_TYPED_SIM_VALUE:" + tag)



def canonical_bytes(value, canonical):
    return json.dumps(canonical(value), separators=(",", ":"),
                      ensure_ascii=True).encode("utf-8")


class Flavor(Enum):
    TEXT = "α"
    NESTED = (1, True, Decimal("1.00"))


class Number(IntEnum):
    ONE = 1


@dataclass(frozen=True, slots=True)
class Row:
    key: str
    payload: object


@dataclass
class MutableRow:
    value: object


class CanonicalPerformanceTests(unittest.TestCase):
    def test_exact_scalar_and_nested_canonical_bytes_and_fingerprint(self):
        values = (None, False, True, 0, -4, 10**80, "", "α\n\x00", (),
                  Decimal("-0.000"), Decimal("1.00"), Decimal("NaN"),
                  Decimal("Infinity"), datetime(2026, 1, 1, tzinfo=timezone.utc),
                  datetime(2026, 11, 1, fold=1), timedelta(days=-2, microseconds=7),
                  Flavor.TEXT, Flavor.NESTED, Number.ONE,
                  Row("nested", (Row("inner", (True, 2)), Decimal("2.0"))))
        for value in (*values, values):
            old = canonical_bytes(value, reference_canonical)
            self.assertEqual(canonical_bytes(value, suite._canonical), old)
            self.assertEqual(suite._fingerprint(value), sha256(old).hexdigest())

    def test_unsupported_types_and_subclasses_retain_exact_exception(self):
        class IntChild(int):
            pass
        class TupleChild(tuple):
            pass
        for value in (1.2, [], {}, b"x", object(), Row, IntChild(3), TupleChild((1,))):
            with self.assertRaises(TypeError) as old:
                reference_canonical(value)
            with self.assertRaises(TypeError) as new:
                suite._canonical(value)
            self.assertEqual(str(new.exception), str(old.exception))

    def test_mutation_never_reuses_stale_canonical_value(self):
        row = MutableRow(1)
        before = suite._fingerprint(row)
        row.value = 2
        self.assertNotEqual(before, suite._fingerprint(row))
        self.assertEqual(canonical_bytes(row, suite._canonical),
                         canonical_bytes(row, reference_canonical))

    def test_exact_type_tag_changes_and_dataclass_enum_precedence(self):
        row = Row("x", 1)
        old_name = Row.__qualname__
        try:
            Row.__qualname__ = "Renamed"
            self.assertEqual(canonical_bytes(row, suite._canonical),
                             canonical_bytes(row, reference_canonical))
        finally:
            Row.__qualname__ = old_name
        @dataclass
        class Mixed(Enum):
            ITEM = 1
        self.assertEqual(canonical_bytes(Mixed.ITEM, suite._canonical),
                         canonical_bytes(Mixed.ITEM, reference_canonical))

    def test_builtin_paths_avoid_reflection_but_dataclass_still_validated(self):
        with patch.object(suite, "is_dataclass", wraps=is_dataclass) as check:
            value = Row("x", (None, True, 1, Decimal("1.00"), Flavor.TEXT))
            self.assertEqual(canonical_bytes(value, suite._canonical),
                             canonical_bytes(value, reference_canonical))
            self.assertEqual(check.call_count, 2)


if __name__ == "__main__":
    unittest.main()
