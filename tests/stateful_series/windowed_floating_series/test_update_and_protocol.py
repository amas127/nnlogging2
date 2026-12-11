"""Tests for `WindowedFloatingSeries` construction, update, and two-phase protocol."""

import pytest

import statelog.stateful_series.series._windowed_floating_series as ss
from statelog.stateful_series.series._protocols import StatefulSeries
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

from .._oracles import SERIES_STATE_NAMES, isnan
from ._shared import (
    INF,
    NAN,
    FloatLikeObj,
    IndexOnlyObj,
    MyFloat,
    OpaqueObj,
    check_states,
    filled,
    ops,
    probe,
    series_with,
)


def test_construction_and_state_wiring():
    assert isinstance(ss.WindowedFloatingSeries(), StatefulSeries)
    factories = ss.WindowedFloatingSeries.state_factories
    expected = {
        "mean": WindowedFloatMean,
        "max": WindowedFloatMax,
        "min": WindowedFloatMin,
        "median": WindowedFloatMedian,
        "last": WindowedFloatLast,
        "sum": WindowedFloatSum,
    }
    assert tuple(factories) == tuple(expected)
    assert all(factories[k] == cls.from_data for k, cls in expected.items())
    assert ss.WindowedFloatingSeries.state_aliases == {"val": "last"}


@pytest.mark.parametrize(
    ("kwargs", "count", "expected"),
    [
        pytest.param({}, 20, tuple(map(float, range(4, 20))), id="default-16"),
        pytest.param({"maxsize": 3}, 4, (1.0, 2.0, 3.0), id="custom-3"),
        pytest.param({"maxsize": 1}, 3, (2.0,), id="one"),
    ],
)
def test_maxsize_bounds_window(kwargs, count, expected):
    series = ss.WindowedFloatingSeries(**kwargs)
    for v in range(count):
        series.update(float(v))
    assert series.snapshot() == expected


@pytest.mark.parametrize(
    "maxsize",
    [
        pytest.param(0, id="zero"),
        pytest.param(-1, id="negative"),
        pytest.param(True, id="true"),
        pytest.param(False, id="false"),
        pytest.param(1.5, id="float"),
        pytest.param("16", id="str"),
        pytest.param(None, id="none"),
    ],
)
def test_maxsize_raises_valueerror(maxsize):
    with pytest.raises(ValueError, match="positive integer maxsize"):
        ss.WindowedFloatingSeries(maxsize=maxsize)  # type: ignore


def test_update_stores_float_domain_values_raw():
    series = ss.WindowedFloatingSeries(maxsize=10)
    for value in (1.0, MyFloat(2.5), NAN, INF):
        assert series.update(value) is None
    snap = series.snapshot()
    assert snap[0] == 1.0
    assert snap[1] == 2.5
    assert type(snap[1]) is MyFloat
    assert isnan(snap[2])
    assert snap[3] == INF


# PEP 484's numeric tower puts int (and bool) in the float domain; the
# series normalizes them to builtin float before the lock.
@pytest.mark.parametrize(
    "value", [pytest.param(1, id="int"), pytest.param(True, id="bool")]
)
def test_update_normalizes_int_to_float(value):
    series = ss.WindowedFloatingSeries(maxsize=10)
    series.update(value)
    snap = series.snapshot()
    assert snap == (float(value),)
    assert type(snap[0]) is float
    check_states(series, [float(value)], SERIES_STATE_NAMES)


def test_update_hands_maintainers_float_input_types():
    events = []
    series = series_with(boundary=probe(events, "boundary"))(maxsize=4)
    series.get_state(("boundary",))
    for value in (1, True, 2.5, MyFloat(3.5)):
        series.update(value)
    series.update(4)  # evicts 1.0; the prepared value and eviction are floats

    assert [e[2:] for e in ops(events, "prepare")] == [
        (float, None),
        (float, None),
        (float, None),
        (MyFloat, None),
        (float, float),
    ]


@pytest.mark.parametrize(
    "active_states",
    [
        pytest.param((), id="no-active-state"),
        pytest.param(("mean",), id="mean-active"),
        pytest.param(("max",), id="max-active"),
    ],
)
def test_update_raises_valueerror_for_unrepresentable_int(active_states):
    series = filled([1.0], maxsize=4)
    if active_states:
        assert series.get_state(active_states) == dict.fromkeys(
            active_states, 1.0
        )
    assert set(series._states) == set(active_states)

    with pytest.raises(ValueError, match="float-representable"):
        series.update(10**400)

    assert series.snapshot() == (1.0,)
    assert set(series._states) == set(active_states)
    series.update(2.0)
    assert series.snapshot() == (1.0, 2.0)


@pytest.mark.parametrize(
    ("make_value", "match"),
    [
        pytest.param(lambda _: FloatLikeObj(), None, id="float-like"),
        pytest.param(lambda _: IndexOnlyObj(), None, id="index-only"),
        pytest.param(lambda _: [3.0], None, id="list"),
        pytest.param(lambda _: (3.0,), None, id="tuple"),
        pytest.param(lambda _: (v for v in [3.0]), None, id="generator"),
        pytest.param(lambda _: range(3), None, id="range"),
        pytest.param(lambda _: "oops", None, id="str"),
        pytest.param(lambda s: s, None, id="self"),
        pytest.param(lambda _: None, "NoneType", id="none"),
        pytest.param(lambda _: OpaqueObj(), "OpaqueObj", id="opaque"),
    ],
)
def test_update_raises_typeerror_for_non_float(make_value, match):
    series = filled([1.0], maxsize=10)
    with pytest.raises(TypeError, match=match):
        series.update(make_value(series))  # type: ignore
    assert series.snapshot() == (1.0,)


@pytest.mark.parametrize(
    ("exc", "discard_exc", "discards"),
    [
        pytest.param(ValueError("prepare rejected"), None, 1, id="rejected"),
        pytest.param(
            ValueError("prepare rejected"),
            RuntimeError("discard exploded"),
            1,
            id="rejected-discard-raises",
        ),
        pytest.param(
            KeyboardInterrupt("prepare interrupted"), None, 0, id="interrupted"
        ),
    ],
)
def test_update_is_atomic_when_a_prepare_fails(exc, discard_exc, discards):
    events = []
    cfg = {"prepare": exc, "discard": discard_exc}
    series = series_with(
        stable=probe(events, "stable"), bad=probe(events, "bad", cfg)
    )(maxsize=3)
    cfg_ok = {k: cfg.pop(k) for k in list(cfg)}
    series.update(1.0)
    series.update(2.0)
    names = ("mean", "stable", "bad")
    before = series.get_state(names)
    assert before == {"mean": 1.5, "stable": 2.0, "bad": 2.0}

    cfg.update(cfg_ok)
    with pytest.raises(type(exc), match=str(exc)):
        series.update(3.0)

    assert len(ops(events, "discard")) == discards
    assert ops(events, "commit") == []
    assert series.snapshot() == (1.0, 2.0)
    assert series.get_state(names) == before

    cfg.clear()
    series.update(3.0)
    assert series.snapshot() == (1.0, 2.0, 3.0)
    assert series.get_state(names) == {"mean": 2.0, "stable": 3.0, "bad": 3.0}


@pytest.mark.parametrize(
    "exc",
    [
        pytest.param(RuntimeError("commit rejected"), id="exception"),
        pytest.param(KeyboardInterrupt("commit interrupted"), id="interrupt"),
    ],
)
def test_update_clears_states_when_a_commit_fails(exc):
    events = []
    cfg = {}
    series = series_with(
        stable=probe(events, "stable"), flaky=probe(events, "flaky", cfg)
    )(maxsize=3)
    series.update(1.0)
    series.update(2.0)
    names = ("stable", "flaky")
    before = series.get_state(names)
    assert before == {"stable": 2.0, "flaky": 2.0}

    cfg["commit"] = exc
    with pytest.raises(type(exc), match=str(exc)):
        series.update(3.0)

    assert series.snapshot() == (1.0, 2.0)
    assert series._states == {}
    assert series.get_state(names) == before

    cfg.clear()
    series.update(3.0)
    assert series.snapshot() == (1.0, 2.0, 3.0)
    assert series.get_state(names) == {"stable": 3.0, "flaky": 3.0}


def test_get_state_read_failure_drops_maintainer_and_reactivates():
    events = []
    cfg = {"read": RuntimeError("read rejected")}
    series = series_with(flaky=probe(events, "flaky", cfg))(maxsize=3)
    series.update(1.0)
    series.update(2.0)

    with pytest.raises(RuntimeError, match="read rejected"):
        series.get_state(("mean", "flaky"))
    assert series.snapshot() == (1.0, 2.0)

    cfg.clear()
    assert series.get_state(("mean", "flaky")) == {"mean": 1.5, "flaky": 2.0}
    assert len(ops(events, "activate")) == 2


def test_mean_overflow_drops_only_that_state_until_window_scrolls():
    series = ss.WindowedFloatingSeries(maxsize=2)
    series.get_state(("last", "mean"))
    series.update(1e308)
    assert series.get_state(("mean",)) == {"mean": 1e308}

    series.update(1e308)
    assert "mean" not in series._states
    assert "last" in series._states
    assert series.snapshot() == (1e308, 1e308)
    assert series.get_state(("last",)) == {"last": 1e308}

    for _ in range(2):
        with pytest.raises(OverflowError):
            series.get_state(("last", "mean"))
        assert "mean" not in series._states

    series.update(-1e308)
    assert series.get_state(("last", "mean")) == {"last": -1e308, "mean": 0.0}
