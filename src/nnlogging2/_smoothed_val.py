from __future__ import annotations

from collections import deque
from collections.abc import Iterable

import numpy as np

from nnlogging2._typings import MetContT, MetUpContT, TdSeq, UpMetProt

__all__ = ["UpdatableSmoothedMetric"]


class UpdatableSmoothedMetric:
    """Track values and smooth in window."""

    def __init__(self, windowsz: int = 64) -> None:
        self.supported_attrs: tuple[str, ...] = ("median", "mean", "max", "lastval")

        self._sz: int = windowsz
        self._window: deque[float | None] = deque(maxlen=windowsz)

    @property
    def median(self) -> float:
        vs = [v for v in self._window if v is not None]
        if not vs:
            return float("nan")
        return float(np.median(vs))

    @property
    def mean(self) -> float:
        vs = [v for v in self._window if v is not None]
        if not vs:
            return float("nan")
        return float(np.mean(vs))

    @property
    def max(self) -> float:
        vs = [v for v in self._window if v is not None]
        if not len(self._window):
            return float("nan")
        return max(vs)

    @property
    def lastval(self) -> float:
        vs = [v for v in self._window if v is not None]
        if not vs:
            return float("nan")
        return vs[-1]

    @property
    def val(self) -> float:
        return self.lastval

    def update(self, val: MetUpContT[MetContT]) -> None:
        match val:
            case float() | int() | None:
                self._window.append(val)
            case str() | bytes():  # pyright: ignore[reportUnnecessaryComparison]
                msg = f"Cannot recognize value with type '{type(val)}'"  # pyright: ignore[reportUnreachable]
                raise TypeError(msg)
            case Iterable():
                self._window.extend(list(val))
            case _:  # pyright: ignore[reportUnnecessaryComparison]
                msg = f"Cannot recognize value with type '{type(val)}'"  # pyright: ignore[reportUnreachable]
                raise TypeError(msg)


# No need for global modifier function here since got one in `_logging.py`
fallback_updatable_metric_cls: type[UpMetProt] = UpdatableSmoothedMetric
fallback_attrs_recorded: TdSeq[str] = ("val",)
