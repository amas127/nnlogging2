"""Tests for `WindowedFloatingSeries` reads, lifecycle, subclassing, and walk."""

import random

import pytest

import statelog.stateful_series.series._windowed_floating_series as ss

from .._oracles import SERIES_STATE_NAMES, isnan
from ._shared import (
    INF,
    NAN,
    AliasSeries,
    check_states,
    filled,
    probe,
    series_with,
)


@pytest.mark.parametrize(
    "names",
    [
        pytest.param(SERIES_STATE_NAMES, id="declared-order"),
        pytest.param(SERIES_STATE_NAMES[::-1], id="reversed-order"),
        pytest.param(("median", "mean", "val"), id="subset"),
        pytest.param(("val", "last", "val"), id="repeated-alias"),
    ],
)
def test_get_state_matches_oracle_in_request_order(names):
    window = [1.0, 2.0, 3.0, 4.0]
    check_states(filled(window, maxsize=8), window, names)


def test_get_state_accepts_any_collection():
    series = filled([1.0, 2.0], maxsize=4)
    assert series.get_state(iter(["mean", "max"])) == {  # type: ignore[bad-argument-type]
        "mean": 1.5,
        "max": 2.0,
    }
    assert series.get_state([]) == {}
    assert series.get_state(()) == {}


@pytest.mark.parametrize(
    "stream",
    [
        pytest.param((), id="empty"),
        pytest.param((INF, -INF, NAN), id="all-nonfinite"),
    ],
)
def test_get_state_reads_nan_without_finite_values(stream):
    series = filled(stream, maxsize=4)
    got = series.get_state(SERIES_STATE_NAMES)
    assert tuple(got) == SERIES_STATE_NAMES
    assert all(isnan(v) for v in got.values())
    assert len(series.snapshot()) == len(stream)


@pytest.mark.parametrize(
    ("series_cls", "labels", "bad"),
    [
        pytest.param(
            ss.WindowedFloatingSeries, ["bogus"], "bogus", id="unknown"
        ),
        pytest.param(
            ss.WindowedFloatingSeries, ["mean", "bogus"], "bogus", id="mixed"
        ),
        pytest.param(
            ss.WindowedFloatingSeries, ["lastval"], "lastval", id="removed-name"
        ),
        pytest.param(ss.WindowedFloatingSeries, "last", "l", id="bare-string"),
        pytest.param(AliasSeries, ["a"], "a", id="alias-chain"),
    ],
)
def test_get_state_raises_valueerror_for_invalid_label(series_cls, labels, bad):
    series = filled([1.0, 2.0], maxsize=4, series_cls=series_cls)
    with pytest.raises(ValueError, match=f"Invalid state {bad!r}") as ei:
        series.get_state(labels)  # type: ignore[arg-type]
    for name in SERIES_STATE_NAMES:
        assert name in str(ei.value)


def test_get_state_overflowing_activation_raises_uncached():
    stream = (1.7e308, 1.7e308, -1.7e308)
    series = filled(stream, maxsize=3)
    for _ in range(2):
        with pytest.raises(OverflowError):
            series.get_state(["mean"])
        assert "mean" not in series._states
    assert series.snapshot() == stream


def test_clear_empties_window_and_drops_states():
    series = filled([1.0, 2.0, 3.0], maxsize=2)
    check_states(series, [2.0, 3.0], SERIES_STATE_NAMES)

    series.clear()
    series.clear()  # idempotent
    assert series.snapshot() == ()
    assert all(isnan(v) for v in series.get_state(SERIES_STATE_NAMES).values())

    series.update(10.0)
    series.update(20.0)
    assert series.snapshot() == (10.0, 20.0)
    check_states(series, [10.0, 20.0], SERIES_STATE_NAMES)


def test_snapshot_is_an_isolated_bounded_copy():
    series = ss.WindowedFloatingSeries(maxsize=3)
    assert series.snapshot() == ()

    series.update(1.0)
    series.update(NAN)
    snap = series.snapshot()
    assert isinstance(snap, tuple)
    assert snap[0] == 1.0 and isnan(snap[1])

    series.update(3.0)
    series.update(4.0)
    assert len(snap) == 2
    assert series.snapshot()[1:] == (3.0, 4.0)
    assert len(series.snapshot()) == 3


def test_iteration_walks_a_snapshot():
    series = filled([1.0, 2.0, 3.0], maxsize=10)
    assert list(series) == [1.0, 2.0, 3.0]
    for value in series:
        series.update(value + 10.0)
    assert series.snapshot() == (1.0, 2.0, 3.0, 11.0, 12.0, 13.0)


def test_subclass_registers_new_state_and_aliases():
    events = []
    series = series_with(count=probe(events, "count"))(maxsize=3)
    for v in (1.0, NAN, 2.0, 3.0):
        series.update(v)
    assert series.get_state(["count", "last"]) == {"count": 2.0, "last": 3.0}
    series.clear()
    assert series.get_state(["count"]) == {"count": 0.0}

    aliased = filled([1.0, 2.0], maxsize=4, series_cls=AliasSeries)
    got = aliased.get_state(("tail", "val", "last", "b"))
    assert tuple(got) == ("tail", "val", "last", "b")
    assert set(got.values()) == {2.0}


def test_two_series_do_not_share_state():
    a = filled([1.0, 2.0], maxsize=4)
    b = filled([9.0], maxsize=4)
    assert a.get_state(["last"]) == {"last": 2.0}
    assert b.get_state(["last"]) == {"last": 9.0}
    b.clear()
    assert a.get_state(["last"]) == {"last": 2.0}


def _random_value(rng: random.Random) -> float:
    roll = rng.random()
    if roll < 0.7:
        return rng.gauss(0.0, 1.0)
    if roll < 0.85:
        return NAN
    return INF if rng.random() < 0.5 else -INF


@pytest.mark.parametrize("maxsize", [1, 2, 5, 16, 40])
def test_states_match_mirrored_window(maxsize):
    """Seeded walk of update/clear/read/snapshot against a mirrored window."""
    rng = random.Random(20240903 + maxsize)
    series = ss.WindowedFloatingSeries(maxsize=maxsize)
    window: list[float] = []

    for _ in range(120):
        op = rng.random()
        if op < 0.7:
            v = _random_value(rng)
            series.update(v)
            window.append(v)
            del window[: max(0, len(window) - maxsize)]
        elif op < 0.78:
            series.clear()
            window.clear()
        elif op < 0.95:
            check_states(series, window, SERIES_STATE_NAMES)
        else:
            snap = series.snapshot()
            assert len(snap) == len(window)
            for a, b in zip(snap, window, strict=True):
                assert (isnan(a) and isnan(b)) or a == b

    check_states(series, window, SERIES_STATE_NAMES)
