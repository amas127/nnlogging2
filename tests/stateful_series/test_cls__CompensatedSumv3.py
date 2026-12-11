"""Internal invariants of `_CompensatedSumv3`.

The maintainer-level behavior is covered by `test_cls_WindowedFloat.py` and
`test_cls_WindowedFloatSumAndMean.py`. This file keeps only the accumulator
internals that those suites cannot observe directly: the staged transition,
the rebuild path, and the eviction-side overflow.
"""

from collections import deque

import pytest

from statelog.stateful_series.states._windowed_float_sum_and_mean import (
    _CompensatedSumv3,
)


def _make(data, /):
    return _CompensatedSumv3.from_data(data)


def test_empty_state_reads_zero():
    objective = _make([])
    assert objective.total == 0.0
    assert len(objective) == 0


def test_stage_is_pending_until_commit():
    objective = _make([1.0, 2.0, 3.0])

    assert objective.stage(4.0, evict=False) is None
    assert objective.total == 6.0
    assert len(objective) == 3

    assert objective.stage(5.0, evict=False) is None
    assert objective.total == 6.0
    assert len(objective) == 3

    objective.commit()
    assert objective.total == 11.0
    assert len(objective) == 4


def test_evict_last_value_returns_evicted():
    objective = _make([7.0])

    assert objective.stage(2.5, evict=True) == 7.0
    assert objective.total == 7.0
    assert len(objective) == 1

    objective.commit()
    assert objective.total == 2.5
    assert len(objective) == 1


def test_evict_from_empty_stack_raises_valueerror_and_discards_pending():
    objective = _make([])
    with pytest.raises(ValueError, match="empty compensated sum stack"):
        objective.stage(1.0, evict=True)

    assert objective.stage(1.0, evict=False) is None
    with pytest.raises(ValueError, match="empty compensated sum stack"):
        objective.stage(2.0, evict=True)

    objective.commit()
    assert objective.total == 0.0
    assert len(objective) == 0


@pytest.mark.parametrize("window", [1, 2, 3, 4, 5], ids=lambda w: f"window-{w}")
def test_rebuild_boundary_keeps_count_and_exact_small_sum(window):
    data = [float(i) for i in range(1, window + 1)]
    mirror = deque(data, maxlen=window)
    objective = _make(data)

    for step in range(2 * window + 1):
        x = float(100 + step)
        assert objective.stage(x, evict=True) == mirror[0]
        objective.commit()
        mirror.append(x)

        assert objective.total == float(sum(mirror))
        assert len(objective) == window


@pytest.mark.parametrize(
    ("data", "setup", "x"),
    [
        pytest.param([1.0, 9e307], (), 9e307, id="rebalance"),
        pytest.param([1.0, 2.0, 9e307], (1.0,), 1.7e308, id="pop"),
    ],
)
def test_overflow_on_evict_raises_overflowerror_and_keeps_state(data, setup, x):
    objective = _make(data)
    for value in setup:
        objective.stage(value, evict=True)
        objective.commit()

    before_total = objective.total
    before_len = len(objective)
    with pytest.raises(OverflowError, match="Compensated sum overflows"):
        objective.stage(x, evict=True)

    assert objective.total == before_total
    assert len(objective) == before_len
    objective.commit()
    assert objective.total == before_total
    assert len(objective) == before_len
