from abc import abstractmethod

import statelog._typings as tp


class StateMaintainer[IT, OT](tp.Protocol):
    """One lazily maintained derived state over a series window.

    An implementation is a small two-phase state machine. `prepare(x,
    eviction)` validates and stages one transition without touching committed
    history; it may raise, and a failed `prepare` stages nothing, so the
    following `commit()` is a no-op. `discard()` drops the staged transition
    and is a no-op when nothing is staged. `commit()` applies the staged
    transition, should never raise, and is a no-op when nothing is staged.
    `read()` returns the state built from committed history and should not
    raise for a committed transition; if it does, the host series drops that
    maintainer and reactivates it from the window on the next read. `clear()`
    resets committed history and any staged transition.

    The host may have prepared other maintainers before a later `prepare`
    raises, so a staged transition is not guaranteed to be committed. A
    subsequent `prepare` therefore replaces any staged transition instead of
    accumulating on it.

    The protocol has no lock: a maintainer is manipulated under the lock of
    its host series. An implementation either trusts the host, whose values and
    evictions are already validated, or validates them itself.
    """

    @abstractmethod
    def prepare(self, x: IT, eviction: IT | None, /) -> None: ...
    @abstractmethod
    def discard(self) -> None: ...
    @abstractmethod
    def commit(self) -> None: ...
    @abstractmethod
    def read(self) -> OT: ...
    @abstractmethod
    def clear(self) -> None: ...


# The factory receives the series' live window. A factory that retains or
# mutates it owns the consequences; the built-in factories only read it during
# activation.
class StateMaintainerFactory[T, IT, OT](tp.Protocol):
    def __call__(
        self, data: tp.TrueSequence[T], /
    ) -> StateMaintainer[IT, OT]: ...
