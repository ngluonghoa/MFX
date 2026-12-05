"""Experimental canonical byte emitter; not used by the official research path."""
from dataclasses import fields, is_dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from enum import Enum
from hashlib import sha256
import json
from json.encoder import encode_basestring_ascii as quote


def scalar_json(value):
    if type(value) is str:
        return quote(value)
    return json.dumps(value, separators=(",", ":"), ensure_ascii=True)


def canonical_bytes(value):
    """Construct the typed JSON bytes without an intermediate canonical tree."""
    out = []
    add = out.append

    def emit(item):
        kind = type(item)
        if kind is str:
            add('["builtins.str",' + quote(item) + ']')
        elif kind is int:
            add('["builtins.int",' + str(item) + ']')
        elif kind is bool:
            add('["builtins.bool",true]' if item else '["builtins.bool",false]')
        elif item is None:
            add('["builtins.NoneType",null]')
        elif kind is tuple:
            add('["builtins.tuple",[')
            for i, child in enumerate(item):
                if i:
                    add(',')
                emit(child)
            add(']]')
        elif kind is datetime:
            add('["datetime.datetime",' + quote(item.isoformat()) + ',' + str(item.fold) + ']')
        elif kind is timedelta:
            add('["datetime.timedelta",' + str(item.days) + ',' + str(item.seconds) +
                ',' + str(item.microseconds) + ']')
        elif kind is Decimal:
            add('["decimal.Decimal",' + quote(str(item)) + ']')
        else:
            tag = kind.__module__ + "." + kind.__qualname__
            if is_dataclass(item) and not isinstance(item, type):
                add('[' + scalar_json(tag) + ',[')
                for i, field in enumerate(fields(item)):
                    if i:
                        add(',')
                    add('[' + scalar_json(field.name) + ',')
                    emit(getattr(item, field.name))
                    add(']')
                add(']]')
            elif isinstance(item, Enum):
                add('[' + scalar_json(tag) + ',')
                emit(item.value)
                add(']')
            else:
                raise TypeError("P528_UNSUPPORTED_TYPED_SIM_VALUE:" + tag)

    emit(value)
    return "".join(out).encode("utf-8")


def fingerprint(value):
    return sha256(canonical_bytes(value)).hexdigest()
