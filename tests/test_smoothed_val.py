import pytest as pt
import numpy.random as rd
import math
import numpy as np

from nnlogging2._smoothed_val import SmoothedVal as SV


def test_sv_update_single_float() -> None:
    sv = SV()
    data: float = float(rd.randn())
    assert isinstance(data, float)
    sv.update(data)
    assert len(sv._window) == 1 and sv._window[0] == data


def test_sv_update_small_list() -> None:
    sv = SV()
    SZ = int(math.ceil(rd.uniform(0.5, 0.75) * sv._sz))
    datas: list[float] = rd.randn(SZ).tolist()
    assert isinstance(datas, list) and all(isinstance(d, float) for d in datas)
    sv.update(datas)
    assert len(sv._window) == SZ and all(
        d1 == d2 for d1, d2 in zip(list(sv._window)[-SZ:], datas)
    )


def test_sv_update_big_list() -> None:
    sv = SV()
    SZ = int(math.floor(rd.uniform(1.25, 1.5) * sv._sz))
    datas: list[float] = rd.randn(SZ).tolist()
    assert isinstance(datas, list) and all(isinstance(d, float) for d in datas)
    sv.update(datas)
    assert len(sv._window) == sv._sz and all(
        d1 == d2 for d1, d2 in zip(list(sv._window), datas[-sv._sz :])
    )


def test_sv_update_str_fail() -> None:
    sv = SV()
    with pt.raises(TypeError):
        sv.update("Hi, I am weird for updating.")  # pyright: ignore[reportArgumentType]


def test_sv_update_weird_fail() -> None:
    sv = SV()

    class WeirdCls: ...

    with pt.raises(TypeError):
        sv.update(WeirdCls())


@pt.fixture
def sv() -> SV:
    sv = SV()
    random_sz = int(rd.uniform(0.5, 1.5) * sv._sz)
    sv.update(rd.randn(random_sz).tolist())
    return sv


def test_empty_sv_median() -> None:
    assert math.isnan(SV().median)


def test_sv_median(sv: SV) -> None:
    assert np.median(sv._window) == sv.median


def test_empty_sv_mean() -> None:
    assert math.isnan(SV().mean)


def test_sv_mean(sv: SV) -> None:
    assert np.mean(sv._window) == sv.mean


def test_empty_sv_max() -> None:
    assert math.isnan(SV().max)


def test_sv_max(sv: SV) -> None:
    assert max(sv._window) == sv.max


def test_empty_sv_lastval() -> None:
    assert math.isnan(SV().lastval)


def test_sv_lastval(sv: SV) -> None:
    assert sv._window[-1] == sv.lastval
