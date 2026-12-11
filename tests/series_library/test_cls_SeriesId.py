import copy
import dataclasses
import operator
import pickle
from collections import OrderedDict
from collections.abc import Collection, Iterator, Mapping
from types import MappingProxyType

import pytest

import statelog._typings as tp
from statelog.series_library._series_id import NOTAG, ATag, SeriesId


class _OneShotCollection[E](Collection[E]):
    def __init__(self, vals: Collection[E]) -> None:
        self._vals = tuple(vals)
        self._it = iter(self._vals)

    def __contains__(self, val: object, /) -> bool:
        return val in self._vals

    def __iter__(self) -> Iterator[E]:
        return self._it

    def __len__(self) -> int:
        return len(self._vals)


class _OneShotMapping[K, V](Mapping[K, V]):
    def __init__(self, items: Mapping[K, V]) -> None:
        self._items = dict(items)
        self._it = iter(self._items)

    def __getitem__(self, key: K, /) -> V:
        return self._items[key]

    def __iter__(self) -> Iterator[K]:
        return self._it

    def __len__(self) -> int:
        return len(self._items)


@pytest.mark.parametrize(
    "tags", [pytest.param(None, id="none"), pytest.param(NOTAG, id="notag")]
)
def test_construction_without_tags(tags):
    assert SeriesId("loss", tags).tags is NOTAG


def test_construction_requires_the_tags_argument():
    with pytest.raises(TypeError):
        SeriesId("loss")  # type: ignore[call-arg]


def test_subclasses_are_stored_unchanged():
    name = type("Name", (str,), {})("loss")
    val = type("Val", (str,), {})("acc")
    dim = type("Dim", (str,), {})("split")
    assert SeriesId(name, None).name is name
    anon_tags = SeriesId("loss", [val]).tags
    named_tags = SeriesId("loss", {dim: "train"}).tags
    assert anon_tags is not NOTAG and named_tags is not NOTAG
    (anon,) = anon_tags
    (named,) = named_tags
    assert anon.val is val
    assert named.dim is dim
    assert SeriesId("loss", {dim: "train"}) == SeriesId(
        "loss", {"split": "train"}
    )
    assert hash(SeriesId("loss", {dim: "train"})) == hash(
        SeriesId("loss", {"split": "train"})
    )


@pytest.mark.parametrize(
    ("make_sid", "equal_to_plain"),
    [
        pytest.param(
            lambda: SeriesId(
                type("Hostile", (str,), {"__hash__": object.__hash__})("loss"),
                ["acc"],
            ),
            True,
            id="hostile-name",
        ),
        pytest.param(
            lambda: SeriesId(
                "loss",
                type(
                    "HostileTags", (frozenset,), {"__hash__": object.__hash__}
                )({ATag(None, "acc")}),
            ),
            True,
            id="hostile-frozenset",
        ),
        pytest.param(
            lambda: SeriesId(
                "loss",
                [
                    type("HostileVal", (str,), {"__hash__": object.__hash__})(
                        "acc"
                    )
                ],
            ),
            False,
            id="hostile-tag-element",
        ),
    ],
)
def test_hostile_hash_subclasses_are_stored_unchanged(make_sid, equal_to_plain):
    # ADR-0005: a caller subclass that breaks str/frozenset hashing keeps its hash.
    sid = make_sid()
    plain = SeriesId("loss", ["acc"])
    assert (sid == plain) is equal_to_plain
    assert hash(sid) != hash(plain)
    assert len({sid: 1, plain: 2}) == 2


@pytest.mark.parametrize(
    ("tags", "expected"),
    [
        pytest.param(
            ["acc"], frozenset({ATag(None, "acc")}), id="anonymous-list"
        ),
        pytest.param(
            frozenset({"acc"}),
            frozenset({ATag(None, "acc")}),
            id="anonymous-frozenset",
        ),
        pytest.param(
            ("loss", "acc"),
            frozenset({ATag(None, "loss"), ATag(None, "acc")}),
            id="two-string-sequence",
        ),
        pytest.param(
            ["acc", "acc"],
            frozenset({ATag(None, "acc")}),
            id="duplicate-anonymous",
        ),
        pytest.param(
            [""], frozenset({ATag(None, "")}), id="anonymous-empty-value"
        ),
        pytest.param(
            tp.ImmutableMapping({"split": "train"}),
            frozenset({ATag("split", "train")}),
            id="named-immutable",
        ),
        pytest.param({"": "acc"}, frozenset({ATag("", "acc")}), id="empty-dim"),
        pytest.param(
            {"split": ""},
            frozenset({ATag("split", "")}),
            id="named-empty-value",
        ),
        pytest.param(
            {"a": "x", "b": "x"},
            frozenset({ATag("a", "x"), ATag("b", "x")}),
            id="named-shared-value",
        ),
        pytest.param(
            (["acc"], {"split": "train"}),
            frozenset({ATag(None, "acc"), ATag("split", "train")}),
            id="anonymous-and-named",
        ),
        pytest.param(
            (["loss", "acc"], {"split": "train", "fold": "0"}),
            frozenset({
                ATag(None, "loss"),
                ATag(None, "acc"),
                ATag("split", "train"),
                ATag("fold", "0"),
            }),
            id="both-sides-multiple",
        ),
        pytest.param(
            ([], {"split": "train"}),
            frozenset({ATag("split", "train")}),
            id="empty-anonymous-side",
        ),
        pytest.param(
            (["acc"], {}), frozenset({ATag(None, "acc")}), id="empty-named-side"
        ),
        pytest.param(
            (["train"], {"split": "train"}),
            frozenset({ATag(None, "train"), ATag("split", "train")}),
            id="shared-value-across-sides",
        ),
        pytest.param([], NOTAG, id="empty-list"),
        pytest.param(range(0), NOTAG, id="empty-range"),
        pytest.param(frozenset(), NOTAG, id="empty-frozenset"),
        pytest.param(
            (
                ["loss", "loss", "", type("Val", (str,), {})("acc")],
                MappingProxyType({"split": "train", "": "", "fold": "0"}),
            ),
            frozenset({
                ATag(None, "loss"),
                ATag(None, ""),
                ATag(None, "acc"),
                ATag("split", "train"),
                ATag("", ""),
                ATag("fold", "0"),
            }),
            id="complex",
        ),
        pytest.param(
            (["  Acc  "], {"Phase": "  Train  "}),
            frozenset({ATag(None, "  Acc  "), ATag("Phase", "  Train  ")}),
            id="keep-cases-and-whitespaces",
        ),
        pytest.param(
            _OneShotCollection(["loss", "acc"]),
            frozenset({ATag(None, "loss"), ATag(None, "acc")}),
            id="one-shot-collection",
        ),
        pytest.param(
            _OneShotMapping({"split": "train", "phase": "eval"}),
            frozenset({ATag("split", "train"), ATag("phase", "eval")}),
            id="one-shot-mapping",
        ),
        pytest.param(
            (_OneShotCollection(["acc"]), _OneShotMapping({"split": "train"})),
            frozenset({ATag(None, "acc"), ATag("split", "train")}),
            id="one-shot-pair",
        ),
        pytest.param(_OneShotCollection([]), NOTAG, id="empty-one-shot-coll"),
        pytest.param(_OneShotMapping({}), NOTAG, id="empty-one-shot-map"),
    ],
)
def test_tags_match_expected(tags, expected):
    assert SeriesId("loss", tags).tags == expected


def test_many_and_structural_tags_compile():
    anons = [f"a{i}" for i in range(16)] + ["a0"]
    nameds = {f"d{i}": f"v{i}" for i in range(16)}
    expected = frozenset(
        [ATag(None, f"a{i}") for i in range(16)]
        + [ATag(f"d{i}", f"v{i}") for i in range(16)]
    )
    assert SeriesId("loss", (anons, nameds)).tags == expected

    class _StructTags:
        def __init__(self, *vals: str):
            self._vals = vals

        def __contains__(self, val: object):
            return val in self._vals

        def __iter__(self):
            return iter(self._vals)

        def __len__(self):
            return len(self._vals)

    assert SeriesId("loss", _StructTags("loss", "acc")).tags == frozenset({
        ATag(None, "loss"),
        ATag(None, "acc"),
    })  # type: ignore[bad-argument-type]


def test_substitute_spellings_share_one_identity():
    sid = SeriesId(
        "loss",
        (
            ["loss", "loss", "", type("Val", (str,), {})("acc")],
            MappingProxyType({"split": "train", "": "", "fold": "0"}),
        ),
    )
    other = SeriesId(
        "loss",
        (
            frozenset({"loss", "", "acc"}),
            OrderedDict([("fold", "0"), ("", ""), ("split", "train")]),
        ),
    )
    assert other == sid
    assert hash(other) == hash(sid)


@pytest.mark.parametrize(
    "name", [pytest.param(123, id="int"), pytest.param(b"loss", id="bytes")]
)
def test_invalid_name_raises_typeerror(name):
    with pytest.raises(TypeError, match="name like object"):
        SeriesId(name, None)  # type: ignore[bad-argument-type]


@pytest.mark.parametrize(
    "tags",
    [
        pytest.param("loss", id="bare-string"),
        pytest.param(frozenset({"loss", 1}), id="mixed-frozenset"),
        pytest.param(_OneShotCollection([1]), id="one-shot-coll-non-str"),
        pytest.param(_OneShotMapping({1: "train"}), id="one-shot-map-bad-key"),
        pytest.param(_OneShotMapping({"split": 1}), id="one-shot-map-bad-val"),
        pytest.param(
            frozenset({type("SubATag", (ATag,), {})(None, "loss")}),
            id="atag-subclass-frozenset",
        ),
    ],
)
def test_invalid_tags_raise_typeerror(tags):
    with pytest.raises(TypeError, match="tags like object"):
        SeriesId("loss", tags)  # type: ignore[bad-argument-type]


@pytest.mark.parametrize(
    "tags",
    [
        pytest.param(frozenset({ATag(None, "loss")}), id="frozenset"),
        pytest.param(
            type("Tags", (frozenset,), {})({ATag(None, "loss")}),
            id="frozenset-subclass",
        ),
    ],
)
def test_compiled_tags_pass_through(tags):
    assert SeriesId("loss", tags).tags is tags


def test_normalization_does_not_mutate_inputs():
    anons = ["b", "a", "b"]
    nameds = {"B": "2", "A": "1"}
    SeriesId("loss", (anons, nameds))
    assert anons == ["b", "a", "b"]
    assert nameds == {"B": "2", "A": "1"}


def test_equality_copy_pickle_and_distinctness():
    sid = SeriesId("loss", ["acc"])
    copied = copy.copy(sid)
    assert copied == sid and copied is not sid and hash(copied) == hash(sid)
    assert pickle.loads(pickle.dumps(sid)) == sid
    assert sid != "loss"
    assert sid != ("loss", ["acc"])
    assert SeriesId("loss", None) != type("SubId", (SeriesId,), {})(
        "loss", None
    )
    unnorm = SeriesId("loss", (["acc"], {}))
    assert unnorm == sid and hash(unnorm) == hash(sid)
    assert len({unnorm: 1, sid: 2}) == 1
    assert len({SeriesId("loss", ["a"]): 1, SeriesId("loss", ["b"]): 2}) == 2


@pytest.mark.parametrize(
    ("name", "tags", "expected"),
    [
        pytest.param(
            "loss", None, "SeriesId(name='loss', tags=NOTAG)", id="none"
        ),
        pytest.param(
            "loss", NOTAG, "SeriesId(name='loss', tags=NOTAG)", id="notag"
        ),
        pytest.param(
            "loss",
            ([], {}),
            "SeriesId(name='loss', tags=NOTAG)",
            id="empty-pair",
        ),
        pytest.param(
            "loss",
            ["acc"],
            "SeriesId(name='loss', tags=frozenset({ATag(dim=None, val='acc')}))",
            id="single-anonymous",
        ),
        pytest.param(
            "", None, "SeriesId(name='', tags=NOTAG)", id="empty-name"
        ),
        pytest.param(
            "a\nb",
            None,
            "SeriesId(name='a\\nb', tags=NOTAG)",
            id="newline-name",
        ),
        pytest.param(
            "λ", None, "SeriesId(name='λ', tags=NOTAG)", id="unicode-name"
        ),
    ],
)
def test_repr(name, tags, expected):
    assert repr(SeriesId(name, tags)) == expected


@pytest.mark.parametrize(
    "tags",
    [
        pytest.param(None, id="none"),
        pytest.param(["acc", "loss"], id="anonymous-many"),
        pytest.param((["acc"], {"split": "train"}), id="pair"),
    ],
)
def test_repr_roundtrips(tags):
    ns = {
        "ATag": ATag,
        "SeriesId": SeriesId,
        "NOTAG": NOTAG,
        "frozenset": frozenset,
    }
    sid = SeriesId("loss", tags)
    assert eval(repr(sid), {"__builtins__": {}}, ns) == sid


def test_frozen_and_unorderable():
    sid = SeriesId("loss", None)
    with pytest.raises(dataclasses.FrozenInstanceError):
        sid.name = "other"  # type: ignore[misc]
    with pytest.raises(TypeError):
        operator.lt(SeriesId("a", None), SeriesId("b", None))  # type: ignore[bad-argument-type]
