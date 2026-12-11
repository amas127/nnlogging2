import logging

import pytest

from statelog._helpers import to_levelno


class _IntSub(int):
    pass


class _StrSub(str):
    pass


@pytest.mark.parametrize(
    ("args", "expected"),
    [
        pytest.param((20,), 20, id="int"),
        pytest.param((0,), logging.NOTSET, id="notset"),
        pytest.param(("INFO",), logging.INFO, id="registered-name"),
        pytest.param((_IntSub(20),), 20, id="int-subclass"),
        pytest.param((_StrSub("INFO"),), 20, id="str-subclass"),
        pytest.param(("NOT_A_LEVEL", 42), 42, id="name-default"),
    ],
)
def test_to_levelno(args, expected):
    assert to_levelno(*args) == expected


def test_unregistered_name_raises_valueerror():
    with pytest.raises(ValueError, match="NOT_A_LEVEL"):
        to_levelno("NOT_A_LEVEL")


def test_unsupported_object_raises_typeerror():
    with pytest.raises(TypeError):
        to_levelno(object())  # type: ignore[no-matching-overload]
