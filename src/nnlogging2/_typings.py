from __future__ import annotations

import sys
import collections.abc as _atp
import logging
import typing as _tp

TpVar = _tp.TypeVar


_T = TpVar("_T")
_K = TpVar("_K")
_V = TpVar("_V")


if sys.version_info >= (3, 13):
    _PDefault = _tp.ParamSpec(name="_PDefault", default=...)
    _TDefault = TpVar("_TDefault", default=_tp.Any)
else:
    _PDefault = _tp.ParamSpec("_PDefault")
    _TDefault = TpVar("_TDefault")


type LogLevel = int | str
type Any = _tp.Any  # pyright: ignore[reportExplicitAny]
type SIO = _tp.TextIO


Prot = _tp.Protocol
override = _tp.override
overload = _tp.overload
cast = _tp.cast
TDict = _tp.TypedDict
Literal = _tp.Literal
Iter = _atp.Iterable
MaybeMutMap = _atp.Mapping
MutMap = _atp.MutableMapping
Self = _tp.Self
Seq = _atp.Sequence
ClassVar = _tp.ClassVar
Never = _tp.Never
Generic = _tp.Generic


Callable = _tp.Callable[_PDefault, _TDefault]
Factory = Callable[[], _TDefault]

# Promoted logger type
LoggerT = TpVar("LoggerT", bound=logging.Logger)


# Metric value type & Tracer content type
ValueT = TpVar("ValueT", bound=float | None)
MetricUpdateContent = ValueT | Iter[ValueT]


# Metric-Format pair type
type MetricFormatPair = tuple[str, str | None] | tuple[str] | str


runtime_checkable = _tp.runtime_checkable


@runtime_checkable
class Promotable(Prot):
    def promote(self) -> None: ...


class UpdatableMetricProt(Prot):
    """Updatable metric protocol."""

    def update(self, cont: MetricUpdateContent[ValueT], /) -> None: ...
    @property
    def val(self) -> float: ...


# Tedious sequence that could exclude `str` and so on
TdSeq = list[_T] | tuple[_T, ...]


class SingleMetricRecord(TDict):
    """One metric record protocol."""

    attrs: dict[str, str | float]
    fmtstr: str | None


type MetricRecord = dict[str, SingleMetricRecord]
type ContextRecord = dict[str, Any]


@runtime_checkable
class AttyStreamProt(_tp.Protocol):
    def isatty(self) -> bool: ...
