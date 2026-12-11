"""Contract of the small runtime type predicates in `statelog._helpers`."""

from collections import UserDict
from types import MappingProxyType

import pytest

from statelog._helpers import (
    all_elements_are,
    check_mapping,
    check_true_collection,
    is_floatlike,
    is_mapping,
    is_style,
    is_true_collection,
    is_true_sequence,
    typeis_floatlike,
    typeis_mapping,
    typeis_true_collection,
    typeis_true_sequence,
    typename,
)


class _StrSub(str):
    pass


def _rows(pred, accepted, rejected):
    """Build `(pred, obj, expected)` rows, id'd by predicate and type name."""
    name = pred.__name__.replace("_", "-")
    return [
        pytest.param(pred, obj, want, id=f"{name}-{verb}-{_tname(obj)}")
        for want, verb, group in (
            (True, "accepts", accepted),
            (False, "rejects", rejected),
        )
        for obj in group
    ]


def _tname(obj):
    return (obj if isinstance(obj, type) else type(obj)).__name__.lower()


_GEN = (v for v in [1])
_ROWS = [
    *_rows(
        is_true_collection,
        [[1], (1,), {1}, frozenset({1}), range(1)],
        ["s", b"b", memoryview(b"b"), {"a": 1}, MappingProxyType({}), _GEN, 1],
    ),
    *_rows(
        is_true_sequence,
        [[1], (1,), range(1)],
        [{1}, {"a": 1}, _GEN, "s", b"b"],
    ),
    *_rows(
        is_mapping,
        [{}, MappingProxyType({}), UserDict()],
        [[], (), set(), "", 1],
    ),
    *_rows(is_floatlike, [1, 1.5], ["1", None]),
    *_rows(is_style, ["%", "{", "$"], ["", _StrSub("%"), None, [], {}, set()]),
    *_rows(typeis_true_collection, [list, range], [str, dict]),
    *_rows(typeis_true_sequence, [list, tuple], [set, str]),
    *_rows(typeis_mapping, [dict, MappingProxyType], [list]),
    *_rows(typeis_floatlike, [int, float], [str]),
]


@pytest.mark.parametrize(("pred", "obj", "expected"), _ROWS)
def test_predicates(pred, obj, expected):
    assert pred(obj) is expected


@pytest.mark.parametrize(
    "candidate", [pytest.param("!", id="bang"), pytest.param("{}", id="braces")]
)
def test_is_style_rejects_unknown_strings(candidate):
    assert is_style(candidate) is False


_CC, _CM, _AE = check_true_collection, check_mapping, all_elements_are
_MP = MappingProxyType({})
_ELEMENT_CASES = {  # id: (checker, args, kwargs, expected)
    "collection-match": (_CC, ([1, 2], int), {}, True),
    "collection-mismatch": (_CC, ([1, "a"], int), {}, False),
    "collection-non-collection": (_CC, ("str", str), {}, False),
    "mapping-key-match": (_CM, ({1: "a"},), {"kt": int}, True),
    "mapping-key-mismatch": (_CM, ({1: "a", "b": 2},), {"kt": int}, False),
    "mapping-value-match": (_CM, ({1: "a"},), {"vt": str}, True),
    "mapping-value-mismatch": (_CM, ({1: "a", 2: 2},), {"vt": str}, False),
    "mapping-both-match": (_CM, ({1: "a"},), {"kt": int, "vt": str}, True),
    "mapping-both-mismatch": (_CM, ({1: "a"},), {"kt": str, "vt": str}, False),
    "mapping-empty-passes": (_CM, ({},), {"kt": int, "vt": str}, True),
    "mapping-non-mapping": (_CM, ([],), {"kt": int}, False),
    "all-elements-mapping-kind": (_AE, ([{"a": 1}, _MP], dict), {}, True),
    "all-elements-mapping-mismatch": (_AE, ([{"a": 1}, [1]], dict), {}, False),
    "all-elements-mismatch": (_AE, ([1, "two"], int), {}, False),
    # The element check is `all(...)`, so an empty collection passes.
    "collection-empty-passes": (_CC, (range(0), str), {}, True),
    "all-elements-empty-passes": (_AE, (range(0), str), {}, True),
}


@pytest.mark.parametrize(
    ("checker", "args", "kwargs", "expected"),
    [pytest.param(*row, id=key) for key, row in _ELEMENT_CASES.items()],
)
def test_element_checks(checker, args, kwargs, expected):
    assert checker(*args, **kwargs) is expected


class _Subclass:
    pass


@pytest.mark.parametrize(
    ("obj", "expected"),
    [
        pytest.param(int, "int", id="builtin-class"),
        pytest.param(1, "int", id="builtin-instance"),
        pytest.param(None, "NoneType", id="none"),
        pytest.param(_Subclass, "_Subclass", id="custom-class"),
        pytest.param(_Subclass(), "_Subclass", id="custom-instance"),
    ],
)
def test_typename(obj, expected):
    assert typename(obj) == expected
