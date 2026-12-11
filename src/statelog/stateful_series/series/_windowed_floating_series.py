"""`WindowedFloatingSeries`: the shipped floating realization.

The series owns its bounded window, its activated maintainers, and a lock.
Every public operation holds that lock, including the `prepare` / `commit` /
`read` calls into maintainers, so maintainers must not call back into the
series. The two-phase update stages every active maintainer before committing
any of them. A maintainer whose `prepare` raises `OverflowError` is dropped
from the activated set and the update continues for the others; any other
`Exception` from `prepare` rejects the update; a `BaseException` from
`prepare` propagates without discarding the staged transitions, and the next
`prepare` replaces them. Any failure from `commit` or `window.append`
(including `BaseException`) clears every activated maintainer so the next
read rebuilds from the window.

                       ┌──────────────────────────────┐
                       │  class StatefulSeries        │
                       │    update(data): ...         │
                       │    get_state(labels): ...    │
                       │    clear(): ...              │
                       │    snapshot(): ...           │
                       └──────────────────────────────┘
                         ▲
            Implements   │
                         │
┌────────────────────────┴───────────────────────────┐
│  class WindowedFloatingSeries                      │
│    _data: deque[float]                             │
│    _states: dict[str, StateMaintainer]             │
│    state_factories / state_aliases                 │
└────────────────────────────────────────────────────┘
"""

import contextlib
import threading
from collections import deque

import statelog._typings as tp
from statelog._helpers import assert_never_type
from statelog._typings import MISSING

from ..states import (
    StateMaintainer,
    StateMaintainerFactory,
    WindowedFloatLast,
    WindowedFloatMax,
    WindowedFloatMean,
    WindowedFloatMedian,
    WindowedFloatMin,
    WindowedFloatSum,
)
from ._protocols import StatefulSeries

__all__ = ["WindowedFloatingSeries"]

type StateLabel = str
type AnyState = tp.Any


class WindowedFloatingSeries(StatefulSeries[float, float], tp.Iterable[float]):
    """`StatefulSeries` implementation: aggregation of windowed floating values.

    Floats and float subclasses are stored as-is; float-representable ints
    (including bool, under PEP 484's numeric tower) are converted to builtin
    float with `float(data)` before they enter the window. Maintainers
    therefore only ever receive a float instance, never int or bool. Float
    subclasses must preserve normal float arithmetic and comparison
    semantics.

    The shipped state vocabulary is:

    - ``mean`` / ``sum``: compensated sliding-window mean and total;
    - ``max`` / ``min``: monotonic candidate deques;
    - ``median``: sorted finite-value list;
    - ``last``: newest finite value.

    ``val`` aliases ``last``. Non-finite values are stored in the window but
    are not values for any state: activation and updates fold finite values
    only, and a state with no finite value reads ``NAN``. ``sum`` therefore
    reads ``NAN`` for an empty or all-non-finite window, not ``0.0``.

    ``state_factories`` and ``state_aliases`` are class-level extension
    points: a subclass may replace or extend them, and the caller owns the
    resulting thread-safety.

    The series is safe to use from multiple threads: `update`, `get_state`,
    `snapshot`, and `clear` all hold the series lock. That lock is not
    reentrant, and maintainer hooks run under it, so a custom factory or
    maintainer must not call back into the series.
    """

    # Public aliases resolved before factory lookup. Resolution is one hop:
    # an alias must name a canonical state, never another alias. ``val`` is
    # the only shipped alias; subclasses may extend this mapping.
    #
    # Both class dictionaries are deliberately mutable extension points, so a
    # subclass or caller can register a state. The caller owns the resulting
    # thread-safety and any alias/factory consistency.
    state_aliases: tp.ClassVar[dict[str, str]] = {"val": "last"}  # noqa: RUF012

    # Canonical state name -> activation factory. ``WindowedFloatSum`` is a
    # shipped state: it reads the compensated total of the finite window,
    # not the additive identity, when the window has no finite value. ``OT``
    # is ``Any`` at this class seam so consumers can register a custom readout
    # type; the shipped factories read ``float``.
    state_factories: tp.ClassVar[
        dict[str, StateMaintainerFactory[float, float, tp.Any]]
    ] = {  # noqa: RUF012
        "mean": WindowedFloatMean.from_data,
        "max": WindowedFloatMax.from_data,
        "min": WindowedFloatMin.from_data,
        "median": WindowedFloatMedian.from_data,
        "last": WindowedFloatLast.from_data,
        "sum": WindowedFloatSum.from_data,
    }

    _lock: threading.Lock
    _data: deque[float]
    _states: dict[str, StateMaintainer[float, float]]

    def __init__(self, *, maxsize: int = 16) -> None:
        # ``bool`` is an ``int`` subclass, so reject it explicitly; rejecting
        # non-integers and non-positive sizes keeps ``deque(maxlen=...)`` a
        # valid bounded window.
        if (
            isinstance(maxsize, bool)
            or not isinstance(maxsize, int)
            or maxsize <= 0
        ):
            emsg = f"Expected positive integer maxsize, but got {maxsize!r}"
            raise ValueError(emsg)

        self._lock = threading.Lock()
        self._data = deque(maxlen=maxsize)
        self._states = {}

    @tp.override
    def update(self, data: float, /) -> None:
        """Append one float to the window and maintain every active state.

        A full window evicts its oldest value. All active maintainers are
        prepared before any of them commits, and the new value is appended
        only after every commit succeeds. A maintainer whose ``prepare``
        raises ``OverflowError`` is dropped from the activated set once the
        remaining preparations succeed, and the update continues; a later
        read reactivates it from the window. Any other ``Exception`` from
        ``prepare`` rejects the update first and leaves the window unchanged.
        A ``BaseException`` from ``prepare`` is not caught: it propagates
        without discarding the staged transitions, and the next ``prepare``
        replaces them. Any failure from ``commit`` or ``append``, including
        ``BaseException``, clears every activated maintainer before
        propagating, so the next read rebuilds from the window.

        The parameter is typed ``float``; under PEP 484's numeric tower that
        includes ``int`` and therefore ``bool``. An ``int`` or ``bool`` is
        converted to a builtin ``float`` with ``float(data)`` before the
        lock, so maintainers only ever receive ``float`` instances; a
        ``float`` subclass is stored as passed. An ``int`` too large to convert to
        ``float`` is rejected with ``ValueError`` before the lock and before
        any state is touched. Other float-coercible objects are outside the
        float domain and are rejected with ``TypeError``; coerce them at the
        caller boundary.
        """

        # Accept the float domain: float, its subclasses, and int (including
        # bool) under PEP 484's numeric tower. Normalize int/bool to builtin
        # float so maintainers can rely on isinstance(x, float); float
        # subclasses pass through. An int outside the float range cannot be a
        # finite or non-finite value, so it is a caller error. Other
        # float-coercible types are caller errors too. Validation runs before
        # the lock and must not touch the window or active maintainers.
        if not isinstance(data, (float, int)):
            assert_never_type(data)

        if isinstance(data, int):
            try:
                data = float(data)
            except OverflowError as e:
                emsg = (
                    "Expected a float-representable value, but "
                    "got an integer too large to convert to float"
                )
                raise ValueError(emsg) from e

        with self._lock:
            # A full window evicts its oldest value. The same object is
            # handed to every active maintainer so exact-eviction guards
            # can match it.
            window = self._data
            eviction = window[0] if len(window) == window.maxlen else None
            states = self._states
            overflows = []

            # Phase one: Validate and stage transitions. An OverflowError
            # marks that maintainer for removal after the remaining
            # preparations succeed; the update continues without it. Any
            # other Exception discards the failing maintainer and rejects
            # the update; a BaseException propagates untouched.
            for name, maintainer in states.copy().items():
                try:
                    maintainer.prepare(data, eviction)

                except Exception as e:
                    with contextlib.suppress(Exception):
                        maintainer.discard()

                    # An overflowed state is marked for drop; a later read
                    # reactivates it from the window.
                    if isinstance(e, OverflowError):
                        overflows.append(name)
                    else:
                        raise

            # Delete only after every prepare succeeded: a later prepare
            # failure must not lose an overflowed state.
            for name in overflows:
                del states[name]

            # Phase two: Apply. `commit` is expected to be infallible for a
            # prepared transition. Any failure from commit or append leaves an
            # unknown subset committed, so clear every activated maintainer
            # and let the next read rebuild from the window. BaseException is
            # cleared the same way and then propagates.
            try:
                for maintainer in states.copy().values():
                    maintainer.commit()
                window.append(data)

            except BaseException:
                states.clear()
                raise

    @tp.override
    def get_state(self, labels: tp.Many[str], /) -> dict[StateLabel, AnyState]:
        """Read named states, activating missing maintainers from the window.

        Labels are resolved through ``state_aliases`` and returned in request
        order. Aliases are one hop: an alias must point directly at a
        canonical state name, not at another alias. ``labels`` is a non-string
        collection (``Many[str]`` / ``TrueCollection[str]``); a bare ``str``
        is outside the type and is iterated as individual characters at
        runtime. Repeated labels (for example ``("val", "last")``) share one
        maintainer read through the per-call cache. An unknown label raises
        ``ValueError``; activation is per label, so earlier labels may already
        be active when a later one fails. Activation can itself raise (for
        example ``OverflowError`` from an overflowing window) and is not
        cached. The activation factory receives the live window; a factory
        that retains or mutates it owns the consequences. The built-in
        factories only read it during activation. A failed ``read`` drops
        that maintainer and re-raises; a ``BaseException`` is deliberately
        not caught.
        """

        result = {}
        cache = {}
        aliases = self.state_aliases
        factories = self.state_factories
        state_maintainers = self._states

        with self._lock:
            for raw_label in labels:
                canonical_label = aliases.get(raw_label, raw_label)

                # ``MISSING`` marks "not read in this call". A maintainer
                # readout that happens to equal ``MISSING`` is indistinguishable
                # from a miss and is therefore read again for a repeated label.
                state = cache.get(canonical_label, MISSING)
                if state is MISSING:
                    maintainer = state_maintainers.get(canonical_label, MISSING)
                    if maintainer is MISSING:
                        factory = factories.get(canonical_label, MISSING)
                        if factory is MISSING:
                            valid_labels = (*factories.keys(), *aliases.keys())
                            emsg = f"Invalid state {raw_label!r}. Expected one of {valid_labels!r}"
                            raise ValueError(emsg)

                        maintainer = factory(self._data)
                        state_maintainers[canonical_label] = maintainer

                    try:
                        state = maintainer.read()
                    except Exception:
                        # A failed read must not leave a corrupted maintainer
                        # cached; the next read reactivates from the window.
                        state_maintainers.pop(canonical_label)
                        raise

                    cache[canonical_label] = state

                result[raw_label] = state

        return result

    @tp.override
    def snapshot(self) -> tuple[float, ...]:
        """Return a copy of the window under the series lock."""

        with self._lock:
            return tuple(self._data)

    @tp.override
    def clear(self) -> None:
        """Clear the window and drop activated maintainers.

        Maintainers are dropped rather than cleared; `StateMaintainer.clear`
        is for standalone maintainer use.
        """
        with self._lock:
            self._states.clear()
            self._data.clear()

    def __iter__(self) -> tp.Iterator[float]:
        """Iterate over a snapshot, so mutation during iteration is safe."""

        return iter(self.snapshot())
