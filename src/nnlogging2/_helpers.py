import logging
import sys
import threading
from typing import TextIO


__all__ = [
    "add_level_name",
    "detect_attyio",
    "force_atty",
    "get_logger",
    "level_to_colorname",
    "modify_colorname_fallback",
]


_lock = threading.RLock()


_isatty: bool = sys.stdout.isatty() or sys.stderr.isatty()


def detect_attyio(*_ios: TextIO) -> None:
    global _isatty
    with _lock:
        _isatty = all(_.isatty() for _ in _ios)


def force_atty(*, enabled: bool) -> None:
    global _isatty
    with _lock:
        _isatty = enabled


get_logger = logging.getLogger


_name_to_colorname = {
    "CRITICAL": "\033[41mCRITICAL\033[0m",
    "ERROR": "\033[31mERROR\033[0m",
    "WARNING": "\033[33mWARNING\033[0m",
    "INFO": "\033[32mINFO\033[0m",
    "DEBUG": "\033[37mDEBUG\033[0m",
}


_colorname_fb = "\033[36m{}\033[0m"


def level_to_colorname(lvl: str | int, /, *, colored: bool | None = None) -> str:
    match lvl:
        case int():
            name = logging._levelToName.get(lvl, f"Level {lvl}")  # pyright: ignore[reportPrivateUsage]
        case str():
            intlvl = logging._nameToLevel[lvl]  # pyright: ignore[reportPrivateUsage]
            name = logging._levelToName[intlvl]  # pyright: ignore[reportPrivateUsage]
    colored = _isatty if colored is None else colored
    return _name_to_colorname.get(name, _colorname_fb.format(name)) if colored else name


def add_level_name(level: int, levelname: str, colorname: str | None = None) -> None:
    logging.addLevelName(level, levelname)
    if colorname:
        with _lock:
            _name_to_colorname[levelname] = colorname


def modify_colorname_fallback(name: str) -> None:
    global _colorname_fb
    with _lock:
        _colorname_fb = name
