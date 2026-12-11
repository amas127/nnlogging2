import math
from collections import deque

import pytest

from statelog.stateful_series.states._windowed_float_median import (
    WindowedFloatMedian,
)

from ._oracles import (
    MAINTAINER_FACTORIES,
    complex_stream_provider,
    isnan,
    nan_close,
    simple_series_provider,
    state_oracle,
)

_STATE_NAMES = [pytest.param(name, id=name) for name in MAINTAINER_FACTORIES]


@pytest.mark.parametrize("name", _STATE_NAMES)
def test_is_impl(name):
    factory = MAINTAINER_FACTORIES[name]
    assert callable(factory)
    maintainer = factory([])
    for method in ("prepare", "discard", "commit", "read", "clear"):
        assert callable(getattr(maintainer, method))


@pytest.mark.parametrize("name", _STATE_NAMES)
def test_empty_and_cleared_read(name):
    factory = MAINTAINER_FACTORIES[name]
    assert isnan(factory([]).read())
    maintainer = factory(simple_series_provider())
    maintainer.clear()
    assert isnan(maintainer.read())


@pytest.mark.parametrize("name", _STATE_NAMES)
def test_numerical_consistency_simple(name):
    series = simple_series_provider()
    maintainer = MAINTAINER_FACTORIES[name](series)
    assert nan_close(maintainer.read(), state_oracle(name, series))


@pytest.mark.parametrize("name", _STATE_NAMES)
@pytest.mark.parametrize("maxsize", [5, 10], ids=["window-5", "window-10"])
def test_continuous_numerical_comparison(name, maxsize):
    buf: deque[float] = deque(maxlen=maxsize)
    maintainer = MAINTAINER_FACTORIES[name]([])

    for x in complex_stream_provider(maxsize):
        evicted = buf[0] if len(buf) == maxsize else None
        buf.append(x)
        maintainer.prepare(x, evicted)
        maintainer.commit()
        assert nan_close(
            maintainer.read(), state_oracle(name, buf), abs_tol=1.0e-11
        )


@pytest.mark.parametrize("name", _STATE_NAMES)
@pytest.mark.parametrize(
    ("eviction", "expected_window"),
    [
        pytest.param(None, [1.0, 2.0, 3.0], id="push"),
        pytest.param(1.0, [2.0, 3.0], id="evict"),
    ],
)
def test_prepare_leaves_committed_state_unchanged(
    name, eviction, expected_window
):
    maintainer = MAINTAINER_FACTORIES[name]([1.0, 2.0])
    before = maintainer.read()
    maintainer.prepare(3.0, eviction)
    assert nan_close(maintainer.read(), before)
    maintainer.commit()
    assert nan_close(maintainer.read(), state_oracle(name, expected_window))


@pytest.mark.parametrize("name", _STATE_NAMES)
def test_rejected_prepare_discards_pending_transition(name):
    maintainer = MAINTAINER_FACTORIES[name]([])
    maintainer.prepare(1.0, None)
    with pytest.raises(ValueError):
        maintainer.prepare(2.0, 5.0)
    assert isnan(maintainer.read())
    maintainer.commit()
    assert isnan(maintainer.read())


@pytest.mark.parametrize("name", _STATE_NAMES)
def test_commit_without_prepare_is_noop(name):
    maintainer = MAINTAINER_FACTORIES[name]([1.0, 2.0])
    before = maintainer.read()
    maintainer.commit()
    assert nan_close(maintainer.read(), before)


@pytest.mark.parametrize("name", _STATE_NAMES)
def test_clear_between_prepare_and_commit_discards_pending(name):
    maintainer = MAINTAINER_FACTORIES[name]([1.0, 2.0])
    maintainer.prepare(3.0, None)
    maintainer.clear()
    maintainer.commit()
    assert isnan(maintainer.read())


@pytest.mark.parametrize("name", _STATE_NAMES)
def test_discard_discards_pending_transition(name):
    maintainer = MAINTAINER_FACTORIES[name]([1.0, 2.0])
    before = maintainer.read()
    maintainer.prepare(3.0, None)
    maintainer.discard()
    maintainer.commit()
    assert nan_close(maintainer.read(), before)


@pytest.mark.parametrize(
    ("name", "eviction"),
    [
        pytest.param("max", 5.0, id="max"),
        pytest.param("min", 0.0, id="min"),
        pytest.param("last", 5.0, id="last"),
        pytest.param("median", 5.0, id="median"),
    ],
)
def test_prepare_mismatched_eviction_raises_valueerror(name, eviction):
    maintainer = MAINTAINER_FACTORIES[name]([1.0, 2.0])
    before = maintainer.read()

    with pytest.raises(ValueError, match="Too far from eviction candidate"):
        maintainer.prepare(3.0, eviction)

    maintainer.commit()
    assert nan_close(maintainer.read(), before)


@pytest.mark.parametrize(
    ("name", "data", "x", "eviction", "window"),
    [
        pytest.param(
            "max",
            [999999.9999995, 1000000.0],
            0.0,
            999999.9999995,
            [1000000.0, 0.0],
            id="max-dominated-near-extreme",
        ),
        pytest.param(
            "max",
            [1e-13, 2e-13],
            float("nan"),
            1e-13,
            [2e-13, float("nan")],
            id="max-near-zero-dominated",
        ),
        pytest.param(
            "min",
            [1e-13, 0.0],
            5.0,
            1e-13,
            [0.0, 5.0],
            id="min-dominated-near-zero",
        ),
    ],
)
def test_dominated_near_extreme_eviction_does_not_pop(
    name, data, x, eviction, window
):
    maintainer = MAINTAINER_FACTORIES[name](data)

    maintainer.prepare(x, eviction)
    maintainer.commit()

    assert nan_close(maintainer.read(), state_oracle(name, window))


@pytest.mark.parametrize("name", _STATE_NAMES)
@pytest.mark.parametrize(
    "eviction",
    [
        pytest.param(float("nan"), id="nan"),
        pytest.param(float("+inf"), id="positive-infinity"),
        pytest.param(float("-inf"), id="negative-infinity"),
    ],
)
def test_nonfinite_eviction_does_not_pop(name, eviction):
    maintainer = MAINTAINER_FACTORIES[name]([1.0, 2.0])

    maintainer.prepare(3.0, eviction)
    maintainer.commit()

    expected = state_oracle(name, [1.0, 2.0, 3.0])
    assert nan_close(maintainer.read(), expected)


def _finite_sorted(values):
    return sorted(v for v in values if math.isfinite(v))


def test_median_continuous_multiset_matches_window():
    window: deque[float] = deque(maxlen=7)
    maintainer = WindowedFloatMedian.from_data([])

    for x in complex_stream_provider(3):
        evicted = window[0] if len(window) == window.maxlen else None
        window.append(x)
        maintainer.prepare(x, evicted)
        maintainer.commit()

        assert maintainer._sorted == _finite_sorted(window)
        assert nan_close(maintainer.read(), state_oracle("median", window))


def test_median_exact_duplicate_eviction_keeps_multiset():
    maintainer = WindowedFloatMedian.from_data([1.0, 1.0, 2.0, 3.0, 3.0])

    maintainer.prepare(4.0, 1.0)
    maintainer.commit()

    assert maintainer._sorted == [1.0, 2.0, 3.0, 3.0, 4.0]
    assert maintainer.read() == 3.0


@pytest.mark.parametrize(
    ("window", "eviction", "x"),
    [
        pytest.param([1.0, 2.0, 3.0], 5.0, 4.0, id="above-max"),
        pytest.param([1.0, 2.0, 3.0], 0.0, 4.0, id="below-min"),
        pytest.param([1.0, 10.0, 100.0], 2.0, 50.0, id="between-nearer-left"),
        pytest.param([1.0, 10.0, 100.0], 6.0, 50.0, id="between-nearer-right"),
        pytest.param([1.0, 1.0, 2.0], 1.5, 3.0, id="tie-prefers-left"),
    ],
)
def test_median_mismatched_eviction_raises_valueerror(window, eviction, x):
    maintainer = WindowedFloatMedian.from_data(window)
    before = maintainer._sorted.copy()

    with pytest.raises(ValueError, match="Too far from eviction candidate"):
        maintainer.prepare(x, eviction)

    assert maintainer._sorted == before
    maintainer.commit()
    assert maintainer._sorted == before


def test_median_near_tolerance_eviction_pops_nearest():
    # `fisclose` is a tolerance guard, not exact equality: an absent eviction
    # within tolerance is accepted and removes the nearest stored value. Any
    # larger deviation is rejected; see the mismatch cases above.
    maintainer = WindowedFloatMedian.from_data([1.0, 10.0])

    maintainer.prepare(4.0, 1.0 + 5e-13)
    maintainer.commit()

    assert maintainer._sorted == [4.0, 10.0]


@pytest.mark.parametrize(
    ("window", "expected"),
    [
        pytest.param([1e308, 1e308], 1e308, id="same-max"),
        pytest.param([1e308, 1.5e308], 1.25e308, id="different-max"),
        pytest.param([-1e308, -1.5e308], -1.25e308, id="negative-max"),
        pytest.param([1.7e308, 1.7e308], 1.7e308, id="near-float-max"),
    ],
)
def test_median_even_midpoint_avoids_overflow(window, expected):
    assert WindowedFloatMedian.from_data(window).read() == expected


def test_median_even_midpoint_subnormal_underflow_is_accepted():
    # ADR 0003 D5 keeps subnormal precision outside the supported regime;
    # pin the trade-off so a future change is deliberate.
    assert WindowedFloatMedian.from_data([5e-324, 5e-324]).read() == 0.0
