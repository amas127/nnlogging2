from abc import abstractmethod

import statelog._typings as tp

from ..states import StateMaintainerFactory as _StateFactory

__all__ = [
    "BuiltinDataRouter",
    "DataRouter",
    "SeriesProvider",
    "StatefulSeries",
    "WindowedFloatingSeries",
    "default_router",
]

type _StateLabel = str
type _AnyState = tp.Any
type _AnyData = tp.Any

# >>> Series protocols & implementations

@tp.runtime_checkable
class StatefulSeries[IT, ST](tp.Protocol):
    @abstractmethod
    def update(self, data: IT, /) -> None: ...
    @abstractmethod
    def get_state(
        self, labels: tp.Many[str], /
    ) -> dict[_StateLabel, _AnyState]: ...
    @abstractmethod
    def clear(self) -> None: ...
    @abstractmethod
    def snapshot(self) -> tp.TrueSequence[ST]: ...

class WindowedFloatingSeries(StatefulSeries[float, float], tp.Iterable[float]):
    state_aliases: tp.ClassVar[dict[_StateLabel, str]]
    state_factories: tp.ClassVar[
        dict[_StateLabel, _StateFactory[float, float, tp.Any]]
    ]

    def __init__(self, *, maxsize: int = 16) -> None: ...
    def update(self, data: float, /) -> None: ...
    def get_state(
        self, labels: tp.Many[str], /
    ) -> dict[_StateLabel, tp.Any]: ...
    def clear(self) -> None: ...
    def snapshot(self) -> tuple[float, ...]: ...
    def __iter__(self) -> tp.Iterator[float]: ...

# <<< Series protocols & implementations
# >>> Router

class SeriesProvider[IT, ST](tp.Protocol):
    @abstractmethod
    def __call__(self) -> StatefulSeries[IT, ST]: ...

class DataRouter[RoutedT, UpdatedT](tp.Protocol):
    @abstractmethod
    def coerce_data(self, data: RoutedT, /) -> UpdatedT: ...
    @abstractmethod
    def get_factory(
        self, data: UpdatedT, /
    ) -> SeriesProvider[UpdatedT, _AnyData]: ...

class BuiltinDataRouter(DataRouter[tp.FloatLike, float]):
    def __init__(self, *, maxsize: int = 16) -> None: ...
    def coerce_data(self, data: tp.FloatLike, /) -> float: ...
    def get_factory(
        self, data: tp.FloatLike, /
    ) -> SeriesProvider[float, float]: ...

default_router: BuiltinDataRouter

# <<< Router
