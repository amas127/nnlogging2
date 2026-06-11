"""
This module provides a descriptor-based mechanism for class attributes
with default value (fallback).
"""

import nnlogging2._typings as tp


__all__ = [
    "Fallback",
    "FallbackProtectorMeta",
]


_FbT = tp.TpVar("_FbT", default=tp.Any, bound=tp.Any)


class Fallback[_FbT]:
    """A generic data descriptor. When instance initialized at class
    definition, store a fallback."""

    name_public: str
    name_private: str
    val: _FbT

    def __init__(self, val: _FbT, /) -> None:
        self.val = val

    def __set_name__(self, owner: type, name: str) -> None:
        self.name_public = name
        self.name_private = f"_{name}"

    def __get__(self, obj: object, typ: type | None = None) -> _FbT:
        """
        For instance: Looking for a private instance attribute. Return if
        found, otherwise return the fallback.

        For class: Looking for a private class attribute. Return if found,
        otherwise return the fallback.
        """
        return getattr(typ if obj is None else obj, self.name_private, self.val)

    def __set__(self, obj: object, val: _FbT) -> None:
        """Store the value as a private instance attribute."""
        setattr(obj, self.name_private, val)

    def __delete__(self, obj: object) -> None:
        """Remove private attribute and revert to the fallback behavior."""
        try:
            delattr(obj, self.name_private)
        except AttributeError:  # pragma: no cover
            pass


class FallbackProtectorMeta(type):
    """A `Fallback` protector metaclass."""

    def __setattr__(cls, name: str, val: tp.Any) -> None:
        """
        When class attribute is a `Fallback` instance, the metaclass replace
        the fallback instead of replacing the `Fallback` instance. Notice that
        `del MyClass.attr` can remove a `Fallback` instance.
        """

        if isinstance(fb := cls.__dict__.get(name, None), Fallback):
            fb.val = val
        else:  # pragma: no cover
            type.__setattr__(cls, name, val)
