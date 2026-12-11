# Performance

Complexity model and benchmark commands for `WindowedFloatingSeries`. Architectural details and trade-offs live in [docs/adr/0003-stateful-series-and-float-maintainers.md](adr/0003-stateful-series-and-float-maintainers.md).

## Complexity model

Maintenance is **lazy and per-state**: a series whose states are never read via `get_state()` allocates no `StateMaintainer` and pays only the `deque` append cost on `update()`. First access activates that state in `O(W)` (`O(W log W)` for `median`); `val` shares the `last` maintainer.

| Operation / State | Read | Update (`W` = window size) | Backing structure |
| --- | --- | --- | --- |
| Inactive series | — | `O(1)` | `deque[float]` append |
| `mean`, `sum` | `O(1)` | amortized `O(1)` | Neumaier two-stack `_CompensatedSumv3` |
| `max`, `min`, `last` | `O(1)` | amortized `O(1)` | Monotonic / finite-value deques |
| `median` | `O(1)` | `O(W)` (C memmove) | Sorted `list[float]` with `bisect_left` exact-hit fast path |

Non-finite values (`NaN`, `±inf`) are ignored by all maintainers; empty or all-non-finite windows read `NAN`. For `median`, the sorted list beats heap/tree alternatives through the documented window sizes; the measured crossover to a lazy two-heap is ~8.5k–10k stored finite values.

## Benchmarks

Run against the current scalar `update()` / `get_state()` API using the `perf` dependency group (see [benchmarks/windowed-state/README.md](../benchmarks/windowed-state/README.md)):

```bash
uv run --group=perf python benchmarks/windowed-state/grid.py bench --quick
uv run --group=perf python benchmarks/windowed-state/compensated_sum.py
```

To compare interpreters and merge CSVs:

```bash
UV_PYTHON=3.12 uv run --group=perf python benchmarks/windowed-state/grid.py bench --out /tmp/grid_312.csv
UV_PYTHON=3.14 uv run --group=perf python benchmarks/windowed-state/grid.py bench --out /tmp/grid_314.csv
uv run --group=perf python benchmarks/windowed-state/grid.py merge --csvs /tmp/grid_312.csv /tmp/grid_314.csv --out /tmp/grid.csv
```
