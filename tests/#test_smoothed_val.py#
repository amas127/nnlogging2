import pytest as pt
import numpy.random as rd
import math
import numpy as np

import nnlogging2._smoothed_val as sv
import nnlogging2._typings as tp


NM = sv.NullableMetric
NNM = sv.NonnullableMetric


def test_nm_update_single_float():
    """call .update() with single float and check"""
    m = NM(maxlen=10)
    m.update(1.0)
    assert len(m) == 1
    assert m[0] == 1.0
    m.update(2.5)
    assert len(m) == 2
    assert m[1] == 2.5


def test_nm_update_single_none():
    """call .update() with single None and check"""
    m = NM(maxlen=10)
    m.update(None)
    assert len(m) == 1
    assert math.isnan(m[0])


def test_nm_update_iter():
    """call .update() with Iterable[float | None] and check"""
    m = NM(maxlen=10)
    m.update([1.0, None, 2.0])
    assert len(m) == 3
    assert m[0] == 1.0
    assert math.isnan(m[1])
    assert m[2] == 2.0


def test_nm_update_norecognize():
    """call .update() with exception type instance and assert exception raised"""
    m = NM(maxlen=10)

    class Dummy:
        pass

    with pt.raises(TypeError):
        m.update(Dummy())  # type: ignore


@pt.fixture
def random_nm():
    """randomly generate a NM inst. Possibly underfilled or overfilled."""
    maxlen = rd.randint(10, 100)
    m = NM(maxlen=maxlen)
    num_updates = rd.randint(1, maxlen * 2)
    vals = []
    for _ in range(num_updates):
        if rd.random() < 0.2:
            m.update(None)
            vals.append(float("nan"))
        else:
            val = rd.random()
            m.update(val)
            vals.append(val)
    return m, vals[-maxlen:]


def test_nm_median(random_nm):
    """check median property"""
    m, expected_vals = random_nm
    expected = float(np.nanmedian(expected_vals))
    assert math.isclose(m.median, expected, rel_tol=1e-9) or (
        math.isnan(m.median) and math.isnan(expected)
    )


def test_nm_mean(random_nm):
    """check mean property"""
    m, expected_vals = random_nm
    expected = float(np.nanmean(expected_vals))
    assert math.isclose(m.mean, expected, rel_tol=1e-9) or (
        math.isnan(m.mean) and math.isnan(expected)
    )


def test_nm_max(random_nm):
    """check max property"""
    m, expected_vals = random_nm
    if not any(not math.isnan(v) for v in expected_vals):
        assert math.isnan(m.max)
        return
    expected = float(np.nanmax(expected_vals))
    assert math.isclose(m.max, expected, rel_tol=1e-9)


def test_nm_lastval(random_nm):
    """check lastval property"""
    m, expected_vals = random_nm
    expected = float("nan")
    for v in reversed(expected_vals):
        if not math.isnan(v):
            expected = v
            break
    assert math.isclose(m.lastval, expected, rel_tol=1e-9) or (
        math.isnan(m.lastval) and math.isnan(expected)
    )


def test_nnm_update_single_float():
    """call .update() with single float and check"""
    m = NNM(maxlen=10)
    m.update(1.0)
    assert len(m) == 1
    assert m[0] == 1.0


def test_nnm_update_single_none():
    """call .update() with single None and assert exception raised"""
    m = NNM(maxlen=10)
    with pt.raises(TypeError):
        m.update(None)  # type: ignore


def test_nnm_update_iter():
    """call .update() with Iterable[float] and check"""
    m = NNM(maxlen=10)
    m.update([1.0, 2.0, 3.0])
    assert len(m) == 3
    assert list(m) == [1.0, 2.0, 3.0]


def test_nnm_update_norecognize():
    """call .update() with exception type instance and assert exception raised"""
    m = NNM(maxlen=10)

    class Dummy:
        pass

    with pt.raises(TypeError):
        m.update(Dummy())  # type: ignore


@pt.fixture
def random_nnm():
    """randomly generate a NNM inst. Possibly underfilled or overfilled."""
    maxlen = rd.randint(10, 100)
    m = NNM(maxlen=maxlen)
    num_updates = rd.randint(1, maxlen * 2)
    vals = rd.random(num_updates).tolist()
    m.update(vals)
    return m, vals[-maxlen:]


def test_nnm_median(random_nnm):
    """check median property"""
    m, expected_vals = random_nnm
    expected = float(np.median(expected_vals))
    assert math.isclose(m.median, expected, rel_tol=1e-9)


def test_nnm_mean(random_nnm):
    """check mean property"""
    m, expected_vals = random_nnm
    expected = float(np.mean(expected_vals))
    assert math.isclose(m.mean, expected, rel_tol=1e-9)


def test_nnm_max(random_nnm):
    """check max property"""
    m, expected_vals = random_nnm
    expected = float(np.max(expected_vals))
    assert math.isclose(m.max, expected, rel_tol=1e-9)


def test_nnm_lastval(random_nnm):
    """check lastval property"""
    m, expected_vals = random_nnm
    expected = expected_vals[-1]
    assert math.isclose(m.lastval, expected, rel_tol=1e-9)
