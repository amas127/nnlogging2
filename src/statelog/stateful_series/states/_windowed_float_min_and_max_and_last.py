from collections import deque

import statelog._typings as tp

from ._error_raisers import (
    raise_evict_from_empty_state_valueerror,
    raise_intolerant_float_eviction_valueerror,
)
from ._math_helpers import fisclose, fisfinite
from ._protocols import StateMaintainer

NAN: float = float("nan")


class WindowedFloatMax(StateMaintainer[float, float]):
    """Max state maintainer: monotonic deque of candidate maxima."""

    _maxmono: deque[float]
    _pending: tuple[float, bool] | None

    @staticmethod
    def _update_maxmono(mq: deque[float], x: float, /) -> None:
        while len(mq) and x > mq[-1]:
            mq.pop()
        mq.append(x)

    @classmethod
    def from_data(cls, data: tp.Collection[float], /) -> tp.Self:
        obj = object.__new__(cls)

        mq = deque()
        update = cls._update_maxmono
        for v in data:
            if fisfinite(v):
                update(mq, v)

        obj._maxmono = mq
        obj._pending = None
        return obj

    @tp.override
    def prepare(self, x: float, eviction: float | None, /) -> None:
        self._pending = None
        mq = self._maxmono

        # Old behavior: `popleft() if fisclose()`
        # This breaks the monotonic contract when "eviction" and "mq[0]" are
        # "fisclose", and might evict a non-extreme number and lead a bug.

        # New behavior:
        # Raise `ValueError` if state is empty; Then check if the eviction
        # is an extremum of the monotonic queue using comparison operator:
        # If so, check the eviction is "fisclose": If so, evict it; if not,
        # raise `ValueError` since it's out of tolerance.

        evict = False
        if eviction is not None and fisfinite(eviction):
            if not len(mq):
                raise_evict_from_empty_state_valueerror("max")

            curr_maximum = mq[0]
            if eviction >= curr_maximum:
                if not fisclose(eviction, curr_maximum):
                    raise_intolerant_float_eviction_valueerror("max", eviction)

                evict = True

        self._pending = (x, evict)

    @tp.override
    def discard(self) -> None:
        self._pending = None

    @tp.override
    def commit(self) -> None:
        if (pending := self._pending) is None:
            return

        self._pending = None
        x, evict = pending
        mq = self._maxmono

        if evict:
            mq.popleft()

        if fisfinite(x):
            self._update_maxmono(mq, x)

    @tp.override
    def read(self) -> float:
        return NAN if not len(mono := self._maxmono) else mono[0]

    @tp.override
    def clear(self) -> None:
        self._pending = None
        self._maxmono.clear()


class WindowedFloatMin(StateMaintainer[float, float]):
    """Min state maintainer: monotonic deque of candidate minima."""

    _minmono: deque[float]
    _pending: tuple[float, bool] | None

    @staticmethod
    def _update_minmono(mq: deque[float], x: float, /) -> None:
        while len(mq) and x < mq[-1]:
            mq.pop()
        mq.append(x)

    @classmethod
    def from_data(cls, data: tp.Collection[float], /) -> tp.Self:
        obj = object.__new__(cls)

        mq = deque()
        update = cls._update_minmono
        for v in data:
            if fisfinite(v):
                update(mq, v)

        obj._minmono = mq
        obj._pending = None
        return obj

    @tp.override
    def prepare(self, x: float, eviction: float | None, /) -> None:
        self._pending = None
        mq = self._minmono

        # Old behavior: `popleft() if fisclose()`
        # This breaks the monotonic contract when "eviction" and "mq[0]" are
        # "fisclose", and might evict a non-extreme number and lead a bug.

        # New behavior:
        # Raise `ValueError` if state is empty; Then check if the eviction
        # is an extremum of the monotonic queue using comparison operator:
        # If so, check the eviction is "fisclose": If so, evict it; if not,
        # raise `ValueError` since it's out of tolerance.

        evict = False
        if eviction is not None and fisfinite(eviction):
            if not len(mq):
                raise_evict_from_empty_state_valueerror("min")

            curr_minimum = mq[0]
            if eviction <= curr_minimum:
                if not fisclose(eviction, curr_minimum):
                    raise_intolerant_float_eviction_valueerror("min", eviction)

                evict = True

        self._pending = (x, evict)

    @tp.override
    def discard(self) -> None:
        self._pending = None

    @tp.override
    def commit(self) -> None:
        if (pending := self._pending) is None:
            return

        self._pending = None
        x, evict = pending
        mq = self._minmono

        if evict:
            mq.popleft()

        if fisfinite(x):
            self._update_minmono(mq, x)

    @tp.override
    def read(self) -> float:
        return NAN if not len(mono := self._minmono) else mono[0]

    @tp.override
    def clear(self) -> None:
        self._pending = None
        self._minmono.clear()


class WindowedFloatLast(StateMaintainer[float, float]):
    """Last value state maintainer: deque of finite values."""

    _vals: deque[float]
    _pending: tuple[float, bool] | None

    @classmethod
    def from_data(cls, data: tp.Collection[float], /) -> tp.Self:
        obj = object.__new__(cls)

        obj._vals = deque(v for v in data if fisfinite(v))
        obj._pending = None
        return obj

    @tp.override
    def prepare(self, x: float, eviction: float | None, /) -> None:
        self._pending = None
        vs = self._vals

        evict = False
        if eviction is not None and fisfinite(eviction):
            if not len(vs):
                raise_evict_from_empty_state_valueerror("last")

            oldest = vs[0]
            if not fisclose(eviction, oldest):
                raise_intolerant_float_eviction_valueerror("last", eviction)

            evict = True

        self._pending = (x, evict)

    @tp.override
    def discard(self) -> None:
        self._pending = None

    @tp.override
    def commit(self) -> None:
        if (pending := self._pending) is None:
            return

        self._pending = None
        x, evict = pending
        vs = self._vals

        if evict:
            vs.popleft()

        if fisfinite(x):
            vs.append(x)

    @tp.override
    def read(self) -> float:
        return NAN if not len(vs := self._vals) else vs[-1]

    @tp.override
    def clear(self) -> None:
        self._pending = None
        self._vals.clear()
