from collections import deque
from collections.abc import Sequence

import numpy as np


__all__ = ["SmoothedVal"]


class SmoothedVal:
    """Track values and smooth in window."""

    def __init__(self, windowsz: int = 64) -> None:
        self.supported_attrs: tuple[str, ...] = ("median", "mean", "max", "lastval")

        self._sz: int = windowsz
        self._window: deque[float] = deque(maxlen=windowsz)

    @property
    def median(self) -> float:
        if not len(self._window):
            return float("nan")
        return float(np.median(self._window))

    @property
    def mean(self) -> float:
        if not len(self._window):
            return float("nan")
        return float(np.mean(self._window))

    @property
    def max(self) -> float:
        if not len(self._window):
            return float("nan")
        return max(self._window)

    @property
    def lastval(self) -> float:
        if not len(self._window):
            return float("nan")
        return self._window[-1]

    def update(self, val: float | Sequence[float]) -> None:
        match val:
            case float() | int():
                self._window.append(val)
            case str() | bytes():  # pyright: ignore[reportUnnecessaryComparison]
                msg = f"Cannot recognize value with type '{type(val)}'"
                raise TypeError(msg)
            case Sequence():
                self._window.extend(list(val))
            case _:  # pyright: ignore[reportUnnecessaryComparison]
                msg = f"Cannot recognize value with type '{type(val)}'"
                raise TypeError(msg)  # pyright: ignore[reportUnreachable]
