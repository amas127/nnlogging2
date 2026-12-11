"""Tests for ``scripts.test.load_config``."""

from __future__ import annotations

from pathlib import Path

import pytest

from scripts.test import load_config

from ._toml import HEADER, layer

_T = HEADER


def _layer(name: str, *lines: str, path: str = "tests/a") -> str:
    return layer(name, *lines, path=path)


def _write(root: Path, text: str | None, ini: str | None = None) -> None:
    if text is not None:
        (root / "pyproject.toml").write_text(text, encoding="utf-8")
    for name in "abcd":
        (root / "tests" / name).mkdir(parents=True, exist_ok=True)
    if ini is not None:
        (root / "pytest.ini").write_text(ini, encoding="utf-8")


def test_load_config_orders_dag_and_computes_relations(tmp_path: Path) -> None:
    text = (
        _T
        + 'coverage-dir = ".cov-out"\ncoverage-sources = ["src/pkg"]\n'
        + "coverage-branch = false\n"
        + _layer(
            "top",
            'depends-on = ["mid"]',
            'sources = ["pkg.top"]',
            path="tests/c",
        )
        + _layer(
            "mid",
            'depends-on = ["base"]',
            'sources = ["pkg.mid"]',
            path="tests/b",
        )
        + _layer("base", "depends-on = []", 'sources = ["pkg.base"]')
        + _layer("docs", "coverage = false", path="tests/d")
    )
    ini = "[pytest]\ntestpaths = tests/a tests/b tests/c tests/d\n"
    _write(tmp_path, text, ini)

    cfg = load_config(tmp_path)

    assert [lay.name for lay in cfg.layers] == ["base", "mid", "top", "docs"]
    assert cfg.coverage_dir == (tmp_path / ".cov-out").resolve()
    assert cfg.coverage_sources == ("src/pkg",)
    assert cfg.coverage_branch is False
    assert cfg.ancestors == {
        "base": frozenset(),
        "mid": frozenset({"base"}),
        "top": frozenset({"base", "mid"}),
        "docs": frozenset(),
    }
    assert cfg.descendants == {
        "base": frozenset({"mid", "top"}),
        "mid": frozenset({"top"}),
        "top": frozenset(),
        "docs": frozenset(),
    }
    assert cfg.layers[0].sources == ("pkg.base",)
    assert cfg.layers[3].coverage is False


@pytest.mark.parametrize(
    ("text", "ini", "match"),
    [
        pytest.param(None, None, "missing", id="missing-pyproject"),
        pytest.param(
            "[project]\nname = 'x'\n",
            None,
            "missing \\[tool\\.statelog\\.test-layers\\]",
            id="missing-test-layers-table",
        ),
        pytest.param(
            _T + "bogus = 1\n" + _layer("a"),
            None,
            "unknown key",
            id="unknown-top-level-key",
        ),
        pytest.param(
            _T + "layer = []\n",
            None,
            "define at least one",
            id="empty-layer-list",
        ),
        pytest.param(
            _T + 'layer = ["not-a-table"]\n',
            None,
            "must be a TOML table",
            id="non-table-layer",
        ),
        pytest.param(
            _T + _layer("bad/name"),
            None,
            "needs a 'name'",
            id="invalid-layer-name",
        ),
        pytest.param(
            _T + _layer("dup") + _layer("dup", path="tests/b"),
            None,
            "must be unique",
            id="duplicate-layer-names",
        ),
        pytest.param(
            _T + _layer("a", "extra = true"),
            None,
            "unknown key",
            id="unknown-layer-key",
        ),
        pytest.param(
            _T
            + '[[tool.statelog.test-layers.layer]]\nname = "a"\npaths = []\n',
            None,
            "non-empty 'paths'",
            id="empty-paths",
        ),
        pytest.param(
            _T + _layer("a", path="tests/missing"),
            None,
            "missing path",
            id="missing-path-on-disk",
        ),
        pytest.param(
            _T + _layer("a", 'depends-on = ["ghost"]'),
            None,
            "unknown layer",
            id="unknown-dependency",
        ),
        pytest.param(
            _T
            + _layer("a", 'depends-on = ["b"]')
            + _layer("b", 'depends-on = ["a"]', path="tests/b"),
            None,
            "dependency cycle",
            id="dependency-cycle",
        ),
        pytest.param(
            _T + _layer("a", "coverage = false", 'sources = ["pkg.a"]'),
            None,
            "while coverage is false",
            id="sources-with-coverage-false",
        ),
        pytest.param(
            _T + 'coverage-dir = "../outside"\n' + _layer("a"),
            None,
            "stay inside the repository",
            id="coverage-dir-outside-root",
        ),
        pytest.param(
            _T + _layer("a"),
            "[pytest]\ntestpaths = tests/a tests/other\n",
            "testpaths differ",
            id="pytest-ini-testpaths-mismatch",
        ),
    ],
)
def test_load_config_raises_system_exit(
    tmp_path: Path, text: str | None, ini: str | None, match: str
) -> None:
    _write(tmp_path, text, ini=ini)

    with pytest.raises(SystemExit, match=match):
        load_config(tmp_path)
