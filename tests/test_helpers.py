import logging
import pytest

import nnlogging2._helpers as hp
from nnlogging2._logging import MetricLogger


class Test_f_get_level:
    def test_colored(self):
        assert hp.f_get_level("INFO", colored=True) == "\033[32mINFO\033[0m"
        assert hp.f_get_level(20, colored=True) == "\033[32mINFO\033[0m"
        assert hp.f_get_level("DEBUG", colored=True) == "\033[37mDEBUG\033[0m"
        assert hp.f_get_level(10, colored=True) == "\033[37mDEBUG\033[0m"

    def test_uncolored(self):
        assert hp.f_get_level("INFO", colored=False) == "INFO"
        assert hp.f_get_level(20, colored=False) == "INFO"


class Test_f_set_level:
    def test_no_name(self):
        hp.f_set_level(val=20, coloredname="\033[42m%s\033[0m")
        assert logging.getLevelName(20) == "INFO"
        assert hp.f_get_level("INFO", colored=True) == "\033[42mINFO\033[0m"

    def test_no_name_failure(self):
        with pytest.raises(ValueError):
            hp.f_set_level(val=21, coloredname="\033[42m%s\033[0m")

    def test_no_colorname(self):
        hp.f_set_level(val=60, name="SUPER_CRITICAL")
        assert logging.getLevelName(60) == "SUPER_CRITICAL"
        assert hp.f_get_level(60, colored=False) == "SUPER_CRITICAL"

    def test_with_colorname(self):
        hp.f_set_level(val=70, name="ULTRA_CRITICAL", coloredname="\033[45m%s\033[0m")
        assert logging.getLevelName(70) == "ULTRA_CRITICAL"
        assert hp.f_get_level(70, colored=True) == "\033[45mULTRA_CRITICAL\033[0m"

    def test_modify_original(self):
        hp.f_set_level(val=20, name="INFO", coloredname="\033[42m%s\033[0m")
        assert logging.getLevelName(20) == "INFO"
        assert hp.f_get_level("INFO", colored=True) == "\033[42mINFO\033[0m"


class Test_f_set_fblevel:
    def test_set(self):
        hp.f_set_fblevel("\033[38m%s\033[0m")
        assert hp.f_get_level(80, colored=True) == "\033[38mLevel 80\033[0m"


class Test_promote_logger:
    def test_success(self):
        logger = logging.getLogger("test_promote")
        promoted = hp.promote_logger(logger, MetricLogger)
        assert isinstance(promoted, MetricLogger)
        assert promoted.name == "test_promote"

    def test_failed(self):
        class LoggerVariant(logging.Logger): ...

        logger = logging.getLogger("test_promote")
        logger.__class__ = LoggerVariant

        with pytest.raises(TypeError):
            hp.promote_logger(logger, MetricLogger)
