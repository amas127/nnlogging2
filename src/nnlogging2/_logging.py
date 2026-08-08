from __future__ import annotations

import logging
import threading
from collections import defaultdict

import nnlogging2._helpers as hp
import nnlogging2._smoothed_val as sv
import nnlogging2._typings as tp
from nnlogging2._fallback import Fallback, FallbackProtectorMeta as FPM

__all__ = [
    "AttyStreamHandler",
    "ContextedMetricFormatter",
    "ContextedMetricLogger",
    "MetricLogger",
]


_lock = threading.Lock()


class MetricLogger(logging.Logger, metaclass=FPM):
    """A customizable `logging.Logger` subclass.

    `py.logging` library ultilizes a global manager to maintain logger tree status.
    Despite a `logging.setLoggerClass` method is provided, it has a deeper impact.

    `MetricLogger` works in a non-invasive way: user gets its instance by calling
    `get_metric_logger`, and `nnlogging2` promote it without impacting other
    modules or creating a new tree; `MetricLogger` will put all attributes it is
    assigned to trace to `LogRecord`.

    Reference:

    - https://docs.python.org/3/tutorial/classes
    - https://docs.python.org/3/library/logging
    """

    # Fallbacks
    extra_key: str = Fallback("metrics_ext")  # type: ignore[bad-assignment]
    metric_factory: tp.Factory[tp.UpdatableMetricProt] = Fallback(sv.NullableMetric)  # type: ignore[bad-assignment]
    metric_attrs: tuple[str, ...] = Fallback(("val",))  # type: ignore[bad-assignment]

    tracer: defaultdict[str, tp.UpdatableMetricProt]

    def promote(self) -> None:  # pragma: no cover
        """Init tracer when promoted.

        Go `nnlogging2._helpers::promote_logger` for better understanding.
        """

        with _lock:
            self.tracer = defaultdict(self.metric_factory)

    def update(
        self,
        **kwargs: tp.MetricUpdateContent[tp.ValueT],
    ) -> None:  # pragma: no cover
        for k, v in kwargs.items():
            self.tracer[k].update(v)

    def log_metric(
        self,
        level: tp.LogLevel,
        *,
        msg: str = "",
        metrics: tp.Iter[tp.MetricFormatPair] | None = None,
        **kwargs: tp.Any,
    ) -> None:
        """Log provided metric names with a specified level.

        Record format:
        ```json
        {
          'extra': {
            extra_key: {
              metric_name1: {
                'attrs': { attribute_name1: ..., ... },
                'fmtstr': ... (String / None)
              }, ...
            }, ...
          }, ...
        }
        ```
        """

        level = hp.level_to_int(level)
        if not self.isEnabledFor(level):
            return

        record: tp.MetricRecord = {}
        for met in metrics or self.tracer:
            name, fmtstr = hp.unpack_metric_format(met)
            record[name] = {
                "attrs": {a: getattr(self.tracer[name], a) for a in self.metric_attrs},
                "fmtstr": fmtstr,
            }

        if "extra" not in kwargs:
            kwargs["extra"] = {}
        record_orig: tp.MetricRecord = kwargs["extra"].get(self.extra_key, {})
        kwargs["extra"][self.extra_key] = {**record_orig, **record}

        self.log(level, msg=msg, **kwargs)

    def export_tracer(self) -> dict[str, tp.UpdatableMetricProt]:  # pragma: no cover
        return dict(self.tracer)

    def contexted(
        self,
        context: tp.MaybeMutMap[str, tp.Any] | None = None,
        *,
        cover: bool = False,
    ) -> ContextedMetricLogger:  # pragma: no cover
        return ContextedMetricLogger(self, context, cover=cover)


class ContextedMetricLogger(logging.LoggerAdapter[MetricLogger], metaclass=FPM):
    """Yet another `logging.LoggerAdapter`.

    Its responsibility is to attach a context to log record emitted.
    """

    # Fallbacks
    extra_key: str = Fallback("context_ext")  # type: ignore[bad-assignment]

    context: tp.MaybeMutMap[str, tp.Any]
    cover: bool

    def __init__(
        self,
        logger: MetricLogger,
        context: tp.MaybeMutMap[str, tp.Any] | None = None,
        *,
        cover: bool = False,
    ) -> None:  # pragma: no cover
        super().__init__(logger)
        self.context = context or {}
        self.cover = cover

    @tp.override
    def process(
        self,
        msg: str,
        kwargs: tp.MutMap[str, tp.Any],
    ) -> tuple[str, tp.MutMap[str, tp.Any]]:
        if self.context:
            if "extra" not in kwargs:
                kwargs["extra"] = {}
            context_orig: tp.ContextRecord = kwargs["extra"].get(self.extra_key, {})
            kwargs["extra"][self.extra_key] = (
                {**context_orig, **self.context}
                if self.cover
                else {**self.context, **context_orig}
            )

        return msg, kwargs

    def update(
        self,
        **kwargs: tp.MetricUpdateContent[tp.ValueT],
    ) -> None:  # pragma: no cover
        self.logger.update(**kwargs)

    def log_metric(
        self,
        level: tp.LogLevel,
        *,
        msg: str = "",
        metrics: tp.Iter[tp.MetricFormatPair] | None = None,
        **kwargs: tp.Any,
    ) -> None:  # pragma: no cover
        level = hp.level_to_int(level)
        if not self.isEnabledFor(level):
            return

        msg, kwargs_new = self.process(msg, kwargs)
        self.logger.log_metric(level, msg=msg, metrics=metrics, **kwargs_new)

    def export_tracer(self) -> dict[str, tp.UpdatableMetricProt]:  # pragma: no cover
        return self.logger.export_tracer()

    def contexted(
        self,
        context: tp.MaybeMutMap[str, tp.Any] | None = None,
        *,
        cover: bool | None = None,
    ) -> tp.Self:
        cover = self.cover if cover is None else cover
        context = (
            {**self.context, **(context or {})}
            if cover
            else {**(context or {}), **self.context}
        )
        return type(self)(self.logger, context, cover=cover)


class AttyStreamHandler(logging.StreamHandler[tp.SIO]):
    """An atty-aware `StreamHandler`.

    `AttyStreamHandler` now only provide colored level. And because ANSI
    escaped code print nothing but hold length size when formatting, please
    increase 9 character length, e.g. '%(levelname)-8s' -> '%(levelname)-17s',
    when you know ANSI escaped codes will work.
    """

    colored_level: bool

    @tp.override
    def __init__(
        self,
        stream: tp.SIO | None = None,
        *,
        force_colored_level: bool | None = None,
    ) -> None:
        super().__init__(stream)
        if isinstance(force_colored_level, bool):
            self.colored_level = force_colored_level
        else:
            isatty = isinstance(self.stream, tp.AttyStreamProt) and self.stream.isatty()
            self.colored_level = isatty

    @tp.override
    def format(self, record: logging.LogRecord) -> str:
        levelname_orig = record.levelname

        try:
            levelname = hp.f_get_level(record.levelno, colored=self.colored_level)
            record.levelname = levelname
            return super().format(record)

        finally:
            record.levelname = levelname_orig


class ContextedMetricFormatter(logging.Formatter, metaclass=FPM):
    """Format context and metrics if provided.

    This formatter extracts context and metric data from the `LogRecord`,
    formats them according to the specified format strings, and temporarily
    injects them into the record as attributes so they can be used in the
    main log message format string.

    Note: Currently only '%' formatting style is supported.
    """

    # Fallbacks
    context_fmtstr: str = Fallback("(%(context)s)")  # type: ignore[bad-assignment]
    context_delim: str = Fallback("")  # type: ignore[bad-assignment]
    context_key: str = Fallback("context_ext")  # type: ignore[bad-assignment]
    metrics_fmtstr: str = Fallback("[%(metricname)s: %(val).4f]")  # type: ignore[bad-assignment]
    metrics_delim: str = Fallback(" ")  # type: ignore[bad-assignment]
    metrics_key: str = Fallback("metrics_ext")  # type: ignore[bad-assignment]

    def __init__(
        self,
        fmt: str | None = None,
        datefmt: str | None = None,
        *,
        validate: bool = True,
        defaults: dict[str, tp.Any] | None = None,
        **kwargs: str,
    ) -> None:  # pragma: no cover
        """Initialize the formatter with specific formats for context and metrics.

        Reference for other arguments:

        - https://docs.python.org/3/library/logging.html#logging.Formatter

        Args:
            context_fmtstr (str): Context format string. Supported formatting keys:
                - `contextname`: Name of the context.
                - `context`: Content of the context.

            metrics_fmtstr (str): Metric format string. Supported formatting keys:
                - `metricname`: Name of the metric.
                - `<attribute name>`: Any legal attribute name (e.g. 'val', 'mean').

            context_delim (str): Delimiter used to join multiple formatted context strings.

            metrics_delim (str): Delimiter used to join multiple formatted metric strings.

            context_key (str): Record key used for storing contexts.

            metrics_key (str): Record key used for storing metrics.
        """

        super().__init__(fmt, datefmt, style="%", validate=validate, defaults=defaults)

        for k, v in kwargs.items():
            if k in type(self).__dict__ and k not in self.__dict__:
                setattr(self, k, v)

    def format_context(self, record: logging.LogRecord, /) -> str:
        if hasattr(record, self.context_key):
            return self.context_delim.join(
                self.context_fmtstr % {"contextname": name, "context": context}
                for name, context in getattr(record, self.context_key).items()
            )
        return ""

    def format_metrics(self, record: logging.LogRecord, /) -> str:
        if hasattr(record, self.metrics_key):
            return self.metrics_delim.join(
                (metric.get("fmtstr") or self.metrics_fmtstr)
                % {"metricname": name, **metric.get("attrs", {})}
                for name, metric in getattr(record, self.metrics_key).items()
            )
        return ""

    @tp.override
    def format(self, record: logging.LogRecord) -> str:
        context_str = self.format_context(record)
        metrics_str = self.format_metrics(record)

        setattr(record, self.context_key, context_str)
        setattr(record, self.metrics_key, metrics_str)

        return super().format(record)
