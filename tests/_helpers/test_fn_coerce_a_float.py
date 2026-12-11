"""Behavior of `coerce_a_float`, the scalar update path."""

from decimal import Decimal
from fractions import Fraction

import numpy as np
import pytest

import statelog._typings as tp
from statelog._helpers import coerce_a_float


class _FloatSubclass(float):
    pass


def _with(**methods):
    """Instance of a fresh class defining only the given dunder methods."""
    return type("_Proto", (), methods)()


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        pytest.param(1.5, 1.5, id="float"),
        pytest.param(_FloatSubclass(2.5), 2.5, id="float-subclass"),
        pytest.param(1, 1.0, id="int"),
        pytest.param(True, 1.0, id="bool"),
        pytest.param(_with(__float__=lambda _: 2.5), 2.5, id="supports-float"),
        pytest.param(_with(__index__=lambda _: 7), 7.0, id="supports-index"),
        pytest.param(_with(__int__=lambda _: 3), 3.0, id="supports-int"),
        pytest.param(
            _with(__int__=lambda _: 2, __float__=lambda _: 2.5),
            2.5,
            id="dual-int-float",
        ),
        pytest.param(Decimal("2.5"), 2.5, id="decimal"),
        pytest.param(Fraction(5, 2), 2.5, id="fraction"),
        pytest.param(np.float32(2.5), 2.5, id="numpy-float32"),
        pytest.param(np.float16(1.5), 1.5, id="numpy-float16"),
    ],
)
def test_float_like_values_are_coerced(value, expected):
    assert coerce_a_float(tp.cast("tp.FloatLike", value)) == expected


def test_uncoercible_object_raises_typeerror():
    with pytest.raises(TypeError, match="float coercible"):
        coerce_a_float(tp.cast("tp.FloatLike", object()))
