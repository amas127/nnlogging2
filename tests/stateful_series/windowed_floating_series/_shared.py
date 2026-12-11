"""Shared helpers for `WindowedFloatingSeries` tests."""

import math
from typing import ClassVar

import statelog._typings as tp
import statelog.stateful_series.series._windowed_floating_series as ss
from statelog.stateful_series.states._protocols import (
    StateMaintainer,
    StateMaintainerFactory,
)

from .._oracles import nan_close, state_oracle

NAN = float("nan")
INF = float("inf")


class FloatLikeObj:
    def __float__(self) -> float:
        return 2.5


class IndexOnlyObj:
    def __index__(self) -> int:
        return 7


class OpaqueObj:
    pass


class MyFloat(float):
    pass


class ProbeMaintainer(StateMaintainer[float, float]):
    """Two-phase finite counter with injectable per-op failures."""

    def __init__(self, data, label, events, cfg):
        self._label, self._events, self._cfg = label, events, cfg
        self._count = sum(1 for v in data if math.isfinite(v))
        self._pending: int | None = None
        events.append((label, "activate"))

    def _hook(self, op, *extra):
        self._events.append((self._label, op, *extra))
        if (exc := self._cfg.get(op)) is not None:
            raise exc

    @tp.override
    def prepare(self, x, eviction, /):
        self._hook(
            "prepare", type(x), None if eviction is None else type(eviction)
        )
        c = self._count - int(eviction is not None and math.isfinite(eviction))
        self._pending = c + int(math.isfinite(x))

    @tp.override
    def discard(self):
        self._hook("discard")
        self._pending = None

    @tp.override
    def commit(self):
        self._hook("commit")
        if self._pending is not None:
            self._count, self._pending = self._pending, None

    @tp.override
    def read(self):
        self._hook("read")
        return float(self._count)

    @tp.override
    def clear(self):
        self._count, self._pending = 0, None


def probe(events, label, cfg=None) -> StateMaintainerFactory:
    cfg = {} if cfg is None else cfg
    return lambda data: ProbeMaintainer(data, label, events, cfg)


def series_with(**factories):
    class _Series(ss.WindowedFloatingSeries):
        state_factories: ClassVar[dict[str, StateMaintainerFactory]] = {
            **ss.WindowedFloatingSeries.state_factories,
            **factories,
        }

    return _Series


class AliasSeries(ss.WindowedFloatingSeries):
    state_aliases: ClassVar[dict[str, str]] = {
        **ss.WindowedFloatingSeries.state_aliases,
        "tail": "last",
        "a": "b",
        "b": "last",
    }


def filled(values, *, maxsize=16, series_cls=ss.WindowedFloatingSeries):
    series = series_cls(maxsize=maxsize)
    for value in values:
        series.update(value)
    return series


def ops(events, op):
    return [e for e in events if e[1] == op]


def check_states(series, window, names):
    got = series.get_state(tuple(names))
    assert tuple(got) == tuple(dict.fromkeys(names))
    for n, v in got.items():
        expected = state_oracle("last" if n == "val" else n, window)
        assert nan_close(v, expected, abs_tol=1.0e-12), (
            f"state {n!r}: got {v}, oracle {expected}, window {window!r}"
        )
