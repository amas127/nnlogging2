"""Public float maintainers and the maintainer protocols."""

from ._protocols import StateMaintainer, StateMaintainerFactory
from ._windowed_float_median import WindowedFloatMedian
from ._windowed_float_min_and_max_and_last import (
    WindowedFloatLast,
    WindowedFloatMax,
    WindowedFloatMin,
)
from ._windowed_float_sum_and_mean import WindowedFloatMean, WindowedFloatSum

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
