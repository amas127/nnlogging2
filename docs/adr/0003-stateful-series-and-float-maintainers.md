# Stateful series and float maintainers

Status: Current
Replaces: docs/adr/windowed-series/0001..0005

Seam: **the windowed-series realization** (`src/statelog/stateful_series/`) — the open `StatefulSeries` and `StateMaintainer` protocols, `WindowedFloatingSeries`, and the shipped float maintainers.

## Decisions

### D1 — Protocols and standalone realization

`StatefulSeries[IT, ST]` (`@runtime_checkable`: `update`, `get_state`, `clear`, `snapshot`) is the open container protocol, and `StateMaintainer[IT, OT]` (`prepare`, `discard`, `commit`, `read`, `clear`) plus `StateMaintainerFactory` define the two-phase incremental state contract. `WindowedFloatingSeries` is a standalone realization with no speculative generic base class; shared-core extraction is deferred until a second element domain exists.

### D2 — Lazy activation and two-phase maintenance

`WindowedFloatingSeries` owns a bounded `deque[float]` (`maxsize=16` default via `BuiltinDataRouter`), a lazy `_states` dict, a non-reentrant `threading.Lock`, and mutable class-level extension dicts `state_factories` (`mean`, `sum`, `max`, `min`, `median`, `last`) and one-hop `state_aliases` (`val -> last`).

Maintainers are allocated lazily on first `get_state()`, paying zero update cost on unread states. Every `update()` runs two phases under the series lock:

1. Call `prepare(x, eviction)` on every active maintainer. On `Exception`, `discard()` is called on the failing maintainer (suppressing ordinary `Exception` from `discard`): an `OverflowError` marks that maintainer for removal once the remaining preparations succeed and continues the update; any other `Exception` aborts with window and committed states unchanged (earlier maintainers keep their staged state until the next `prepare` overwrites it). A `BaseException` propagates immediately without calling `discard()`.
2. Call `commit()` on every active maintainer and `window.append(x)`. Any failure here (including `BaseException`) clears `_states` so the next `get_state()` rebuilds from the window.

If `read()` raises `Exception`, that maintainer is dropped and the exception is re-raised.

### D3 — PEP 484 numeric-tower boundary

`WindowedFloatingSeries.update(data: float)` checks `isinstance(data, (float, int))` because `ty` narrows `float`'s negative branch to `int` under PEP 484 while `pyrefly` does not. Representable `int` and `bool` values are converted via `float(data)` before acquiring the lock (`ValueError` on overflowing `int`; `float` subclasses pass through; `SupportsFloat`/`SupportsIndex` raise `TypeError` on direct series calls, while `BuiltinDataRouter.coerce_data` coerces `FloatLike` via `coerce_a_float`). Maintainers only ever receive `float` instances.

### D4 — Finite-everywhere values and exact eviction

Non-finite values (`NaN`, `±inf`) are stored in the raw window (`snapshot()`) but ignored by all maintainers. Empty or all-non-finite windows read `NAN` for every shipped state (including `sum`, never `0.0`).

Because the window hands maintainers the exact stored `float` object on eviction, normal-path eviction matching is exact (`>=`/`<=` on `max`/`min` monotonic heads, exact oldest finite on `last`, `bisect_left` exact hit on `median`). `fisclose` (`rel_tol=1e-12, abs_tol=1e-12`) is strictly a defensive guard against corrupted state, raising `ValueError` (`Too far from eviction candidate`).

### D5 — Shipped maintainer data structures

- **`mean` and `sum` (`_CompensatedSumv3`)**: Neumaier-compensated two-stack sliding sum (`_in_stack` + `_out_stack` of `(val, sum, comp)` frames). `O(1)` read and amortized `O(1)` push/evict (rebuilding `_out_stack` only when empty), preventing subtraction cancellation when large values leave the window. Non-finite candidate totals raise `OverflowError` in `stage`/`prepare` before commit. Known limit: arrival-order rebuild can raise `OverflowError` if an intermediate prefix overflows even when the mathematical total is finite; subnormal precision is out of scope.
- **`max`, `min`, and `last`**: Monotonic candidate deques and a finite-values deque (`O(1)` read, amortized `O(1)` update).
- **`median` (`WindowedFloatMedian`)**: Sorted `list[float]` (`O(W log W)` activation, `O(1)` two-index read with overflow-safe `a/2 + b/2` even midpoint, `O(W)` C-level `pop`/`insort_right` update with `bisect_left` exact-hit fast path). Measured faster and smaller than indexed/lazy two-heaps, treaps, block lists, and radix structures below the ~8.5k–10k finite-element crossover.
