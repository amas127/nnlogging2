# Logging adapter, specs, and state records

Status: Current
Replaces: ADR-0002, ADR-0004, ADR-0006, ADR-0007, ADR-0009 (shipped payload & formatter rules)

Seam: **the logging surface** (`src/statelog/logging/` and `src/statelog/__init__.py`) — how logger values compose stdlib `logging`, how `log_state` builds `StateRecord` payloads, and how `StateFormatter` renders them.

## Decisions

### D1 — Lazy root boundary

`statelog/__init__.py` imports data-plane names (`SeriesId`, `NOTAG`, `WILDCARD`) eagerly and resolves `statelog.logging` exports lazily via `__getattr__`. Importing data-plane types never imports the logging package.

### D2 — Composed `LoggerAdapter` and ephemeral logger values

`StateLogger` is an abstract `logging.LoggerAdapter` base over a plain `logging.Logger` without mutating `logger.__class__`. No module-level adapter cache exists: `get_state_logger(name, *, series_id=None, **kwargs)` and `get_state_logger(conf)` assemble fresh values (which can also be constructed directly via `StateLoggerRoot(conf)` and `StateLoggerFork(conf)`):

- `StateLoggerRoot` when `series_id is None` (`update(sid, data)` names the series explicitly);
- `StateLoggerFork` when `series_id` is set (`update(data)` addresses the bound `SeriesId`).

`StateLoggerConfig` (`name`, `series_id`, `entry`, `registry`, `router`) is a frozen construction snapshot whose `entry`, `registry`, and `router` copy onto live adapter attributes (`config` reconstructs the current snapshot; `series_id` and `library` are read-only). `root()` and `bound(sid)` derive new values without mutating the receiver; `copy.copy()` and `copy.deepcopy()` return `self`. `None`, `""`, and `"root"` all resolve to the stdlib root logger; passing a `Logger` instance raises `TypeError`. Direct subclassing of `StateLogger` is unsupported.

Each data operation resolves its `SeriesLibrary` dynamically from `self.registry` by `self.logger.name` rather than pinning a library reference.

### D3 — Narrow stdlib forwarding and caller attribution

`StateLogger` forwards only the common logger configuration surface: `level` / `setLevel` (normalized via `to_levelno`: accepts `int` or registered `str`, raises `ValueError` for unregistered `str` and `TypeError` for `float` or other types), `propagate`, a read-only `filters` tuple snapshot (`AttributeError` on assignment), and camelCase `addHandler`, `removeHandler`, `addFilter`, `removeFilter`. There are no snake_case aliases and no `getChild`/`getChildren`/`fatal`. `disabled`, `handlers`, `parent`, and inherited `merge_extra` are not forwarded; assigning them on the adapter is inert, so callers use `.logger`.

`log()` and `log_state()` normalize the level, adjust `stacklevel` (`+1` and `+2`), and call `self.logger._log(...)` directly instead of `Logger.log` so caller file/line attribution is preserved.

### D4 — User-owned `extra` (no context channel)

The library has no context channel. Data-splitting dimensions belong in `SeriesId` tags; per-record metadata belongs in call-site `extra`. `StateLogger.process()` is an identity override so stdlib `LoggerAdapter` does not overwrite call-site `extra`, and `LoggerAdapter.extra` is inert. `log_state()` requires `extra` (when provided) to be a `Mapping`, copies it with `dict(extra)` so the caller's mapping is never mutated, and raises `KeyError` if `self.entry` is already present in `extra`.

### D5 — Explicit `log_state` spec grammar and pre-gate checks

There is no all-series `log_state` default. Both outer `specs` and per-series `labels` must be a `TrueCollection` (mappings, strings, bytes, and generators raise `TypeError`):

- **Root**: each entry is `(sid, labels)` or `(sid, labels, fmt)`. Duplicate `sid` entries union their labels and allow at most one distinct non-`None` `fmt` (conflicting formats raise `TypeError`).
- **Fork**: `log_state(level, labels, fmt=None, msg="", *args, **kwargs)`.

Both accept an optional `style` keyword (`"%"`, `"{"`, or `"$"`) stored on `StateRecord.style`. Spec parsing and an advisory `sid in self.library` check run before `self.isEnabledFor(levelno)`, so malformed specs or uninitialized series raise `TypeError`/`ValueError` even when the level is disabled; a disabled call reads no state and emits no record. Reads never create cells.

### D6 — Structural `StateRecord` and non-mutating `StateFormatter`

`log_state()` writes `StateRecord(states={SeriesId: SeriesRecord(states, fmt)}, style=style)` under `self.entry` (default `"states_ext"`). `validate_entry` enforces `[A-Za-z_][A-Za-z0-9_]*` and rejects any `LogRecord` instance or MRO class attribute at config construction, formatter construction, and live `StateLogger.entry` assignment.

`StateFormatter(fmt=None, datefmt=None, style="%", validate=True, *, defaults=None, delim=None, entry=None)` preserves `logging.Formatter`'s four positional parameters for `dictConfig` and `fileConfig` `class:` compatibility:

- `delim` defaults to `" "` and rejects non-`str` values (other than `None`) with `TypeError`.
- `defaults` is merged behind `{entry: ""}` for records without the channel; any present channel value that is not an exact `StateRecord` (including `None`) raises `TypeError`.
- `formatMessage` builds a shallow `_RecordView` copy of `record.__dict__` and writes the joined string there, leaving the original `LogRecord` payload intact for chained handlers.
- Each series renders using its `fmt` (validated per record against `_SeriesFieldsView` when `validate=True`) or the built-in `[<seriesname>: <val>]` template (which skips `validate_template`).
- `_SeriesFieldsView` exposes `seriesid` (`repr(sid)`), `seriesname` (`sid.name`), `seriestags` (`repr(sid.tags)`), and `val` (the sole state value when `len(states) == 1`, else `None`), with the series' own state labels taking precedence over all four built-in names.
