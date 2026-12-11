"""Reference values shared by the stateful-series tests.

`state_oracle` recomputes each state from the finite values of the window
with numpy, so incremental drift in the maintainers cannot mask itself.
This is a plain helper module, not a test module: pytest does not collect it.
"""

import math

import numpy as np

import statelog._typings as tp
from statelog.stateful_series.states._protocols import StateMaintainerFactory
from statelog.stateful_series.states._windowed_float_median import (
    WindowedFloatMedian,
)
from statelog.stateful_series.states._windowed_float_min_and_max_and_last import (
    WindowedFloatLast,
    WindowedFloatMax,
    WindowedFloatMin,
)
from statelog.stateful_series.states._windowed_float_sum_and_mean import (
    WindowedFloatMean,
    WindowedFloatSum,
)

NAN: float = float("nan")

SERIES_STATE_NAMES: tuple[str, ...] = (
    "mean",
    "max",
    "min",
    "median",
    "last",
    "sum",
    "val",
)

MAINTAINER_FACTORIES: dict[str, StateMaintainerFactory] = {
    "mean": WindowedFloatMean.from_data,
    "max": WindowedFloatMax.from_data,
    "min": WindowedFloatMin.from_data,
    "median": WindowedFloatMedian.from_data,
    "last": WindowedFloatLast.from_data,
    "sum": WindowedFloatSum.from_data,
}


def isnan(x: float, /) -> bool:
    return math.isnan(x)


def nan_close(
    a: float, b: float, *, rel_tol: float = 1e-9, abs_tol: float = 0.0
) -> bool:
    """NaN-aware closeness: both NaN, or `math.isclose`."""

    return (math.isnan(a) and math.isnan(b)) or math.isclose(
        a, b, rel_tol=rel_tol, abs_tol=abs_tol
    )


def keepfinite(series: tp.Sequence[float], /) -> list[float]:
    return [e for e in series if math.isfinite(e)]


def mean_fsum(series: tp.Sequence[float], /) -> float:
    """Divide-first mean over finite values; never overflows."""
    vals = keepfinite(series)
    if not vals:
        return NAN
    return math.fsum(v / len(vals) for v in vals)


def state_oracle(name: str, series: tp.Sequence[float], /) -> float:
    """Reference value of a state over the finite values of `series`."""

    vals = keepfinite(series)
    if not vals:
        return NAN

    match name:
        case "mean":
            # ``mean_fsum`` divides before summing, so a window whose total
            # would overflow still has a finite, drift-free reference mean.
            return mean_fsum(vals)
        case "sum":
            # ``vals`` is non-empty here; ``math.fsum`` is the independent
            # finite-only total, so it never inherits the accumulator's drift.
            return math.fsum(vals)
        case "max":
            return float(np.nanmax(np.asarray(vals, dtype=np.float64)))
        case "min":
            return float(np.nanmin(np.asarray(vals, dtype=np.float64)))
        case "median":
            return float(np.nanmedian(np.asarray(vals, dtype=np.float64)))
        case "last":
            return vals[-1]
        case _:
            emsg = f"No matching oracle found for {name!r}"
            raise ValueError(emsg)


def simple_series_provider() -> list[float]:
    return [0.0, float("+inf"), 1.0, float("-inf"), 3.0, float("nan")]


def eviction_stream() -> list[float]:
    return [5.0, 4.0, 3.0, 2.0, 1.0, 0.0, -1.0, -2.0, -3.0]


def complex_stream_provider(size: int = 5) -> list[float]:
    stream: list[float] = []
    stream.extend([5.0] * size * 2)
    stream.extend(np.linspace(1.0, 100.0, size * 2).tolist())
    stream.extend(np.linspace(100.0, 1.0, size * 2).tolist())
    stream.extend([1.0 if i % 2 == 0 else 50.0 for i in range(size * 3)])
    stream.extend([7.0, 8.0, 9.0])
    stream.extend([1.0, 1e15, 2.0, 3.0, 1e15, 4.0])
    stream.extend([-0.0, +0.0, -0.0, 1e-15, -1e-15])
    return stream
