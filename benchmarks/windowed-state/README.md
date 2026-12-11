# Windowed-state benchmarks

Both maintained scripts run against the current tree and require the `perf`
dependency group.

- `grid.py` times the shipped `WindowedFloatingSeries` scalar
  `update(value)` / `get_state(labels)` API across interpreters, NaN
  placement modes, NaN ratios, and window sizes. Start with `bench --quick`,
  then run `bench` once per interpreter and `merge` the CSVs.
- `compensated_sum.py` times the `_CompensatedSumv3` operations that back the
  `mean` and `sum` states, with a plain stackless running-sum baseline.

```bash
uv run --group=perf python benchmarks/windowed-state/grid.py bench --quick
uv run --group=perf python benchmarks/windowed-state/compensated_sum.py
```

`compensated_sum_opt.py` was retired on 2026-11-03. It compared the former
`_windowed_float_mean.py` reference with its adjacent
`_windowed_float_mean_opt.py` copy; both modules were removed when the
accumulator moved to
`stateful_series/states/_windowed_float_sum_and_mean.py`. The file remains in
git history, and no current performance claim depends on it.
