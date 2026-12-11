#!/usr/bin/env python3
"""Run the test suites one layer at a time, bottom-up."""

from __future__ import annotations

import argparse
import configparser
import enum
import json
import os
import re
import subprocess
import sys
import time
import tomllib
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONFIG_PATH = ROOT / "pyproject.toml"
DEFAULT_COVERAGE_DIR = ".module-coverage"
DEFAULT_COVERAGE_SOURCES = ("src",)
_LAYER_NAME = re.compile(r"[A-Za-z0-9_-]+")
_TOP_LEVEL_KEYS = frozenset({
    "layer",
    "coverage-dir",
    "coverage-sources",
    "coverage-branch",
})
_LAYER_KEYS = frozenset({"name", "paths", "depends-on", "coverage", "sources"})
_SELECTION_FLAGS = frozenset({
    "-k",
    "--keyword",
    "-m",
    "--markexpr",
    "--lf",
    "--last-failed",
    "--nf",
    "--new-first",
    "--sw",
    "--stepwise",
})
_SELECTION_PREFIXES = ("-k", "-m", "--keyword=", "--markexpr=")
_VALUE_OPTIONS = frozenset({
    "-k",
    "--keyword",
    "-m",
    "--markexpr",
    "-o",
    "--override-ini",
    "-c",
    "--ignore",
    "--ignore-glob",
    "--deselect",
    "--confcutdir",
    "--basetemp",
    "--rootdir",
})


class LayerStatus(enum.StrEnum):
    PASS = "PASS"
    FAIL = "FAIL"
    SKIP = "SKIP"
    NO_TESTS = "NO_TESTS"
    INTERRUPTED = "INTERRUPTED"
    ERROR = "ERROR"


@dataclass(frozen=True)
class Layer:
    name: str
    paths: tuple[str, ...]
    depends_on: tuple[str, ...]
    coverage: bool = True
    sources: tuple[str, ...] = ()


@dataclass(frozen=True)
class RunnerConfig:
    layers: tuple[Layer, ...]
    ancestors: dict[str, frozenset[str]]
    descendants: dict[str, frozenset[str]]
    coverage_dir: Path
    coverage_sources: tuple[str, ...] = DEFAULT_COVERAGE_SOURCES
    coverage_branch: bool = True


@dataclass(frozen=True)
class PytestOptions:
    receptor: str | None = None
    tb: str = "short"
    keyword: str | None = None
    markexpr: str | None = None
    exitfirst: bool = False
    maxfail: int | None = None
    last_failed: bool = False
    failed_first: bool = False
    capture_no: bool = False
    passthrough: tuple[str, ...] = ()

    @property
    def has_selection_filter(self) -> bool:
        if (
            self.keyword is not None
            or self.markexpr is not None
            or self.last_failed
        ):
            return True
        return any(
            token in _SELECTION_FLAGS or token.startswith(_SELECTION_PREFIXES)
            for token in self.passthrough
        )

    @property
    def uses_last_failed(self) -> bool:
        return self.last_failed or any(
            token in {"--lf", "--last-failed"} for token in self.passthrough
        )


@dataclass(frozen=True)
class LayerResult:
    layer: Layer
    status: LayerStatus
    exit_code: int
    duration: float
    collected_coverage: bool = False
    note: str = ""

    @property
    def passed(self) -> bool:
        return self.status in {LayerStatus.PASS, LayerStatus.NO_TESTS}

    @property
    def failed(self) -> bool:
        return self.status in {LayerStatus.FAIL, LayerStatus.ERROR}


def _is_nonempty_str_list(value: object) -> bool:
    return (
        isinstance(value, list)
        and bool(value)
        and all(isinstance(item, str) and bool(item) for item in value)
    )


def _parse_layer(raw: object) -> Layer:
    if not isinstance(raw, dict):
        raise SystemExit("each test layer must be a TOML table")

    name = raw.get("name")
    paths = raw.get("paths")
    depends_on = raw.get("depends-on", [])
    coverage = raw.get("coverage", True)
    sources = raw.get("sources", [])

    if not isinstance(name, str) or not _LAYER_NAME.fullmatch(name):
        raise SystemExit(
            "each test layer needs a 'name' matching [A-Za-z0-9_-]+"
        )

    unknown = sorted(set(raw) - _LAYER_KEYS)
    if unknown:
        raise SystemExit(
            f"layer {name!r} has unknown key(s): " + ", ".join(unknown)
        )

    if not _is_nonempty_str_list(paths):
        raise SystemExit(f"layer {name!r} needs a non-empty 'paths' list")
    if not isinstance(depends_on, list) or not all(
        isinstance(dependency, str) and dependency for dependency in depends_on
    ):
        raise SystemExit(f"layer {name!r} has an invalid 'depends-on' list")
    if not isinstance(coverage, bool):
        raise SystemExit(f"layer {name!r} needs a boolean 'coverage'")
    if not isinstance(sources, list) or not all(
        isinstance(source, str) and source for source in sources
    ):
        raise SystemExit(f"layer {name!r} has an invalid 'sources' list")
    if not coverage and sources:
        raise SystemExit(
            f"layer {name!r} sets 'sources' while coverage is false"
        )

    assert isinstance(paths, list)
    return Layer(
        name=name,
        paths=tuple(paths),
        depends_on=tuple(depends_on),
        coverage=coverage,
        sources=tuple(sources),
    )


def _order_layers(layers: list[Layer]) -> list[Layer]:
    by_name = {layer.name: layer for layer in layers}
    state: dict[str, int] = {}
    ordered: list[Layer] = []

    def visit(name: str, trail: tuple[str, ...]) -> None:
        current = state.get(name, 0)
        if current == 2:
            return
        if current == 1:
            cycle = " -> ".join((*trail, name))
            raise SystemExit(f"test layer dependency cycle: {cycle}")

        state[name] = 1
        layer = by_name[name]
        for dependency in layer.depends_on:
            visit(dependency, (*trail, name))
        state[name] = 2
        ordered.append(layer)

    for layer in layers:
        visit(layer.name, ())

    return ordered


def _compute_relations(
    layers: Sequence[Layer],
) -> tuple[dict[str, frozenset[str]], dict[str, frozenset[str]]]:
    ancestors: dict[str, frozenset[str]] = {}
    for layer in layers:
        anc: set[str] = set()
        for dep in layer.depends_on:
            anc.add(dep)
            anc.update(ancestors[dep])
        ancestors[layer.name] = frozenset(anc)

    descendants: dict[str, set[str]] = {layer.name: set() for layer in layers}
    for layer in layers:
        for ancestor in ancestors[layer.name]:
            descendants[ancestor].add(layer.name)

    return ancestors, {
        name: frozenset(children) for name, children in descendants.items()
    }


def _pytest_testpaths(root: Path = ROOT) -> set[str]:
    parser = configparser.ConfigParser(interpolation=None)
    if not parser.read(root / "pytest.ini", encoding="utf-8"):
        return set()
    raw = parser.get("pytest", "testpaths", fallback="")
    return {Path(item).as_posix() for item in raw.split()}


def load_config(root: Path = ROOT) -> RunnerConfig:
    resolved_root = root.resolve()
    config_path = resolved_root / "pyproject.toml"
    try:
        data = tomllib.loads(config_path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise SystemExit(f"missing {config_path}") from exc
    except tomllib.TOMLDecodeError as exc:
        raise SystemExit(f"invalid TOML in {config_path}: {exc}") from exc

    tool = data.get("tool", {})
    package = tool.get("statelog", {})
    config = package.get("test-layers")
    if not isinstance(config, dict):
        raise SystemExit(
            "pyproject.toml is missing [tool.statelog.test-layers]"
        )

    unknown_top = sorted(set(config) - _TOP_LEVEL_KEYS)
    if unknown_top:
        raise SystemExit(
            "[tool.statelog.test-layers] has unknown key(s): "
            + ", ".join(unknown_top)
        )

    raw_layers = config.get("layer")
    if not isinstance(raw_layers, list) or not raw_layers:
        raise SystemExit(
            "define at least one [[tool.statelog.test-layers.layer]]"
        )

    layers = [_parse_layer(raw) for raw in raw_layers]
    names = {layer.name for layer in layers}
    if len(names) != len(layers):
        raise SystemExit("test layer names must be unique")

    for layer in layers:
        unknown = sorted(set(layer.depends_on) - names)
        if unknown:
            raise SystemExit(
                f"layer {layer.name!r} depends on unknown layer(s): "
                + ", ".join(unknown)
            )
        missing = [
            path for path in layer.paths if not (resolved_root / path).exists()
        ]
        if missing:
            raise SystemExit(
                f"layer {layer.name!r} has missing path(s): "
                + ", ".join(missing)
            )

    runner_paths = {
        Path(path).as_posix() for layer in layers for path in layer.paths
    }
    testpaths = _pytest_testpaths(resolved_root)
    if testpaths and runner_paths != testpaths:
        only_runner = sorted(runner_paths - testpaths)
        only_pytest = sorted(testpaths - runner_paths)
        raise SystemExit(
            "runner layer paths and pytest.ini testpaths differ; "
            f"only in runner: {only_runner}; only in pytest.ini: {only_pytest}"
        )

    coverage_dir_raw = config.get("coverage-dir", DEFAULT_COVERAGE_DIR)
    if not isinstance(coverage_dir_raw, str) or not coverage_dir_raw:
        raise SystemExit("coverage-dir must be a non-empty string")

    coverage_dir = (resolved_root / coverage_dir_raw).resolve()
    if resolved_root not in coverage_dir.parents:
        raise SystemExit("coverage-dir must stay inside the repository")

    coverage_sources_raw = config.get(
        "coverage-sources", list(DEFAULT_COVERAGE_SOURCES)
    )
    if not _is_nonempty_str_list(coverage_sources_raw):
        raise SystemExit("coverage-sources must be a non-empty list of strings")

    coverage_branch = config.get("coverage-branch", True)
    if not isinstance(coverage_branch, bool):
        raise SystemExit("coverage-branch must be a boolean")

    ordered = tuple(_order_layers(layers))
    ancestors, descendants = _compute_relations(ordered)
    return RunnerConfig(
        layers=ordered,
        ancestors=ancestors,
        descendants=descendants,
        coverage_dir=coverage_dir,
        coverage_sources=tuple(coverage_sources_raw),
        coverage_branch=coverage_branch,
    )


def _expand_layer_names(
    raw_items: Sequence[str], valid_names: set[str], available: Sequence[str]
) -> list[str]:
    names: list[str] = []
    for item in raw_items:
        parts = item.split(",")
        if any(not part for part in parts):
            raise SystemExit(f"empty layer name in {item!r}")
        for part in parts:
            if part not in valid_names:
                raise SystemExit(
                    f"unknown layer {part!r}; available: {", ".join(available)}"
                )
            names.append(part)
    return names


def select_layers(
    config: RunnerConfig,
    *,
    layers: Sequence[str] = (),
    from_layers: Sequence[str] = (),
    up_to_layers: Sequence[str] = (),
) -> tuple[list[Layer], bool]:
    available = [layer.name for layer in config.layers]
    valid_names = set(available)

    explicit = _expand_layer_names(layers, valid_names, available)
    from_expanded = _expand_layer_names(from_layers, valid_names, available)
    up_to_expanded = _expand_layer_names(up_to_layers, valid_names, available)

    if not explicit and not from_expanded and not up_to_expanded:
        return list(config.layers), False

    from_set: set[str] = set()
    for name in from_expanded:
        from_set.add(name)
        from_set.update(config.descendants[name])

    up_to_set: set[str] = set()
    for name in up_to_expanded:
        up_to_set.add(name)
        up_to_set.update(config.ancestors[name])

    if from_expanded and up_to_expanded:
        range_set = from_set & up_to_set
        if not range_set and not explicit:
            raise SystemExit("--from and --up-to select an empty layer slice")
    elif from_expanded:
        range_set = from_set
    else:
        range_set = up_to_set

    selected_names = set(explicit) | range_set
    selected = [
        layer for layer in config.layers if layer.name in selected_names
    ]
    return selected, len(selected) != len(config.layers)


def layers_with_lastfailed(
    layers: Sequence[Layer],
    root: Path = ROOT,
    *,
    passthrough: Sequence[str] = (),
) -> set[str] | None:
    if any("cache_dir" in token for token in passthrough):
        return None

    resolved_root = root.resolve()
    cache_file = resolved_root / ".pytest_cache" / "v" / "cache" / "lastfailed"
    if not cache_file.is_file():
        return set()

    try:
        raw = json.loads(cache_file.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None

    if not isinstance(raw, dict):
        return None

    failed_files: list[Path] = []
    for nodeid, active in raw.items():
        if not active or not isinstance(nodeid, str):
            continue
        rel_path = nodeid.split("::", 1)[0]
        candidate = (resolved_root / rel_path).resolve()
        if candidate.exists():
            failed_files.append(candidate)

    matched: set[str] = set()
    for layer in layers:
        layer_paths = [(resolved_root / p).resolve() for p in layer.paths]
        for failed_file in failed_files:
            if any(
                failed_file == lp or lp in failed_file.parents
                for lp in layer_paths
            ):
                matched.add(layer.name)
                break
    return matched


def _split_argv(
    argv: Sequence[str] | None,
) -> tuple[list[str], tuple[str, ...]]:
    raw = list(sys.argv[1:] if argv is None else argv)
    if "--" not in raw:
        return raw, ()
    idx = raw.index("--")
    return raw[:idx], tuple(raw[idx + 1 :])


def _validate_passthrough(
    passthrough: Sequence[str], root: Path = ROOT
) -> None:
    resolved_root = root.resolve()
    tests_root = (resolved_root / "tests").resolve()
    skip_next = False
    for token in passthrough:
        if skip_next:
            skip_next = False
            continue
        if token in _VALUE_OPTIONS:
            skip_next = True
            continue
        if token.startswith("-"):
            continue
        candidate = (resolved_root / token.split("::", 1)[0]).resolve()
        is_test_path = token.startswith(("tests/", "./tests/")) or (
            candidate.exists()
            and (candidate == tests_root or tests_root in candidate.parents)
        )
        if is_test_path:
            raise SystemExit(
                f"unexpected test path {token!r} after '--'; "
                "use --layer and -k to target tests"
            )


def _reset_coverage_dir(coverage_dir: Path) -> None:
    coverage_dir.mkdir(parents=True, exist_ok=True)
    for stale in coverage_dir.glob(".coverage*"):
        if stale.is_file() or stale.is_symlink():
            stale.unlink()


def _pytest_command(
    layer: Layer,
    *,
    use_cov: bool,
    cov_sources: Sequence[str],
    cov_branch: bool,
    options: PytestOptions,
) -> list[str]:
    # The runner owns its pytest flags. Ignoring pytest.ini addopts here
    # keeps per-layer coverage files independent.
    command = [
        sys.executable,
        "-m",
        "pytest",
        "-o",
        "addopts=",
        "-q",
        f"--tb={options.tb}",
        "--continue-on-collection-errors",
    ]
    if options.keyword is not None:
        command.extend(["-k", options.keyword])
    if options.markexpr is not None:
        command.extend(["-m", options.markexpr])
    if options.exitfirst:
        command.append("-x")
    if options.maxfail is not None:
        command.append(f"--maxfail={options.maxfail}")
    if options.last_failed:
        command.append("--lf")
    if options.failed_first:
        command.append("--ff")
    if options.capture_no:
        command.append("-s")
    if use_cov:
        for src in cov_sources:
            command.append(f"--cov={src}")
        if cov_branch:
            command.append("--cov-branch")
        command.append("--cov-report=")
    else:
        command.append("--no-cov")
    if options.receptor is not None:
        command.append(f"--receptor={options.receptor}")
    command.extend(options.passthrough)
    command.extend(layer.paths)
    return command


def run_layer(
    layer: Layer,
    config: RunnerConfig,
    *,
    use_cov: bool,
    scope_to_layer_sources: bool,
    options: PytestOptions,
    root: Path = ROOT,
) -> LayerResult:
    layer_cov = use_cov and layer.coverage
    cov_sources = (
        layer.sources or config.coverage_sources
        if scope_to_layer_sources
        else config.coverage_sources
    )
    env = os.environ.copy()
    # Inherited options could turn a layer into collect-only or disable
    # coverage; the runner owns pytest configuration instead.
    env.pop("PYTEST_ADDOPTS", None)
    env.pop("PYTEST_PLUGINS", None)
    cov_file = config.coverage_dir / f".coverage.{layer.name}"
    if layer_cov:
        env["COVERAGE_FILE"] = str(cov_file)

    print(f"==> {layer.name}", flush=True)
    started = time.monotonic()
    completed = subprocess.run(
        _pytest_command(
            layer,
            use_cov=layer_cov,
            cov_sources=cov_sources,
            cov_branch=config.coverage_branch,
            options=options,
        ),
        cwd=root,
        env=env,
        check=False,
    )
    duration = time.monotonic() - started
    rc = completed.returncode

    if rc == 0:
        return LayerResult(
            layer=layer,
            status=LayerStatus.PASS,
            exit_code=rc,
            duration=duration,
            collected_coverage=layer_cov,
        )
    if rc in {1, 6}:
        return LayerResult(
            layer=layer,
            status=LayerStatus.FAIL,
            exit_code=rc,
            duration=duration,
            collected_coverage=layer_cov,
        )
    if rc == 5:
        if layer_cov and cov_file.is_file():
            cov_file.unlink()
        if options.has_selection_filter:
            return LayerResult(
                layer=layer,
                status=LayerStatus.NO_TESTS,
                exit_code=rc,
                duration=duration,
            )
        return LayerResult(
            layer=layer,
            status=LayerStatus.FAIL,
            exit_code=rc,
            duration=duration,
            note="no tests collected",
        )
    if rc in {2, 130} or rc < 0:
        if layer_cov and cov_file.is_file():
            cov_file.unlink()
        return LayerResult(
            layer=layer,
            status=LayerStatus.INTERRUPTED,
            exit_code=rc,
            duration=duration,
        )
    if rc in {3, 4}:
        if layer_cov and cov_file.is_file():
            cov_file.unlink()
        note = "usage error" if rc == 4 else "internal error"
        return LayerResult(
            layer=layer,
            status=LayerStatus.ERROR,
            exit_code=rc,
            duration=duration,
            note=note,
        )
    return LayerResult(
        layer=layer, status=LayerStatus.FAIL, exit_code=rc, duration=duration
    )


def _read_coverage_percent(data_file: Path, root: Path = ROOT) -> str | None:
    env = os.environ.copy()
    completed = subprocess.run(
        [
            sys.executable,
            "-m",
            "coverage",
            "json",
            f"--data-file={data_file}",
            "--quiet",
            "-o",
            "-",
        ],
        cwd=root,
        env=env,
        check=False,
        capture_output=True,
        text=True,
    )
    if completed.returncode != 0:
        return None
    try:
        totals = json.loads(completed.stdout)["totals"]
        return f"{totals["percent_covered_display"]}%"
    except (json.JSONDecodeError, KeyError, TypeError):
        return None


def print_total_coverage(env: dict[str, str], root: Path = ROOT) -> int:
    """Print the combined total on one readable line."""
    completed = subprocess.run(
        [sys.executable, "-m", "coverage", "json", "--quiet", "-o", "-"],
        cwd=root,
        env=env,
        check=False,
        capture_output=True,
        text=True,
    )
    if completed.returncode != 0:
        sys.stderr.write(completed.stderr)
        return completed.returncode
    try:
        totals = json.loads(completed.stdout)["totals"]
        percent = totals["percent_covered_display"]
        statements = totals["num_statements"]
        covered = totals["covered_lines"]
        missed = totals["missing_lines"]
    except (json.JSONDecodeError, KeyError, TypeError):
        print("Could not read the combined coverage totals.", file=sys.stderr)
        return 1

    num_branches = totals.get("num_branches")
    if isinstance(num_branches, int) and num_branches > 0:
        covered_branches = totals["covered_branches"]
        missing_branches = totals["missing_branches"]
        branch_part = (
            f", {covered_branches}/{num_branches} branches "
            f"({missing_branches} missed)"
        )
    else:
        branch_part = ""

    print(
        f"coverage: {percent}% of {statements} statements "
        f"({covered} covered, {missed} missed){branch_part}"
        " — pass --verbose for the per-file table"
    )
    return 0


def finalize_coverage(
    coverage_dir: Path,
    results: Sequence[LayerResult],
    *,
    partial: bool,
    isolated_cov: bool,
    is_sliced: bool,
    receptor: str | None = None,
    verbose: bool = False,
    root: Path = ROOT,
) -> tuple[int, dict[str, str]]:
    cov_results = [r for r in results if r.collected_coverage]
    collected_names = {r.layer.name for r in cov_results}
    for stale in coverage_dir.glob(".coverage.*"):
        layer_name = stale.name.removeprefix(".coverage.")
        if layer_name not in collected_names and (
            stale.is_file() or stale.is_symlink()
        ):
            stale.unlink()

    if not cov_results:
        return 0, {}

    data_files: list[Path] = []
    for result in cov_results:
        data_file = coverage_dir / f".coverage.{result.layer.name}"
        if not data_file.is_file():
            print(
                f"Missing coverage data for layer {result.layer.name!r}: "
                f"{data_file}",
                file=sys.stderr,
            )
            return 1, {}
        data_files.append(data_file)

    per_layer_cov: dict[str, str] = {}
    if isolated_cov:
        for result, data_file in zip(cov_results, data_files, strict=True):
            pct = _read_coverage_percent(data_file, root=root)
            if pct is not None:
                per_layer_cov[result.layer.name] = pct

    env = os.environ.copy()
    env["COVERAGE_FILE"] = str(coverage_dir / ".coverage")

    print("\n==> coverage combine", flush=True)
    if partial:
        print("Coverage scope: partial (--fail-fast / --skip-dependents)")
    elif isolated_cov:
        print("Coverage scope: isolated layer sources")
    elif is_sliced:
        print("Coverage scope: sliced layer selection")

    combined = subprocess.run(
        [
            sys.executable,
            "-m",
            "coverage",
            "combine",
            *[str(p) for p in data_files],
        ],
        cwd=root,
        env=env,
        check=False,
    )
    if combined.returncode != 0:
        return combined.returncode, per_layer_cov

    # The agent and CI profiles default to the shortest possible report: a
    # single readable total line. `--verbose` restores the full per-file table
    # with missing line numbers, which is also what the human profile shows.
    if receptor in {"ci", "llm"} and not verbose:
        return print_total_coverage(env, root=root), per_layer_cov

    reported = subprocess.run(
        [sys.executable, "-m", "coverage", "report", "-m"],
        cwd=root,
        env=env,
        check=False,
    )
    return reported.returncode, per_layer_cov


def print_summary(
    results: Sequence[LayerResult],
    ancestors: dict[str, frozenset[str]],
    *,
    per_layer_cov: dict[str, str] | None = None,
    receptor: str | None = None,
) -> int:
    failed_names = {result.layer.name for result in results if result.failed}
    cov_map = per_layer_cov or {}

    print("\n==> test layer summary")
    for result in results:
        if result.status == LayerStatus.SKIP or (
            result.status == LayerStatus.NO_TESTS and result.duration == 0.0
        ):
            duration_str = "      -"
        else:
            duration_str = f"{result.duration:6.2f}s"

        cov_str = ""
        if cov_map:
            pct = cov_map.get(result.layer.name)
            cov_str = f"  cov {pct:>4}" if pct is not None else "  cov    -"

        notes: list[str] = []
        if result.failed and (ancestors[result.layer.name] & failed_names):
            notes.append("cascade?")
        if result.note:
            notes.append(result.note)
        note_str = f"  ({"; ".join(notes)})" if notes else ""

        print(
            f"  {result.layer.name:<24} {result.status.value:<8} "
            f"{duration_str}{cov_str}{note_str}"
        )

    counts = dict.fromkeys(LayerStatus, 0)
    total_duration = 0.0
    for result in results:
        counts[result.status] += 1
        total_duration += result.duration

    parts = []
    if counts[LayerStatus.PASS]:
        parts.append(f"{counts[LayerStatus.PASS]} passed")
    if counts[LayerStatus.FAIL]:
        parts.append(f"{counts[LayerStatus.FAIL]} failed")
    if counts[LayerStatus.ERROR]:
        parts.append(f"{counts[LayerStatus.ERROR]} error")
    if counts[LayerStatus.SKIP]:
        parts.append(f"{counts[LayerStatus.SKIP]} skipped")
    if counts[LayerStatus.NO_TESTS]:
        parts.append(f"{counts[LayerStatus.NO_TESTS]} no-tests")
    if parts:
        print(f"\n{", ".join(parts)} in {total_duration:.2f}s")

    roots = [
        result.layer.name
        for result in results
        if result.failed and not (ancestors[result.layer.name] & failed_names)
    ]
    if roots:
        root_names = ", ".join(roots)
        print(f"Root failure layer(s): {root_names}")
        layer_arg = ",".join(roots)
        receptor_flag = f" --receptor={receptor}" if receptor else ""
        print(
            f"Rerun: uv run scripts/test.py --layer {layer_arg}{receptor_flag}"
        )

    return 1 if failed_names else 0


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "-l",
        "--layer",
        action="append",
        default=[],
        metavar="NAME",
        help="run only the named layer(s); repeatable or comma-separated",
    )
    parser.add_argument(
        "--from",
        dest="from_layers",
        action="append",
        default=[],
        metavar="NAME",
        help="run from the named layer(s) through their transitive dependents",
    )
    parser.add_argument(
        "--up-to",
        dest="up_to_layers",
        action="append",
        default=[],
        metavar="NAME",
        help="run transitive dependencies up to the named layer(s)",
    )
    parser.add_argument(
        "--list", action="store_true", help="print the execution order and exit"
    )
    policy = parser.add_mutually_exclusive_group()
    policy.add_argument(
        "--fail-fast",
        action="store_true",
        help="stop after the first failing layer",
    )
    policy.add_argument(
        "--skip-dependents",
        action="store_true",
        help="skip transitive dependents of any failed layer",
    )
    parser.add_argument(
        "--no-cov",
        action="store_true",
        help="disable per-layer coverage collection",
    )
    parser.add_argument(
        "--isolated-cov",
        action="store_true",
        help="scope each layer's coverage to its own configured sources",
    )
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="print the full per-file coverage table instead of the TOTAL "
        "line (default for the ci and llm receptor profiles)",
    )
    parser.add_argument(
        "--receptor",
        choices=["human", "llm", "ci"],
        help="forward --receptor=<profile> to every layer's pytest run; "
        "ci and llm default to a TOTAL-only coverage report",
    )
    parser.add_argument(
        "--tb",
        choices=["auto", "long", "short", "line", "native", "no"],
        default="short",
        help="traceback print mode forwarded to pytest (default: short)",
    )
    parser.add_argument(
        "-k",
        dest="keyword",
        metavar="EXPR",
        help="only run tests matching the given pytest -k expression",
    )
    parser.add_argument(
        "-m",
        dest="markexpr",
        metavar="EXPR",
        help="only run tests matching the given pytest -m marker expression",
    )
    parser.add_argument(
        "-x",
        "--exitfirst",
        action="store_true",
        help="forward -x to pytest to stop each layer on its first failure",
    )
    parser.add_argument(
        "--maxfail",
        type=int,
        metavar="N",
        help="forward --maxfail=N to each layer's pytest run",
    )
    parser.add_argument(
        "--lf",
        "--last-failed",
        dest="last_failed",
        action="store_true",
        help="rerun only tests that failed in the last pytest run",
    )
    parser.add_argument(
        "--ff",
        "--failed-first",
        dest="failed_first",
        action="store_true",
        help="run previously failed tests first in each layer",
    )
    parser.add_argument(
        "-s",
        dest="capture_no",
        action="store_true",
        help="disable pytest output capturing",
    )
    return parser


def main(argv: Sequence[str] | None = None, *, root: Path = ROOT) -> int:
    runner_argv, passthrough = _split_argv(argv)
    parser = _build_parser()
    args = parser.parse_args(runner_argv)

    if args.maxfail is not None and args.maxfail <= 0:
        parser.error("--maxfail must be >= 1")

    _validate_passthrough(passthrough, root=root)
    config = load_config(root=root)
    selected_layers, is_sliced = select_layers(
        config,
        layers=args.layer,
        from_layers=args.from_layers,
        up_to_layers=args.up_to_layers,
    )

    if args.list:
        for layer in selected_layers:
            dependencies = ", ".join(layer.depends_on) or "-"
            paths = " ".join(layer.paths)
            print(f"{layer.name}: {paths}  (depends on: {dependencies})")
        return 0

    options = PytestOptions(
        receptor=args.receptor,
        tb=args.tb,
        keyword=args.keyword,
        markexpr=args.markexpr,
        exitfirst=args.exitfirst,
        maxfail=args.maxfail,
        last_failed=args.last_failed,
        failed_first=args.failed_first,
        capture_no=args.capture_no,
        passthrough=passthrough,
    )

    lf_layers = (
        layers_with_lastfailed(
            selected_layers, root=root, passthrough=passthrough
        )
        if options.uses_last_failed
        else None
    )

    use_cov = not args.no_cov
    if use_cov:
        _reset_coverage_dir(config.coverage_dir)

    scope_to_layer_sources = (
        args.isolated_cov or is_sliced or lf_layers is not None
    )

    results: list[LayerResult] = []
    failed_names: set[str] = set()
    aborted_code: int | None = None

    try:
        for index, layer in enumerate(selected_layers):
            failed_ancestors = sorted(
                failed_names & config.ancestors[layer.name]
            )
            if args.skip_dependents and failed_ancestors:
                results.append(
                    LayerResult(
                        layer=layer,
                        status=LayerStatus.SKIP,
                        exit_code=0,
                        duration=0.0,
                        note=f"depends on failed: {", ".join(failed_ancestors)}",
                    )
                )
                continue

            if lf_layers is not None and layer.name not in lf_layers:
                results.append(
                    LayerResult(
                        layer=layer,
                        status=LayerStatus.NO_TESTS,
                        exit_code=5,
                        duration=0.0,
                        note="no recorded failures",
                    )
                )
                continue

            result = run_layer(
                layer,
                config,
                use_cov=use_cov,
                scope_to_layer_sources=scope_to_layer_sources,
                options=options,
                root=root,
            )
            results.append(result)

            if result.status == LayerStatus.INTERRUPTED:
                print("\nInterrupted.", file=sys.stderr)
                return 130
            if result.status == LayerStatus.ERROR:
                aborted_code = result.exit_code
                break
            if result.failed:
                failed_names.add(layer.name)
                if args.fail_fast:
                    for rem in selected_layers[index + 1 :]:
                        results.append(
                            LayerResult(
                                layer=rem,
                                status=LayerStatus.SKIP,
                                exit_code=0,
                                duration=0.0,
                                note="stopped by --fail-fast",
                            )
                        )
                    break
    except KeyboardInterrupt:
        print("\nInterrupted.", file=sys.stderr)
        return 130

    if aborted_code is not None:
        print_summary(results, config.ancestors, receptor=args.receptor)
        return aborted_code

    if results and all(r.status == LayerStatus.NO_TESTS for r in results):
        print("No tests matched across the selected layer(s).", file=sys.stderr)
        print_summary(results, config.ancestors, receptor=args.receptor)
        return 5

    partial = any(r.status == LayerStatus.SKIP for r in results)
    coverage_code, per_layer_cov = (
        finalize_coverage(
            config.coverage_dir,
            results,
            partial=partial,
            isolated_cov=args.isolated_cov,
            is_sliced=is_sliced,
            receptor=args.receptor,
            verbose=args.verbose,
            root=root,
        )
        if use_cov
        else (0, {})
    )
    summary_code = print_summary(
        results,
        config.ancestors,
        per_layer_cov=per_layer_cov,
        receptor=args.receptor,
    )
    return 1 if summary_code or coverage_code else 0


if __name__ == "__main__":
    raise SystemExit(main())
