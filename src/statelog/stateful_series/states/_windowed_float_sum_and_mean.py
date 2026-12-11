import statelog._typings as tp

from ._error_raisers import raise_intolerant_float_eviction_valueerror
from ._math_helpers import fisclose, fisfinite
from ._protocols import StateMaintainer

type Sum = float
type Comp = float
type OutFrame = tuple[float, Sum, Comp]

NAN: float = float("nan")


class _CompensatedSumv3:
    """Compensated sum that returns the evicted finite value."""

    __slots__ = (
        "_cnt",
        "_in_comp",
        "_in_stack",
        "_in_sum",
        "_out_stack",
        "_st_cnt",
        "_st_new_in_frame",
        "_st_new_out_stack",
        "_st_pop",
        "_st_total",
        "_staging",
        "_total",
    )

    _in_stack: list[float]
    _in_sum: Sum
    _in_comp: Comp
    _out_stack: list[OutFrame]
    _total: Sum
    _cnt: int
    _staging: bool

    _st_new_out_stack: list[OutFrame] | None
    _st_new_in_frame: tuple[float, Sum, Comp] | None
    _st_pop: bool
    _st_total: Sum
    _st_cnt: int

    @staticmethod
    def _neumaier_update(x: float, s: Sum, c: Comp, /) -> tuple[Sum, Comp]:
        res = s + x
        c += (s - res) + x if abs(s) >= abs(x) else (x - res) + s
        return res, c

    @classmethod
    def from_data(cls, data: tp.Collection[float], /) -> tp.Self:
        obj = object.__new__(cls)
        obj.clear()

        in_stack = obj._in_stack
        s = 0.0
        c = 0.0
        cnt = 0

        update = cls._neumaier_update
        for v in data:
            if fisfinite(v):
                s, c = update(v, s, c)
                in_stack.append(v)
                cnt += 1

        total = s + c
        if not fisfinite(total):
            cls._raise_sum_overflow_overflowerror()

        obj._in_sum = s
        obj._in_comp = c
        obj._total = total
        obj._cnt = cnt
        return obj

    @tp.overload
    def stage(self, x: float, /, *, evict: tp.Literal[True]) -> float: ...
    @tp.overload
    def stage(self, x: float, /, *, evict: tp.Literal[False]) -> None: ...
    def stage(self, x: float, /, *, evict: bool) -> float | None:
        self._staging = False
        out_stack = self._out_stack
        cnt = self._cnt

        if evict:
            if not cnt:
                self._raise_evict_sum_from_empty_stack_valueerror()
            if not len(out_stack):
                return self._rebalance_stage(x)  # Rebalance branch

            future_top_out_frame = out_stack[-2] if len(out_stack) > 1 else None
            evicted = out_stack[-1][0]
            new_cnt = cnt - 1

        else:
            future_top_out_frame = out_stack[-1] if out_stack else None
            evicted = None
            new_cnt = cnt

        if len(self._in_stack):
            if fisfinite(x):
                ins, inc = self._neumaier_update(x, self._in_sum, self._in_comp)
                new_in_frame = (x, ins, inc)
                new_cnt += 1
            else:
                ins = self._in_sum
                inc = self._in_comp
                new_in_frame = None

            if future_top_out_frame is not None:
                s, c = self._neumaier_update(
                    ins, future_top_out_frame[1], future_top_out_frame[2]
                )
                total = s + (c + inc)
            else:
                total = ins + inc

        else:  # Empty `_in_stack`
            if fisfinite(x):
                new_in_frame = (x, x, 0.0)
                new_cnt += 1

                if future_top_out_frame is not None:
                    s, c = self._neumaier_update(
                        x, future_top_out_frame[1], future_top_out_frame[2]
                    )
                    total = s + c
                else:
                    total = x + 0.0  # Prevent `-0.0`

            else:
                new_in_frame = None

                if future_top_out_frame is not None:
                    total = future_top_out_frame[1] + future_top_out_frame[2]
                else:
                    total = 0.0

        if not fisfinite(total):
            self._raise_sum_overflow_overflowerror()

        self._st_new_out_stack = None
        self._st_new_in_frame = new_in_frame
        self._st_pop = evict
        self._st_total = total
        self._st_cnt = new_cnt
        self._staging = True
        return evicted

    def _rebalance_stage(self, x: float, /) -> float:
        in_stack = self._in_stack  # Never empty
        evicted = in_stack[0]
        new_cnt = self._cnt - 1
        new_out_stack = []

        s = 0.0
        c = 0.0
        for v in reversed(in_stack[1:]):
            s, c = r = self._neumaier_update(v, s, c)
            new_out_stack.append((v, s, c))
        future_top_out_frame = new_out_stack[-1] if len(new_out_stack) else None

        if fisfinite(x):
            new_in_frame = (x, x, 0.0)
            new_cnt += 1

            if future_top_out_frame is not None:
                s, c = self._neumaier_update(
                    x, future_top_out_frame[1], future_top_out_frame[2]
                )
                total = s + c
            else:
                total = x + 0.0  # Prevent `-0.0`

        else:
            new_in_frame = None

            if future_top_out_frame is not None:
                total = future_top_out_frame[1] + future_top_out_frame[2]
            else:
                total = 0.0

        if not fisfinite(total):
            self._raise_sum_overflow_overflowerror()

        self._st_new_out_stack = new_out_stack
        self._st_new_in_frame = new_in_frame
        self._st_pop = False
        self._st_total = total
        self._st_cnt = new_cnt
        self._staging = True
        return evicted

    def discard(self) -> None:
        self._staging = False

    def commit(self) -> None:
        if not self._staging:
            return

        if (new_out_stack := self._st_new_out_stack) is not None:
            self._in_stack = []
            self._in_sum = 0.0
            self._in_comp = 0.0
            self._out_stack = new_out_stack

        if (new_in_frame := self._st_new_in_frame) is not None:
            self._in_stack.append(new_in_frame[0])
            self._in_sum = new_in_frame[1]
            self._in_comp = new_in_frame[2]

        if self._st_pop:
            self._out_stack.pop()
        self._total = self._st_total
        self._cnt = self._st_cnt
        self._staging = False

    def clear(self) -> None:
        self._in_stack = []
        self._in_sum = 0.0
        self._in_comp = 0.0
        self._out_stack = []
        self._total = 0.0
        self._cnt = 0
        self._staging = False

    @property
    def total(self) -> float:
        return self._total

    def __len__(self) -> int:
        return self._cnt

    @staticmethod
    def _raise_sum_overflow_overflowerror() -> tp.Never:
        emsg = "Compensated sum overflows: total is non-finite"
        raise OverflowError(emsg)

    @staticmethod
    def _raise_evict_sum_from_empty_stack_valueerror() -> tp.Never:
        emsg = "Cannot evict from an empty compensated sum stack"
        raise ValueError(emsg)


class WindowedFloatSum(StateMaintainer[float, float]):
    """Sum state maintainer: compensated sliding-window total.

    The maintainer folds finite values only. Non-finite pushed values and
    non-finite evictions are ignored, and an empty or all-non-finite window
    reads ``NAN`` rather than the additive identity ``0.0``. A prepared
    transition whose candidate total would be non-finite raises
    ``OverflowError`` before any committed frame changes.
    """

    _compsum: _CompensatedSumv3

    @classmethod
    def from_data(cls, data: tp.Collection[float], /) -> tp.Self:
        # The accumulator owns the finite-only sliding total and filters the
        # activation window; ``sum`` never sees non-finite values.
        obj = object.__new__(cls)

        obj._compsum = _CompensatedSumv3.from_data(data)
        return obj

    @tp.override
    def prepare(self, x: float, eviction: float | None, /) -> None:
        # Stage first, then validate the evicted value; a mismatch discards the
        # staged transition and leaves committed state untouched.
        evict = eviction is not None and fisfinite(eviction)
        staged_eviction = self._compsum.stage(x, evict=evict)
        if evict and not fisclose(eviction, staged_eviction):  # type: ignore
            self._compsum.discard()
            raise_intolerant_float_eviction_valueerror("sum", eviction)

    @tp.override
    def discard(self) -> None:
        self._compsum.discard()

    @tp.override
    def commit(self) -> None:
        self._compsum.commit()

    @tp.override
    def read(self) -> float:
        # ``sum`` deliberately does not expose additive identity: a window
        # with no finite value reads ``NAN``, not ``0.0`` (ADR 0003 D2).
        return cs.total if len(cs := self._compsum) else NAN

    @tp.override
    def clear(self) -> None:
        self._compsum.clear()


class WindowedFloatMean(StateMaintainer[float, float]):
    """Mean state maintainer: compensated sliding-window mean.

    The mean is derived from the same finite-only compensated accumulator as
    ``WindowedFloatSum``; an empty or all-non-finite window reads ``NAN``, and
    a transition whose candidate total would be non-finite raises
    ``OverflowError`` during ``prepare``.
    """

    _compsum: _CompensatedSumv3

    @classmethod
    def from_data(cls, data: tp.Collection[float], /) -> tp.Self:
        obj = object.__new__(cls)

        obj._compsum = _CompensatedSumv3.from_data(data)
        return obj

    @tp.override
    def prepare(self, x: float, eviction: float | None, /) -> None:
        evict = eviction is not None and fisfinite(eviction)
        staged_eviction = self._compsum.stage(x, evict=evict)
        if evict and not fisclose(eviction, staged_eviction):  # type: ignore
            self._compsum.discard()
            raise_intolerant_float_eviction_valueerror("mean", eviction)

    @tp.override
    def discard(self) -> None:
        self._compsum.discard()

    @tp.override
    def commit(self) -> None:
        self._compsum.commit()

    @tp.override
    def read(self) -> float:
        # A window with no finite value has no mean; a non-empty accumulator
        # returns the compensated total divided by its finite count.
        return cs.total / cnt if (cnt := len(cs := self._compsum)) else NAN

    @tp.override
    def clear(self) -> None:
        self._compsum.clear()
