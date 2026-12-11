"""Provide `SeriesId`, `ATag`, and tag-like coercion.

A `SeriesId` is a structural, hashable `(name, tags)` identity. The input
spellings accepted by `coerce_series_id` and the `SeriesId` constructor
normalize to a `frozenset[ATag]`; an empty Tag set normalizes to the single
`NOTAG` sentinel, so no constructed identity carries an empty `frozenset`.
Test emptiness with `sid.tags is NOTAG`: `NOTAG` is a plain object, so its
truthiness is always `True` and `len()` is unavailable.

Within `ATag`, `dim=None` is the anonymous Tag — a bare value that carries
no dimension. On the tags side, a collection of bare `str` values coerces to
anonymous Tags, a `Mapping[str, str]` coerces to named Tags, and an
`(anonymous, named)` pair combines both. Anonymous and named Tags stay
distinct even when their values collide; a two-element sequence of `str`
values is two anonymous Tags, never a named pair. A `Collection` or
`Mapping` tag source is snapshotted once before it is validated and
compiled, so a custom implementation that hands out a one-shot iterator
still yields all of its Tags.

The declared types spell the precise shapes; the boundary is deliberately
more permissive. At the top level, a bare `str` is always the name form and a
two-element sequence is interpreted as `(name, tags)` after that arm; other
sequences and objects follow the tags-side rules above. `str` / `frozenset`
subclasses are accepted and stored unchanged, so callers that mix subclasses
with plain values must preserve the usual `str` / `frozenset` equality and
hash semantics, including normal set iteration for a `frozenset` subclass.

Known limitation: `SeriesId` and `ATag` are frozen slotted dataclasses, so
`dataclasses` generates a `__setstate__` that writes fields directly,
without the `__init__` / `__post_init__` normalization and validation.
Calling `__setstate__` directly, or unpickling an identity produced by other
code, can therefore install a non-canonical Tag set (for example an empty
`frozenset` instead of `NOTAG`) or a non-`str` `ATag` field, and can change
the object's hash. Construction through `__init__` and round-tripping
canonical objects are safe; `__setstate__` is not a supported mutation path,
and untrusted `SeriesId` / `ATag` pickles must not be trusted.
"""

from abc import abstractmethod
from dataclasses import dataclass

import statelog._typings as tp
from statelog._helpers import (
    check_mapping,
    check_true_collection,
    is_mapping,
    is_true_collection,
)
from statelog._typings import NOTAG

__all__ = [
    "NOTAG",
    "ATag",
    "SeriesId",
    "SeriesIdLike",
    "SeriesIdName",
    "SeriesIdNameLike",
    "SeriesIdTags",
    "SeriesIdTagsLike",
    "coerce_series_id",
    "is_series_id",
]


@tp.final
@dataclass(repr=True, eq=True, order=False, frozen=True, slots=True)
class ATag:
    """One Tag: a `str` value on a `str` dimension, or `dim=None` for the
    anonymous Tag that carries no dimension.

    The generated `__setstate__` bypasses validation; see the module
    docstring. It is not a supported mutation path."""

    dim: str | None
    val: str

    def __post_init__(self) -> None:
        if self.dim is not None and not isinstance(self.dim, str):
            emsg = f"Expected ATag.dim to be str or None, but got {self.dim!r}"
            raise TypeError(emsg)

        if not isinstance(self.val, str):
            emsg = f"Expected ATag.val to be str, but got {self.val!r}"
            raise TypeError(emsg)


type _NameLike = str
type _ATagDim = str
type _ATagVal = str
type _AnonTagsLike = tp.TrueCollection[_ATagVal]
type _NamedTagsLike = tp.Mapping[_ATagDim, _ATagVal]
type _TagsLike = (
    None | _AnonTagsLike | _NamedTagsLike | tuple[_AnonTagsLike, _NamedTagsLike]
)


type SeriesIdName = str
type SeriesIdNameLike = _NameLike | SeriesIdName
# A constructed `SeriesId` never holds an empty `frozenset`: the empty Tag
# set canonicalizes to `NOTAG`, the single "no Tags" value (test with
# `sid.tags is NOTAG`).
type SeriesIdTags = frozenset[ATag] | NOTAG
type SeriesIdTagsLike = _TagsLike | SeriesIdTags


type _SeriesIdNameLike = SeriesIdNameLike
type _SeriesIdTupleLike = tuple[SeriesIdNameLike, SeriesIdTagsLike]


class _SeriesIdDictLike(tp.TypedDict):
    name: SeriesIdNameLike
    tags: tp.NotRequired[SeriesIdTagsLike]


class _SeriesIdObjLikeWithoutTags(tp.Protocol):
    @property
    @abstractmethod
    def name(self) -> SeriesIdNameLike: ...


class _SeriesIdObjLikeWithTags(tp.Protocol):
    @property
    @abstractmethod
    def name(self) -> SeriesIdNameLike: ...

    @property
    @abstractmethod
    def tags(self) -> SeriesIdTagsLike: ...


type _SeriesIdObjLike = _SeriesIdObjLikeWithoutTags | _SeriesIdObjLikeWithTags


type SeriesIdLike = (
    _SeriesIdNameLike
    | _SeriesIdTupleLike
    | _SeriesIdDictLike
    | _SeriesIdObjLike
)


def _ensure_name(obj: SeriesIdNameLike, /) -> SeriesIdName:
    """Return `obj` when it is a `str`, else raise `TypeError`."""

    if not isinstance(obj, str):
        emsg = f"Expected name like object, but got {obj!r}"
        raise TypeError(emsg)
    return obj


def _is_anonymous_tags_like(obj: object, /) -> tp.TypeIs[_AnonTagsLike]:
    """Return whether `obj` is a true collection of bare `str` values."""

    return check_true_collection(obj, str)


def _is_named_tags_like(obj: object, /) -> tp.TypeIs[_NamedTagsLike]:
    """Return whether `obj` is a mapping of `str` keys to `str` values."""

    return check_mapping(obj, kt=str, vt=str)


def _materialize_anonymous_tags(obj: object, /) -> list[str] | None:
    """Snapshot an anonymous tag collection, or return `None`.

    A `Collection` may hand out a one-shot iterator, so the source is
    iterated exactly once. Validation and compilation then read the snapshot
    instead of asking the source for a second iterator.
    """

    if not is_true_collection(obj):
        return None

    anons = list(obj)
    if not _is_anonymous_tags_like(anons):
        return None
    return anons


def _materialize_named_tags(obj: object, /) -> dict[str, str] | None:
    """Snapshot a named tag mapping, or return `None`.

    A `Mapping` may hand out one-shot keys or values, so the source is copied
    into a `dict` exactly once. Validation and compilation then read the
    snapshot instead of asking the source for a second iterator.
    """

    if not is_mapping(obj):
        return None

    nameds: dict[str, str] = dict(obj)
    if not _is_named_tags_like(nameds):
        return None
    return nameds


def _coerce_anonymous_and_named_tags(
    *, anons: _AnonTagsLike | None = None, nameds: _NamedTagsLike | None = None
) -> SeriesIdTags:
    """Compile the two tag spellings into one `frozenset[ATag]` or `NOTAG`."""

    tags = []
    if anons is not None:
        tags += [ATag(None, t) for t in anons]
    if nameds is not None:
        tags += [ATag(k, t) for k, t in nameds.items()]
    return frozenset(tags) if len(tags) else NOTAG


def _ensure_frozenset_with_tags(
    obj: frozenset[object],
) -> tp.TypeIs[frozenset[ATag]]:
    """Return whether every element of the set is exactly an `ATag`."""

    return all(type(t) is ATag for t in obj)


def _coerce_tags(obj: SeriesIdTagsLike | SeriesIdTags) -> SeriesIdTags:
    """Normalize any accepted tag spelling to `SeriesIdTags`."""

    if obj is None or obj is NOTAG:
        return NOTAG

    if isinstance(obj, frozenset):
        if not len(obj):
            return NOTAG

        if _ensure_frozenset_with_tags(obj):
            return obj

    if is_mapping(obj):
        nameds = _materialize_named_tags(obj)
        if nameds is not None:
            return _coerce_anonymous_and_named_tags(nameds=nameds)

    if is_true_collection(obj):
        anons = _materialize_anonymous_tags(obj)
        if anons is not None:
            return _coerce_anonymous_and_named_tags(anons=anons)

    match obj:
        case (anons_like, nameds_like):
            anons = _materialize_anonymous_tags(anons_like)
            nameds = _materialize_named_tags(nameds_like)
            if anons is not None and nameds is not None:
                return _coerce_anonymous_and_named_tags(
                    anons=anons, nameds=nameds
                )

            emsg = f"Expected anonymous tags followed by named tags, but got {obj!r}"
            raise TypeError(emsg)

    # Runtime callers may pass a shape outside the declared union; reject it
    # with the same message as an invalid declared spelling.
    emsg = f"Expected tags like object, but got {obj!r}"
    raise TypeError(emsg)


@tp.final
@dataclass(repr=True, eq=True, order=False, frozen=True, slots=True)
class SeriesId:
    """A canonical, structural `(name, tags)` Series identity.

    `tags` is a `frozenset[ATag]`, or `NOTAG` when the identity carries no
    Tag; test the empty Tag set with `sid.tags is NOTAG`.

    The generated `__setstate__` bypasses canonicalization; see the module
    docstring. It is not a supported mutation path."""

    name: SeriesIdName
    tags: SeriesIdTags

    def __init__(self, name: SeriesIdNameLike, tags: SeriesIdTagsLike) -> None:
        object.__setattr__(self, "name", _ensure_name(name))
        object.__setattr__(self, "tags", _coerce_tags(tags))


def is_series_id(obj: object, /) -> tp.TypeIs[SeriesId]:
    """Return whether `obj` is exactly a `SeriesId`; a subclass never is."""

    return type(obj) is SeriesId


def coerce_series_id(obj: SeriesIdLike, /) -> SeriesId:
    """Coerce a `SeriesIdLike` spelling to the exact `SeriesId`.

    Accepts a bare `str` name, a `(name, tags)` sequence, a
    `{"name": ..., "tags": ...}` mapping, or an object with a `name`
    attribute (and optional `tags`). The tag side accepts `None`/`NOTAG`,
    a collection of bare `str` values (anonymous Tags), a
    `Mapping[str, str]` (named Tags), or an `(anonymous, named)` pair. An
    existing `SeriesId` passes through unchanged; a runtime subclass is
    re-coerced. The mapping form ignores keys other than `name`/`tags`, so a
    misspelled `tags` key is treated as no Tags. On the object form, a
    missing `tags` attribute and a `tags` property that raises
    `AttributeError` are equivalent: both coerce as no Tags. Callers should
    pass a `SeriesIdLike`, not an arbitrary object that happens to expose
    `name`. Tags are normalized once, in `SeriesId.__init__`.
    """

    match obj:
        case _ if is_series_id(obj):
            return obj

        case str() as name:
            return SeriesId(name, NOTAG)

        case (name, tags):
            return SeriesId(name, tags)  # type: ignore

        case _ if isinstance(obj, tp.Mapping) and "name" in obj:
            tags = obj["tags"] if "tags" in obj else None  # noqa: SIM401
            return SeriesId(obj["name"], tags)

        case _:
            if hasattr(obj, "name"):
                return SeriesId(obj.name, getattr(obj, "tags", None))

            emsg = f"Expected SeriesId like object, but got {obj!r}"
            raise TypeError(emsg)
