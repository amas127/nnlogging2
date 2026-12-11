# Level palette: unregistered names and type validation

Status: Current
Replaces: ADR-0008

Seam: **the ANSI level palette** (`src/statelog/logging/_level_palette.py`) — how `AnsiStreamHandler` colors log levels and which inputs `LevelPalette` accepts.

## Decisions

### D1 — Singleton palette and `LevelPalette` protocol

`LevelPalette` defines the read protocol (`format(level)`), `BuiltinLevelPalette` is the thread-safe process-wide singleton (`_lock` protecting `_templates` and `_fallback`), and `default_palette` is its module instance. `BuiltinLevelPalette(templates=None, fallback=None)` returns the singleton and, when given `templates` and/or `fallback`, atomically overwrites those entries without clearing untouched ones. `AnsiStreamHandler` passes `record.levelno` to `self.palette.format(...)` when `self.enabled` is true and formats via a shallow `_RecordView` copy so the original `LogRecord` is never mutated.

### D2 — Unregistered names are valid; `bool` is rejected

`format(level)` and `set(level, template)` (as well as `templates` keys passed to `BuiltinLevelPalette(...)`) accept any `int` or `str`, except `bool` (which is rejected with `TypeError` despite being an `int` subclass). `set`, `set_fallback`, and `BuiltinLevelPalette(...)` also require `str` templates (and a `Mapping` for `templates`), and reject a template that `%`-formatting with a single string cannot consume (for example a missing placeholder, a second placeholder, or `%d`) with `ValueError`. All type and template checks run before acquiring `_lock` so rejected calls never mutate the table.

Unregistered level names are stored and formatted under the exact string given, allowing pre-registration configuration before `logging.addLevelName`.

### D3 — Integer resolution and lazy migration

Integer levels resolve through `logging._levelToName`, falling back to `"Level <n>"` when unregistered. If a template was stored under `"Level <n>"` and that integer is later registered with `logging.addLevelName`, the first `format(n)` call migrates the template to the canonical registered name.
