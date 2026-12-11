import logging

import pytest

from statelog._helpers import to_levelname


class _IntSub(int):
    pass


class _StrSub(str):
    pass


@pytest.mark.parametrize(
    ("args", "expected"),
    [
        pytest.param((20,), "INFO", id="registered-number"),
        pytest.param(("INFO",), "INFO", id="registered-name"),
        pytest.param((logging.NOTSET,), "NOTSET", id="notset"),
        pytest.param((_IntSub(20),), "INFO", id="int-subclass"),
        pytest.param((_StrSub("INFO"),), "INFO", id="str-subclass"),
        pytest.param((80,), "Level 80", id="unregistered-number"),
        pytest.param(("NOT_A_LEVEL", "INFO"), "INFO", id="name-default"),
    ],
)
def test_to_levelname(args, expected):
    assert to_levelname(*args) == expected


def test_unregistered_name_raises_valueerror():
    with pytest.raises(ValueError, match="NOT_A_LEVEL"):
        to_levelname("NOT_A_LEVEL")


@pytest.mark.parametrize(
    "value",
    [pytest.param(3.7, id="float"), pytest.param(object(), id="object")],
)
def test_unsupported_values_raise_typeerror(value):
    with pytest.raises(TypeError):
        to_levelname(value)
