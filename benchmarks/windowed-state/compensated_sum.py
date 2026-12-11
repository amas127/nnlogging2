"""Microbenchmark for the shipped windowed sum/mean accumulator.

Target: ``_CompensatedSumv3`` in
``src/statelog/stateful_series/states/_windowed_float_sum_and_mean.py``.
The accumulator backs both ``WindowedFloatSum`` and ``WindowedFloatMean``.

Rows are ns per operation, except ``from_data`` (ns per element). The
``stackless/update`` row is the plain running-sum baseline (one add and one
subtract per update, no compensation); it is a speed reference, not a
numerical one. For each size, a contract check compares ``from_data`` and
one window transition against ``math.fsum`` before timing starts.

Run with the project interpreter:

    uv run --group=perf python benchmarks/windowed-state/compensated_sum.py

Each row is the best of ``_ROUNDS`` alternating rounds, so a single OS or GC
pause does not move it. The data value is constant, so the caller-side fetch
of ``x`` is not measured.
"""

import math
import platform
import random
import time
from collections.abc import Callable

from statelog.stateful_series.states._windowed_float_sum_and_mean import (
    _CompensatedSumv3,
)

SIZES: tuple[int, ...] = (16, 256, 2048, 8192)
_ROUNDS = 7
_BUDGET_NS = 20_000_000
_MAX_ITERS = 100_000
_X = 0.123456789
_DATA: list[float] = [
    random.Random(0).uniform(-1e6, 1e6) for _ in range(max(SIZES))
]

type Op = Callable[[], object]
type MakeOp = Callable[[], Op]

CASES: tuple[str, ...] = (
    "from_data",
    "push/stage",
    "push/stage+commit",
    "evict/stage",
    "rebuild/stage",
    "window/stage+commit",
    "total",
    "stackless/update",
)


def _same(a: float, b: float) -> bool:
    return math.isclose(a, b, rel_tol=1e-12, abs_tol=1e-12)


def _check_contract(data: list[float], /) -> None:
    """Guard against accumulator API or arithmetic drift before timing."""
    summation = _CompensatedSumv3.from_data(data)
    expected = math.fsum(data)
    if not _same(summation.total, expected):
        raise AssertionError(
            f"from_data total {summation.total!r} != {expected!r}"
        )

    evicted = summation.stage(_X, evict=True)
    if evicted != data[0]:
        raise AssertionError(f"evicted {evicted!r} != {data[0]!r}")
    summation.commit()
    expected = math.fsum([*data[1:], _X])
    if not _same(summation.total, expected):
        raise AssertionError(
            f"window total {summation.total!r} != {expected!r}"
        )


def _measure(op: Op, iters: int) -> int:
    start = time.perf_counter_ns()
    for _ in range(iters):
        op()
    return time.perf_counter_ns() - start


def _time_ns(make_op: MakeOp, /) -> float:
    """Return one batch's ns/op on freshly built state."""
    op = make_op()
    for _ in range(10):
        op()

    probe = max(1, _measure(op, 20) // 20)
    iters = max(1, min(_MAX_ITERS, _BUDGET_NS // probe))
    return _measure(op, iters) / iters


def _best_ns(make_op: MakeOp, /) -> float:
    return min(_time_ns(make_op) for _ in range(_ROUNDS))


def _make_from_data(data: list[float], /) -> Op:
    return lambda: _CompensatedSumv3.from_data(data)


def _make_push(data: list[float], /, *, commit: bool) -> MakeOp:
    def make() -> Op:
        summation = _CompensatedSumv3.from_data(data)
        if commit:

            def op() -> None:
                summation.stage(_X, evict=False)
                summation.commit()

        else:

            def op() -> None:
                summation.stage(_X, evict=False)

        return op

    return make


def _make_evict(data: list[float], /) -> MakeOp:
    def make() -> Op:
        summation = _CompensatedSumv3.from_data(data)
        # Drain the in-stack into the out-stack once, then stage without
        # committing so the out-stack stays populated.
        summation.stage(_X, evict=True)
        summation.commit()

        def op() -> None:
            summation.stage(_X, evict=True)

        return op

    return make


def _make_rebuild(data: list[float], /) -> MakeOp:
    def make() -> Op:
        summation = _CompensatedSumv3.from_data(data)

        def op() -> None:
            # Not committed: every call rebuilds the out-stack from scratch.
            summation.stage(_X, evict=True)

        return op

    return make


def _make_window(data: list[float], /) -> MakeOp:
    def make() -> Op:
        summation = _CompensatedSumv3.from_data(data)

        def op() -> None:
            summation.stage(_X, evict=True)
            summation.commit()

        return op

    return make


def _make_total(data: list[float], /) -> MakeOp:
    def make() -> Op:
        summation = _CompensatedSumv3.from_data(data)
        summation.stage(_X, evict=True)
        summation.commit()

        def op() -> float:
            return summation.total

        return op

    return make


class _Stackless:
    """Plain running-sum baseline; not compensated."""

    __slots__ = ("_evicted", "_sum")

    def __init__(self, data: list[float], /) -> None:
        self._sum = math.fsum(data)
        self._evicted = data[0]

    def update(self, x: float, /) -> None:
        self._sum += x
        self._sum -= self._evicted


def _make_stackless(data: list[float], /) -> MakeOp:
    def make() -> Op:
        summation = _Stackless(data)

        def op() -> None:
            summation.update(_X)

        return op

    return make


def _makers(n: int, /) -> dict[str, MakeOp]:
    data = _DATA[:n]
    return {
        "from_data": lambda: _make_from_data(data),
        "push/stage": _make_push(data, commit=False),
        "push/stage+commit": _make_push(data, commit=True),
        "evict/stage": _make_evict(data),
        "rebuild/stage": _make_rebuild(data),
        "window/stage+commit": _make_window(data),
        "total": _make_total(data),
        "stackless/update": _make_stackless(data),
    }


def main() -> None:
    print(
        f"CPython {platform.python_version()} | ns/op; from_data is ns/element"
    )
    header = f"{"n":>6} " + " ".join(f"{case:>20}" for case in CASES)
    print(header)
    print("-" * len(header))
    for n in SIZES:
        _check_contract(_DATA[:n])
        row = {case: _best_ns(make) for case, make in _makers(n).items()}
        row["from_data"] /= n
        print(f"{n:>6} " + " ".join(f"{row[case]:>20.3f}" for case in CASES))


if __name__ == "__main__":
    main()
