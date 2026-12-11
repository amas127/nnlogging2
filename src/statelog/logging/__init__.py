"""The library's logging surface.

`StateLogger` is a `logging.LoggerAdapter` over a stdlib logger;
`StateLoggerConfig` describes one logger value; `get_state_logger(name)`
returns a fresh root value for a logger name, or a Fork when `series_id` is
given. `AnsiStreamHandler` and `StateFormatter` are the shipped handler and
formatter.

The series data plane lives in `statelog.series_library`; this package only
turns it into log records.
"""

from statelog._typings import WILDCARD
from statelog.series_library import SeriesId

from ._config import StateLoggerConfig
from ._formatter import StateFormatter
from ._handler import AnsiStreamHandler
from ._level_palette import BuiltinLevelPalette, LevelPalette, default_palette
from ._state_logger import (
    StateLogger,
    StateLoggerFork,
    StateLoggerRoot,
    get_state_logger,
)
from ._typings import SeriesRecord, StateRecord, Style

__all__ = [
    "WILDCARD",
    "AnsiStreamHandler",
    "BuiltinLevelPalette",
    "LevelPalette",
    "SeriesId",
    "SeriesRecord",
    "StateFormatter",
    "StateLogger",
    "StateLoggerConfig",
    "StateLoggerFork",
    "StateLoggerRoot",
    "StateRecord",
    "Style",
    "default_palette",
    "get_state_logger",
]
