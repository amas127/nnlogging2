import sys
from builtins import frozenset as frozenset  # noqa: A004
from collections.abc import (
    Buffer as Buffer,
    Callable as Callable,
    Collection as Collection,
    Container as Container,
    Generator as Generator,
    Hashable as Hashable,
    Iterable as Iterable,
    Iterator as Iterator,
    Mapping as Mapping,
    MutableMapping as MutableMapping,
    MutableSequence as MutableSequence,
    Sequence as Sequence,
    Set as Set,
    Sized as Sized,
)
from logging import Filter as LoggingFilter, LogRecord
from types import TracebackType
from typing import (
    TYPE_CHECKING as TYPE_CHECKING,
    Annotated as Annotated,
    Any as Any,
    ClassVar as ClassVar,
    Literal as Literal,
    NamedTuple as NamedTuple,
    Never as Never,
    NotRequired as NotRequired,
    Protocol as Protocol,
    Self as Self,
    SupportsFloat as SupportsFloat,
    SupportsIndex as SupportsIndex,
    SupportsInt as SupportsInt,
    TypedDict as TypedDict,
    TypeGuard as TypeGuard,
    TypeVar as TypeVar,
    Unpack as Unpack,
    _SpecialForm as _SpecialForm,
    assert_never as assert_never,
    cast as cast,
    final as final,
    overload as overload,
    override as override,
    runtime_checkable as runtime_checkable,
)

from typing_extensions import (
    TypeIs as TypeIs,
    deprecated as deprecated,
    sentinel as sentinel,
)

if sys.version_info >= (3, 15):
    from builtins import frozendict as ImmutableMapping  # noqa: N812

else:
    from types import MappingProxyType as ImmutableMapping


if TYPE_CHECKING:
    from typing import type_check_only as type_check_only
else:

    def type_check_only[T](x: T) -> T:
        return x


# --- Sentinels --- #


ALL = sentinel("ALL")
MISSING = sentinel("MISSING")
RUNTIME = not TYPE_CHECKING
WILDCARD = sentinel("WILDCARD")
NOTAG = sentinel("NOTAG")
NAN = sentinel("NAN")

type FloatLike = SupportsFloat | SupportsInt | SupportsIndex
# The level boundary accepts integers and registered names; `to_levelno` /
# `to_levelname` validate at runtime and raise for unregistered names or
# unsupported objects. The `Any` overloads keep that boundary explicit.
type LogLevel = int | str
type ExcInfoType = (
    BaseException
    | None
    | tuple[type[BaseException], BaseException, TracebackType | None]
    | tuple[None, None, None]
)

type Provider[T] = Callable[[], T]


@runtime_checkable
class Closable(Protocol):
    def close(self) -> None: ...


# --- TrueCollection / TrueSequence --- #

# Copied and modified from:
# https://github.com/hauntsaninja/useful_types/blob/a8a495555fa71bd0bf40081878748f6fcc750e33/useful_types/__init__.py#L285-L296
#
# `collections.abc.Sequence` is an ABC where `str` is registered as a sequence,
# causing static type checkers to infer `str` as `Sequence[str]`. This is often
# undesirable when differentiating between a single string and a collection of
# strings.
#
# - `TrueCollection`: a static protocol that excludes `str` (and `bytes`) by
#   requiring `__contains__(object, /) -> bool`, which strings do not satisfy
#   in static type checkers due to contravariant parameter narrowing.
# - `TrueSequence`: a static `Sequence`-like protocol that excludes `str` (and
#   `bytes`) like `TrueCollection`.


class TrueCollection[T](Sized, Iterable[T], Container[T], Protocol):
    def __contains__(self, x: object, /) -> bool: ...
    def __len__(self) -> int: ...


class TrueSequence[T](TrueCollection[T], Protocol):
    def __getitem__(self, index: SupportsIndex, /) -> T: ...

    # Seperated with `Mapping`
    def index(self, value: Any, start: int = 0, stop: int = ..., /) -> int: ...
    def count(self, value: Any, /) -> int: ...


type Many[T] = TrueCollection[T]
type OneOrMany[T] = T | TrueCollection[T]


type ASeriesSnapshot[T] = TrueSequence[T]


# >>> Logger


class SupportsFilter(Protocol):
    def filter(self, record: LogRecord, /) -> bool | LogRecord: ...


type FilterLike = (
    LoggingFilter | Callable[[LogRecord], bool | LogRecord] | SupportsFilter
)

# <<< Logger
# >>> Handler


@runtime_checkable
class SupportsWriteAndFlush(Protocol):
    def write(self, s: str, /) -> int: ...
    def flush(self) -> None: ...


@runtime_checkable
class SupportsCheckAtty(Protocol):
    def isatty(self) -> bool: ...


# <<< Handler
# >>> Formatter

type FormatStyle = Literal["%", "{", "$"]
type Style = Literal["%", "{", "$"]

# <<< Formatter
