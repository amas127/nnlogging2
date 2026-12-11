"""Shared configuration and record-channel contract for the logging surface.

The producer (`StateLogger`) and the consumer (`StateFormatter`) both default
to the `states_ext` channel. A custom `StateLoggerConfig.entry` must be
matched by the formatter's `entry`; the two defaults are kept equal.
"""

import logging
import re
from dataclasses import dataclass, field
from functools import lru_cache

from statelog._helpers import typename
from statelog.series_library import (
    SeriesId,
    SeriesIdLike,
    SeriesLibraryRegistry,
    coerce_series_id,
    default_registry,
)
from statelog.stateful_series import DataRouter, default_router

__all__ = ["StateLoggerConfig"]


# Instance attributes a record channel must not shadow. Two sources: the
# attributes `makeRecord` installs on the instance (`makeRecord` raises
# `KeyError` for a colliding `extra` key), plus `message` and `asctime`,
# which `Formatter` computes on the instance on the way out. Class attributes
# are not listed here; `_validate_entry` resolves those against
# `logging.LogRecord.__mro__`.
_RESERVED_LOGRECORD_INSTANCE_ATTRS: frozenset[str] = frozenset({
    "args",
    "asctime",
    "created",
    "exc_info",
    "exc_text",
    "filename",
    "funcName",
    "levelname",
    "levelno",
    "lineno",
    "message",
    "module",
    "msecs",
    "msg",
    "name",
    "pathname",
    "process",
    "processName",
    "relativeCreated",
    "stack_info",
    "taskName",
    "thread",
    "threadName",
})


@lru_cache(maxsize=16)
def _validate_entry(entry: str) -> None:
    if not re.fullmatch(r"[a-zA-Z_][a-zA-Z0-9_]*", entry):
        raise ValueError("entry should be an attribute name")
    if entry in _RESERVED_LOGRECORD_INSTANCE_ATTRS or any(
        entry in vars(cls) for cls in logging.LogRecord.__mro__
    ):
        raise ValueError("entry cannot be a reserved LogRecord attribute")


def validate_entry(entry: str) -> None:
    """Reject an unusable record channel name.

    A channel must not collide with an attribute `getattr` can find on a
    `LogRecord`, whether the instance installs it or the class does.
    """

    if not isinstance(entry, str):
        raise ValueError("entry should be an attribute name")
    _validate_entry(entry)


@dataclass(frozen=True, match_args=False, slots=True)
class StateLoggerConfig:
    """A frozen construction snapshot for one `StateLogger` value.

    `name` is the stdlib logger name; `None` resolves to the root logger at
    construction time. `series_id` selects the value shape: `None` builds a
    `StateLoggerRoot`, and a non-`None` identity builds a `StateLoggerFork`.
    `entry` is the `LogRecord` attribute that carries the state payload and is
    validated on construction. `registry` and `router` default to the
    process-wide `default_registry` and `default_router` singletons.

    Fields are per value: the adapter copies them onto live attributes, while
    stdlib logger configuration stays shared by logger name.
    """

    name: str
    series_id: SeriesId | None = None
    entry: str = "states_ext"

    registry: SeriesLibraryRegistry = field(
        default=default_registry, repr=False
    )
    router: DataRouter = field(default=default_router, repr=False)

    def __init__(
        self,
        *,
        name: str | None = None,
        series_id: SeriesIdLike | None = None,
        entry: str = "states_ext",
        registry: SeriesLibraryRegistry = default_registry,
        router: DataRouter = default_router,
    ) -> None:
        validate_entry(entry)

        if name is None:
            name = logging.root.name  # In case of dynamic rebounding root

        if not isinstance(name, str):
            emsg = f"Expected a logger name string, but got {typename(name)!r}"
            raise TypeError(emsg)

        object.__setattr__(self, "name", name)
        object.__setattr__(
            self,
            "series_id",
            None if series_id is None else coerce_series_id(series_id),
        )
        object.__setattr__(self, "entry", entry)
        object.__setattr__(self, "registry", registry)
        object.__setattr__(self, "router", router)
