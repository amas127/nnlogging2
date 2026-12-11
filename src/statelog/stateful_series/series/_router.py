from abc import abstractmethod
from functools import partial

import statelog._typings as tp
from statelog._helpers import (
    assert_never_type,
    coerce_a_float,
    is_floatlike,
    typename,
)

from ._protocols import StatefulSeries
from ._windowed_floating_series import WindowedFloatingSeries

__all__ = [
    "BuiltinDataRouter",
    "DataRouter",
    "SeriesProvider",
    "default_router",
]


type _AnyData = tp.Any


class SeriesProvider[IT, ST](tp.Protocol):
    """A zero-argument factory that builds a new `StatefulSeries`.

    The library calls it with its lock released, and a result can be
    discarded when a concurrent first use installs the cell first; see
    `SeriesLibrary`.
    """

    @abstractmethod
    def __call__(self) -> StatefulSeries[IT, ST]: ...


class DataRouter[RoutedT, UpdatedT](tp.Protocol):
    """Maps one update datum to coerced data and to a series provider.

    `coerce_data` validates the datum and returns what the series ingests.
    `get_factory` resolves the provider for that coerced datum. The library
    calls `get_factory` on every update but only uses the provider when the
    call creates a cell, so it must be cheap and free of side effects.
    """

    @abstractmethod
    def coerce_data(self, data: RoutedT, /) -> UpdatedT: ...
    @abstractmethod
    def get_factory(
        self, data: UpdatedT, /
    ) -> SeriesProvider[UpdatedT, _AnyData]: ...


class BuiltinDataRouter(DataRouter[tp.FloatLike, float]):
    """The default router: float data in `WindowedFloatingSeries` cells.

    `coerce_data` converts any `FloatLike` to `float`, and `get_factory`
    supplies a `WindowedFloatingSeries` provider with the configured window
    size, 16 by default.
    """

    _maxsize: int

    def __init__(self, *, maxsize: int = 16) -> None:
        self._maxsize = maxsize

    @tp.override
    def coerce_data(self, data: tp.FloatLike, /) -> float:
        return coerce_a_float(data)

    @tp.override
    def get_factory(
        self, data: tp.FloatLike, /
    ) -> SeriesProvider[float, float]:
        if is_floatlike(data):
            return partial(WindowedFloatingSeries, maxsize=self._maxsize)

        emsg = f"Expected FloatLike, but got {typename(data)!r}"
        assert_never_type(data, emsg)


# The process-wide router that `StateLoggerConfig.router` defaults to.
default_router = BuiltinDataRouter()
