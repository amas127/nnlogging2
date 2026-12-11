"""Tests for the immutable logger configuration and its repr."""

import dataclasses
import logging

import pytest

from statelog.logging import StateLoggerConfig
from statelog.logging._config import (
    _RESERVED_LOGRECORD_INSTANCE_ATTRS,
    validate_entry,
)
from statelog.series_library import default_registry
from statelog.stateful_series import default_router


def test_defaults_and_immutability():
    conf = StateLoggerConfig()
    assert conf.name == logging.root.name
    assert conf.series_id is None
    assert conf.registry is default_registry
    assert conf.router is default_router
    assert conf.entry == "states_ext"
    assert not hasattr(conf, "extra")
    assert not hasattr(conf, "merge_extra")
    fields = {f.name for f in dataclasses.fields(conf)}
    assert {"extra", "merge_extra"}.isdisjoint(fields)
    with pytest.raises(dataclasses.FrozenInstanceError):
        conf.name = "train"  # type: ignore


def test_name_accepts_child_and_rejects_logger_instance():
    assert StateLoggerConfig(name="train").name == "train"
    with pytest.raises(TypeError, match="Expected a logger name string"):
        StateLoggerConfig(name=logging.getLogger("train"))  # type: ignore[arg-type]


def test_replace_and_repr():
    conf = StateLoggerConfig(name="train", series_id="loss", entry="states")
    derived = dataclasses.replace(conf, name="eval")
    assert (derived.name, conf.name, derived.entry) == (
        "eval",
        "train",
        "states",
    )
    assert derived.registry is conf.registry and derived.router is conf.router

    text = repr(conf)
    assert "train" in text and "loss" in text and "states" in text
    for hidden in (
        "SeriesLibraryRegistry",
        "BuiltinDataRouter",
        "object at 0x",
    ):
        assert hidden not in text


@pytest.mark.parametrize(
    "entry",
    [
        pytest.param("custom", id="free"),
        pytest.param("_states", id="leading-underscore"),
        pytest.param("states_2", id="trailing-digit"),
        pytest.param("State", id="mixed-case"),
    ],
)
def test_entry_accepts_identifier_values(entry):
    assert StateLoggerConfig(entry=entry).entry == entry


def test_validate_entry_allows_dunder_and_metaclass_names_not_on_logrecord():
    validate_entry("__states__")
    validate_entry("mro")


def test_reserved_instance_table_covers_runtime_logrecord_attributes():
    runtime = set(logging.makeLogRecord({}).__dict__) | {"asctime", "message"}
    assert runtime <= _RESERVED_LOGRECORD_INSTANCE_ATTRS


@pytest.mark.parametrize("entry", sorted(_RESERVED_LOGRECORD_INSTANCE_ATTRS))
def test_reserved_instance_entry_raises_valueerror(entry):
    with pytest.raises(ValueError, match="reserved LogRecord attribute"):
        StateLoggerConfig(entry=entry)


@pytest.mark.parametrize(
    "entry",
    [
        pytest.param("__class__", id="class"),
        pytest.param("__dict__", id="dict"),
        pytest.param("__weakref__", id="weakref"),
        pytest.param("__doc__", id="doc"),
        pytest.param("getMessage", id="method"),
    ],
)
def test_logrecord_class_attributes_raise_valueerror(entry):
    with pytest.raises(ValueError, match="reserved LogRecord attribute"):
        StateLoggerConfig(entry=entry)


@pytest.mark.parametrize(
    "entry",
    [
        pytest.param("", id="empty"),
        pytest.param(None, id="none"),
        pytest.param(0, id="int"),
        pytest.param([], id="list"),
        pytest.param(3.7, id="float"),
        pytest.param("states ext", id="space"),
        pytest.param("states-ext", id="hyphen"),
        pytest.param("states.ext", id="dot"),
        pytest.param("1states", id="leading-digit"),
        pytest.param("states\n", id="trailing-newline"),
        pytest.param("状态", id="non-ascii"),
    ],
)
def test_entry_raises_valueerror_for_invalid_attribute_name(entry):
    with pytest.raises(ValueError, match="attribute name"):
        StateLoggerConfig(entry=entry)  # type: ignore[arg-type]
