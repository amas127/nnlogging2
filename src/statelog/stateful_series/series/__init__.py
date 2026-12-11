"""Public series protocol and the shipped floating realization."""

from ._protocols import StatefulSeries
from ._router import (
    BuiltinDataRouter,
    DataRouter,
    SeriesProvider,
    default_router,
)
from ._windowed_floating_series import WindowedFloatingSeries

__all__ = [
    "BuiltinDataRouter",
    "DataRouter",
    "SeriesProvider",
    "StatefulSeries",
    "WindowedFloatingSeries",
    "default_router",
]
