from abc import ABC, abstractmethod

import statelog._typings as tp

__all__ = [
    "StateMaintainer",
    "StateMaintainerFactory",
    "WindowedFloatLast",
    "WindowedFloatMax",
    "WindowedFloatMean",
    "WindowedFloatMedian",
    "WindowedFloatMin",
    "WindowedFloatSum",
]

class StateMaintainer[IT, OT](tp.Protocol):
    @abstractmethod
    def prepare(self, x: IT, eviction: IT | None, /) -> None: ...
    @abstractmethod
    def discard(self) -> None: ...
    @abstractmethod
    def commit(self) -> None: ...
    @abstractmethod
    def read(self) -> OT: ...
    @abstractmethod
    def clear(self) -> None: ...

class StateMaintainerFactory[T, IT, OT](tp.Protocol):
    def __call__(
        self, data: tp.TrueSequence[T], /
    ) -> StateMaintainer[IT, OT]: ...

@tp.type_check_only
class _FromData:
    @classmethod
    def from_data(cls, data: tp.TrueSequence[float], /) -> tp.Self: ...
    @tp.deprecated("Use from_data() instead.")
    def __new__(self) -> None: ...

# fmt: off
# Maintainers are constructed through `from_data()`. The classes stay
# abstract, and the deprecated `__init__` makes static checkers point a
# direct construction at the supported entry point.
class WindowedFloatLast(StateMaintainer[float, float], _FromData, ABC): ...
class WindowedFloatMax(StateMaintainer[float, float], _FromData, ABC): ...
class WindowedFloatMean(StateMaintainer[float, float], _FromData, ABC): ...
class WindowedFloatMedian(StateMaintainer[float, float], _FromData, ABC): ...
class WindowedFloatMin(StateMaintainer[float, float], _FromData, ABC): ...
class WindowedFloatSum(StateMaintainer[float, float], _FromData, ABC): ...
# fmt: on
