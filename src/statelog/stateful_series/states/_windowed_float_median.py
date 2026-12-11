from bisect import bisect_left, insort_right

import statelog._typings as tp

from ._error_raisers import (
    raise_evict_from_empty_state_valueerror,
    raise_intolerant_float_eviction_valueerror,
)
from ._math_helpers import fisclose, fisfinite
from ._protocols import StateMaintainer

NAN: float = float("nan")


class WindowedFloatMedian(StateMaintainer[float, float]):
    """Median state maintainer: sorted list of the finite window values."""

    _sorted: list[float]
    _pending: tuple[float, int | None] | None

    @classmethod
    def from_data(cls, data: tp.Collection[float], /) -> tp.Self:
        obj = object.__new__(cls)

        vals = [v for v in data if fisfinite(v)]
        vals.sort()

        obj._sorted = vals
        obj._pending = None
        return obj

    @tp.override
    def prepare(self, x: float, eviction: float | None, /) -> None:
        self._pending = None

        s = self._sorted
        s_len = len(s)
        pop_index: int | None = None

        if eviction is not None and fisfinite(eviction):
            if s_len == 0:
                raise_evict_from_empty_state_valueerror("median")

            pop_index = bisect_left(s, eviction)
            if pop_index == s_len:
                # Above the maximum: compare the guard against the maximum
                # instead of indexing past the list.
                pop_index -= 1
            elif pop_index > 0 and s[pop_index] != eviction:
                # A valid host update evicts a value that is still stored,
                # so `bisect_left` already points at the oldest copy of the
                # evicted tie group. An absent eviction uses its nearest
                # stored value as the guard candidate; skipping this on the
                # normal path avoids two `abs` calls per update.
                lnbr_index, rnbr_index = pop_index - 1, pop_index
                pop_index = (
                    lnbr_index
                    if (
                        abs(eviction - s[lnbr_index])
                        <= abs(eviction - s[rnbr_index])
                    )
                    else rnbr_index
                )

            # Deviations beyond `fisclose` are illegal: the host hands over
            # the stored object, so a larger difference means the maintainer
            # and the window have desynchronized.
            if not fisclose(eviction, s[pop_index]):
                raise_intolerant_float_eviction_valueerror("median", eviction)

        self._pending = (x, pop_index)

    @tp.override
    def discard(self) -> None:
        self._pending = None

    @tp.override
    def commit(self) -> None:
        pending = self._pending
        if pending is None:
            return

        self._pending = None
        x, pop_index = pending
        s = self._sorted

        # `prepare` validated the index against the committed list, so this
        # replay cannot raise.
        if pop_index is not None:
            s.pop(pop_index)

        if fisfinite(x):
            insort_right(s, x)

    @tp.override
    def read(self) -> float:
        if (n := len(s := self._sorted)) == 0:
            return NAN

        midpos = n // 2
        return s[midpos] if n % 2 else s[midpos - 1] / 2 + s[midpos] / 2

    @tp.override
    def clear(self) -> None:
        self._pending = None
        self._sorted = []
