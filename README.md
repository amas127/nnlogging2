# statelog

[![status-badge](https://ci.codeberg.org/api/badges/16633/status.svg)](https://ci.codeberg.org/repos/16633)
[![PyPI - Version](https://img.shields.io/pypi/v/statelog)](https://pypi.org/project/statelog/)
![PyPI - Downloads](https://img.shields.io/pypi/dm/statelog)
![PyPI - Python Version](https://img.shields.io/pypi/pyversions/statelog)

`statelog` is a non-invasive series-tracing extension of Python's standard
`logging` library. It reports named derived states on log records at read time.

## Highlights

- **Non-invasive stdlib composition:** Works alongside standard handlers, filters,
  `dictConfig`, and `fileConfig`.
- **Windowed series with lazy `O(1)` reads:** Tracks recent values per `SeriesId`
  and activates each state maintainer only when read.
- **Structured records & flexible formatting:** Attaches `StateRecord` payloads
  to `LogRecord` without mutating them across chained handlers.
- **Extensible:** Ships extension points via `StateLoggerConfig`, `DataRouter`,
  `StateFormatter`, `AnsiStreamHandler`, and `LevelPalette`.

## Installation

Requires Python 3.12+.

```sh
pip install statelog
```

Or with `uv`:

```sh
uv add statelog
```

## Quick start

```python
import logging
from statelog import AnsiStreamHandler, StateFormatter, get_state_logger

logger = get_state_logger("train")
logger.setLevel("INFO")

handler = AnsiStreamHandler()
handler.setFormatter(
    StateFormatter(fmt="%(levelname)-17s %(message)s%(states_ext)s")
)
logger.addHandler(handler)

# Ordinary logging passes through untouched.
logger.info("starting run")

# Update an untagged series and log named states with a custom format.
for step, loss in enumerate((0.50, 0.25, 0.15), start=1):
    logger.update("loss", loss)
    logger.log_state(
        logging.INFO,
        [
            (
                "loss",
                ["last", "mean"],
                "[%(seriesname)s: last=%(last).4f mean=%(mean).4f]",
            ),
        ],
        "step %d ",
        step,
    )

# Bind a fork to a tagged SeriesId; fmt=None uses the built-in [<seriesname>: <val>] template.
val_loss = logger.bound(("loss", {"phase": "val"}))
val_loss.update(0.32)
val_loss.log_state(logging.INFO, ["last"])
```

Output (colors omitted):

```text
INFO              starting run
INFO              step 1 [loss: last=0.5000 mean=0.5000]
INFO              step 2 [loss: last=0.2500 mean=0.3750]
INFO              step 3 [loss: last=0.1500 mean=0.3000]
INFO              [loss: 0.32]
```

## Public surface

Top-level exports from `statelog` (logging names are imported lazily on first
access):

| Symbol | Purpose |
| --- | --- |
| `get_state_logger(name, **kwargs)` / `get_state_logger(conf)` | Construct a fresh `StateLoggerRoot` (or `StateLoggerFork` when `series_id` is set) |
| `StateLoggerRoot` | Untagged logger view: `update(sid, data)`, `log_state(level, specs, ...)`, `export_series()`, `drop_series(...)` |
| `StateLoggerFork` | Single-series logger view returned by `logger.bound(sid)`: `update(data)`, `log_state(level, labels, fmt=None, ...)`, `export_series()`, `drop_series()` |
| `StateLoggerConfig` | Frozen construction config (`name`, `series_id`, `entry`, `registry`, `router`) |
| `StateFormatter` | `logging.Formatter` that renders `StateRecord` payloads in `%`, `{`, or `$` style |
| `AnsiStreamHandler` | `logging.StreamHandler` with configurable ANSI level coloring |
| `SeriesId`, `NOTAG`, `WILDCARD` | Structural series identity, empty-tag sentinel, and whole-library selector |

Lower-level protocols, palettes, registries, routers, and maintainers live in
`statelog.logging`, `statelog.series_library`, and `statelog.stateful_series`.
`StateLogger` is an abstract base class—extend behavior through
`StateLoggerConfig`, a custom `DataRouter`, or handler/formatter subclasses
rather than subclassing `StateLogger` directly.

## Documentation

| Document | Contents |
| --- | --- |
| [docs/usage.md](docs/usage.md) | Logger values, configuration, `DataRouter`, call-site `extra`, snapshots/drops, `AnsiStreamHandler`, and `StateFormatter` |
| [docs/performance.md](docs/performance.md) | `O(1)` state-read complexity model, lazy maintenance, and benchmark commands |
| [docs/testing.md](docs/testing.md) | Layered test runner, static gates, test layout, and conventions |
| [docs/README.md](docs/README.md) | Documentation map and Architecture Decision Records (`docs/adr/0001`–`0004`) |

## Development

Run the layered test suite and static checks:

```sh
uv run scripts/test.py
```

See [docs/testing.md](docs/testing.md) for runner options, coverage modes, and
linter/type-checker commands.

## Migrating from `nnlogging2` 0.2.1

`statelog` 0.3.0 renames the package from `nnlogging2` and replaces the 0.2.1
surface (`MetricLogger`, `AttyStreamHandler`, `ContextedMetricFormatter`,
`metrics_ext` / `context_ext`) with composed `StateLogger` adapters
(`StateLoggerRoot` / `StateLoggerFork` via `get_state_logger`),
`AnsiStreamHandler`, `StateFormatter`, and `StateRecord` under `states_ext`.
Data-splitting dimensions belong in `SeriesId` tags; per-record metadata
belongs in call-site `extra`. See
[docs/adr/0001-logging-adapter-and-records.md](docs/adr/0001-logging-adapter-and-records.md)
and [docs/usage.md](docs/usage.md) for the current API.

## License

MIT — see [LICENSE](LICENSE).
