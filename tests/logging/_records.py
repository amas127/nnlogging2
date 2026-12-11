"""Plain helpers shared by the `statelog.logging` tests.

No pytest fixtures and no `conftest.py` in this directory: every helper is a
plain function or class. The default library registry and the libraries it
creates are process-global and never evicted, so tests isolate themselves
with unique logger names (and, where the data plane matters, a fresh
`SeriesLibraryRegistry`).
"""

from __future__ import annotations

import itertools
import logging
from functools import partial
from pathlib import Path
from types import ModuleType

import statelog._typings as tp
from statelog._helpers import coerce_a_float
from statelog.logging import (
    StateLogger,
    StateLoggerConfig,
    StateLoggerFork,
    StateLoggerRoot,
    StateRecord,
)
from statelog.series_library import SeriesLibraryRegistry
from statelog.stateful_series import WindowedFloatingSeries

OMITTED = object()
"""Marks an omitted argument in the parametrized `extra` cases."""

_name_counter = itertools.count()


def unique_logger_name(prefix: str, /) -> str:
    """Return a process-unique logger name."""

    return f"tests.logging.{prefix}.{next(_name_counter)}"


class RecordingHandler(logging.Handler):
    """Keep every record it is given instead of writing it."""

    def __init__(self) -> None:
        super().__init__()
        self.records: list[logging.LogRecord] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.records.append(record)

    @property
    def last(self) -> logging.LogRecord:
        """The most recent record."""

        return self.records[-1]

    def last_state(self, entry: str = "states_ext") -> StateRecord:
        """The `StateRecord` payload on the most recent record."""

        val = getattr(self.records[-1], entry)
        assert isinstance(val, StateRecord)
        return val


class CountingRouter:
    """A data router that counts its provider resolutions."""

    def __init__(self, maxsize: int = 16) -> None:
        self.route_calls = 0

        self._maxsize = maxsize

    def coerce_data(self, data: tp.FloatLike, /) -> float:
        return coerce_a_float(data)

    def get_factory(
        self, data: float, /
    ) -> tp.Provider[WindowedFloatingSeries]:
        self.route_calls += 1
        return partial(WindowedFloatingSeries, maxsize=self._maxsize)


def _prepare(state_logger: StateLogger, /) -> None:
    state_logger.logger.setLevel(1)
    state_logger.logger.propagate = False


def capture(state_logger: StateLogger, /) -> RecordingHandler:
    """Attach a recording handler to the logger's stdlib logger."""

    handler = RecordingHandler()
    state_logger.logger.addHandler(handler)
    return handler


def make_root(
    prefix: str = "root", /, *, name: str | None = None, **kwargs: tp.Any
) -> StateLoggerRoot:
    """Build a root logger value over a fresh library registry."""

    conf = StateLoggerConfig(
        name=unique_logger_name(prefix) if name is None else name,
        registry=SeriesLibraryRegistry(),
        **kwargs,
    )
    logger = StateLoggerRoot(conf)
    _prepare(logger)
    return logger


def make_fork(
    series_id: tp.Any = "loss", /, *, name: str | None = None, **kwargs: tp.Any
) -> StateLoggerFork:
    """Build a fork logger value over a fresh library registry."""

    conf = StateLoggerConfig(
        name=unique_logger_name("fork") if name is None else name,
        registry=SeriesLibraryRegistry(),
        series_id=series_id,
        **kwargs,
    )
    logger = StateLoggerFork(conf)
    _prepare(logger)
    return logger


def make_record(*, msg: str = "", **attrs: tp.Any) -> logging.LogRecord:
    """Build a bare record; `attrs` become record attributes."""

    record = logging.LogRecord(
        "tests.logging", logging.INFO, __file__, 1, msg, (), None
    )
    for key, value in attrs.items():
        setattr(record, key, value)
    return record


def marked_line(module: ModuleType, name: str, /) -> int:
    """Return the line number that carries the `# MARK: <name>` comment."""

    marker = f"# MARK: {name}"
    if module.__file__ is None:
        emsg = f"{module!r} has no source file"
        raise AssertionError(emsg)
    source = Path(module.__file__).read_text(encoding="utf-8").splitlines()
    for lineno, text in enumerate(source, 1):
        if text.rstrip().endswith(marker):
            return lineno
    emsg = f"no {marker!r} comment in {module.__file__}"
    raise AssertionError(emsg)
