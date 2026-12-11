# Usage

Public API, configuration, `DataRouter`, `AnsiStreamHandler`, and `StateFormatter`. For installation, the quick start, and the 0.3.0 migration note, see [README.md](../README.md).

## Series identity

A **series identity** is a `SeriesId`: a key plus a Tag set. `coerce_series_id` accepts a bare `str` key, a `(key, tags)` pair, a `{"name": ..., "tags": ...}` mapping, or an object with a `.name` attribute (and optional `.tags`); an existing `SeriesId` passes through unchanged. Tags can be a collection of bare `str` values (anonymous Tags), a `Mapping[str, str]` (named Tags), or an `(anonymous, named)` pair. The empty Tag set is the `NOTAG` sentinel — test emptiness with `sid.tags is NOTAG` (`NOTAG` and `SeriesId` are importable from `statelog`).

## Logger values and configuration

`get_state_logger(name, **kwargs)` assembles a fresh logger value from the module default `StateLoggerConfig` plus keyword overrides (`series_id` selects a `StateLoggerFork`; otherwise a `StateLoggerRoot`). `get_state_logger(conf)` constructs from a config (`StateLoggerRoot(conf)` and `StateLoggerFork(conf)` construct the concrete shapes directly; `StateLogger` is their abstract base). Passing a `logging.Logger` instance raises `TypeError`. `None`, `""`, and `"root"` all resolve to the stdlib root logger.

```python
import logging
from statelog import AnsiStreamHandler, StateFormatter, get_state_logger

logger = get_state_logger("train")
logger.logger.setLevel(logging.INFO)
handler = AnsiStreamHandler()
handler.setFormatter(
    StateFormatter(fmt="%(levelname)-17s %(message)s%(states_ext)s")
)
logger.logger.addHandler(handler)

logger.update("loss", 0.5)
logger.update(("loss", {"phase": "train"}), 0.6)

logger.log_state(
    logging.INFO,
    [("loss", ["last", "mean"], "[last=%(last).4f mean=%(mean).4f]")],
)
# INFO              [last=0.5000 mean=0.5000]
```

`bound(sid)` returns a `StateLoggerFork` fixed to one identity, and `root()` derives a fresh `StateLoggerRoot` without mutating the receiver (`copy.copy` / `copy.deepcopy` return `self`). Both share the same stdlib logger and `SeriesLibrary`:

```python
train = logger.bound(("loss", {"phase": "train"}))
train.update(0.6)
train.log_state(
    logging.INFO,
    ["last", "mean"],
    fmt="[%(seriesname)s: last=%(last).4f mean=%(mean).4f]",
)
# INFO              [loss: last=0.6000 mean=0.6000]
```

- **`update`**: accepts one float-coercible scalar per call; creates a missing cell on first write.
- **`log_state`**: takes explicit specs as a true collection (`list`, `tuple`, `set`, etc. — never a mapping, `str`, `bytes`, or generator, which raise `TypeError`) for both outer specs and `labels`. Root specs are `(sid, labels)` or `(sid, labels, fmt)`; duplicate `sid` entries union their labels and allow at most one distinct non-`None` `fmt` (conflicts raise `TypeError`). Fork takes `log_state(level, labels, fmt=None, msg="", *args, **kwargs)`. Both accept an optional `style="%" | "{" | "$"` keyword override stored on `StateRecord.style`. Spec parsing and series-existence checks run before the level gate, so malformed specs or absent series raise even when the level is disabled; a disabled call reads no state and emits no record, and reads never create cells.

Configuration has two layers:

- **Per-value `StateLoggerConfig`**: `entry`, `registry`, and `router` copy onto live adapter attributes (`config` reconstructs the current snapshot; invalid `entry` assignment raises `ValueError`; `series_id` and `library` are read-only).
- **Per-name stdlib `Logger`**: `level`, `propagate`, `filters`, and `handlers` are shared by logger name. The adapter forwards `level` / `setLevel` (int or registered name; unsupported types raise `TypeError`), `propagate`, a read-only `filters` tuple snapshot (`AttributeError` on assignment), and `addHandler` / `removeHandler` / `addFilter` / `removeFilter`. Use `.logger` for `disabled`, `handlers`, and `parent`. `log()` accepts an integer or registered level name and preserves caller location.

## Window size and `DataRouter`

The built-in `BuiltinDataRouter` keeps the last 16 values per series. Pass `BuiltinDataRouter(maxsize=...)` as `router` to change the cap for cells created by this logger:

```python
from statelog import StateLoggerConfig, get_state_logger
from statelog.stateful_series import BuiltinDataRouter

logger = get_state_logger(
    StateLoggerConfig(name="train", router=BuiltinDataRouter(maxsize=64))
)
```

The router is consulted on every `update`, and its provider (`StatefulSeries` or `ASeriesWithMeta`; anything else raises `TypeError`) is used only when that call creates a cell. Assign `logger.router` to change routing for future cells, or pass `update(..., router=...)` for a single call; neither reshapes existing cells.

## Call-site `extra`

Data-splitting dimensions belong in `SeriesId` tags; per-record metadata belongs in call-site `extra`. Ordinary logging calls pass `extra` to the underlying logger unchanged. `log_state` requires `extra` (when given) to be a `Mapping`, copies it with `dict(extra)` before attaching `states_ext` (raising `KeyError` if `entry` is already in `extra`), and never mutates the caller's mapping.

```python
logger.info("start", extra={"run": 2})  # record.run == 2
logger.update("loss", 0.5)
logger.log_state(logging.INFO, [("loss", ["last"])], extra={"run": 2})
```

The inherited `LoggerAdapter.extra` attribute is inert; attach default metadata with an outer `LoggerAdapter`, a `Filter`, or a `Handler`.

## Snapshots and drops

`export_series()` returns window snapshots under the library lock (the built-in `WindowedFloatingSeries` returns a `tuple` copy). On a Root, `export_series()` with no argument returns every non-empty cell keyed by `SeriesId`, while `export_series(sid)` returns that cell's window (which may be `()`) or `None` if absent. On a Fork, `export_series()` returns its own window or `None`. Reads never create cells.

`drop_series(sid)` removes that exact cell (`KeyError` if absent), `drop_series(WILDCARD)` empties the whole library in place, and `fork.drop_series()` drops the fork's bound cell (`fork.root().drop_series(fork.series_id)` is equivalent). Key-level wildcard read/drop is not implemented.

`logger.library` exposes the raw `SeriesLibrary`; its `snapshot` and `drop` require an exact `SeriesId` (coerce raw spellings with `coerce_series_id()`). Each library operation is atomic under the library lock, but `StateLogger` holds no lock across separate calls or across series.

## `AnsiStreamHandler`

`AnsiStreamHandler(stream=None, *, enabled=None, palette=default_palette)` colors `record.levelname` according to `record.levelno` when enabled (`enabled=None` follows `stream.isatty()`). `default_palette`, `LevelPalette`, and `BuiltinLevelPalette` are importable from `statelog.logging`. Because ANSI escapes occupy no visible width, widen level fields when colors apply (e.g., `%(levelname)-8s` -> `%(levelname)-17s`). Unregistered numeric levels render as `Level <n>`.

## `StateFormatter`

`StateFormatter(fmt=None, datefmt=None, style="%", validate=True, *, defaults=None, delim=None, entry=None)` reads `StateRecord(states={SeriesId: SeriesRecord(states, fmt)}, style=style)` (importable from `statelog.logging`; produced by `log_state`) from `entry` (default `"states_ext"`) and formats via a shallow `_RecordView` copy so chained handlers still see the structured payload.

- **Positional slots**: the first four parameters match `logging.Formatter` for `dictConfig` and `fileConfig` `class:` compatibility. `defaults`, `delim` (default `" "`, non-`str` other than `None` raises `TypeError`), and `entry` are keyword-only.
- **Main `fmt` and channel**: `fmt=None` defaults to the channel placeholder (`%(states_ext)s`, `{states_ext}`, or `${states_ext}`); `fmt=""` falls back to stdlib `logging.Formatter` message-only rendering. Records without the channel use `defaults[entry]` or `""`; any present non-`StateRecord` value (including `None`) raises `TypeError`.
- **Series rendering**: `fmt=None` renders the built-in `[<seriesname>: <val>]` template in the active style; `fmt=""` renders `""` (still occupying a slot in `delim`-joined multi-series output).

### Styles and template fields

`StateFormatter` supports `%` (default), `{`, and `$` for both the main `fmt` and per-series `fmt` (or a per-record `log_state(..., style=...)` override). `$` has no format specifications and accepts only ASCII identifiers `[A-Za-z_][A-Za-z0-9_]*`. Escape literal style characters as `%%`, `{{`/`}}`, and `$$`. Because a per-series `fmt` is shared across handlers, leave `fmt=None` when handlers mix styles.

| Meaning | `%` | `{` | `$` |
| --- | --- | --- | --- |
| series id (`repr(SeriesId)`) | `%(seriesid)s` | `{seriesid}` | `${seriesid}` |
| series name | `%(seriesname)s` | `{seriesname}` | `${seriesname}` |
| tags (`repr(tags)`) | `%(seriestags)s` | `{seriestags}` | `${seriestags}` |
| `val` field / fallback | `%(val)s` | `{val}` | `${val}` |
| state label `last` | `%(last)s` | `{last}` | `${last}` |

State labels shadow built-in keys of the same name. Without a state literally named `val`, `val` resolves to the sole state value when `len(states) == 1` and `None` when empty or multi-state (a numeric format spec on `None` raises `TypeError`). `seriestags` renders `repr(tags)` (whose set iteration order is not stable across processes).

With `validate=True`, `logging.Formatter` syntax-checks the main `fmt` at construction, and explicit per-series `fmt` strings are checked against the series mapping at render time (the built-in fallback skips this check). `StateLoggerConfig.entry` and `StateFormatter(..., entry=...)` must match (`[A-Za-z_][A-Za-z0-9_]*`, not a `LogRecord` attribute; invalid names raise `ValueError`, mismatched valid names render nothing). `SeriesId` keys are not JSON-serializable; JSON sinks must project the payload themselves.
