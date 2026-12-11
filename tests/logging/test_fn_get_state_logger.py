"""Tests for the fresh per-name `get_state_logger` fetch."""

import logging
import threading

import pytest

from statelog.logging import (
    StateLoggerConfig,
    StateLoggerFork,
    StateLoggerRoot,
    get_state_logger,
)
from statelog.series_library import SeriesId, coerce_series_id

from ._records import unique_logger_name


def test_fetch_returns_fresh_wrappers_sharing_library():
    name = unique_logger_name("fresh")
    first = get_state_logger(name)
    second = get_state_logger(name)
    assert first is not second
    assert isinstance(first, StateLoggerRoot)
    assert isinstance(second, StateLoggerRoot)
    assert first.library is second.library

    assert get_state_logger(None).library is get_state_logger("").library
    assert get_state_logger("").library is get_state_logger("root").library
    assert (
        first.library is not get_state_logger(unique_logger_name("d")).library
    )


def test_fetch_configuration_is_per_call():
    name = unique_logger_name("per-call-config")
    configured = get_state_logger(name, entry="custom_states")
    default = get_state_logger(name)
    assert configured is not default
    assert (configured.config.name, configured.config.entry) == (
        name,
        "custom_states",
    )
    assert (default.config.name, default.config.entry) == (name, "states_ext")
    assert configured.library is default.library


def test_fetch_series_id_and_constructor_share_library():
    name = unique_logger_name("fork-fetch")
    root = get_state_logger(name)
    fork = get_state_logger(name, series_id="loss")
    instance = StateLoggerFork(StateLoggerConfig(name=name, series_id="loss"))
    assert isinstance(fork, StateLoggerFork)
    assert isinstance(instance, StateLoggerFork)
    assert fork.series_id == coerce_series_id("loss")
    assert fork.library is root.library is instance.library


@pytest.mark.parametrize(
    ("series_id", "expected"),
    [
        pytest.param(None, StateLoggerRoot, id="root"),
        pytest.param("loss", StateLoggerFork, id="fork"),
        pytest.param(
            ("loss", {"phase": "train"}), StateLoggerFork, id="tagged-fork"
        ),
    ],
)
def test_fetch_accepts_a_config_value(series_id, expected):
    name = unique_logger_name("config-argument")
    conf = StateLoggerConfig(name=name, series_id=series_id)
    logger = get_state_logger(conf)
    assert type(logger) is expected
    assert (logger.config.name, logger.config.series_id) == (
        name,
        conf.series_id,
    )
    if series_id is not None:
        assert isinstance(logger.config.series_id, SeriesId)


@pytest.mark.parametrize(
    ("args", "kwargs", "match"),
    [
        pytest.param((3,), {}, None, id="int"),
        pytest.param((["train"],), {}, None, id="list"),
        pytest.param(
            (logging.getLogger("logger-instance"),),
            {},
            "Expected a name or StateLoggerConfig, but got 'Logger'",
            id="logger-instance",
        ),
        pytest.param(("bad",), {"merge_extra": True}, None, id="merge-extra"),
        pytest.param(("bad",), {"extra": {}}, None, id="extra"),
        pytest.param(
            (StateLoggerConfig(name="ov"),),
            {"series_id": "loss"},
            "does not accept overrides",
            id="override-series-id",
        ),
        pytest.param(
            (StateLoggerConfig(name="ov"),),
            {"entry": "custom_states"},
            "does not accept overrides",
            id="override-entry",
        ),
    ],
)
def test_fetch_raises_typeerror(args, kwargs, match):
    with pytest.raises(TypeError, match=match):
        get_state_logger(*args, **kwargs)


def test_concurrent_fetches_share_one_library():
    name = unique_logger_name("concurrent-fetch")
    barrier = threading.Barrier(8)
    fetched: list[StateLoggerRoot] = []
    lock = threading.Lock()

    def fetch() -> None:
        barrier.wait()
        logger = get_state_logger(name)
        with lock:
            fetched.append(logger)

    threads = [threading.Thread(target=fetch) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert len(fetched) == 8
    assert all(logger.library is fetched[0].library for logger in fetched)
