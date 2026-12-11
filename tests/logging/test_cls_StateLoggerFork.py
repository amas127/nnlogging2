"""Tests for the series-identity-bound fork logger value."""

import logging

import pytest

from statelog.logging import StateLoggerFork
from statelog.series_library import SeriesId, coerce_series_id

from ._records import capture, make_fork


@pytest.mark.parametrize(
    ("series_id", "expected"),
    [
        pytest.param("loss", coerce_series_id("loss"), id="str"),
        pytest.param(
            ("loss", {"phase": "train"}),
            coerce_series_id(("loss", {"phase": "train"})),
            id="tuple",
        ),
        pytest.param(
            {"name": "loss", "tags": {"phase": "train"}},
            coerce_series_id(("loss", {"phase": "train"})),
            id="mapping",
        ),
    ],
)
def test_series_id_is_a_coerced_seriesid(series_id, expected):
    logger = make_fork(series_id)
    assert isinstance(logger, StateLoggerFork)
    assert isinstance(logger.series_id, SeriesId)
    assert logger.series_id == expected


def test_update_targets_the_bound_identity_only():
    logger = make_fork(("loss", {"phase": "train"}))
    tagged = coerce_series_id(("loss", {"phase": "train"}))
    logger.update(1.0)
    logger.root().update("loss", 2.0)

    assert logger.export_series() == (1.0,)
    assert logger.root().export_series() == {
        tagged: (1.0,),
        coerce_series_id("loss"): (2.0,),
    }


def test_to_specs_uses_bound_series_id_and_deduplicates():
    logger = make_fork("spec-grammar")
    labels, fmt = logger._to_specs(["last", "mean", "last"])[  # type: ignore[missing-attribute]
        logger.series_id
    ]
    assert len(labels) == 2 and set(labels) == {"last", "mean"} and fmt is None


def test_log_state_rejects_a_non_string_format():
    logger = make_fork("bad-format")
    with pytest.raises(TypeError, match="Only accept str for fmt"):
        logger.log_state(logging.INFO, ["last"], fmt=5)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("specs", "kwargs", "expected_labels", "expected_fmt"),
    [
        pytest.param([], {}, set(), None, id="empty-list"),
        pytest.param((), {}, set(), None, id="empty-tuple"),
        pytest.param(["last"], {}, {"last"}, None, id="one-label"),
        pytest.param(
            ["last", "mean"], {}, {"last", "mean"}, None, id="two-labels"
        ),
        pytest.param(
            ["last", "last"], {}, {"last"}, None, id="duplicate-label"
        ),
        pytest.param(
            ["last"],
            {"fmt": "[%(last).2f]"},
            {"last"},
            "[%(last).2f]",
            id="fmt",
        ),
        pytest.param(("last",), {}, {"last"}, None, id="tuple"),
        pytest.param({"last"}, {}, {"last"}, None, id="set"),
        pytest.param(frozenset({"last"}), {}, {"last"}, None, id="frozenset"),
    ],
)
def test_log_state_records_bound_states(
    specs, kwargs, expected_labels, expected_fmt
):
    logger = make_fork(("loss", {"phase": "train"}))
    records = capture(logger)
    logger.update(2.0)

    logger.log_state(logging.INFO, specs, **kwargs)

    if not expected_labels:
        assert records.last_state().states == {}
        return
    assert set(records.last_state().states) == {logger.series_id}
    states, fmt = records.last_state().states[logger.series_id]
    assert set(states) == expected_labels
    assert all(v == 2.0 for v in states.values())
    assert fmt == expected_fmt


def test_log_state_raises_valueerror_for_a_missing_series_below_the_gate():
    logger = make_fork("level-gate-missing")
    records = capture(logger)
    logger.logger.setLevel(logging.WARNING)
    with pytest.raises(ValueError, match="call update"):
        logger.log_state(logging.DEBUG, ["last"])
    assert records.records == []
    assert logger.export_series() is None


@pytest.mark.parametrize(
    "specs",
    [
        pytest.param("last", id="specs-is-a-string"),
        pytest.param(None, id="specs-is-none"),
        pytest.param([("loss", "last")], id="root-shaped-tuple-entry"),
        pytest.param([("last",)], id="tuple-entry"),
        pytest.param([["last"]], id="list-entry"),
        pytest.param([()], id="empty-tuple-entry"),
        pytest.param([(123,)], id="non-string-tuple-entry"),
        pytest.param([123], id="non-string-entry"),
        pytest.param({"last": None}, id="mapping-container"),
        pytest.param((label for label in ("last",)), id="generator-container"),
    ],
)
def test_log_state_raises_typeerror_for_a_bad_spec_shape(specs):
    logger = make_fork("loss")
    capture(logger)
    with pytest.raises(TypeError, match="raw specs"):
        logger.log_state(logging.INFO, specs)
    assert logger.export_series() is None


def test_export_drop_and_root_lifecycle():
    fork = make_fork(("loss", {"phase": "train"}))
    root = fork.root()
    assert root.config.series_id is None and root.library is fork.library

    with pytest.raises(ValueError, match="call update"):
        fork.log_state(logging.INFO, ["last"])
    assert fork.export_series() is None
    with pytest.raises(KeyError):
        fork.drop_series()

    fork.update(1.0)
    fork.update(2.0)
    root.update("acc", 3.0)
    assert fork.export_series() == (1.0, 2.0)
    assert root.export_series("acc") == (3.0,)
    assert root.export_series(("loss", {"phase": "train"})) == (1.0, 2.0)

    fork.drop_series()
    assert fork.export_series() is None
    fork.update(4.0)
    assert fork.export_series() == (4.0,)

    root.drop_series(fork.series_id)
    assert fork.export_series() is None
    assert root.export_series("acc") == (3.0,)
