from __future__ import annotations

import math
from collections import deque

import numpy as np

import nnlogging2._typings as tp


__all__ = ["NonnullableMetric", "NullableMetric"]


class NullableMetric(deque[float]):
    def __init__(self, *, maxlen: int = 64) -> None:
        super().__init__(maxlen=maxlen)

    @property
    def median(self) -> float:
        return float(np.nanmedian(self))

    @property
    def mean(self) -> float:
        return float(np.nanmean(self))

    @property
    def max(self) -> float:
        return float(np.nanmax(self))

    @property
    def lastval(self) -> float:
        for ele in reversed(self):
            if not math.isnan(ele):
                return ele
        return float("nan")

    @property
    def val(self) -> float:  # pragma: no cover
        return self.lastval

    def update(self, val: tp.MetricUpdateContent[float | None], /) -> None:
        if isinstance(val, (float, int)):
            self.append(val)
            return

        elif val is None:
            self.append(float("nan"))
            return

        elif isinstance(val, tp.Iter):
            self.extend(float("nan") if v is None else v for v in val)
            return

        emsg = f"Cannot update value with type '{type(val)}'"
        raise TypeError(emsg)


class NonnullableMetric(deque[float]):
    def __init__(self, *, maxlen: int = 64) -> None:
        super().__init__(maxlen=maxlen)

    @property
    def median(self) -> float:
        return float(np.nanmedian(self))

    @property
    def mean(self) -> float:
        return float(np.nanmean(self))

    @property
    def max(self) -> float:
        return float(np.nanmax(self))

    @property
    def lastval(self) -> float:
        if len(self):
            return self[-1]
        return float("nan")

    @property
    def val(self) -> float:  # pragma: no cover
        return self.lastval

    def update(self, val: tp.MetricUpdateContent[float], /) -> None:
        if isinstance(val, (float, int)):
            self.append(val)
            return

        elif isinstance(val, tp.Iter):
            self.extend(val)
            return

        emsg = f"Cannot update value with type '{type(val)}'"
        raise TypeError(emsg)
