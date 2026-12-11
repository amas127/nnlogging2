# Series library and structural identity

Status: Current
Replaces: ADR-0003, ADR-0005

Seam: **the data plane and series identity** (`src/statelog/series_library/`) — how a series is named, how per-name tables are locked and accessed, and how cells are created, snapshotted, and dropped.

## Decisions

### D1 — Structural `SeriesId` and `ATag`

A series is keyed by `SeriesId(name: str, tags: frozenset[ATag] | NOTAG)`, where `ATag(dim: str | None, val: str)` represents either a named tag or an anonymous tag (`dim=None`). Both classes are `@final`, frozen, slotted dataclasses. Empty tag sets canonicalize to the single `NOTAG` sentinel (`sid.tags is NOTAG`).

`coerce_series_id` normalizes a bare `str`, `(name, tags)`, `{"name": ..., "tags": ...}`, or an object with `.name` (and optional `.tags`). Tag collections/mappings are snapshotted once before validation so one-shot iterators contribute every tag. Untagged and tagged cells are completely independent (no implicit rollup).

Caveats: `str`/`frozenset` subclasses are stored unchanged and must preserve base equality and hash semantics; `dataclasses`-generated `__setstate__` bypasses `__init__` normalization, so untrusted pickles are unsupported.

### D2 — Per-name `SeriesLibrary` and locking hierarchy

`SeriesLibraryRegistry` (`default_registry` singleton) maps `logger.name -> SeriesLibrary` for the program lifetime; libraries are never deleted (mirroring `logging.Manager.loggerDict`). Each `SeriesLibrary` couples one non-reentrant `threading.Lock` with its `dict[SeriesId, ASeriesWithMeta]`.

Lock ordering is strictly:

```text
SeriesLibraryRegistry._lock (index lookup only, released immediately)
  -> SeriesLibrary._lock (table & single-series ops)
    -> StatefulSeries lock (if any)
```

There is no reliance on GIL atomicity. Custom `StatefulSeries` providers and maintainers must never call back into `SeriesLibrary` while running under its lock. `StateLogger` holds no lock across separate `update` or `log_state` calls.

### D3 — Write-only cell creation with `BaseException` rollback

Only `SeriesLibrary.update(sid, data, sfactory)` can create a cell (`get_state` and `snapshot` never create cells; `get_state` raises `ValueError` for an absent `sid`). `sfactory()` runs *outside* `SeriesLibrary._lock` and must return a `StatefulSeries` instance or `ASeriesWithMeta` (class objects are rejected with `TypeError`).

Under `SeriesLibrary._lock`, `setdefault` resolves concurrent first-use creators (losers discard their candidate), and `series.update(data)` executes in the same lock hold. If that first `series.update(data)` raises any `BaseException`, the candidate installed by that call is popped from the table before unwinding so half-created cells never persist.

### D4 — Snapshots and `drop` cancellation

- `snapshot(WILDCARD)` copies every cell in the table (including empty `()`) under one lock hold; `snapshot(sid)` returns that cell's window copy or `None`. (`StateLoggerRoot.export_series()` filters out empty windows only in the no-argument `WILDCARD` form.)
- `drop(WILDCARD)` clears the table in place and marks all in-flight `_CreationToken`s canceled; `drop(sid)` deletes one cell (`KeyError` if absent) and cancels its in-flight token.
- `drop` is an effect barrier, not a completion barrier: it does not block on in-flight providers, and a canceled creator discards its candidate when it re-acquires the lock.
