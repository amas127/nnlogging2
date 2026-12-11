"""Tests for ``scripts.test`` CLI, execution policies, and coverage."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

import scripts.test as runner

from ._toml import HEADER, layer

_Done = subprocess.CompletedProcess[str]
_TOTALS = {
    "percent_covered_display": "98",
    "num_statements": 100,
    "covered_lines": 98,
    "missing_lines": 2,
    "num_branches": 20,
    "covered_branches": 19,
    "missing_branches": 1,
}


def _row(name: str, status: str) -> str:
    return f"{name:<25}{status}"


def _make_repo(root: Path) -> Path:
    text = (
        HEADER
        + 'coverage-dir = ".module-coverage"\ncoverage-sources = ["src"]\n'
        + "coverage-branch = true\n"
        + layer("a", 'sources = ["pkg.a"]', "depends-on = []")
        + layer("b", 'sources = ["pkg.b"]', 'depends-on = ["a"]')
        + layer("c", 'sources = ["pkg.c"]', 'depends-on = ["b"]')
        + layer("indep", "depends-on = []", "coverage = false")
    )
    (root / "pyproject.toml").write_text(text, encoding="utf-8")
    for name in ("a", "b", "c", "indep"):
        (root / "tests" / name).mkdir(parents=True, exist_ok=True)
    return root


def _fake_subprocess(
    monkeypatch: pytest.MonkeyPatch,
    rc: Any = 0,
    *,
    seen_env: dict[str, str] | None = None,
) -> list[str]:
    """Patch ``subprocess.run``; return the list of executed test paths.

    ``rc`` is an int, or a callable mapping a test path to an exit code.
    Coverage ``combine``/``json`` succeed and report ``_TOTALS``.
    """
    executed: list[str] = []

    def fake_run(cmd: list[str], **kwargs: Any) -> _Done:
        if cmd[1:3] == ["-m", "pytest"]:
            executed.append(cmd[-1])
            if seen_env is not None:
                seen_env.update(kwargs["env"])
            if "COVERAGE_FILE" in kwargs["env"]:
                cov = Path(kwargs["env"]["COVERAGE_FILE"])
                cov.parent.mkdir(parents=True, exist_ok=True)
                cov.write_text("stub", encoding="utf-8")
            return subprocess.CompletedProcess(
                cmd, rc(cmd[-1]) if callable(rc) else rc
            )
        if cmd[1:4] == ["-m", "coverage", "combine"]:
            return subprocess.CompletedProcess(cmd, 0)
        if cmd[1:4] == ["-m", "coverage", "json"]:
            out = json.dumps({"totals": _TOTALS})
            return subprocess.CompletedProcess(cmd, 0, stdout=out, stderr="")
        raise AssertionError(f"unexpected command: {cmd}")

    monkeypatch.setattr(subprocess, "run", fake_run)
    return executed


def test_split_argv_and_pytest_command() -> None:
    runner_argv, passthrough = runner._split_argv([
        "--layer",
        "a",
        "--",
        "-k",
        "foo",
        "--maxfail=2",
    ])
    assert runner_argv == ["--layer", "a"]
    assert passthrough == ("-k", "foo", "--maxfail=2")

    layer = runner.Layer("a", ("tests/a",), (), sources=("pkg.a",))
    opts = runner.PytestOptions(
        receptor="llm",
        tb="short",
        keyword="bar",
        markexpr="not slow",
        exitfirst=True,
        maxfail=3,
        last_failed=True,
        failed_first=True,
        capture_no=True,
        passthrough=("--lf",),
    )
    cmd = runner._pytest_command(
        layer,
        use_cov=True,
        cov_sources=layer.sources,
        cov_branch=True,
        options=opts,
    )
    assert cmd[:3] == [sys.executable, "-m", "pytest"]
    expected = ["-q", "--tb=short", "-k", "bar", "-m", "not slow", "-x"]
    expected += ["--maxfail=3", "--lf", "--ff", "-s", "--cov=pkg.a"]
    expected += ["--cov-branch", "--receptor=llm", "-o", "addopts="]
    assert set(expected) <= set(cmd)
    assert cmd[-1] == "tests/a"


def test_validate_passthrough_rejects_test_paths_raises_system_exit(
    tmp_path: Path,
) -> None:
    _make_repo(tmp_path)
    (tmp_path / "tests" / "a" / "test_one.py").write_text("", encoding="utf-8")

    # Value arguments like `-k tests/a` are allowed.
    runner._validate_passthrough(["-k", "tests/a"], root=tmp_path)

    with pytest.raises(SystemExit, match="unexpected test path"):
        runner._validate_passthrough(["tests/a/test_one.py"], root=tmp_path)


def test_main_list_prints_selected_layers(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _make_repo(tmp_path)
    code = runner.main(["--up-to", "b", "--list"], root=tmp_path)

    assert code == 0
    assert capsys.readouterr().out.splitlines() == [
        "a: tests/a  (depends on: -)",
        "b: tests/b  (depends on: a)",
    ]


def test_main_transitive_cascade_and_summary_last(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _make_repo(tmp_path)
    failing = {"tests/a", "tests/c"}
    executed = _fake_subprocess(monkeypatch, lambda p: int(p in failing))

    code = runner.main(["--receptor=llm"], root=tmp_path)
    out = capsys.readouterr().out

    assert code == 1
    assert executed == ["tests/a", "tests/b", "tests/c", "tests/indep"]
    assert "98% of 100 statements" in out
    assert "19/20 branches (1 missed)" in out
    assert out.index("==> coverage combine") < out.index(
        "==> test layer summary"
    )
    assert _row("c", "FAIL") in out
    assert "(cascade?)" in out
    assert "Root failure layer(s): a" in out
    assert "Rerun: uv run scripts/test.py --layer a --receptor=llm" in out


@pytest.mark.parametrize(
    ("args", "rc", "expected_code", "expected_executed", "expected_out"),
    [
        pytest.param(
            ["--fail-fast"],
            1,
            1,
            ["tests/a"],
            [
                _row("b", "SKIP"),
                _row("c", "SKIP"),
                _row("indep", "SKIP"),
                "stopped by --fail-fast",
            ],
            id="fail-fast-skips-remaining-layers",
        ),
        pytest.param(
            ["--skip-dependents"],
            lambda p: int(p == "tests/a"),
            1,
            ["tests/a", "tests/indep"],
            [_row("b", "SKIP"), _row("c", "SKIP"), _row("indep", "PASS")],
            id="skip-dependents-skips-transitive-only",
        ),
        pytest.param([], 2, 130, ["tests/a"], [], id="interrupted-returns-130"),
        pytest.param(
            [], 4, 4, ["tests/a"], [], id="usage-error-stops-immediately"
        ),
    ],
)
def test_main_scheduling_and_exit_codes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    args: list[str],
    rc: Any,
    expected_code: int,
    expected_executed: list[str],
    expected_out: list[str],
) -> None:
    _make_repo(tmp_path)
    executed = _fake_subprocess(monkeypatch, rc)

    code = runner.main([*args, "--no-cov"], root=tmp_path)
    out = capsys.readouterr().out

    assert code == expected_code
    assert executed == expected_executed
    for fragment in expected_out:
        assert fragment in out


@pytest.mark.parametrize(
    ("args", "rc_a", "expected_code", "expect_no_tests"),
    [
        pytest.param(
            ["-k", "x", "--receptor=llm"], 0, 0, True, id="filtered-partial"
        ),
        pytest.param(
            ["-k", "x", "--no-cov"], 5, 5, True, id="filtered-all-empty"
        ),
        pytest.param(
            ["--layer", "a", "--no-cov"], 5, 1, False, id="unfiltered-fails"
        ),
    ],
)
def test_main_exit_code_5_semantics(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    args: list[str],
    rc_a: int,
    expected_code: int,
    *,
    expect_no_tests: bool,
) -> None:
    _make_repo(tmp_path)
    _fake_subprocess(monkeypatch, lambda p: rc_a if p == "tests/a" else 5)

    code = runner.main(args, root=tmp_path)
    out = capsys.readouterr().out

    assert code == expected_code
    assert ("NO_TESTS" in out) is expect_no_tests
    assert not (tmp_path / ".module-coverage" / ".coverage.b").exists()


def test_layers_with_lastfailed_ignores_deleted_and_filters(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _make_repo(tmp_path)
    (tmp_path / "tests" / "b" / "test_b.py").write_text("", encoding="utf-8")
    cache_dir = tmp_path / ".pytest_cache" / "v" / "cache"
    cache_dir.mkdir(parents=True)
    (cache_dir / "lastfailed").write_text(
        json.dumps({
            "tests/b/test_b.py::test_b": True,
            "tests/a/deleted_test.py::test_old": True,
            "tests/c/test_c.py::test_c": False,
        }),
        encoding="utf-8",
    )

    cfg = runner.load_config(tmp_path)
    assert runner.layers_with_lastfailed(cfg.layers, root=tmp_path) == {"b"}

    executed = _fake_subprocess(monkeypatch)
    assert runner.main(["--lf", "--no-cov"], root=tmp_path) == 0
    assert executed == ["tests/b"]


def test_finalize_coverage_handles_no_cov_layers_and_missing_data(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    cov_dir = tmp_path / ".module-coverage"
    cov_dir.mkdir()
    layers = {
        True: runner.Layer("a", ("tests/a",), (), coverage=True),
        False: runner.Layer("indep", ("tests/indep",), (), coverage=False),
    }

    def finalize(*, with_cov: bool) -> tuple[int, dict[str, Any]]:
        result = runner.LayerResult(
            layers[with_cov],
            runner.LayerStatus.PASS,
            0,
            0.1,
            collected_coverage=with_cov,
        )
        return runner.finalize_coverage(
            cov_dir,
            [result],
            partial=False,
            isolated_cov=False,
            is_sliced=not with_cov,
            root=tmp_path,
        )

    assert finalize(with_cov=False) == (0, {})
    code_missing, _ = finalize(with_cov=True)
    assert code_missing == 1
    assert "Missing coverage data" in capsys.readouterr().err


def test_run_layer_strips_inherited_pytest_env(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _make_repo(tmp_path)
    cfg = runner.load_config(tmp_path)
    monkeypatch.setenv("PYTEST_ADDOPTS", "--collect-only")
    monkeypatch.setenv("PYTEST_PLUGINS", "bad_plugin")
    seen_env: dict[str, str] = {}
    _fake_subprocess(monkeypatch, seen_env=seen_env)
    res = runner.run_layer(
        cfg.layers[0],
        cfg,
        use_cov=True,
        scope_to_layer_sources=True,
        options=runner.PytestOptions(receptor="llm"),
        root=tmp_path,
    )

    assert res.status == runner.LayerStatus.PASS
    assert "PYTEST_ADDOPTS" not in seen_env
    assert "PYTEST_PLUGINS" not in seen_env
    assert Path(seen_env["COVERAGE_FILE"]).name == ".coverage.a"
