from abc import ABC, abstractmethod
from dataclasses import replace as replace
from functools import singledispatch
from logging import (
    Handler,
    Logger as LoggerBase,
    LoggerAdapter,
    getLogger as getLoggerBase,
)

import statelog._typings as tp
from statelog._helpers import (
    check_true_collection,
    is_style,
    is_true_collection,
    to_levelno,
    typename,
)
from statelog._typings import WILDCARD, Mapping
from statelog.series_library import (
    SeriesId,
    SeriesIdLike,
    SeriesLibrary,
    SeriesLibraryRegistry,
    coerce_series_id,
)
from statelog.stateful_series import DataRouter

from ._config import StateLoggerConfig, validate_entry
from ._styles import unknown_style as _unknown_style
from ._typings import (
    RawForkStateSpec,
    RawRootStateSpec,
    SeriesFmt,
    SeriesRecord,
    StateRecord,
    StateSpec,
)


def _require_config(conf: object) -> None:
    if not isinstance(conf, StateLoggerConfig):
        emsg = f"Expected 'StateLoggerConfig', but got {typename(conf)!r}"
        raise TypeError(emsg)


class StateLogger[SidT: tp.Any](LoggerAdapter[LoggerBase], ABC):
    """A composed `LoggerAdapter` over one stdlib logger name.

    This is an abstract base for `StateLoggerRoot` (`series_id` is `None`)
    and `StateLoggerFork` (`series_id` is a `SeriesId`); construct values via
    `get_state_logger()`, `StateLoggerRoot(conf)`, or `StateLoggerFork(conf)`.

    Configuration is held as live attributes copied from `StateLoggerConfig`;
    `config` reconstructs the effective snapshot, and deriving a new value
    from a new config is optional. The registry owns library lookup: each
    data operation resolves the same-name library through it rather than
    pinning a reference at construction.

    The base value owns the shared logging and series-read pipeline. The two
    concrete shapes add their own `update()` signature: `StateLoggerRoot`
    names the series explicitly, and `StateLoggerFork` uses its bound
    identity.

    The adapter carries no default `extra`: call-site `extra` passes through
    unchanged, as it does for a plain `Logger`. The inherited
    `LoggerAdapter.extra` attribute is inert.

    `disabled`, `handlers`, `parent`, and `merge_extra` are not forwarded:
    assigning them on the adapter is inert and does not affect the wrapped
    logger. `handlers` belongs to `.logger`, so use `logger.logger.handlers`
    (and the other stdlib attributes on `.logger`) to inspect or change the
    underlying logger.

    `copy.copy()` and `copy.deepcopy()` return this same value: the adapter
    is a lightweight view over the shared stdlib logger, registry, router,
    and library.
    """

    registry: SeriesLibraryRegistry
    router: DataRouter

    def __init__(self, conf: StateLoggerConfig) -> None:
        _require_config(conf)
        super().__init__(getLoggerBase(conf.name))
        self.entry = conf.entry
        self.registry = conf.registry
        self.router = conf.router

    # >>> Copy semantics

    def __copy__(self) -> tp.Self:
        return self

    def __deepcopy__(self, _: tp.Any) -> tp.Self:
        return self

    # <<< Copy semantics
    # >>> Stdlib logging port

    @property
    def level(self) -> int:
        return self.logger.level

    @level.setter
    def level(self, val: tp.LogLevel) -> None:
        self.setLevel(val)

    @property
    def propagate(self) -> bool:
        return self.logger.propagate

    @propagate.setter
    def propagate(self, val: bool) -> None:
        self.logger.propagate = val

    @property
    def filters(self) -> tuple[tp.FilterLike, ...]:
        """A read-only snapshot of the underlying logger's filters."""

        return tuple(self.logger.filters)

    @filters.setter
    def filters(self, _: tp.Never) -> tp.Never:
        emsg = (
            f"{typename(self)}.filters is a read-only snapshot, "
            "use addFilter() / removeFilter() instead"
        )
        raise AttributeError(emsg)

    @tp.override
    def setLevel(self, level: tp.LogLevel) -> None:
        self.logger.setLevel(to_levelno(level))

    @tp.override
    def process(
        self, msg: tp.Any, kwargs: tp.MutableMapping[str, tp.Any]
    ) -> tuple[tp.Any, tp.MutableMapping[str, tp.Any]]:
        return msg, kwargs

    @tp.override
    def log(
        self, level: tp.LogLevel, msg: object, *args: object, **kwargs: tp.Any
    ) -> None:
        if self.isEnabledFor(levelno := to_levelno(level)):
            msg, proc_kwargs = self.process(msg, kwargs)
            # `Logger._log()` -> `StateLogger.log()`
            proc_kwargs["stacklevel"] = proc_kwargs.get("stacklevel", 1) + 1
            self.logger._log(levelno, msg, args, **proc_kwargs)

    def addHandler(self, hdlr: Handler) -> None:
        self.logger.addHandler(hdlr)

    def removeHandler(self, hdlr: Handler) -> None:
        self.logger.removeHandler(hdlr)

    def addFilter(self, fltr: tp.FilterLike) -> None:
        self.logger.addFilter(fltr)

    def removeFilter(self, fltr: tp.FilterLike) -> None:
        self.logger.removeFilter(fltr)

    # <<< Stdlib logging port
    # >>> Easy properties and boundings

    @property
    def entry(self) -> str:
        """The `LogRecord` attribute that carries the state payload."""

        return self._entry

    @entry.setter
    def entry(self, val: str) -> None:
        validate_entry(val)
        self._entry = val

    @abstractmethod
    def _get_series_id(self) -> SidT: ...

    @property
    def series_id(self) -> SidT:
        """`series_id` can be ignored."""
        return self._get_series_id()

    @series_id.setter
    def series_id(self, _: tp.Never) -> tp.Never:
        emsg = (
            f"{typename(self)}.series_id is the read-only identity of the "
            "series this logger is bound to (if non-null); To switch to a "
            "new series, obtain a new logger via root() / bound()"
        )
        raise AttributeError(emsg)

    @property
    def config(self) -> StateLoggerConfig:
        """Return a snapshot of the adapter's current live configuration."""

        return StateLoggerConfig(
            name=self.logger.name,
            series_id=self.series_id,
            entry=self.entry,
            registry=self.registry,
            router=self.router,
        )

    @property
    def library(self) -> SeriesLibrary:
        """`library` is a lookup cache, following `registry` and `logger`."""

        return self.registry.get_or_create_library(self.logger.name)

    @library.setter
    def library(self, _: tp.Never) -> tp.Never:
        emsg = (
            f"{typename(self)}.library is a read-only lookup cache of "
            "the logger name in the binding registry; To switch to a "
            "new library, create a new logger"
        )
        raise AttributeError(emsg)

    def root(self) -> "StateLoggerRoot":
        return StateLoggerRoot(replace(self.config, series_id=None))

    def bound(self, sid: SeriesIdLike, /) -> "StateLoggerFork":
        sid = coerce_series_id(sid)
        return StateLoggerFork(replace(self.config, series_id=sid))

    # <<< Easy properties and boundings
    # >>> State logging pipeline

    def _log_state(
        self,
        levelno: int,
        specs: StateSpec,
        msg: object,
        args: tuple[object, ...],
        raw_kwargs: dict[str, tp.Any],
    ) -> None:
        """Read parsed specs as `{sid: (labels, fmt)}` and emit one record.

        Shared by the two value shapes after their own `log_state()` grammar
        has produced the nested specs.
        """

        library = self.library
        for sid in specs:
            if sid not in library:
                emsg = f"Series {sid!r} has not been initialized; call update() to create it"
                raise ValueError(emsg)

        msg, kwargs = self.process(msg, raw_kwargs)
        extra = kwargs.get("extra")
        if extra is None:
            extra = {}
        elif not isinstance(extra, Mapping):
            emsg = f"Expected Mapping for 'extra', but got {typename(extra)!r}"
            raise TypeError(emsg)
        else:
            extra = dict(extra)

        if (entry := self.entry) in extra:
            emsg = f"Attempt to override {entry!r} in LogRecord"
            raise KeyError(emsg)

        style = kwargs.pop("style", None)
        if style is not None and not is_style(style):
            emsg = _unknown_style(style)
            raise ValueError(emsg)

        if self.isEnabledFor(levelno):
            extra[entry] = StateRecord(
                {
                    sid: SeriesRecord(library.get_state(sid, spec[0]), spec[1])
                    for sid, spec in specs.items()
                },
                style,
            )
            kwargs["extra"] = extra
            # `Logger._log()` -> `StateLogger._log_state()` -> `StateLogger.log_state()`
            kwargs["stacklevel"] = kwargs.get("stacklevel", 1) + 2
            self.logger._log(levelno, msg, args, **kwargs)

    # <<< State logging pipeline
    # >>> Update pipeline

    def _update(
        self, sid: SeriesId, data: tp.Any, router: DataRouter | None
    ) -> None:
        """`_update()` update one data at a time.

        The router is consulted on every update: `coerce_data()` validates the
        raw datum and returns the coerced datum, and `get_factory()` resolves
        the provider for that coerced datum. A cell is
        created lazily by the first update that reaches a missing identity; the
        provider resolved by later updates is unused because the cell keeps the
        provider installed at creation. `get_factory()` must therefore be
        cheap and free of side effects.

        A per-call `router` replaces `self.router` for this update only. It
        coerces this datum and supplies the provider if this call creates the
        cell; it does not change the shape of an existing cell.
        """

        router = self.router if router is None else router
        data = router.coerce_data(data)
        factory = router.get_factory(data)
        self.library.update(sid, data, factory)

    # <<< Update pipeline


@tp.final
class StateLoggerRoot(StateLogger[None]):
    """A logger value that addresses every series by explicit identity."""

    def __init__(self, conf: StateLoggerConfig) -> None:
        _require_config(conf)
        if conf.series_id is not None:
            emsg = "Cannot create 'StateLoggerRoot' with non-null 'series_id'"
            raise ValueError(emsg)

        super().__init__(conf)

    def _to_specs(self, raw_specs: RawRootStateSpec) -> StateSpec:
        if not is_true_collection(raw_specs):
            emsg = f"Expect TrueCollection for raw specs, but got {typename(raw_specs)!r}"
            raise TypeError(emsg)

        specs: StateSpec = {}
        for spec in raw_specs:
            if not (type(spec) is tuple and (len(spec) == 2 or len(spec) == 3)):
                emsg = (
                    f"Only accept raw specs like (series_id, labels) or "
                    "(series_id, labels, series_fmt)"
                )
                raise TypeError(emsg)

            # parse
            sid = coerce_series_id(spec[0])
            labels = spec[1]
            if not check_true_collection(labels, str):
                emsg = "Only accept TrueCollection[str] for labels in raw specs"
                raise TypeError(emsg)
            fmt = None if len(spec) == 2 else spec[2]
            if not (fmt is None or isinstance(fmt, str)):
                emsg = f"Only accept str for fmt in raw specs"
                raise TypeError(emsg)

            # merge
            labels_orig, fmt_orig = specs.get(sid, ((), None))
            labels = tuple(set(labels_orig).union(labels))
            if fmt is None:
                fmt = fmt_orig
            elif fmt_orig is not None and fmt != fmt_orig:
                emsg = (
                    "Cannot handle conflict series formats "
                    f"for {sid!r}: {fmt_orig!r} and {fmt!r}"
                )
                raise TypeError(emsg)

            specs[sid] = (labels, fmt)
        return specs

    def log_state(
        self,
        level: tp.LogLevel,
        raw_specs: RawRootStateSpec,
        msg: object = "",
        *args: object,
        **kwargs: tp.Any,
    ) -> None:
        levelno = to_levelno(level)
        specs = self._to_specs(raw_specs)
        self._log_state(levelno, specs, msg, args, kwargs)

    def update(
        self, sid: SeriesIdLike, data: tp.Any, router: DataRouter | None = None
    ) -> None:
        self._update(coerce_series_id(sid), data, router)

    @tp.overload
    def export_series(
        self, selector: WILDCARD = WILDCARD
    ) -> dict[SeriesId, tp.ASeriesSnapshot[tp.Any]]: ...
    @tp.overload
    def export_series(
        self, selector: SeriesIdLike
    ) -> tp.ASeriesSnapshot[tp.Any] | None: ...
    def export_series(
        self, selector: SeriesIdLike | WILDCARD = WILDCARD
    ) -> (
        dict[SeriesId, tp.ASeriesSnapshot[tp.Any]]
        | tp.ASeriesSnapshot[tp.Any]
        | None
    ):
        if selector is WILDCARD:
            return {
                sid: snapshot
                for sid, snapshot in self.library.snapshot(WILDCARD).items()
                if len(snapshot)
            }
        return self.library.snapshot(coerce_series_id(selector))

    def drop_series(self, selector: SeriesIdLike | WILDCARD) -> None:
        if selector is not WILDCARD:
            selector = coerce_series_id(selector)
        self.library.drop(selector)

    @tp.override
    def _get_series_id(self) -> None:
        return None


@tp.final
class StateLoggerFork(StateLogger[SeriesId]):
    """A logger value bound to one `SeriesId`, addressed by label specs."""

    def __init__(self, conf: StateLoggerConfig) -> None:
        _require_config(conf)
        if (sid := conf.series_id) is None:
            emsg = "Cannot create 'StateLoggerFork' with empty 'series_id'"
            raise ValueError(emsg)

        super().__init__(conf)
        self._sid: SeriesId = sid

    def _to_specs(
        self, raw_specs: RawForkStateSpec, fmt: SeriesFmt = None
    ) -> StateSpec:
        if not is_true_collection(raw_specs):
            emsg = f"Expect TrueCollection for raw specs, but got {typename(raw_specs)!r}"
            raise TypeError(emsg)

        if not check_true_collection(raw_specs, str):
            emsg = f"Only accept TrueCollection[str] for raw specs"
            raise TypeError(emsg)
        labels = tuple(set(raw_specs))

        if not (fmt is None or isinstance(fmt, str)):
            emsg = f"Only accept str for fmt in raw specs"
            raise TypeError(emsg)

        return {} if not len(labels) else {self._sid: (labels, fmt)}

    def log_state(
        self,
        level: tp.LogLevel,
        raw_specs: RawForkStateSpec,
        fmt: SeriesFmt = None,
        msg: object = "",
        *args: object,
        **kwargs: tp.Any,
    ) -> None:
        levelno = to_levelno(level)
        specs = self._to_specs(raw_specs, fmt)
        self._log_state(levelno, specs, msg, args, kwargs)

    def update(self, data: tp.Any, router: DataRouter | None = None) -> None:
        """Append one datum to the bound series, creating its cell on first use.

        A per-call `router` replaces the adapter router for this update only.
        """

        self._update(self._sid, data, router)

    def export_series(self) -> tp.ASeriesSnapshot[tp.Any] | None:
        return self.library.snapshot(self._sid)

    def drop_series(self) -> None:
        self.library.drop(self._sid)

    @tp.override
    def _get_series_id(self) -> SeriesId:
        return self._sid


_default_conf = StateLoggerConfig()


def _new_state_logger(
    conf: StateLoggerConfig,
) -> StateLoggerRoot | StateLoggerFork:
    """Build the concrete logger value selected by `conf.series_id`."""

    if conf.series_id is None:
        return StateLoggerRoot(conf)
    return StateLoggerFork(conf)


@singledispatch
def get_state_logger(obj, *args, **kwargs):
    emsg = f"Expected a name or StateLoggerConfig, but got {typename(obj)!r}"
    raise TypeError(emsg)


@get_state_logger.register(type(None) | str)
def _(name, *, series_id: SeriesIdLike | None = None, **kwargs):
    if series_id is not None:
        series_id = coerce_series_id(series_id)
    name = getLoggerBase(name).name
    conf = replace(_default_conf, name=name, series_id=series_id, **kwargs)
    return _new_state_logger(conf)


@get_state_logger.register(StateLoggerConfig)
def _(conf, *args, **kwargs):
    if len(args) or len(kwargs):
        emsg = (
            "get_state_logger(conf) does not accept overrides; "
            "replace them in StateLoggerConfig instead"
        )
        raise TypeError(emsg)
    return _new_state_logger(conf)
