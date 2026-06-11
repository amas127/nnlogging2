from __future__ import annotations

import logging
import sys
import threading


import nnlogging2._typings as tp

__all__ = [
    "level_to_int",
    "promote_logger",
    "unpack_metric_format",
    "f_detect_atty",
    "f_force_atty",
    "f_is_atty",
    "f_set_level",
    "f_get_level",
    "f_set_fblevel",
]


_lock = threading.Lock()


def _atty_func_factory():  # pragma: no cover
    lock = threading.Lock()
    v_isatty: bool = sys.stdout.isatty() or sys.stderr.isatty()

    def f_detect_atty(*ios: tp.SIO) -> None:
        nonlocal v_isatty
        with lock:
            v_isatty = all(_.isatty() for _ in ios)

    def f_force_atty(*, enabled: bool) -> None:
        nonlocal v_isatty
        with lock:
            v_isatty = enabled

    def f_is_atty() -> bool:
        with lock:
            return v_isatty

    return f_detect_atty, f_force_atty, f_is_atty


f_detect_atty, f_force_atty, f_is_atty = _atty_func_factory()


def _level_func_factory():
    lock = threading.Lock()
    v_fblevel = "__FALLBACK__"
    v_coloredlevel: dict[str, str] = {
        "CRITICAL": "\033[41m%s\033[0m",
        "ERROR": "\033[31m%s\033[0m",
        "WARNING": "\033[33m%s\033[0m",
        "INFO": "\033[32m%s\033[0m",
        "DEBUG": "\033[37m%s\033[0m",
        v_fblevel: "\033[36m%s\033[0m",
    }

    def f_get_level(lvl: tp.LogLevel, /, *, colored: bool | None = None) -> str:
        if isinstance(lvl, str):
            lvl = logging._nameToLevel[lvl]
        level = logging._levelToName.get(lvl, "Level %s" % lvl)
        colored = f_is_atty() if colored is None else colored
        with lock:
            template = v_coloredlevel.get(level, v_coloredlevel[v_fblevel])
        return template % level if colored else level

    @tp.overload
    def f_set_level(*, val: int, name: str, coloredname: str | None = None) -> None: ...
    @tp.overload
    def f_set_level(*, name: str, coloredname: str) -> None: ...
    @tp.overload
    def f_set_level(*, val: int, coloredname: str) -> None: ...
    def f_set_level(
        *,
        name: str | None = None,
        val: int | None = None,
        coloredname: str | None = None,
        **kwargs: tp.Any,
    ) -> None:
        if name is None:
            if val not in logging._levelToName:
                raise ValueError

            name = logging._levelToName[val]

        elif name == v_fblevel:
            if val is not None:  # pragma: no cover
                raise ValueError

        elif val is not None:
            logging.addLevelName(val, name)

        with lock:
            if coloredname is not None:
                v_coloredlevel[name] = coloredname

    def f_set_fblevel(coloredname: str, /) -> None:
        with lock:
            v_coloredlevel[v_fblevel] = coloredname

    return f_get_level, f_set_level, f_set_fblevel


f_get_level, f_set_level, f_set_fblevel = _level_func_factory()


def level_to_int(lvl: tp.LogLevel, /) -> int:  # pragma: no cover
    if isinstance(lvl, int):
        return lvl
    elif isinstance(lvl, str):
        return logging._nameToLevel[lvl]
    raise TypeError(f"{type(lvl).__name__}")


def unpack_metric_format(
    formattable: tp.MetricFormatPair,
) -> tuple[str, str | None]:  # pragma: no cover
    if isinstance(formattable, tuple):
        if len(formattable) == 1:
            return formattable[0], None
        return formattable[0], formattable[1]
    return formattable, None


def promote_logger[T: logging.Logger](logger: logging.Logger, cls: type[T]) -> T:
    """Promote a standard `logging.Logger` instance to a specialized subclass
    (e.g., `MetricLogger`) at runtime.

    Why `promote_logger`?

    - Non-Invasive: `logging.setLoggerClass` changes the type of future loggers
    globally, while promotion is surgical. It only modifies the provided logger.

    - Registry Compatibility: Loggers are singletons managed by `logging.Manager`.
    Modifying a logger help other modules enjoy the benefit from the new features
    without breaking changes.

    Args:
        logger (Logger): The logger instance to be 'promoted'.
        cls (Subclass of `Logger`): The target subclass type.

    Returns:
        The promoted logger instance.
    """

    if type(logger) not in (logging.Logger, cls):
        emsg = (
            f"Cannot promote '{type(logger).__name__}' object '{logger}' "
            f"neither '{logging.Logger.__name__}' nor '{cls.__name__}'"
        )
        raise TypeError(emsg)

    with _lock:
        if type(logger) is logging.Logger:
            logger.__class__ = cls

            if isinstance(logger, tp.Promotable):
                logger.promote()

    return tp.cast(T, logger)
