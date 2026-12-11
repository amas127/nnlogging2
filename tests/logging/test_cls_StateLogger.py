"""Tests for the `StateLogger` adapter base: dispatch, views, caller."""

import copy
import logging
import sys
from collections import ChainMap, UserDict
from collections.abc import MutableMapping
from functools import partial
from pathlib import Path
from types import MappingProxyType

import pytest

from statelog.logging import (
    StateLogger,
    StateLoggerConfig,
    StateLoggerFork,
    StateLoggerRoot,
)
from statelog.series_library import coerce_series_id

from ._records import (
    OMITTED,
    RecordingHandler,
    capture,
    make_root,
    marked_line,
    unique_logger_name,
)

_MARK = partial(marked_line, sys.modules[__name__])


def _root(*, router=OMITTED):
    if router is OMITTED:
        return make_root("adapter")
    return make_root("adapter", router=router)


class _DictBackedMapping(MutableMapping[str, object]):
    def __init__(self, data=None) -> None:
        self._data = dict(data or {})

    def __getitem__(self, key):
        return self._data[key]

    def __setitem__(self, key, value):
        self._data[key] = value

    def __delitem__(self, key):
        del self._data[key]

    def __iter__(self):
        return iter(self._data)

    def __len__(self):
        return len(self._data)


def test_state_logger_is_an_abstract_base():
    assert StateLogger.__abstractmethods__ == frozenset({"_get_series_id"})
    root = _root()
    fork = root.bound("loss")
    assert isinstance(root, StateLogger)
    assert isinstance(fork, StateLogger)
    assert root.series_id is None
    assert fork.series_id == coerce_series_id("loss")

    with pytest.raises(AttributeError, match="series_id"):
        root.series_id = None  # type: ignore[misc]
    with pytest.raises(AttributeError, match="library"):
        root.library = root.library  # type: ignore[misc]

    with pytest.raises(TypeError, match="abstract"):
        StateLogger(root.config)  # type: ignore[abstract]

    class Incomplete(StateLogger):
        pass

    with pytest.raises(TypeError, match="abstract"):
        Incomplete(root.config)  # type: ignore[abstract]

    class Custom(StateLogger):
        def _get_series_id(self):
            return None

    custom = Custom(root.config)
    assert isinstance(custom, StateLogger)
    assert custom.series_id is None


@pytest.mark.parametrize(
    "cls", [StateLoggerRoot, StateLoggerFork], ids=("root", "fork")
)
def test_constructor_raises_typeerror_for_a_non_config_argument(cls):
    with pytest.raises(TypeError, match="StateLoggerConfig"):
        cls("train")  # type: ignore


@pytest.mark.parametrize(
    ("cls", "kwargs", "match"),
    [
        pytest.param(
            StateLoggerRoot, {"series_id": "loss"}, "StateLoggerRoot", id="root"
        ),
        pytest.param(StateLoggerFork, {}, "StateLoggerFork", id="fork"),
    ],
)
def test_subclass_constructor_raises_valueerror_for_mismatched_series_id(
    cls, kwargs, match
):
    with pytest.raises(ValueError, match=match):
        cls(StateLoggerConfig(name=unique_logger_name(match), **kwargs))


def test_bound_and_root_do_not_mutate_the_receiver():
    root = _root()
    tagged = coerce_series_id(("loss", {"phase": "train"}))
    fork = root.bound(("loss", {"phase": "train"}))
    assert root.config.series_id is None
    assert fork.config.series_id == tagged and fork.library is root.library

    back = fork.root()
    assert back.config.series_id is None and back.library is root.library
    assert fork.config.series_id == tagged and back.logger is root.logger


@pytest.mark.parametrize(
    "copier", [copy.copy, copy.deepcopy], ids=("copy", "deepcopy")
)
@pytest.mark.parametrize("shape", ["root", "fork"])
def test_copy_returns_the_same_adapter_and_shares_state(copier, shape):
    root = _root()
    records = capture(root)
    original = (
        root if shape == "root" else root.bound(("loss", {"phase": "train"}))
    )

    clone = copier(original)

    assert clone is original
    assert clone.config == original.config
    assert clone.logger is original.logger and clone.library is original.library
    if shape == "root":
        assert isinstance(clone, StateLoggerRoot)
        clone.update("loss", 1.5)
        clone.log_state(logging.INFO, [("loss", ["last"])])
    else:
        assert isinstance(clone, StateLoggerFork)
        clone.update(1.5)
        clone.log_state(logging.INFO, ["last"])
    sid = coerce_series_id(
        "loss" if shape == "root" else ("loss", {"phase": "train"})
    )
    assert records.last_state().states[sid] == ({"last": 1.5}, None)


def test_inherited_adapter_extra_is_inert_and_process_is_identity():
    logger = _root()
    logger.extra = {"run": 1}
    records = capture(logger)
    logger.info("plain")
    assert not hasattr(records.last, "run")

    kwargs = {"extra": {"run": 1}}
    msg, processed = logger.process("plain", kwargs)
    assert msg == "plain" and processed is kwargs


@pytest.mark.parametrize(
    ("method_name", "levelno"),
    [
        pytest.param("debug", logging.DEBUG, id="debug"),
        pytest.param("info", logging.INFO, id="info"),
        pytest.param("warning", logging.WARNING, id="warning"),
        pytest.param("error", logging.ERROR, id="error"),
        pytest.param("critical", logging.CRITICAL, id="critical"),
    ],
)
def test_level_methods_emit_the_expected_record(method_name, levelno):
    logger = _root()
    records = capture(logger)
    getattr(logger, method_name)("event %s", 1)
    assert records.last.levelno == levelno
    assert records.last.getMessage() == "event 1"


def test_level_gate_exception_and_log_method():
    logger = _root()
    records = capture(logger)
    logger.level = logging.WARNING

    logger.debug("hidden")
    logger.info("hidden")
    logger.warning("shown")
    logger.error("shown")
    logger.critical("shown")
    assert [r.getMessage() for r in records.records] == ["shown"] * 3

    for lvl in (logging.WARNING, "WARNING"):
        logger.log(lvl, "event")
        assert (records.last.levelno, records.last.getMessage()) == (
            logging.WARNING,
            "event",
        )

    try:
        raise ValueError("boom")
    except ValueError:
        logger.exception("failed")
    rec = records.last
    assert rec.levelno == logging.ERROR and isinstance(rec.exc_info, tuple)
    assert rec.exc_info[0] is ValueError and str(rec.exc_info[1]) == "boom"


def test_level_and_propagate_forwarding():
    logger = _root()
    assert logger.level == logger.logger.level
    assert logger.propagate == logger.logger.propagate

    logger.level = "DEBUG"
    assert logger.logger.level == logging.DEBUG
    with pytest.raises(TypeError):
        logger.level = 3.7  # type: ignore[assignment]
    with pytest.raises(TypeError):
        logger.setLevel(3.7)  # type: ignore[arg-type]
    assert logger.logger.level == logging.DEBUG

    parent = logger.logger.parent
    assert parent is not None
    handler = RecordingHandler()
    old_level = parent.level
    parent.addHandler(handler)
    parent.setLevel(1)
    try:
        logger.propagate = True
        assert logger.logger.propagate is True
        logger.info("propagated")
        assert len(handler.records) == 1
        logger.propagate = False
        assert not logger.logger.propagate
        logger.info("blocked")
        assert len(handler.records) == 1
    finally:
        parent.removeHandler(handler)
        parent.setLevel(old_level)


def test_handler_and_filter_forwarding_and_readonly_filters():
    logger = _root()
    handler = logging.NullHandler()
    fltr = logging.Filter("tests.logging")

    logger.addHandler(handler)
    logger.addFilter(fltr)
    assert handler in logger.logger.handlers
    snapshot = logger.filters
    assert isinstance(snapshot, tuple) and snapshot == (fltr,)

    with pytest.raises(AttributeError):
        snapshot.append(fltr)  # type: ignore[attr-defined]
    with pytest.raises(AttributeError, match="addFilter"):
        logger.filters = ()  # type: ignore[read-only]

    logger.removeHandler(handler)
    logger.removeFilter(fltr)
    assert handler not in logger.logger.handlers
    assert logger.filters == ()


@pytest.mark.parametrize(
    ("call_extra", "expected"),
    [
        pytest.param(OMITTED, None, id="no-call-extra"),
        pytest.param(None, None, id="explicit-none"),
        pytest.param({"run": 2}, 2, id="call-extra"),
        pytest.param({"phase": "train"}, None, id="different-key"),
    ],
)
def test_plain_and_state_logging_pass_call_site_extra(call_extra, expected):
    logger = _root()
    records = capture(logger)
    logger.update("loss", 1.0)

    if call_extra is OMITTED:
        logger.info("plain")
        logger.log_state(logging.INFO, [("loss", ["last"])])
    else:
        logger.info("plain", extra=call_extra)
        logger.log_state(logging.INFO, [("loss", ["last"])], extra=call_extra)

    for rec in records.records:
        if expected is None:
            assert not hasattr(rec, "run")
        else:
            assert rec.__dict__["run"] == expected
    assert set(records.last_state().states) == {coerce_series_id("loss")}


def test_log_state_writes_the_configured_entry_channel():
    logger = make_root("custom-entry", entry="custom_states")
    records = capture(logger)
    logger.update("loss", 1.0)
    logger.log_state(logging.INFO, [("loss", ["last"])])
    assert not hasattr(records.last, "states_ext")
    assert set(records.last_state("custom_states").states) == {
        coerce_series_id("loss")
    }


@pytest.mark.parametrize(
    ("call_kwargs", "expected"),
    [
        pytest.param({}, None, id="omitted"),
        pytest.param({"style": None}, None, id="explicit-none"),
        pytest.param({"style": "{"}, "{", id="brace"),
    ],
)
def test_log_state_carries_the_style_keyword(call_kwargs, expected):
    logger = _root()
    records = capture(logger)
    logger.update("loss", 1.0)
    logger.log_state(logging.INFO, [("loss", ["last"])], **call_kwargs)
    assert records.last_state().style == expected


@pytest.mark.parametrize(
    "style",
    [
        pytest.param("!", id="unknown"),
        pytest.param("{x}", id="brace-text"),
        pytest.param(3, id="non-string"),
    ],
)
def test_log_state_raises_valueerror_for_unknown_style(style):
    logger = _root()
    records = capture(logger)
    logger.update("loss", 1.0)
    logger.logger.setLevel(logging.WARNING)
    with pytest.raises(ValueError, match="unknown style"):
        logger.log_state(logging.DEBUG, [("loss", ["last"])], style=style)
    assert records.records == []
    assert logger.export_series("loss") == (1.0,)


@pytest.mark.parametrize(
    ("entry", "match"),
    [
        pytest.param("", "attribute name", id="empty"),
        pytest.param("message", "reserved", id="reserved"),
        pytest.param(3, "attribute name", id="non-string"),
        pytest.param("states ext", "attribute name", id="space"),
        pytest.param("1states", "attribute name", id="leading-digit"),
    ],
)
def test_entry_assignment_raises_valueerror(entry, match):
    logger = _root()
    logger.entry = "custom_states"
    with pytest.raises(ValueError, match=match):
        logger.entry = entry  # type: ignore[assignment]
    assert logger.entry == "custom_states"
    assert logger.config.entry == "custom_states"


def _emit_from_inner(logger, /):
    logger.update("loss", 1.0)
    logger.info("plain")  # MARK: plain
    logger.log_state(logging.INFO, [("loss", ["last"])])  # MARK: log-state
    logger.info("stacked", stacklevel=2)  # MARK: stacked-info
    logger.log_state(
        logging.INFO, [("loss", ["last"])], stacklevel=2
    )  # MARK: stacked-log-state


def test_log_state_records_the_caller_location():
    logger = _root()
    records = capture(logger)
    _emit_from_inner(logger)  # MARK: invoke

    mark = _MARK
    expected = [
        mark("plain"),
        mark("log-state"),
        mark("invoke"),
        mark("invoke"),
    ]
    assert [r.lineno for r in records.records] == expected
    assert {Path(r.pathname).resolve() for r in records.records} == {
        Path(__file__).resolve()
    }
    assert [r.funcName for r in records.records] == [
        "_emit_from_inner",
        "_emit_from_inner",
        "test_log_state_records_the_caller_location",
        "test_log_state_records_the_caller_location",
    ]


@pytest.mark.parametrize(
    "gate",
    [
        pytest.param(logging.INFO, id="above-gate"),
        pytest.param(logging.WARNING, id="below-gate"),
    ],
)
def test_log_state_raises_typeerror_for_non_mapping_extra(gate):
    logger = _root()
    logger.setLevel(gate)
    logger.update("loss", 1.0)
    records = capture(logger)
    with pytest.raises(TypeError, match="Mapping"):
        logger.log_state(logging.INFO, [("loss", ["last"])], extra=[])
    assert records.records == []
    assert logger.export_series("loss") == (1.0,)


@pytest.mark.parametrize(
    "gate",
    [
        pytest.param(logging.INFO, id="above-gate"),
        pytest.param(logging.WARNING, id="below-gate"),
    ],
)
def test_log_state_raises_keyerror_for_entry_collision(gate):
    logger = _root()
    logger.setLevel(gate)
    logger.update("loss", 1.0)
    records = capture(logger)
    with pytest.raises(KeyError, match=logger.entry):
        logger.log_state(
            logging.INFO, [("loss", ["last"])], extra={logger.entry: {}}
        )
    assert records.records == []
    assert logger.export_series("loss") == (1.0,)


@pytest.mark.parametrize(
    "make_extra",
    [
        pytest.param(dict, id="dict"),
        pytest.param(UserDict, id="userdict"),
        pytest.param(lambda d: ChainMap(dict(d)), id="chainmap"),
        pytest.param(MappingProxyType, id="mapping-proxy"),
        pytest.param(_DictBackedMapping, id="custom-mutable-mapping"),
    ],
)
def test_log_state_isolates_call_site_extra_mapping(make_extra):
    logger = _root()
    logger.setLevel(logging.INFO)
    records = capture(logger)
    logger.update("loss", 1.0)
    caller_extra = make_extra({"run": 1})

    logger.log_state(logging.INFO, [("loss", ["last"])], extra=caller_extra)

    assert dict(caller_extra) == {"run": 1}
    if isinstance(caller_extra, _DictBackedMapping):
        assert caller_extra._data == {"run": 1}
    assert records.last.__dict__["run"] == 1
    assert set(records.last_state().states) == {coerce_series_id("loss")}
