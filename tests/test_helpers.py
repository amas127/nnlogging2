import logging

import nnlogging2._helpers as hp
from nnlogging2._logging import MetricLogger


def test_level_to_colorname_colored():
    """give a level (int / str), check if its correctly wrapped in ansiecs."""
    assert hp.level_to_colorname("INFO", colored=True) == "\033[32mINFO\033[0m"
    assert hp.level_to_colorname(20, colored=True) == "\033[32mINFO\033[0m"
    assert hp.level_to_colorname("DEBUG", colored=True) == "\033[37mDEBUG\033[0m"
    assert hp.level_to_colorname(10, colored=True) == "\033[37mDEBUG\033[0m"


def test_level_to_colorname_nocolored():
    """give a level (int / str), check if its correctly not wrapped."""
    assert hp.level_to_colorname("INFO", colored=False) == "INFO"
    assert hp.level_to_colorname(20, colored=False) == "INFO"


def test_add_level_name_no_colorname():
    """try to add a level without colored name and check."""
    hp.add_level_name(60, "SUPER_CRITICAL")
    assert logging.getLevelName(60) == "SUPER_CRITICAL"
    assert hp.level_to_colorname(60, colored=False) == "SUPER_CRITICAL"


def test_add_level_name_with_colorname():
    """try to add a level with colored name and check."""
    hp.add_level_name(70, "ULTRA_CRITICAL", "\033[45mULTRA_CRITICAL\033[0m")
    assert logging.getLevelName(70) == "ULTRA_CRITICAL"
    assert hp.level_to_colorname(70, colored=True) == "\033[45mULTRA_CRITICAL\033[0m"


def test_add_level_and_get_colorname_newone():
    """Integration of `add_level_name` and `level_to_colorname`.

    Add a new level with colored level name, then try to get its colorname and check."""
    hp.add_level_name(80, "MEGA_CRITICAL", "\033[46mMEGA_CRITICAL\033[0m")
    assert (
        hp.level_to_colorname("MEGA_CRITICAL", colored=True)
        == "\033[46mMEGA_CRITICAL\033[0m"
    )


def test_add_level_and_get_colorname_modify():
    """Integration of `add_level_name` and `level_to_colorname`.

    Modify a level with colored level name using `add_level_name` and get and check."""
    hp.add_level_name(20, "INFO", "\033[42mINFO\033[0m")
    assert hp.level_to_colorname("INFO", colored=True) == "\033[42mINFO\033[0m"


def test_modify_colorname_fallback():
    """Modify colorname fallback, get a colored level name not stated, and check."""
    hp.modify_colorname_fallback("\033[35m%s\033[0m")
    hp.add_level_name(90, "GIGA_CRITICAL")
    assert (
        hp.level_to_colorname("GIGA_CRITICAL", colored=True)
        == "\033[35mGIGA_CRITICAL\033[0m"
    )


def test_promote_logger():
    """Get a logger from `logging.getLogger` then promote it with `MetricLogger` and check."""
    logger = logging.getLogger("test_promote")
    promoted = hp.promote_logger(logger, MetricLogger)
    assert isinstance(promoted, MetricLogger)
    assert promoted.name == "test_promote"
    assert hasattr(promoted, "promote")
    assert hasattr(promoted, "log_metric")
