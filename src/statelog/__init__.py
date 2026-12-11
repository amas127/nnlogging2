"""The non-invasive logging extension and its series data plane.

The root imports `statelog.logging` lazily, on the first access to one of
its names. The data-plane names (`SeriesId`, `NOTAG`, `WILDCARD`) are imported
eagerly.
"""

from importlib import import_module

from . import _helpers as helpers
from ._typings import WILDCARD
from .series_library import NOTAG, SeriesId

_LOGGING_EXPORTS = frozenset({
    "AnsiStreamHandler",
    "StateFormatter",
    "StateLogger",
    "StateLoggerConfig",
    "StateLoggerFork",
    "StateLoggerRoot",
    "get_state_logger",
})

__all__ = [
    "NOTAG",
    "WILDCARD",
    "AnsiStreamHandler",
    "SeriesId",
    "StateFormatter",
    "StateLogger",
    "StateLoggerConfig",
    "StateLoggerFork",
    "StateLoggerRoot",
    "get_state_logger",
]


def __getattr__(name: str) -> object:
    """Resolve one logging name on first access.

    The first access imports `statelog.logging` and caches the value in this
    module's globals, so later access costs a name lookup. A name outside
    `_LOGGING_EXPORTS` raises `AttributeError` without importing the logging
    package.
    """

    if name not in _LOGGING_EXPORTS:
        emsg = f"module {__name__!r} has no attribute {name!r}"
        raise AttributeError(emsg)

    logging_pkg = import_module(".logging", __name__)
    value = getattr(logging_pkg, name)
    globals()[name] = value
    return value
