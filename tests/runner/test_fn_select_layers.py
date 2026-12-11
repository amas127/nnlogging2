"""Tests for ``scripts.test.select_layers``."""

from __future__ import annotations

from pathlib import Path

import pytest

from scripts.test import Layer, RunnerConfig, select_layers

_ORDER = [
    "helpers",
    "stateful_series",
    "series_library",
    "logging",
    "root",
    "runner",
]
_CHAIN = ["helpers", "stateful_series", "series_library", "logging"]


def _sample_config(tmp_path: Path) -> RunnerConfig:
    layers = tuple(
        Layer(
            name,
            (f"tests/{name}",),
            (_CHAIN[_CHAIN.index(name) - 1],) if name in _CHAIN[1:] else (),
            coverage=name in _CHAIN,
        )
        for name in _ORDER
    )
    return RunnerConfig(
        layers=layers,
        ancestors={
            name: frozenset(_CHAIN[: _CHAIN.index(name)])
            if name in _CHAIN
            else frozenset()
            for name in _ORDER
        },
        descendants={
            name: frozenset(_CHAIN[_CHAIN.index(name) + 1 :])
            if name in _CHAIN
            else frozenset()
            for name in _ORDER
        },
        coverage_dir=tmp_path / ".module-coverage",
    )


@pytest.mark.parametrize(
    ("sel", "expected", "expected_sliced"),
    [
        pytest.param({}, _ORDER, False, id="default-returns-all-unsliced"),
        pytest.param(
            {"layers": ["logging", "helpers"]},
            ["helpers", "logging"],
            True,
            id="repeated-layer-preserves-topo-order",
        ),
        pytest.param(
            {"layers": ["root,helpers"]},
            ["helpers", "root"],
            True,
            id="comma-separated-layers",
        ),
        pytest.param(
            {"up_to_layers": ["series_library"]},
            _CHAIN[:3],
            True,
            id="up-to-transitive-ancestors",
        ),
        pytest.param(
            {"from_layers": ["stateful_series"]},
            _CHAIN[1:],
            True,
            id="from-transitive-descendants",
        ),
        pytest.param(
            {
                "from_layers": ["stateful_series"],
                "up_to_layers": ["series_library"],
            },
            _CHAIN[1:3],
            True,
            id="from-and-up-to-intersection",
        ),
        pytest.param(
            {"layers": ["runner"], "up_to_layers": ["stateful_series"]},
            ["helpers", "stateful_series", "runner"],
            True,
            id="layer-combined-with-up-to",
        ),
        pytest.param(
            {"layers": [",".join(_ORDER)]},
            _ORDER,
            False,
            id="all-layers-explicit-not-sliced",
        ),
    ],
)
def test_select_layers_variants(
    tmp_path: Path,
    sel: dict[str, list[str]],
    expected: list[str],
    *,
    expected_sliced: bool,
) -> None:
    selected, is_sliced = select_layers(_sample_config(tmp_path), **sel)

    assert [layer.name for layer in selected] == expected
    assert is_sliced is expected_sliced


@pytest.mark.parametrize(
    ("sel", "match"),
    [
        pytest.param(
            {"layers": ["nonexistent"]},
            "unknown layer 'nonexistent'",
            id="unknown-layer",
        ),
        pytest.param(
            {"layers": ["helpers,"]}, "empty layer name", id="trailing-comma"
        ),
        pytest.param({"layers": [""]}, "empty layer name", id="empty-token"),
        pytest.param(
            {"from_layers": ["logging"], "up_to_layers": ["helpers"]},
            "empty layer slice",
            id="empty-from-up-to-intersection",
        ),
    ],
)
def test_select_layers_raises_system_exit(
    tmp_path: Path, sel: dict[str, list[str]], match: str
) -> None:
    with pytest.raises(SystemExit, match=match):
        select_layers(_sample_config(tmp_path), **sel)
