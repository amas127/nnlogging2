"""Public surface of the stateful-series package.

`StatefulSeries` is the protocol and `SeriesProvider` is its no-argument
factory. `DataRouter` maps one datum to a provider;
`BuiltinDataRouter` is the shipped float-domain router. The maintainers and
their protocols live in `statelog.stateful_series.states`;
`WindowedFloatingSeries` is the shipped floating realization. The package
root re-exports all of them.
"""

from .series import *
from .states import *

__all__ = [
    "BuiltinDataRouter",
    "DataRouter",
    "SeriesProvider",
    "StateMaintainer",
    "StateMaintainerFactory",
    "StatefulSeries",
    "WindowedFloatLast",
    "WindowedFloatMax",
    "WindowedFloatMean",
    "WindowedFloatMedian",
    "WindowedFloatMin",
    "WindowedFloatSum",
    "WindowedFloatingSeries",
    "default_router",
]
