"""Tests for the untagged root logger value."""

import logging

import numpy as np
import pytest

from statelog import WILDCARD
from statelog.series_library import coerce_series_id
from statelog.stateful_series import BuiltinDataRouter, WindowedFloatingSeries

from ._records import CountingRouter, capture, make_root


@pytest.mark.parametrize(
    ("router", "values", "expected"),
    [
        pytest.param(None, (1.5, np.float32(2.5)), (1.5, 2.5), id="scalar-f32"),
        pytest.param(
            BuiltinDataRouter(maxsize=2),
            (1.0, 2.0, 3.0),
            (2.0, 3.0),
            id="custom-maxsize-2",
        ),
        pytest.param(
            None,
            tuple(float(i) for i in range(20)),
            tuple(float(i) for i in range(4, 20)),
            id="default-maxsize-16",
        ),
    ],
)
def test_update_appends_and_bounds_window(router, values, expected):
    logger = make_root(
        "update", **({} if router is None else {"router": router})
    )
    for v in values:
        logger.update("loss", v)
    assert logger.export_series("loss") == expected


@pytest.mark.parametrize(
    ("data", "match"),
    [
        pytest.param("2.5", "float coercible", id="numeric-string"),
        pytest.param("abc", None, id="string"),
        pytest.param({"a": 1}, None, id="mapping"),
        pytest.param([1.0, 2.0], None, id="list"),
        pytest.param((3.0, 4.0), None, id="tuple"),
    ],
)
def test_update_raises_typeerror_for_non_float_coercible_data(data, match):
    logger = make_root("bad-update")
    with pytest.raises(TypeError, match=match):
        logger.update("loss", data)


def test_update_resolves_the_provider_from_the_coerced_datum():
    seen: list[float] = []

    class _StringRouter:
        def coerce_data(self, data: str, /) -> float:
            return float(data)

        def get_factory(self, data: float, /) -> type[WindowedFloatingSeries]:
            seen.append(data)
            return WindowedFloatingSeries

    logger = make_root("coerced-route", router=_StringRouter())
    logger.update("loss", "2.5")
    assert seen == [2.5]
    assert logger.export_series("loss") == (2.5,)


def test_a_hostile_name_subclass_splits_into_two_cells():
    # ADR-0005: a subclass that changes __hash__ is the caller's defect.
    class HostileName(str):
        __hash__ = object.__hash__

    logger = make_root("hostile-name")
    logger.update(HostileName("loss"), 1.0)
    logger.update("loss", 2.0)

    snapshot = logger.export_series()
    assert len(snapshot) == 2
    assert len({repr(key) for key in snapshot}) == 1
    assert logger.export_series("loss") == (2.0,)
    assert logger.export_series(HostileName("loss")) is None


def test_nested_specs_groups_and_unions_labels():
    logger = make_root("nested-specs")
    sid = coerce_series_id("loss")

    labels, fmt = logger._to_specs([  # type: ignore[missing-attribute]
        ("loss", ["mean", "last"], "[%(last).2f]"),
        ("loss", ["last", "max"], "[%(last).2f]"),
    ])[sid]
    assert set(labels) == {"mean", "last", "max"}
    assert fmt == "[%(last).2f]"

    with pytest.raises(TypeError, match="conflict series formats"):
        logger._to_specs([  # type: ignore[missing-attribute]
            ("loss", ["last"], "A"),
            ("loss", ["mean"], "B"),
        ])


@pytest.mark.parametrize(
    ("spec", "expected_states", "expected_fmt"),
    [
        pytest.param(("loss", ["last"]), {"last": 2.0}, None, id="two-tuple"),
        pytest.param(
            ("loss", ("last",)), {"last": 2.0}, None, id="tuple-labels"
        ),
        pytest.param(
            ("loss", ["mean", "last"], "[%(last).2f]"),
            {"mean": 2.0, "last": 2.0},
            "[%(last).2f]",
            id="three-tuple",
        ),
        pytest.param(
            ("loss", ["last"], None), {"last": 2.0}, None, id="explicit-none"
        ),
    ],
)
def test_log_state_records_states_and_format(
    spec, expected_states, expected_fmt
):
    logger = make_root("spec-forms")
    records = capture(logger)
    logger.update("loss", 2.0)

    logger.log_state(logging.INFO, [spec])

    sid = coerce_series_id("loss")
    assert set(records.last_state().states) == {sid}
    assert records.last_state().states[sid] == (expected_states, expected_fmt)


def test_log_state_reads_only_the_named_series():
    logger = make_root("named-series")
    records = capture(logger)
    logger.update("loss", 1.0)
    logger.update("acc", 2.0)
    before = logger.export_series()

    logger.log_state(logging.INFO, [("loss", ["last"])])

    assert set(records.last_state().states) == {coerce_series_id("loss")}
    assert logger.export_series() == before


@pytest.mark.parametrize(
    ("specs", "expected"),
    [
        pytest.param([], None, id="empty-list"),
        pytest.param((), None, id="empty-tuple"),
        pytest.param(
            (("loss", ["last"]), ("loss", ["mean"], "[%(mean).2f]")),
            ({"last": 2.0, "mean": 2.0}, "[%(mean).2f]"),
            id="tuple-container",
        ),
        pytest.param(
            {("loss", ("last",))}, ({"last": 2.0}, None), id="set-container"
        ),
        pytest.param(
            frozenset({("loss", ("last",))}),
            ({"last": 2.0}, None),
            id="frozenset-container",
        ),
    ],
)
def test_log_state_accepts_collection_spec_containers(specs, expected):
    logger = make_root("containers")
    records = capture(logger)
    logger.update("loss", 2.0)

    logger.log_state(logging.INFO, specs)

    if expected is None:
        assert records.last_state().states == {}
    else:
        assert records.last_state().states[coerce_series_id("loss")] == expected


def test_log_state_below_level_gate_behavior():
    logger = make_root("level-gate")
    records = capture(logger)
    logger.update("loss", 1.0)
    logger.logger.setLevel(logging.WARNING)

    logger.log_state(logging.DEBUG, [("loss", ["not-a-state"])])
    assert records.records == []
    assert logger.export_series("loss") == (1.0,)

    with pytest.raises(ValueError, match="call update"):
        logger.log_state(logging.DEBUG, [("absent", ["last"])])
    with pytest.raises(TypeError, match="raw specs"):
        logger.log_state(logging.DEBUG, ("loss", ["last"]))  # type: ignore[bad-argument-type]
    assert records.records == []


@pytest.mark.parametrize(
    "specs",
    [
        pytest.param("last", id="specs-is-a-string"),
        pytest.param(None, id="specs-is-none"),
        pytest.param(["last"], id="bare-label-entry"),
        pytest.param([("loss", "last")], id="bare-label-in-entry"),
        pytest.param([("loss",)], id="one-tuple-entry"),
        pytest.param([("loss", ["last"], "x", "junk")], id="four-tuple-entry"),
        pytest.param([("loss", [123])], id="non-string-label"),
        pytest.param([("loss", ["last"], 5)], id="non-string-format"),
        pytest.param(
            [("loss", (label for label in ("last",)))], id="generator-labels"
        ),
        pytest.param([123], id="non-sequence-entry"),
        pytest.param({"loss": ["last"]}, id="mapping-container"),
        pytest.param((label for label in ("last",)), id="generator-container"),
    ],
)
def test_log_state_raises_typeerror_for_a_bad_spec_shape(specs):
    logger = make_root("bad-spec")
    capture(logger)
    with pytest.raises(TypeError, match="raw specs"):
        logger.log_state(logging.INFO, specs)
    assert logger.export_series() == {}


def test_read_before_write_raises_and_does_not_materialize():
    router = CountingRouter(maxsize=2)
    logger = make_root("read-first", router=router)
    capture(logger)

    with pytest.raises(ValueError, match="call update"):
        logger.log_state(logging.INFO, [("loss", ["last"])])

    assert router.route_calls == 0
    assert logger.export_series() == {}
    assert logger.export_series("loss") is None

    for value in (1.0, 2.0, 3.0):
        logger.update("loss", value)

    assert router.route_calls == 3
    assert logger.export_series("loss") == (2.0, 3.0)


def test_export_and_drop_series_contract():
    logger = make_root("export-drop")
    logger.update("loss", 1.0)
    logger.update("loss", 2.0)
    logger.update(("acc", {"phase": "train"}), 3.0)
    loss = coerce_series_id("loss")
    acc = coerce_series_id(("acc", {"phase": "train"}))

    snapshot = logger.export_series()
    assert snapshot == {loss: (1.0, 2.0), acc: (3.0,)}
    assert logger.export_series("loss") == (1.0, 2.0)
    assert logger.export_series(acc) == (3.0,)
    assert logger.export_series("absent") is None
    assert logger.export_series() == snapshot

    logger.drop_series("loss")
    assert set(logger.export_series()) == {acc}
    with pytest.raises(KeyError):
        logger.drop_series("loss")

    logger.drop_series(WILDCARD)
    assert logger.export_series() == {}

    logger.update("loss", 4.0)
    assert logger.export_series("loss") == (4.0,)
