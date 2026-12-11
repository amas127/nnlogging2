from types import SimpleNamespace
from typing import NamedTuple

import pytest

import statelog._typings as tp
from statelog.series_library._series_id import (
    NOTAG,
    ATag,
    SeriesId,
    coerce_series_id,
    is_series_id,
)


class _NamedTupleWithExtra(NamedTuple):
    name: str
    tags: list[str]
    extra: int


class _NoGetMapping(tp.Mapping):
    def __init__(self, **fields: object) -> None:
        self._fields = fields

    def __getitem__(self, key: str) -> object:
        return self._fields[key]

    def __iter__(self):
        return iter(self._fields)

    def __len__(self) -> int:
        return len(self._fields)

    def get(self, key, default=None):
        raise AttributeError("`.get` must not be used")


class _RaisingTags:
    name = "loss"

    @property
    def tags(self):
        raise AttributeError("tags unavailable")


class _RaisingName:
    @property
    def name(self):
        raise AttributeError("name unavailable")


@pytest.mark.parametrize(
    ("obj", "expected"),
    [
        pytest.param("loss", SeriesId("loss", None), id="str"),
        pytest.param(
            type("Name", (str,), {})("loss"),
            SeriesId("loss", None),
            id="str-subclass",
        ),
        pytest.param(
            ("loss", ["acc"]), SeriesId("loss", ["acc"]), id="tuple-anonymous"
        ),
        pytest.param(
            ["loss", ["acc"]], SeriesId("loss", ["acc"]), id="two-element-list"
        ),
        pytest.param({"name": "loss"}, SeriesId("loss", None), id="mapping"),
        pytest.param(
            {"name": "loss", "unrelated": 1},
            SeriesId("loss", None),
            id="mapping-ignores-unrelated",
        ),
        pytest.param(
            _NoGetMapping(name="loss", tags=["acc"]),
            SeriesId("loss", ["acc"]),
            id="mapping-no-get-with-tags",
        ),
        pytest.param(
            _NoGetMapping(name="loss"),
            SeriesId("loss", None),
            id="mapping-no-get-bare",
        ),
        pytest.param(
            SimpleNamespace(name="loss", tags=["acc"]),
            SeriesId("loss", ["acc"]),
            id="object-tags",
        ),
        pytest.param(
            SimpleNamespace(name="loss"),
            SeriesId("loss", None),
            id="object-bare",
        ),
        pytest.param(_RaisingTags(), SeriesId("loss", None), id="raising-tags"),
        pytest.param(
            _NamedTupleWithExtra("loss", ["acc"], 0),
            SeriesId("loss", ["acc"]),
            id="namedtuple-extra-fields",
        ),
    ],
)
def test_coercion(obj: object, expected):
    assert coerce_series_id(obj) == expected  # type: ignore[bad-argument-type]


def test_untagged_spellings_collapse_to_one_identity():
    spellings = [
        "loss",
        SeriesId("loss", None),
        ("loss", NOTAG),
        ("loss", []),
        {"name": "loss"},
        {"name": "loss", "tags": None},
    ]
    assert len({coerce_series_id(s) for s in spellings}) == 1  # type: ignore[arg-type]


def test_existing_series_id_and_subclass_handling():
    sid = SeriesId("loss", ["acc"])
    assert coerce_series_id(sid) is sid

    class SubId(SeriesId):  # type: ignore[invalid-inheritance]
        pass

    sub = SubId("loss", ["acc"])
    assert is_series_id(sub) is False
    coerced = coerce_series_id(sub)
    assert type(coerced) is SeriesId
    assert (coerced.name, coerced.tags) == (sub.name, sub.tags)


def test_precompiled_tags_pass_through():
    tags = frozenset({ATag(None, "loss")})
    for obj in (
        ("loss", tags),
        {"name": "loss", "tags": tags},
        SimpleNamespace(name="loss", tags=tags),
    ):
        assert coerce_series_id(obj).tags is tags  # type: ignore[bad-argument-type]


@pytest.mark.parametrize(
    ("value", "match"),
    [
        pytest.param((123, ["acc"]), "name like object", id="tuple-bad-name"),
        pytest.param({"name": 123}, "name like object", id="mapping-bad-name"),
        pytest.param(
            SimpleNamespace(name=123), "name like object", id="object-bad-name"
        ),
        pytest.param(
            ("loss", "acc"), "Expected tags like object", id="bare-string-tags"
        ),
        pytest.param(
            {"name": "loss", "tags": 123},
            "Expected tags like object",
            id="mapping-bad-tags",
        ),
        pytest.param(
            SimpleNamespace(name="loss", tags=123),
            "Expected tags like object",
            id="object-bad-tags",
        ),
        pytest.param(b"loss", "Expected SeriesId like object", id="bytes"),
        pytest.param([], "Expected SeriesId like object", id="empty-list"),
        pytest.param(
            ("loss",), "Expected SeriesId like object", id="one-element-tuple"
        ),
        pytest.param(
            {"tags": ["acc"]},
            "Expected SeriesId like object",
            id="mapping-without-name",
        ),
        pytest.param(
            _NoGetMapping(),
            "Expected SeriesId like object",
            id="empty-no-get-mapping",
        ),
        pytest.param(
            _RaisingName(), "Expected SeriesId like object", id="raising-name"
        ),
        pytest.param(123, "123", id="error-mentions-value"),
    ],
)
def test_coerce_series_id_raises_typeerror(value, match):
    with pytest.raises(TypeError, match=match):
        coerce_series_id(value)  # type: ignore[bad-argument-type]
