import logging

import pytest

from statelog._helpers import get_logger


class _LoggerSubclass(logging.Logger):
    pass


def test_none_returns_the_root_logger():
    assert get_logger() is logging.getLogger()
    assert get_logger(None) is logging.getLogger()


def test_str_returns_the_named_logger():
    logger = get_logger("statelog.tests.helpers")
    assert logger is logging.getLogger("statelog.tests.helpers")


@pytest.mark.parametrize(
    "logger",
    [
        pytest.param(logging.getLogger("statelog.tests.pass"), id="logger"),
        pytest.param(_LoggerSubclass("statelog.tests.sub"), id="subclass"),
    ],
)
def test_logger_instance_passes_through(logger):
    assert get_logger(logger) is logger


def test_other_objects_are_rejected():
    with pytest.raises(TypeError, match="int"):
        get_logger(1)  # type: ignore
