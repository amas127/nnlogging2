from abc import abstractmethod
from dataclasses import dataclass

import statelog._typings as tp
from statelog._typings import NOTAG, WILDCARD
from statelog.stateful_series import (
    SeriesProvider as _SeriesProvider,
    StatefulSeries as _ASeries,
)

__all__ = [
    "NOTAG",
    "WILDCARD",
    "ASeriesWithMeta",
    "ATag",
    "SeriesId",
    "SeriesIdLike",
    "SeriesIdName",
    "SeriesIdNameLike",
    "SeriesIdTags",
    "SeriesIdTagsLike",
    "SeriesLibrary",
    "SeriesLibraryRegistry",
    "coerce_series_id",
    "default_registry",
    "is_series_id",
]

# >>> Series identity

@tp.final
@dataclass(repr=True, eq=True, order=False, frozen=True, slots=True)
class ATag:
    dim: str | None
    val: str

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

@tp.final
@dataclass(repr=True, eq=True, order=False, frozen=True, slots=True)
class SeriesId:
    name: SeriesIdName
    tags: SeriesIdTags

    def __init__(
        self, name: SeriesIdNameLike, tags: SeriesIdTagsLike
    ) -> None: ...

def is_series_id(obj: object, /) -> tp.TypeIs[SeriesId]: ...
def coerce_series_id(obj: SeriesIdLike, /) -> SeriesId: ...

# <<< Series identity
# >>> Library

type _StateLabel = str
type _AnyState = tp.Any
type _AnyData = tp.Any

@tp.final
class ASeriesWithMeta[IT, ST]:
    _wrapped: _ASeries[IT, ST]
    meta: tp.Any | None

    def __init__(
        self, _wrapped: _ASeries[IT, ST], *, meta: tp.Any | None = None
    ) -> None: ...
    def update(self, data: IT) -> None: ...
    def get_state(
        self, labels: tp.Many[str]
    ) -> dict[_StateLabel, _AnyState]: ...
    def clear(self) -> None: ...
    def snapshot(self) -> tp.TrueSequence[ST]: ...

class SeriesLibrary:
    def __init__(self) -> None: ...
    def __contains__(self, sid: object, /) -> bool: ...
    def update(
        self,
        sid: SeriesId,
        data: _AnyData,
        sfactory: _SeriesProvider[_AnyData, _AnyData] | None = None,
    ) -> None: ...
    def get_state(
        self, sid: SeriesId, labels: tp.Many[str]
    ) -> tp.Mapping[_StateLabel, _AnyState]: ...
    @tp.overload
    def snapshot(
        self, wildcard: WILDCARD = WILDCARD, /
    ) -> dict[SeriesId, tp.TrueSequence[_AnyData]]: ...
    @tp.overload
    def snapshot(
        self, sid: SeriesId, /
    ) -> tp.TrueSequence[_AnyData] | None: ...
    @tp.overload
    def drop(self, wildcard: WILDCARD, /) -> None: ...
    @tp.overload
    def drop(self, sid: SeriesId, /) -> None: ...

class SeriesLibraryRegistry:
    def __init__(self) -> None: ...
    def get_or_create_library(self, name: str, /) -> SeriesLibrary: ...

default_registry: SeriesLibraryRegistry

# <<< Library
