"""Shared coercion, level-name, and type-narrowing helpers.

The module converts a logging level between its integer and registered-name
forms, coerces float-like input, and narrows objects to the `TrueCollection`,
`TrueSequence`, `Mapping`, and `FloatLike` shapes. The `typeis_*` forms check
a class and cache the result, so repeated narrowing of the same type does not
redo the `issubclass` work.
"""

import logging
from collections import UserDict, UserList
from functools import cache
from logging import (
    Logger as LoggingLogger,
    _nameToLevel as _LOGGING_NAMETOLEVEL,
    getLevelName as logging_get_level_name,  # noqa: N813
)
from typing import assert_never, get_args

import statelog._typings as tp
from statelog._typings import (
    Buffer,
    Collection,
    Mapping,
    Sequence,
    SupportsFloat,
    SupportsIndex,
    SupportsInt,
)

__all__ = [
    "assert_never",
    "assert_never_type",
    "get_logger",
    "is_style",
    "is_true_collection",
    "to_levelname",
    "to_levelno",
    "typename",
]


def typename(x: object, /) -> str:
    """Return the name of a type or name of the type of an object."""
    return x.__name__ if isinstance(x, type) else type(x).__name__


def assert_never_type(obj: tp.Never, emsg: str | None = None) -> tp.Never:
    """Raise `TypeError` for a value that reached a `Never` branch.

    The message is `emsg`, or the type name of `obj` when `emsg` is omitted.
    """

    emsg = repr(typename(obj)) if emsg is None else emsg
    try:
        assert_never(obj)
    except AssertionError as e:
        raise TypeError(emsg) from e


# >>> level transform


def _raise_unregistered_levelname_valueerror(levelname: str) -> tp.Never:
    emsg = f"Expected a registered level name, but got {levelname!r}"
    raise ValueError(emsg)


@tp.overload
def to_levelno(levelno: int, /) -> int: ...
@tp.overload
def to_levelno(levelname: str, /) -> int | tp.Never: ...
@tp.overload
def to_levelno(levelname: str, default: int, /) -> int: ...
def to_levelno(
    level: tp.LogLevel, default: int | None = None, /
) -> int | tp.Never:
    """Return an integer level number from an integer or a level name.

    A registered name resolves through `logging`'s name table. `default` is
    used only for an unregistered name; without a default, an unregistered
    name raises `ValueError`. A float or any other unsupported object raises
    `TypeError`.
    """

    if isinstance(level, int):
        return level

    elif isinstance(level, str):
        if (levelno := _LOGGING_NAMETOLEVEL.get(level, default)) is None:
            _raise_unregistered_levelname_valueerror(level)
        return levelno

    emsg = f"Expected a LogLevel like object, but got {typename(level)!r}"
    assert_never_type(level, emsg)


@tp.overload
def to_levelname(levelno: int, /) -> str: ...
@tp.overload
def to_levelname(levelname: str, /) -> str | tp.Never: ...
@tp.overload
def to_levelname(levelname: str, default: str, /) -> str: ...
def to_levelname(
    level: tp.LogLevel, default: str | None = None, /
) -> str | tp.Never:
    """Return a level name from an integer or a registered level name.

    An integer is rendered even when it is not registered; a registered name
    passes through. `default` is used only for an unregistered name; without a
    default, an unregistered name raises `ValueError`. A float or any other
    unsupported object raises `TypeError`.
    """

    if isinstance(level, int):
        return logging_get_level_name(level)

    elif isinstance(level, str):
        if level in _LOGGING_NAMETOLEVEL:
            return level
        if default is None:
            _raise_unregistered_levelname_valueerror(level)
        return default

    emsg = f"Expected a LogLevel like object, but got {typename(level)!r}"
    assert_never_type(level, emsg)


# <<< level transform
# >>> typeis


@cache
def typeis_true_collection(cls: type) -> tp.TypeIs[type[tp.TrueCollection]]:
    """Return whether `cls` is a true collection class.

    `str`, `bytes`, and `Mapping` subclasses are not true collections.
    """

    return issubclass(cls, (list, tuple, set, UserList)) or (
        issubclass(cls, Collection)
        and not issubclass(cls, (str, Buffer, Mapping))
    )


def is_true_collection(obj: object) -> tp.TypeIs[tp.TrueCollection]:
    """Return whether `obj` is an instance of a true collection class."""

    return typeis_true_collection(type(obj))


@cache
def typeis_true_sequence(cls: type) -> tp.TypeIs[type[tp.TrueSequence]]:
    """Return whether `cls` is a sequence class other than `str` / `bytes`."""

    return issubclass(cls, (list, tuple, UserList)) or (
        issubclass(cls, Sequence) and not issubclass(cls, (str, Buffer))
    )


def is_true_sequence(obj: object) -> tp.TypeIs[tp.TrueSequence]:
    """Return whether `obj` is an instance of a true sequence class."""

    return typeis_true_sequence(type(obj))


@cache
def typeis_mapping(cls: type) -> tp.TypeIs[type[tp.Mapping]]:
    """Return whether `cls` is a mapping class."""

    return issubclass(cls, (dict, UserDict, Mapping))


def is_mapping(obj: object) -> tp.TypeIs[Mapping]:
    """Return whether `obj` is an instance of a mapping class."""

    return typeis_mapping(type(obj))


@cache
def _get_all_elements_are_checker(cls: type) -> tp.Callable[[object], bool]:
    """Return the element predicate for a `cls`-kind container."""

    if typeis_mapping(cls):
        return is_mapping
    elif typeis_true_sequence(cls):
        return is_true_sequence
    elif typeis_true_collection(cls):
        return is_true_collection
    return cls.__instancecheck__


def all_elements_are[T](
    obj: tp.Iterable, cls: type[T]
) -> tp.TypeIs[tp.Iterable[T]]:
    """Return whether every element of `obj` is of the `cls` kind.

    A mapping, sequence, or collection class checks its elements by that
    contract, so a `MappingProxyType` element passes for `cls=dict`. Any
    other class checks through `isinstance`. An empty `obj` passes.
    """

    return all(map(_get_all_elements_are_checker(cls), obj))


def check_true_collection[T](
    obj: object, cls: type[T]
) -> tp.TypeIs[tp.TrueCollection[T]]:
    """Return whether `obj` is a true collection of `cls`-kind elements."""

    return is_true_collection(obj) and all_elements_are(obj, cls)


def check_mapping[KT, VT](
    obj: object, *, kt: type[KT] | None = None, vt: type[VT] | None = None
) -> tp.TypeIs[tp.Mapping[KT, VT]]:
    """Return whether `obj` is a mapping with the requested key/value kinds.

    Each requested axis iterates `obj` once; `all_elements_are` decides what
    "kind" means for the given class.
    """

    return (
        is_mapping(obj)
        and (kt is None or all_elements_are(obj.keys(), kt))
        and (vt is None or all_elements_are(obj.values(), vt))
    )


@cache
def typeis_floatlike(cls: type) -> tp.TypeIs[type[tp.FloatLike]]:
    """Return whether `cls` is float-coercible."""

    return issubclass(
        cls, (float, int, SupportsFloat, SupportsInt, SupportsIndex)
    )


def is_floatlike(obj: object) -> tp.TypeIs[tp.FloatLike]:
    """Return whether `obj` is float-coercible."""

    return typeis_floatlike(type(obj))


_STYLES = frozenset(get_args(tp.Style.__value__))


def is_style(obj: object) -> tp.TypeIs[tp.Style]:
    return type(obj) is str and obj in _STYLES


# <<< typeis
# >>> coerce float


def coerce_a_float(x: tp.FloatLike, /) -> float:
    """Convert a float-coercible object to a float."""

    if isinstance(x, float):
        return x

    if isinstance(x, (int, SupportsFloat, SupportsIndex)):
        return float(x)

    if isinstance(x, SupportsInt):
        return float(int(x))

    emsg = f"Expected a float coercible object, but got {typename(x)!r}"
    assert_never_type(x, emsg)


# <<< coerce float


@tp.overload
def get_logger(name: str | None = None, /) -> logging.Logger: ...
@tp.overload
def get_logger(logger: logging.Logger, /) -> logging.Logger: ...
def get_logger(x: str | logging.Logger | None = None, /) -> logging.Logger:
    """Return `x` itself when it is already a `logging.Logger`.

    A name, or `None` for the root logger, resolves through
    `logging.getLogger`.
    """

    if isinstance(x, LoggingLogger):
        return x

    elif x is None or isinstance(x, str):
        return logging.getLogger(x)

    assert_never_type(x)
