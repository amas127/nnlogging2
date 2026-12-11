"""Arithmetic behavior shared by `WindowedFloatSum` and `WindowedFloatMean`.

Both states are the same compensated sliding-window accumulator with a
different reading rule, so their contract is tested once here and
parametrized over the two classes. The generic maintainer protocol lives in
`test_cls_WindowedFloat.py`.
"""

import math
from collections import deque

import pytest

from statelog.stateful_series.states._windowed_float_sum_and_mean import (
    WindowedFloatMean,
    WindowedFloatSum,
)

from ._oracles import (
    eviction_stream,
    mean_fsum,
    simple_series_provider,
    state_oracle,
)

_SUBJECTS = [
    pytest.param(WindowedFloatSum, "sum", id="sum"),
    pytest.param(WindowedFloatMean, "mean", id="mean"),
]


def _window_reference(name, window):
    return state_oracle("sum", window) if name == "sum" else mean_fsum(window)


@pytest.mark.parametrize("cls,name", _SUBJECTS)
def test_all_nonfinite_reads_nan(cls, name):
    assert math.isnan(cls.from_data([float("nan"), float("inf")]).read())


@pytest.mark.parametrize(
    ("cls", "data", "expected"),
    [
        pytest.param(
            WindowedFloatSum,
            simple_series_provider(),
            4.0,
            id="sum-finite-only",
        ),
        pytest.param(WindowedFloatSum, (1.0, 2.0, 3.0), 6.0, id="sum-tuple"),
        pytest.param(
            WindowedFloatSum,
            [1e16, 1.0, 1.0],
            1.0000000000000002e16,
            id="sum-1e16",
        ),
        pytest.param(
            WindowedFloatSum,
            [1e9, 1e-7, 1e-7],
            1000000000.0000002,
            id="sum-1e9",
        ),
        pytest.param(
            WindowedFloatSum,
            [1e308, -1e308, 1e-300],
            1e-300,
            id="sum-cancel-max",
        ),
        pytest.param(
            WindowedFloatMean,
            simple_series_provider(),
            4.0 / 3.0,
            id="mean-finite-only",
        ),
        pytest.param(WindowedFloatMean, (1.0, 2.0, 3.0), 2.0, id="mean-tuple"),
        pytest.param(
            WindowedFloatMean,
            [1e16, 1.0, 1.0],
            3333333333333334.0,
            id="mean-1e16",
        ),
        pytest.param(
            WindowedFloatMean,
            [1e9, 1e-7, 1e-7],
            333333333.33333343,
            id="mean-1e9",
        ),
        pytest.param(
            WindowedFloatMean,
            [1e308, -1e308, 1e-300],
            3.3333333333333334e-301,
            id="mean-cancel-max",
        ),
    ],
)
def test_from_data_matches_reference(cls, data, expected):
    assert cls.from_data(data).read() == expected


@pytest.mark.parametrize("cls,name", _SUBJECTS)
@pytest.mark.parametrize("window", [1, 2, 3, 5], ids=lambda w: f"window-{w}")
def test_eviction_matches_mirrored_window(cls, name, window):
    data = [float(i) for i in range(1, window + 1)]
    mirror = deque(data, maxlen=window)
    maintainer = cls.from_data(data)

    for x in eviction_stream():
        maintainer.prepare(x, mirror[0])
        maintainer.commit()
        mirror.append(x)
        expected = _window_reference(name, mirror)
        if name == "sum":
            assert maintainer.read() == expected
        else:
            assert math.isclose(maintainer.read(), expected, rel_tol=1e-12)


@pytest.mark.parametrize("cls,name", _SUBJECTS)
def test_evict_last_value_reads_nan_then_recovers(cls, name):
    maintainer = cls.from_data([7.0])
    maintainer.prepare(float("nan"), 7.0)
    maintainer.commit()
    assert math.isnan(maintainer.read())

    maintainer.prepare(5.0, None)
    maintainer.commit()
    assert maintainer.read() == 5.0


@pytest.mark.parametrize("cls,name", _SUBJECTS)
def test_nonfinite_pushes_are_ignored(cls, name):
    maintainer = cls.from_data([1.0, 2.0])
    before = 3.0 if name == "sum" else 1.5

    for x in (float("nan"), float("inf"), float("-inf")):
        maintainer.prepare(x, None)
        maintainer.commit()
        assert maintainer.read() == before

    maintainer.prepare(3.0, None)
    maintainer.commit()
    assert maintainer.read() == (6.0 if name == "sum" else 2.0)


@pytest.mark.parametrize("cls,name", _SUBJECTS)
def test_nonfinite_eviction_on_empty_is_ignored(cls, name):
    maintainer = cls.from_data([])
    maintainer.prepare(3.0, float("nan"))
    maintainer.commit()
    assert maintainer.read() == 3.0


@pytest.mark.parametrize(
    ("cls", "data", "eviction", "expected"),
    [
        pytest.param(
            WindowedFloatSum, [1e-13, 1.0], 2e-13, 4.0, id="sum-near-zero"
        ),
        pytest.param(
            WindowedFloatSum, [1.0, 2.0], 1.0 + 1e-13, 5.0, id="sum-near-dup"
        ),
        pytest.param(
            WindowedFloatMean, [1e-13, 1.0], 2e-13, 2.0, id="mean-near-zero"
        ),
        pytest.param(
            WindowedFloatMean, [1.0, 2.0], 1.0 + 1e-13, 2.5, id="mean-near-dup"
        ),
    ],
)
def test_eviction_within_tolerance_is_accepted(cls, data, eviction, expected):
    maintainer = cls.from_data(data)
    maintainer.prepare(3.0, eviction)
    maintainer.commit()
    assert maintainer.read() == expected


@pytest.mark.parametrize(
    ("cls", "data", "x", "eviction", "match", "expected"),
    [
        pytest.param(
            WindowedFloatSum,
            [],
            2.0,
            5.0,
            "compensated sum stack",
            3.0,
            id="sum-evict-from-empty",
        ),
        pytest.param(
            WindowedFloatSum,
            [1.0, 2.0],
            3.0,
            5.0,
            "Too far from eviction candidate",
            6.0,
            id="sum-mismatched-eviction",
        ),
        pytest.param(
            WindowedFloatMean,
            [],
            2.0,
            5.0,
            "compensated sum stack",
            3.0,
            id="mean-evict-from-empty",
        ),
        pytest.param(
            WindowedFloatMean,
            [1.0, 2.0],
            3.0,
            5.0,
            "Too far from eviction candidate",
            2.0,
            id="mean-mismatched-eviction",
        ),
    ],
)
def test_failed_prepare_raises_valueerror_and_discards_pending(
    cls, data, x, eviction, match, expected
):
    maintainer = cls.from_data(data)

    with pytest.raises(ValueError, match=match):
        maintainer.prepare(x, eviction)

    maintainer.commit()
    maintainer.prepare(3.0, None)
    maintainer.commit()
    assert maintainer.read() == expected


@pytest.mark.parametrize("cls,name", _SUBJECTS)
@pytest.mark.parametrize(
    "data",
    [
        pytest.param([9e307, 9e307], id="overflow"),
        # Every accumulator prefix must stay finite (ADR-0003 D5).
        pytest.param([1.7e308, 1.7e308, -1.7e308], id="cancelling-extremes"),
    ],
)
def test_from_data_raises_overflowerror(cls, name, data):
    with pytest.raises(OverflowError, match="Compensated sum overflows"):
        cls.from_data(data)


@pytest.mark.parametrize(
    ("cls", "data", "x", "eviction", "recovery", "expected"),
    [
        pytest.param(
            WindowedFloatSum, [1e308], 1e308, None, -1e308, 0.0, id="sum-push"
        ),
        pytest.param(
            WindowedFloatSum,
            [1.0, 9e307],
            9e307,
            1.0,
            -9e307,
            1.0,
            id="sum-evict",
        ),
        pytest.param(
            WindowedFloatMean, [1e308], 1e308, None, -1e308, 0.0, id="mean-push"
        ),
        pytest.param(
            WindowedFloatMean,
            [1.0, 9e307],
            9e307,
            1.0,
            -9e307,
            1.0 / 3.0,
            id="mean-evict",
        ),
    ],
)
def test_overflowing_prepare_raises_overflowerror_and_keeps_committed_state(
    cls, data, x, eviction, recovery, expected
):
    maintainer = cls.from_data(data)
    before = maintainer.read()

    with pytest.raises(OverflowError, match="Compensated sum overflows"):
        maintainer.prepare(x, eviction)

    assert maintainer.read() == before
    maintainer.commit()
    assert maintainer.read() == before

    maintainer.prepare(recovery, None)
    maintainer.commit()
    assert maintainer.read() == expected


@pytest.mark.parametrize(
    ("cls", "initial", "expected"),
    [
        pytest.param(WindowedFloatSum, 1.0000000000000002e16, 3.0, id="sum"),
        pytest.param(WindowedFloatMean, 3333333333333334.0, 1.0, id="mean"),
    ],
)
def test_cancellation_survives_eviction(cls, initial, expected):
    maintainer = cls.from_data([1e16, 1.0, 1.0])
    assert maintainer.read() == initial

    maintainer.prepare(1.0, 1e16)
    maintainer.commit()
    assert maintainer.read() == expected

    for _ in range(2):
        maintainer.prepare(1.0, 1.0)
        maintainer.commit()
        assert maintainer.read() == expected
