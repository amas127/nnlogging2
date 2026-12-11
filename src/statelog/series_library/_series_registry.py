"""Per-name data plane: one lock, one `SeriesId` table, one provider per cell.

`SeriesLibrary` owns the lock and the table; every table access and every
series operation happens under that lock. `update` is the only operation that
creates a missing cell: the caller's provider runs *without* the lock, then
the table is re-checked under it. `get_state` reads an existing cell only; a
read has no datum to route and never fabricates a provider call. A concurrent
first use may have inserted a different series in the meantime, in which case
the provider's result is discarded. Providers must therefore tolerate being
called more than once and must not depend on their result being the one
stored.

`SeriesLibraryRegistry` maps a logger name to one library for the program
lifetime. Its lock guards only that index and is released before a library
lock is taken. The supported nesting is `SeriesLibrary._lock` -> the series
lock (if any); custom series and state maintainers must not call back into
the library while their `update`/`get_state`/`snapshot` methods run, because
the library lock is held across those calls.
"""

import threading
from dataclasses import dataclass, field

import statelog._typings as tp
from statelog._helpers import assert_never_type, typename
from statelog._typings import WILDCARD
from statelog.stateful_series import SeriesProvider, StatefulSeries as ASeries

from ._series_id import SeriesId

__all__ = [
    "ASeriesWithMeta",
    "SeriesLibrary",
    "SeriesLibraryRegistry",
    "default_registry",
]

type StateLabel = str
type AnyState = tp.Any
type AnyData = tp.Any


@tp.final
@dataclass(slots=True, repr=False, eq=False)
class ASeriesWithMeta[IT, ST]:
    """A series plus optional caller metadata, stored as the table value.

    The `StatefulSeries` operations are forwarded to `_wrapped`; `meta` is
    carried for the caller and is never read by the library.
    """

    _wrapped: ASeries[IT, ST]
    meta: tp.Any | None = field(default=None, kw_only=True)

    def update(self, data: IT) -> None:
        self._wrapped.update(data)

    def get_state(self, labels: tp.Many[str]) -> dict[StateLabel, AnyState]:
        return self._wrapped.get_state(labels)

    # Add this method to play as `ASeries`, but not used currently
    def clear(self) -> None:
        self._wrapped.clear()

    def snapshot(self) -> tp.TrueSequence[ST]:
        return self._wrapped.snapshot()


def _create_a_series_with_meta_from_provider(
    sfactory: SeriesProvider,
) -> ASeriesWithMeta:
    series = sfactory()
    emsg = f"Expected ASeries or ASeriesWithMeta, but got {typename(series)!r}"

    # A class object satisfies the structural protocol because `update`,
    # `get_state`, `clear`, and `snapshot` all resolve on it, but calling an
    # unbound method does not make it a usable series. Reject it here so the
    # first `update` cannot fail after the cell is installed.
    if isinstance(series, type):
        raise TypeError(emsg)

    if type(series) is ASeriesWithMeta:
        return series

    elif isinstance(series, ASeries):
        return ASeriesWithMeta(series, meta=None)

    assert_never_type(series, emsg)


class SeriesLibrary:
    """One logger name's series table, its lock, and first-use cancellation.

    The table maps a `SeriesId` to its series, and every access happens under
    `_lock`. The provider still runs without the library lock. Each first use
    registers a token under the lock; `drop(WILDCARD)` and an exact `drop` that
    finds its cell cancel the affected token(s) under the same lock. A creator
    whose token was canceled discards its candidate instead of installing it,
    so those drops cannot be undone by an in-flight first use. An exact drop of
    an absent cell raises `KeyError` before it reaches the token, so it does not
    cancel a creation that is still in flight.

    `drop` is an effect barrier, not a completion barrier: it does not wait for
    an in-flight provider. An update for a series whose first-use is canceled by
    a concurrent drop is linearized before that drop and discarded. Providers
    already have to tolerate discarded results (see the module docstring).

    Reentrant access to other sids, `snapshot`, and `drop(WILDCARD)` is safe.
    An exact `drop` keeps the usual absent-cell `KeyError`. A provider that
    updates or reads the same sid while its own creation is in flight is not
    supported; it would recurse into a second first-use.
    """

    @dataclass(slots=True)
    class _CreationToken:
        """Cancellation state shared by concurrent first-use creators of one sid."""

        count: int = 0
        canceled: bool = False

    _lock: threading.Lock
    _library: dict[SeriesId, ASeriesWithMeta]
    _creation_status: dict[SeriesId, _CreationToken]

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._library = {}
        self._creation_status = {}

    def __contains__(self, sid: object, /) -> bool:
        """Return whether `sid` names an initialized cell, under the lock."""

        with self._lock:
            return sid in self._library

    def _begin_creation_locked(self, sid: SeriesId) -> _CreationToken:
        token = self._creation_status.get(sid)
        if token is None:
            token = self._CreationToken()
            self._creation_status[sid] = token
        token.count += 1
        return token

    def _finish_creation_locked(
        self, sid: SeriesId, token: _CreationToken
    ) -> None:
        token.count -= 1
        if token.count == 0 and self._creation_status.get(sid) is token:
            del self._creation_status[sid]

    def update(
        self,
        sid: SeriesId,
        data: AnyData,
        sfactory: SeriesProvider | None = None,
    ) -> None:
        """Update one series, creating it on first use.

        The provider is called without the library lock. A drop that completes
        while the provider is running cancels this first-use; the update is
        then discarded rather than installing a cell after the drop.
        """

        lock = self._lock
        library = self._library

        with lock:
            series = library.get(sid)
            if series is not None:
                series.update(data)
                return

            if sfactory is None:
                emsg = (
                    f"Series {sid!r} has not been initialized and no factory "
                    "is provided; pass a factory to update() to create it"
                )
                raise ValueError(emsg)

            token = self._begin_creation_locked(sid)

        try:
            candidate = _create_a_series_with_meta_from_provider(sfactory)
        except BaseException:
            with lock:
                self._finish_creation_locked(sid, token)
            raise

        with lock:
            if token.canceled:
                self._finish_creation_locked(sid, token)
                return

            series = None
            try:
                series = library.setdefault(sid, candidate)
                series.update(data)
            except BaseException:
                if series is candidate:
                    library.pop(sid, None)
                raise
            finally:
                self._finish_creation_locked(sid, token)

    def get_state(
        self, sid: SeriesId, labels: tp.Many[str]
    ) -> tp.Mapping[StateLabel, AnyState]:
        """Read states from one existing series.

        A read never creates a cell and accepts no provider/factory argument:
        the provider belongs to `update`, whose caller has the datum that
        selects the series shape. An absent identity raises `ValueError`;
        callers that need read-before-write must materialize the cell with an
        update first.
        """

        with self._lock:
            if (series := self._library.get(sid)) is None:
                emsg = (
                    f"Series {sid!r} has not been initialized; "
                    "call update() to create it before reading its state"
                )
                raise ValueError(emsg)
            return series.get_state(labels)

    @tp.overload
    def snapshot(
        self, wildcard: WILDCARD = WILDCARD, /
    ) -> dict[SeriesId, tp.TrueSequence[AnyData]]: ...
    @tp.overload
    def snapshot(self, sid: SeriesId, /) -> tp.TrueSequence[AnyData] | None: ...
    def snapshot(self, selector: WILDCARD | SeriesId = WILDCARD, /):
        if selector is WILDCARD:
            with self._lock:
                return {
                    sid: series.snapshot()
                    for sid, series in self._library.items()
                }

        elif type(selector) is SeriesId:
            with self._lock:
                series = self._library.get(selector)
                return None if series is None else series.snapshot()

        assert_never_type(selector)

    @tp.overload
    def drop(self, wildcard: WILDCARD, /) -> None: ...
    @tp.overload
    def drop(self, sid: SeriesId, /) -> None: ...
    def drop(self, selector: SeriesId | WILDCARD, /) -> None:
        if selector is WILDCARD:
            with self._lock:
                self._library.clear()
                for token in self._creation_status.values():
                    token.canceled = True
                self._creation_status.clear()
            return

        elif type(selector) is SeriesId:
            with self._lock:
                # Keep v1's absent-cell behavior. Switching to `pop(selector,
                # None)` would let an exact drop cancel an in-flight creation
                # even before its cell exists, at the cost of no longer raising.
                del self._library[selector]
                token = self._creation_status.pop(selector, None)
                if token is not None:
                    token.canceled = True
            return

        assert_never_type(selector)


class SeriesLibraryRegistry:
    """Program-lifetime index of per-name libraries."""

    _lock: threading.Lock
    _libraries: dict[str, SeriesLibrary]

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._libraries = {}

    def get_or_create_library(self, name: str, /) -> SeriesLibrary:
        libraries = self._libraries
        with self._lock:
            library = libraries.get(name)
            if library is None:
                library = SeriesLibrary()
                libraries[name] = library

        return library


default_registry = SeriesLibraryRegistry()
