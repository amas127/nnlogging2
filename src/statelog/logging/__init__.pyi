from abc import ABC
from dataclasses import dataclass
import logging

import statelog._typings as tp
from statelog._typings import WILDCARD
from statelog.series_library import (
    SeriesId,
    SeriesIdLike,
    SeriesLibrary,
    SeriesLibraryRegistry,
)
from statelog.stateful_series import DataRouter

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

type Style = tp.Literal["%", "{", "$"]

type _StateLabel = str
type _SeriesFmt = str | None
type _RawRootStateSpec = tp.Many[
    tuple[SeriesIdLike, tp.Many[_StateLabel]]
    | tuple[SeriesIdLike, tp.Many[_StateLabel], _SeriesFmt]
]
type _RawForkStateSpec = tp.Many[_StateLabel]

@tp.final
class SeriesRecord(tp.NamedTuple):
    states: tp.Mapping[_StateLabel, tp.Any]
    fmt: _SeriesFmt = None

@tp.final
@dataclass(eq=False, match_args=True, slots=True)
class StateRecord:
    states: tp.Mapping[SeriesId, SeriesRecord]
    style: Style | None = ...

class LevelPalette(tp.Protocol):
    def format(self, level: tp.LogLevel, /) -> str: ...

class BuiltinLevelPalette(LevelPalette):
    def __new__(
        cls,
        templates: tp.Mapping[tp.LogLevel, str] | None = None,
        fallback: str | None = None,
    ) -> tp.Self: ...
    def format(self, level: tp.LogLevel) -> str: ...
    def set(self, level: tp.LogLevel, template: str) -> None: ...
    def set_fallback(self, template: str) -> None: ...

default_palette: BuiltinLevelPalette

class AnsiStreamHandler(logging.StreamHandler[tp.SupportsWriteAndFlush]):
    enabled: bool
    palette: LevelPalette

    @tp.override
    def __init__(
        self,
        stream: tp.SupportsWriteAndFlush | None = None,
        *,
        enabled: bool | None = None,
        palette: LevelPalette = ...,
    ) -> None: ...
    @tp.override
    def format(self, record: logging.LogRecord) -> str: ...

class StateFormatter(logging.Formatter):
    _entry: str
    _delim: str
    _validate: bool
    _style_fb: Style

    def __init__(
        self,
        fmt: str | None = None,
        datefmt: str | None = None,
        style: Style = "%",
        validate: bool = True,
        *,
        defaults: tp.Mapping[str, tp.Any] | None = None,
        delim: str | None = None,
        entry: str | None = None,
    ) -> None: ...
    @tp.override
    def formatMessage(self, record: logging.LogRecord) -> str: ...

@dataclass(frozen=True, match_args=False, slots=True)
class StateLoggerConfig:
    name: str
    series_id: SeriesId | None = None
    entry: str = "states_ext"
    registry: SeriesLibraryRegistry = ...
    router: DataRouter[tp.Any, tp.Any] = ...

    def __init__(
        self,
        *,
        name: str | None = None,
        series_id: SeriesIdLike | None = None,
        entry: str = "states_ext",
        registry: SeriesLibraryRegistry = ...,
        router: DataRouter[tp.Any, tp.Any] = ...,
    ) -> None: ...

class StateLogger[SidT: tp.Any](logging.LoggerAdapter[logging.Logger], ABC):
    registry: SeriesLibraryRegistry
    router: DataRouter[tp.Any, tp.Any]

    def __init__(self, conf: StateLoggerConfig) -> None: ...
    def __copy__(self) -> tp.Self: ...
    def __deepcopy__(self, _: tp.Any) -> tp.Self: ...
    @property
    def level(self) -> int: ...
    @level.setter
    def level(self, val: tp.LogLevel) -> None: ...
    @property
    def propagate(self) -> bool: ...
    @propagate.setter
    def propagate(self, val: bool) -> None: ...
    @property
    def filters(self) -> tuple[tp.FilterLike, ...]: ...
    @tp.override
    def setLevel(self, level: tp.LogLevel) -> None: ...
    @tp.override
    def process(
        self, msg: tp.Any, kwargs: tp.MutableMapping[str, tp.Any]
    ) -> tuple[tp.Any, tp.MutableMapping[str, tp.Any]]: ...
    @tp.override
    def log(
        self, level: tp.LogLevel, msg: object, *args: object, **kwargs: tp.Any
    ) -> None: ...
    def addHandler(self, hdlr: logging.Handler) -> None: ...
    def removeHandler(self, hdlr: logging.Handler) -> None: ...
    def addFilter(self, fltr: tp.FilterLike) -> None: ...
    def removeFilter(self, fltr: tp.FilterLike) -> None: ...
    @property
    def entry(self) -> str: ...
    @entry.setter
    def entry(self, val: str) -> None: ...
    @property
    def series_id(self) -> SidT: ...
    @property
    def config(self) -> StateLoggerConfig: ...
    @property
    def library(self) -> SeriesLibrary: ...
    def root(self) -> StateLoggerRoot: ...
    def bound(self, sid: SeriesIdLike, /) -> StateLoggerFork: ...

@tp.final
class StateLoggerRoot(StateLogger[None]):
    def __init__(self, conf: StateLoggerConfig) -> None: ...
    def log_state(
        self,
        level: tp.LogLevel,
        raw_specs: _RawRootStateSpec,
        msg: object = "",
        *args: object,
        **kwargs: tp.Any,
    ) -> None: ...
    def update(
        self,
        sid: SeriesIdLike,
        data: tp.Any,
        router: DataRouter[tp.Any, tp.Any] | None = None,
    ) -> None: ...
    @tp.overload
    def export_series(
        self, selector: WILDCARD = WILDCARD
    ) -> dict[SeriesId, tp.ASeriesSnapshot[tp.Any]]: ...
    @tp.overload
    def export_series(
        self, selector: SeriesIdLike
    ) -> tp.ASeriesSnapshot[tp.Any] | None: ...
    @tp.overload
    def export_series(
        self, selector: SeriesIdLike | WILDCARD = WILDCARD
    ) -> (
        dict[SeriesId, tp.ASeriesSnapshot[tp.Any]]
        | tp.ASeriesSnapshot[tp.Any]
        | None
    ): ...
    def drop_series(self, selector: SeriesIdLike | WILDCARD) -> None: ...

@tp.final
class StateLoggerFork(StateLogger[SeriesId]):
    def __init__(self, conf: StateLoggerConfig) -> None: ...
    def log_state(
        self,
        level: tp.LogLevel,
        raw_specs: _RawForkStateSpec,
        fmt: _SeriesFmt = None,
        msg: object = "",
        *args: object,
        **kwargs: tp.Any,
    ) -> None: ...
    def update(
        self, data: tp.Any, router: DataRouter[tp.Any, tp.Any] | None = None
    ) -> None: ...
    def export_series(self) -> tp.ASeriesSnapshot[tp.Any] | None: ...
    def drop_series(self) -> None: ...

@tp.overload
def get_state_logger(
    name: str | None,
    /,
    *,
    series_id: None = None,
    entry: str = ...,
    registry: SeriesLibraryRegistry = ...,
    router: DataRouter[tp.Any, tp.Any] = ...,
) -> StateLoggerRoot: ...
@tp.overload
def get_state_logger(
    name: str | None,
    /,
    *,
    series_id: SeriesIdLike,
    entry: str = ...,
    registry: SeriesLibraryRegistry = ...,
    router: DataRouter[tp.Any, tp.Any] = ...,
) -> StateLoggerFork: ...
@tp.overload
def get_state_logger(
    name: str | None,
    /,
    *,
    series_id: SeriesIdLike | None = ...,
    entry: str = ...,
    registry: SeriesLibraryRegistry = ...,
    router: DataRouter[tp.Any, tp.Any] = ...,
) -> StateLoggerRoot | StateLoggerFork: ...
@tp.overload
def get_state_logger(
    conf: StateLoggerConfig, /
) -> StateLoggerRoot | StateLoggerFork: ...
