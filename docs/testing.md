# Testing

Test runner, static gates, suite layout, and test-writing conventions.

## Commands

Agents must pass `--receptor=llm` on every `pytest` and `scripts/test.py` invocation (use `uv run --no-sync ...` in offline sandboxes):

```bash
# Layered runner (maintained entry point; runs 6 layers in dependency order)
uv run scripts/test.py --receptor=llm
uv run scripts/test.py --no-cov --receptor=llm
uv run scripts/test.py --receptor=llm --verbose   # per-file coverage table
uv run scripts/test.py --isolated-cov --receptor=llm
uv run scripts/test.py --layer helpers --receptor=llm
uv run scripts/test.py --up-to series_library --receptor=llm
uv run scripts/test.py --from stateful_series --skip-dependents --receptor=llm
uv run scripts/test.py -k test_coerce_a_float --no-cov --receptor=llm
uv run scripts/test.py --list

# Focused pytest runs
uv run pytest -q --no-cov --receptor=llm
uv run pytest tests/logging -q --no-cov --receptor=llm
uv run pytest tests/stateful_series -q --no-cov --receptor=llm
uv run pytest tests/series_library -q --no-cov --receptor=llm
uv run pytest tests/runner -q --no-cov --receptor=llm

# Static gates
uv run ruff check src/ scripts/test.py tests/
uv run ruff format --check src/ scripts/test.py tests/
uv run pyrefly check src/ scripts/test.py tests/
uv run ty check src/ scripts/test.py tests/runner
```

`scripts/test.py` owns its flags: it passes `-o addopts=` (ignoring `pytest.ini` `addopts`), strips `PYTEST_ADDOPTS` and `PYTEST_PLUGINS`, defaults `--tb` to `short` (preserving stack frames for `pytest-receptor`), and forwards `--receptor` (`human`, `llm`, `ci`), `--verbose`, `-k`, `-m`, `-x`, `--maxfail`, `--lf`, `--ff`, `-s`, and `-- <pytest-opts>`. `--fail-fast` stops after the first failing layer and marks remaining layers `SKIP`; `--skip-dependents` skips only transitive dependents of failed layers while continuing independent layers. `.woodpecker/test.yml` runs `ruff check src/ scripts/test.py tests/`, `pyrefly check src/ scripts/test.py tests/`, and `scripts/test.py --receptor=ci` across Python 3.12–3.15 using `--group=lint` and `--group=test`.

## Layout and layers

Layer definitions, `coverage-dir = ".module-coverage"`, `coverage-sources = ["src"]`, and `coverage-branch = true` live in `[tool.statelog.test-layers]` in `pyproject.toml`, which must match `pytest.ini` `testpaths`:

| Layer | Path | Depends on | Coverage | Source scope |
| --- | --- | --- | --- | --- |
| `helpers` | `tests/_helpers` | — | yes | `statelog._helpers`, `statelog._typings` |
| `stateful_series` | `tests/stateful_series` | `helpers` | yes | `statelog.stateful_series` |
| `series_library` | `tests/series_library` | `stateful_series` | yes | `statelog.series_library` |
| `logging` | `tests/logging` | `series_library` | yes | `statelog.logging` |
| `root` | `tests/test_package_root.py` | — | no | `statelog/__init__.py` lazy/eager boundary |
| `runner` | `tests/runner` | — | no | `scripts/test.py` |

- `tests/__init__.py` is required so `tests/logging/` imports as `tests.logging.*` rather than shadowing stdlib `logging`.
- Per-layer coverage writes `.module-coverage/.coverage.<layer>` (with branch coverage enabled) and combines into `.module-coverage/.coverage`. Sliced runs (`--layer`, `--from`, `--up-to`), `--lf`, and `--isolated-cov` scope each layer to its configured `sources`; runs executing only `coverage = false` layers skip coverage combination cleanly.
- A failed layer whose transitive dependency failed is marked `(cascade?)`, and the summary (printed last) reports root failure layer(s) and a pasteable rerun command.
- Pytest exit code `5` (`NO_TESTS`) is tolerated per layer when a selection filter (`-k`, `-m`, `--lf`) is active (exiting `5` if every selected layer matches zero tests, and `1` on unfiltered runs), and `--lf` pre-filters layers using `.pytest_cache/v/cache/lastfailed`. Pytest exit codes `2` (interrupted -> `130`) and `3`/`4` (internal/usage error) stop the runner immediately.
- `pytest.ini` also carries `--continue-on-collection-errors` for bare `uv run pytest`.

## Conventions

- **Structure**: One file per unit (`test_cls_<Class>.py`, `test_fn_<fn>.py`, `test_module_exports.py`; `pyproject.toml` ignores `N801`/`N999` under `tests/**`). When a unit exceeds ~500 lines after deduplication, split it into per-aspect files under `tests/<layer>/<unit_snake>/test_<aspect>.py` (e.g. `tests/logging/state_formatter/`, `tests/stateful_series/windowed_floating_series/`). Module-level functions only — no `Test*` classes and no `conftest.py`. Shared plain helpers live in `tests/logging/_records.py`, `tests/stateful_series/_oracles.py`, `tests/runner/_toml.py`, and per-unit `_shared.py` modules.
- **Naming & parametrization**: Error tests are named `test_<subject>_raises_<exception>`. Every `pytest.param` carries a kebab-case `id`. Group cases sharing one assertion contract into one parametrized test; keep distinct expected exceptions separate.
- **Isolation**: Logging tests use unique logger names and, where data-plane state matters, a fresh `SeriesLibraryRegistry()`.
- **Stateful-series & maintainer tests**:
  - Deterministic, fast, literal/mirrored (`deque(maxlen=...)`) cases only — no stress or long-loop tests outside the shipped-series seeded random walk.
  - Activate states with `get_state([...])` before updates that exercise eviction.
  - Construct maintainers directly via `from_data(...)` to test defensive branches, `prepare`/`discard`/`commit`/`clear` lifecycle invariants, and `fisclose` eviction-guard rejections (`Too far from eviction candidate`).
  - Pin `int`/`bool` normalization to builtin `float` before the series lock (`type(snapshot()[0]) is float`) and `ValueError` rejection of unrepresentable `int` values. Keep `isinstance(data, (float, int))` in `WindowedFloatingSeries.update`: `ty` narrows `float`'s negative branch to `int` under PEP 484 while `pyrefly` does not.
