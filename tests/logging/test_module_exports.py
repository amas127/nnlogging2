"""The logging package's export surface and the record-channel contract."""

import ast
import importlib.util
from pathlib import Path

import statelog
import statelog.logging as lg


def test_package_all_is_exact_and_resolvable():
    assert set(lg.__all__) == {
        "WILDCARD",
        "AnsiStreamHandler",
        "BuiltinLevelPalette",
        "LevelPalette",
        "SeriesId",
        "SeriesRecord",
        "StateFormatter",
        "StateLogger",
        "StateLoggerConfig",
        "StateLoggerFork",
        "StateLoggerRoot",
        "StateRecord",
        "Style",
        "default_palette",
        "get_state_logger",
    }
    for name in lg.__all__:
        assert hasattr(lg, name), name


def _parse_stub_all(stub_path: Path) -> list[str]:
    tree = ast.parse(stub_path.read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
            isinstance(t, ast.Name) and t.id == "__all__" for t in node.targets
        ):
            return ast.literal_eval(node.value)
    raise AssertionError(f"__all__ not found in {stub_path}")


def test_package_stubs_match_runtime_all():
    src_root = Path(statelog.__file__).parent
    root_stub = src_root / "__init__.pyi"
    logging_stub = src_root / "logging" / "__init__.pyi"

    assert root_stub.is_file()
    assert logging_stub.is_file()
    assert _parse_stub_all(root_stub) == statelog.__all__
    assert _parse_stub_all(logging_stub) == lg.__all__


def test_top_level_exports_are_exact_and_resolvable():
    assert set(statelog.__all__) == {
        "NOTAG",
        "WILDCARD",
        "AnsiStreamHandler",
        "SeriesId",
        "StateFormatter",
        "StateLogger",
        "StateLoggerConfig",
        "StateLoggerFork",
        "StateLoggerRoot",
        "get_state_logger",
    }
    for name in statelog.__all__:
        assert hasattr(statelog, name), name


def test_record_channel_defaults_agree():
    assert lg.StateLoggerConfig().entry == "states_ext"
    assert lg.StateFormatter()._entry == "states_ext"


def test_legacy_modules_and_names_are_gone():
    assert importlib.util.find_spec("statelog._logging") is None
    assert importlib.util.find_spec("statelog._state_logger") is None

    for name in (
        "MetricLogger",
        "get_metric_logger",
        "ContextedStateLogger",
        "TaggedStateLogger",
    ):
        assert not hasattr(statelog, name), name

    for name in (
        "tagged",
        "contexted",
        "states",
        "extra_key",
        "context_key",
        "series_factory",
    ):
        assert not hasattr(lg.StateLogger, name), name


def test_wildcard_and_series_id_are_importable_from_the_package_root():
    from statelog import WILDCARD, SeriesId

    assert WILDCARD is lg.WILDCARD
    assert SeriesId is lg.SeriesId


def test_helpers_import_used_by_preview():
    from statelog import helpers as hp

    assert hp.to_levelno("INFO") == 20
