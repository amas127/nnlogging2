"""Behavior of `BuiltinDataRouter`, the built-in series data router."""

import pytest

from statelog.stateful_series.series import _router as router_mod
from statelog.stateful_series.series._router import (
    BuiltinDataRouter,
    default_router,
)
from statelog.stateful_series.series._windowed_floating_series import (
    WindowedFloatingSeries,
)


class _MyFloat(float):
    pass


def test_module_exports_are_exact_and_resolvable():
    assert set(router_mod.__all__) == {
        "BuiltinDataRouter",
        "DataRouter",
        "SeriesProvider",
        "default_router",
    }
    for name in router_mod.__all__:
        assert hasattr(router_mod, name), name


def test_default_router_and_provider_contract():
    assert isinstance(default_router, BuiltinDataRouter)
    assert not hasattr(BuiltinDataRouter(), "default_provider")
    provider = BuiltinDataRouter().get_factory(1.0)
    first, second = provider(), provider()
    assert isinstance(first, WindowedFloatingSeries)
    assert first is not second
    first.update(1.0)
    assert first.snapshot() == (1.0,)
    assert second.snapshot() == ()


@pytest.mark.parametrize(
    ("router", "count", "expected"),
    [
        pytest.param(
            default_router, 17, tuple(map(float, range(2, 18))), id="default-16"
        ),
        pytest.param(BuiltinDataRouter(maxsize=2), 3, (2.0, 3.0), id="two"),
        pytest.param(BuiltinDataRouter(maxsize=1), 3, (3.0,), id="one"),
    ],
)
def test_router_maxsize_propagates(router, count, expected):
    series = router.get_factory(1.0)()
    for value in range(1, count + 1):
        series.update(float(value))
    assert series.snapshot() == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        pytest.param(1, 1.0, id="int"),
        pytest.param(True, 1.0, id="bool"),
        pytest.param(_MyFloat(2.5), 2.5, id="float-subclass"),
    ],
)
def test_coerce_data_and_get_factory_accept_float_domain(value, expected):
    router = BuiltinDataRouter()
    assert router.coerce_data(value) == expected
    series = router.get_factory(value)()
    series.update(value)
    assert series.snapshot() == (expected,)


_BAD_VALUES = [
    pytest.param("1.0", "str", id="str"),
    pytest.param(b"1.0", "bytes", id="bytes"),
    pytest.param(None, "NoneType", id="none"),
    pytest.param([1.0], "list", id="list"),
    pytest.param((1.0,), "tuple", id="tuple"),
]


@pytest.mark.parametrize(("value", "typename"), _BAD_VALUES)
def test_coerce_data_raises_typeerror_for_non_float(value, typename):
    with pytest.raises(TypeError, match="float coercible"):
        BuiltinDataRouter().coerce_data(value)  # type: ignore


@pytest.mark.parametrize(("value", "typename"), _BAD_VALUES)
def test_get_factory_raises_typeerror_for_non_float(value, typename):
    with pytest.raises(TypeError) as excinfo:
        BuiltinDataRouter().get_factory(value)  # type: ignore
    assert str(excinfo.value) == f"Expected FloatLike, but got {typename!r}"
