"""Grid benchmark: the shipped ``WindowedFloatingSeries`` API across
interpreters, NaN placement modes, NaN ratios, and window sizes.

This harness runs against the current scalar ``update(value)`` /
``get_state(labels)`` API. The scope:

- python versions (run once per interpreter via ``UV_PYTHON``),
- NaN placement modes: ``normal`` (uniform random), ``tail`` (trailing run),
- NaN ratios 0.0 / 0.5,
- window sizes 16 / 256 / 2048.

Every combo times the shipped operations (maintainer-active updates, one
read per state in ``state_factories``/``state_aliases``, ``get_state`` over
all states, ``snapshot``) and sanity-checks a subset of the states --
``median``, ``mean``, ``max``, ``min``, ``last`` -- against numpy references
computed over the window's *finite* values, matching the realization's
finite-everywhere contract (``math.isfinite``: NaN and +/-inf are not
values, so ``last``/``val`` is the newest finite value). Reads are
maintained and O(1) at any window size, so ``mode="tail"`` (a trailing NaN
run) is a regression probe for the declined direct-read/peek path:
``get/last`` must stay at parity with the other states, not scan the tail.

State names come from the realization's wiring, not a second hardcoded
list: ``WindowedFloatingSeries.state_factories`` (canonical, maintainer-
backed) followed by ``state_aliases``. The wiring has six factories
(``mean``, ``max``, ``min``, ``median``, ``last``, ``sum``) and the ``val``
alias of ``last``, so ``get/all`` requests seven names over six
maintainers. Two subcommands:

- ``bench``: time every combo and write one per-version CSV. Run once per
  interpreter and merge the results::

      UV_PYTHON=3.12 uv run --group=perf python \\
          benchmarks/windowed-state/grid.py bench --out /tmp/grid_312.csv
      UV_PYTHON=3.14 uv run --group=perf python \\
          benchmarks/windowed-state/grid.py bench --out /tmp/grid_314.csv
      UV_PYTHON=3.15 uv run --group=perf python \\
          benchmarks/windowed-state/grid.py bench --out /tmp/grid_315.csv

- ``merge``: concatenate the per-version CSVs into one table::

      uv run --group=perf python benchmarks/windowed-state/grid.py \\
          merge --csvs /tmp/grid_312.csv /tmp/grid_314.csv /tmp/grid_315.csv \\
          --out /tmp/grid.csv

``bench --quick`` runs a smoke pass (1 combo, 3 runs, 100 repeats) to
sanity-check the harness.
"""

import csv
import math
import statistics
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import Literal

import numpy as np

from statelog.stateful_series.series import WindowedFloatingSeries

type Mode = Literal["normal", "tail"]

MODES: tuple[Mode, ...] = ("normal", "tail")
RATIOS: tuple[float, ...] = (0.0, 0.5)
SEQLENS: tuple[int, ...] = (16, 256, 2048)

# The realization's wiring is the single source of truth for which names a
# read exercises: canonical maintainer-backed factories first, then alias
# names. Deriving them here keeps the benchmark from drifting when the
# realization adds/renames a state.
STATE_NAMES: tuple[str, ...] = (
    *WindowedFloatingSeries.state_factories,
    *WindowedFloatingSeries.state_aliases,
)

CASES = (
    "snapshot",
    "update/float/1maint",
    "update/float/4maint",
    "update/nan/4maint",
    *(f"get/{name}" for name in STATE_NAMES),
    "get/all",
)


def generate_sequence(
    seqlen: int, nan_ratio: float, mode: Mode, *, rng: np.random.Generator
) -> list[float]:
    num_nans = min(round(seqlen * nan_ratio), seqlen)
    vals = rng.normal(size=seqlen)

    if mode == "normal" or num_nans == 0 or num_nans == seqlen:
        pos = rng.choice(seqlen, size=num_nans, replace=False)
    else:  # tail: one trailing run
        pos = np.arange(seqlen - num_nans, seqlen)

    vals[pos] = float("nan")
    return vals.tolist()


def _same(a: float, b: float) -> bool:
    if math.isnan(a) and math.isnan(b):
        return True
    return math.isclose(a, b, rel_tol=1e-9, abs_tol=1e-12)


# Fixed probe (data-independent) that actually exercises the finite filter
# with +/-inf, which the NaN-only grid data never produces.
_NONFINITE_PROBE: tuple[float, ...] = (
    1.0,
    float("inf"),
    2.0,
    float("-inf"),
    float("nan"),
)
_NONFINITE_EXPECTED: dict[str, float] = {
    "mean": 1.5,
    "max": 2.0,
    "min": 1.0,
    "median": 1.5,
    "last": 2.0,
    "sum": 3.0,
    "val": 2.0,
}


def _check_finite_everywhere() -> None:
    """Assert NaN and +/-inf are excluded from every state."""
    m = WindowedFloatingSeries(maxsize=len(_NONFINITE_PROBE))
    for value in _NONFINITE_PROBE:
        m.update(value)
    for name, got in m.get_state(STATE_NAMES).items():
        expected = _NONFINITE_EXPECTED[name]
        if not _same(got, expected):
            raise AssertionError(
                f"finite-everywhere {name}={got!r} vs {expected!r} "
                f"on {_NONFINITE_PROBE!r}"
            )


def time_case(fn: Callable[[], object], repeat: int) -> float:
    for _ in range(min(repeat, 100)):
        fn()
    t0 = time.perf_counter()
    for _ in range(repeat):
        fn()
    t1 = time.perf_counter()
    return (t1 - t0) / repeat * 1e6


def bench_combo(
    maxlen: int,
    nan_ratio: float,
    mode: Mode,
    *,
    num_runs: int,
    repeat: int,
    seed: int = 0,
) -> dict[str, float]:
    _check_finite_everywhere()

    times: dict[str, list[float]] = {c: [] for c in CASES}
    rngs = np.random.default_rng(seed).spawn(num_runs)

    for rng in rngs:
        seq = generate_sequence(maxlen, nan_ratio, mode, rng=rng)

        def fresh(seq: list[float] = seq) -> WindowedFloatingSeries:
            m = WindowedFloatingSeries(maxsize=maxlen)
            for value in seq:
                m.update(value)
            return m

        m = fresh()
        # Sanity: every state read agrees with its numpy reference (on its own
        # series so the update cases below start with no activated states).
        ms = fresh()
        arr = np.asarray(seq)
        # Finite-everywhere oracle (ADR windowed-series/0003 D2): every state
        # is computed over the window's finite values only, so the reference
        # filters with isfinite, not isnan.
        finite = arr[np.isfinite(arr)]
        for a, ref in (
            ("median", np.median),
            ("mean", np.mean),
            ("max", np.max),
            ("min", np.min),
            ("last", None),
        ):
            got = ms.get_state((a,))[a]
            if ref is None:
                exp = float("nan") if finite.size == 0 else float(finite[-1])
            else:
                exp = float("nan") if finite.size == 0 else float(ref(finite))
            if not _same(got, exp):
                raise AssertionError(
                    f"{a}={got!r} vs numpy {exp!r} at n={maxlen} r={nan_ratio} {mode}"
                )

        cases: dict[str, Callable[[], object]] = {"snapshot": m.snapshot}
        m1 = fresh()
        m1.get_state(("mean",))
        cases["update/float/1maint"] = lambda m1=m1: m1.update(0.5)
        m4 = fresh()
        m4.get_state(("mean", "max", "min", "median"))
        cases["update/float/4maint"] = lambda m4=m4: m4.update(0.5)
        m_nan = fresh()
        m_nan.get_state(("mean", "max", "min", "median"))
        cases["update/nan/4maint"] = lambda m_nan=m_nan: m_nan.update(
            float("nan")
        )
        for a in STATE_NAMES:
            m_r = fresh()
            cases[f"get/{a}"] = lambda m_r=m_r, a=a: m_r.get_state((a,))[a]
        m_g = fresh()
        # `val` aliases `last` (state_aliases): one shared maintainer, so
        # seven requested names activate six maintainers.
        cases["get/all"] = lambda m_g=m_g: m_g.get_state(STATE_NAMES)

        for name, fn in cases.items():
            times[name].append(time_case(fn, repeat))

    return {c: statistics.fmean(ts) for c, ts in times.items()}


def bench(
    out: str = "/tmp/grid.csv",
    num_runs: int = 25,
    repeat: int = 1_000,
    seed: int = 0,
    *,
    quick: bool = False,
) -> None:
    """Time every combo and write a per-version CSV."""
    if quick:
        num_runs = min(num_runs, 3)
        repeat = min(repeat, 100)

    combos: list[tuple[int, float, Mode]] = (
        [(2048, 0.5, "normal")]
        if quick
        else [(s, r, m) for s in SEQLENS for r in RATIOS for m in MODES]
    )
    py = f"{sys.version_info.major}.{sys.version_info.minor}"
    rows: list[dict[str, object]] = []
    for seqlen, ratio, mode in combos:
        t0 = time.perf_counter()
        res = bench_combo(
            seqlen, ratio, mode, num_runs=num_runs, repeat=repeat, seed=seed
        )
        row: dict[str, object] = {
            "python": py,
            "seqlen": seqlen,
            "ratio": ratio,
            "mode": mode,
            **res,
        }
        rows.append(row)
        elapsed = time.perf_counter() - t0
        print(
            f"py{py} n={seqlen:<5} r={ratio:<4} {mode:<7} "
            + " ".join(
                f"{c}={float(str(row[c])):.3f}"
                for c in ("update/float/4maint", "get/val", "get/median")
            )
            + f"  ({elapsed:.0f}s)"
        )
        with Path(out).open("w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)

    print(f"\nwrote {len(rows)} rows -> {out}")
    if not quick:
        header = f"  {"py":<5} {"n":>5} {"r":>4} {"mode":<7} {" ".join(f"{c:>11}" for c in CASES)}"
        print(header)
        print("-" * len(header))
        for row in rows:
            print(
                f"  {row["python"]!s:<5} {int(str(row["seqlen"])):>5} "
                f"{float(str(row["ratio"])):>4} {row["mode"]!s:<7} "
                + " ".join(f"{float(str(row[c])):11.3f}" for c in CASES)
            )


def merge(csvs: tuple[Path, ...], out: str = "/tmp/grid.csv") -> None:
    """Concatenate per-version grid CSVs into one table."""
    out_path = Path(out)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    rows: list[dict[str, str | None]] = []
    fieldnames: list[str] | None = None
    for p in csvs:
        with p.open(newline="") as f:
            r = csv.DictReader(f)
            if r.fieldnames is None:
                raise ValueError(f"missing header in {p}")
            if fieldnames is None:
                fieldnames = list(r.fieldnames)
            elif list(r.fieldnames) != fieldnames:
                raise ValueError(f"column mismatch in {p}: {r.fieldnames}")
            rows.extend(dict(row) for row in r)

    if fieldnames is None:
        raise ValueError("no CSV inputs")

    rows.sort(
        key=lambda row: (
            int(str(row["seqlen"])),
            float(str(row["ratio"])),
            str(row["mode"]),
            str(row["python"]),
        )
    )

    with out_path.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        w.writerows(rows)

    print(f"merged {len(rows)} rows -> {out_path}")


if __name__ == "__main__":
    from tyro.extras import subcommand_cli_from_dict

    subcommand_cli_from_dict({"bench": bench, "merge": merge})
