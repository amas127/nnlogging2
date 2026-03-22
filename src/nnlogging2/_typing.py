from __future__ import annotations

import collections.abc as _atp
import logging
import typing as _tp

TpAlias: _tp.TypeAlias = _tp.TypeAlias
TpVar: TpAlias = _tp.TypeVar


_T = TpVar("_T")
_K = TpVar("_K")
_V = TpVar("_V")


LogLevel: TpAlias = int | str
Any: TpAlias = _tp.Any  # pyright: ignore[reportExplicitAny]
SIO: TpAlias = _tp.TextIO


Prot = _tp.Protocol
override = _tp.override
overload = _tp.overload
cast = _tp.cast
TDict = _tp.TypedDict
Literal = _tp.Literal
Iter = _atp.Iterable
IMap = _atp.Mapping
MMap = _atp.MutableMapping
Self = _tp.Self

# Promoted logger type
PLoggerT = TpVar("PLoggerT", bound=logging.Logger)


# Metric content type & Metric update content type
MetContT = TpVar("MetContT", bound=float | None)
MetUpContT: TpAlias = MetContT | Iter[MetContT]


# Metric-Format pair type
MetFmt: TpAlias = tuple[str, str | None] | tuple[str] | str


class UpMetProt(Prot):
    """Updatable metric protocol."""

    def __init__(self) -> None: ...
    def update(self, cont: MetUpContT[MetContT], /) -> None: ...
    @property
    def val(self) -> float: ...


# Tedious sequence that could exclude `str` and so on
TdSeq: TpAlias = list[_T] | tuple[_T, ...]


class OneMetRecDict(TDict):
    """One metric record protocol."""

    attrs: dict[str, str | float]
    fmtstr: str | None


MetRecDict: TpAlias = dict[str, OneMetRecDict]
CtxRecDict: TpAlias = dict[str, Any]  # pyright: ignore[reportExplicitAny]


Logger: TpAlias = logging.Logger
