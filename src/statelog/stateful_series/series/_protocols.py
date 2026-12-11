"""The `StatefulSeries` protocol.

`StatefulSeries` is the container side of the model: a bounded window of
recent values plus named derived states read from it. It defines method
shapes only; the realization decides how the window is stored, which states
exist, and how updates are validated. States are recommended to be maintained
lazily, one `StateMaintainer` per state, so each can be tested and optimized
independently.

`StatefulSeries` defines no locking of its own. A realization may own a lock
(see `WindowedFloatingSeries`), or leave synchronization to its host.
"""

from abc import abstractmethod

import statelog._typings as tp

__all__ = ["StatefulSeries"]

type StateLabel = str
type AnyState = tp.Any


@tp.runtime_checkable
class StatefulSeries[IT, ST](tp.Protocol):
    """A bounded value window with named derived states read from it.

    `update` ingests one item, `get_state` reads the named states from
    committed history, `snapshot` returns the window, and `clear` resets both.
    States are recommended to be maintained lazily, one `StateMaintainer` per
    state, so each can be tested and optimized independently.

    `update` takes one item per call: item counting and inner type guards are
    the realization's concern, so batching and routing belong to the
    intermediate layers above it. `get_state` takes multiple labels at once so
    a realization can answer them in one pass. `clear` keeps the data object
    self-contained even though the registry does not call it.
    """

    @abstractmethod
    def update(self, data: IT, /) -> None: ...
    @abstractmethod
    def get_state(
        self, labels: tp.Many[str], /
    ) -> dict[StateLabel, AnyState]: ...
    @abstractmethod
    def clear(self) -> None: ...
    @abstractmethod
    def snapshot(self) -> tp.TrueSequence[ST]: ...
