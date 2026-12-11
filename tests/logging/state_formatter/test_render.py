"""Tests for `StateFormatter` rendering, channels, and chained handlers."""

import io
import logging
from collections.abc import Mapping

import pytest

from statelog.logging import StateFormatter, Style
from statelog.logging._formatter import _SeriesFieldsView
from statelog.logging._typings import SeriesRecord, StateRecord
from statelog.series_library import coerce_series_id

from .._records import make_record, make_root
from ._shared import (
    ACC,
    COMPOSITE,
    LOSS,
    MAIN_FMT,
    STYLES,
    VAL_STATE,
    LyingLenValues,
    OneShotValues,
    Styled,
    by_style,
    formatter,
    record,
    render,
)

_CUSTOM = ("%(custom)s", "{custom}", "${custom}")
_VAL = ("[%(val)s]", "[{val}]", "[${val}]")
_SHADOW = {
    "last": 1.5,
    "seriesname": "shadow",
    "seriesid": "shadow",
    "seriestags": "shadow",
    "val": 3.0,
}
_RESERVED = (
    "%(seriesname)s|%(seriesid)s|%(seriestags)s|%(val)s",
    "{seriesname}|{seriesid}|{seriestags}|{val}",
    "${seriesname}|${seriesid}|${seriestags}|${val}",
)
_LABELS = {"last": 1.5, "mean": 2.5, "val": 1.5}


class _PayloadHandler(logging.Handler):
    def __init__(self) -> None:
        super().__init__()
        self.payloads: list[object] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.payloads.append(record.__dict__["states_ext"])


# --- Main format ---


def test_no_payload_and_empty_main_fmt_render_message_only():
    assert (
        StateFormatter(fmt="%(message)s").format(make_record(msg="hello"))
        == "hello"
    )
    for style in STYLES:
        assert (
            StateFormatter(fmt="", style=style).format(make_record(msg="hello"))
            == "hello"
        )


@pytest.mark.parametrize(("style", "fmt"), by_style(COMPOSITE, tag="composite"))
@pytest.mark.parametrize(
    ("defaults", "extra", "expected"),
    [
        pytest.param(None, {}, "hello|", id="no-payload"),
        pytest.param(
            {"states_ext": "none"}, {}, "hello|none", id="defaults-win-absent"
        ),
        pytest.param(
            {"states_ext": "none"},
            {"states_ext": VAL_STATE},
            "hello|[loss: 1.5]",
            id="payload-wins-over-defaults",
        ),
        pytest.param(
            None, {"states_ext": VAL_STATE}, "hello|[loss: 1.5]", id="payload"
        ),
    ],
)
def test_composite_main_fmt_renders_the_channel(
    style, fmt, defaults, extra, expected
):
    fmtter = StateFormatter(fmt=fmt, style=style, defaults=defaults)
    assert fmtter.format(make_record(msg="hello", **extra)) == expected


@pytest.mark.parametrize("style", STYLES)
@pytest.mark.parametrize(
    ("defaults", "extra", "expected"),
    [
        pytest.param(None, {}, "", id="no-payload"),
        pytest.param(None, {"states_ext": StateRecord({})}, "", id="empty"),
        pytest.param(
            {"states_ext": "none"}, {}, "none", id="defaults-win-absent"
        ),
        pytest.param(
            {"states_ext": "none"},
            {"states_ext": StateRecord({})},
            "",
            id="empty-payload-wins-over-defaults",
        ),
    ],
)
def test_pure_entry_main_fmt_renders_the_channel(
    style, defaults, extra, expected
):
    assert (
        formatter(style, defaults=defaults).format(make_record(**extra))
        == expected
    )


def test_defaults_keep_brace_format_semantics_on_the_entry_fast_path():
    fmtter = StateFormatter(
        fmt="{states_ext}", style="{", defaults={"states_ext": Styled()}
    )
    assert fmtter.format(make_record()) == "format"


@pytest.mark.parametrize("style", STYLES)
@pytest.mark.parametrize(
    ("entry_kwargs", "entry"),
    [
        pytest.param({}, "states_ext", id="default-entry"),
        pytest.param({"entry": "custom"}, "custom", id="custom-entry"),
    ],
)
def test_default_fmt_renders_the_entry(style, entry_kwargs, entry):
    fmtter = StateFormatter(style=style, **entry_kwargs)
    rec = make_record()
    setattr(rec, entry, VAL_STATE)
    assert fmtter._style._fmt == MAIN_FMT[style].replace("states_ext", entry)
    assert fmtter.format(rec) == "[loss: 1.5]"


def test_main_fmt_allows_stdlib_indexing_and_dotted_extra():
    brace = StateFormatter(
        fmt="{levelname[0]} {message} {states_ext}", style="{"
    )
    assert brace.format(make_record(msg="hi", states_ext=VAL_STATE)) == (
        "I hi [loss: 1.5]"
    )

    pct = StateFormatter(fmt="%(a.b)s %(message)s", style="%")
    pct_rec = make_record(msg="hi")
    setattr(pct_rec, "a.b", 1)
    assert pct.format(pct_rec) == "1 hi"


def test_positional_slots_select_style_and_validate():
    brace = StateFormatter("{states_ext}", None, "{")
    assert brace._style_fb == "{"
    assert brace.format(record({"last": 1.5}, "[{last:.1f}]")) == "[1.5]"

    unvalidated = StateFormatter("%(states_ext)s", None, "%", False)  # noqa: FBT003
    assert unvalidated._validate is False


# --- Series entries ---


@pytest.mark.parametrize(
    ("style", "values", "fmt", "expected"),
    [
        *by_style({"val": 1.5}, None, "[loss: 1.5]", tag="builtin-val"),
        *by_style(
            {"min": 0.1, "val": 0.9},
            None,
            "[loss: 0.9]",
            tag="builtin-val-of-many",
        ),
        *by_style({"last": 0.5}, None, "[loss: 0.5]", tag="builtin-sole-state"),
        *by_style(
            {"min": 0.1, "max": 0.9}, None, "[loss: None]", tag="builtin-multi"
        ),
        *by_style({}, None, "[loss: None]", tag="builtin-empty"),
        *by_style(
            {"val": Styled()},
            None,
            ("[loss: str]", "[loss: format]", "[loss: str]"),
            tag="builtin-style-conversion",
        ),
        pytest.param(
            "%", LyingLenValues(), None, "[loss: None]", id="builtin-lying-len"
        ),
        *by_style(
            {"last": 1.5, "mean": 1.25},
            ("[%(last).1f]", "[{last:.1f}]", "[${last}]"),
            "[1.5]",
            tag="fmt-wins",
        ),
        *by_style({"last": 1.5}, "", "", tag="empty-fmt"),
        *by_style({"last": 1.5}, "constant", "constant", tag="literal-fmt"),
        *by_style(
            {"mean": 2.0, "max": 3.0}, _VAL, "[None]", tag="val-defaults-none"
        ),
        *by_style({"mean": 2.0}, _VAL, "[2.0]", tag="val-sole-state"),
        *by_style(
            _LABELS,
            (
                "%(seriesname)s/%(val).1f/%(last).2f/%(mean).2f",
                "{seriesname}/{val:.1f}/{last:.2f}/{mean:.2f}",
                "${seriesname}/${val}/${last}/${mean}",
            ),
            ("loss/1.5/1.50/2.50", "loss/1.5/1.50/2.50", "loss/1.5/1.5/2.5"),
            tag="mapping-exposes-labels",
        ),
        *by_style(
            _SHADOW,
            _RESERVED,
            "shadow|shadow|shadow|3.0",
            tag="labels-win-over-reserved",
        ),
        pytest.param(
            "%",
            OneShotValues({"last": 1.5, "mean": 2.5}),
            "[%(last).1f/%(mean).1f]",
            "[1.5/2.5]",
            id="one-shot-values-materialized-once",
        ),
        pytest.param(
            "{", None, "[seriesname]", "[seriesname]", id="literal-text"
        ),
        pytest.param(
            "%",
            {"last": 65},
            "%(last)d %(last)r %(last)c",
            "65 65 A",
            id="percent-conversions",
        ),
        pytest.param(
            "%", None, "[%(last).f]", "[2]", id="percent-empty-precision"
        ),
        pytest.param(
            "%", None, "[%(last).1f%%]", "[1.5%]", id="percent-literal-percent"
        ),
        pytest.param(
            "{",
            {"last": 1.5, "width": 6},
            "[{last:>{width}}]",
            "[   1.5]",
            id="brace-spec-width-field",
        ),
        pytest.param(
            "{",
            {"last": 1.5, "width": 6},
            "[{last:{width}.1f}]",
            "[   1.5]",
            id="brace-spec-nested-trailing-literal",
        ),
        pytest.param(
            "{",
            {"last": 1.5, "width": 6},
            "[{last:>{width!s}}]",
            "[   1.5]",
            id="brace-spec-nested-conversion",
        ),
        pytest.param(
            "{",
            {"last": 1.5, "width": 6},
            "[{last:>{width:d}}]",
            "[   1.5]",
            id="brace-spec-nested-static-subspec",
        ),
        pytest.param(
            "$",
            {"last": 1.5},
            "[$$${last}]",
            "[$1.5]",
            id="dollar-escaped-literal",
        ),
    ],
)
def test_series_entry_renders(style, values, fmt, expected):
    assert render(style, values, fmt) == expected


def test_series_fields_view_mapping_iteration_and_length():
    view = _SeriesFieldsView({"last": 1.5}, sid=LOSS)
    assert isinstance(view, Mapping)
    assert list(view) == ["last", "seriesid", "seriesname", "seriestags", "val"]
    assert len(view) == 5
    assert dict(view)["val"] == 1.5

    shadowed = _SeriesFieldsView(
        {"last": 1.5, "val": 9.0, "seriesname": "custom"}, sid=LOSS
    )
    assert list(shadowed) == [
        "last",
        "val",
        "seriesname",
        "seriesid",
        "seriestags",
    ]
    assert len(shadowed) == 5
    assert dict(shadowed)["val"] == 9.0
    assert dict(shadowed)["seriesname"] == "custom"

    empty = _SeriesFieldsView({}, sid=LOSS)
    assert list(empty) == ["seriesid", "seriesname", "seriestags", "val"]
    assert len(empty) == 4
    assert dict(empty)["val"] is None


@pytest.mark.parametrize(
    ("fmt", "values", "expected"),
    [
        pytest.param(None, {"val": 1.5}, "[loss: 1.5]", id="builtin"),
        pytest.param("[{last:.1f}]", {"last": 1.5}, "[1.5]", id="series-fmt"),
    ],
)
def test_payload_style_selects_the_series_template_style(fmt, values, expected):
    rec = make_record(
        states_ext=StateRecord({LOSS: SeriesRecord(values, fmt)}, style="{")
    )
    assert formatter("%").format(rec) == expected


def test_seriestags_and_seriesid_render_reprs():
    tagged = coerce_series_id((
        "loss",
        (["anon"], {"phase": "train", "fold": "0"}),
    ))
    rec = make_record(
        states_ext=StateRecord({
            tagged: SeriesRecord({"last": 1.5}, "%(seriestags)s|%(seriesid)s")
        })
    )
    tags_part, sid_part = formatter("%").format(rec).split("|", 1)
    assert tags_part.startswith("frozenset({")
    assert "ATag(dim='phase', val='train')" in tags_part
    assert sid_part == repr(tagged)


@pytest.mark.parametrize(
    ("delim_kwargs", "delim", "expected"),
    [
        pytest.param({"delim": "|"}, "|", "[1.5]|(2.5)", id="custom"),
        pytest.param({"delim": ""}, "", "[1.5](2.5)", id="empty"),
        pytest.param({"delim": None}, " ", "[1.5] (2.5)", id="none-is-space"),
        pytest.param({}, " ", "[1.5] (2.5)", id="default-space"),
    ],
)
def test_different_series_join_with_delim(delim_kwargs, delim, expected):
    fmtter = StateFormatter(fmt="%(states_ext)s", **delim_kwargs)
    rec = make_record(
        states_ext=StateRecord({
            LOSS: SeriesRecord({"last": 1.5}, "[%(last).1f]"),
            ACC: SeriesRecord({"mean": 2.5}, "(%(mean).1f)"),
        })
    )
    assert fmtter._delim == delim
    assert fmtter.format(rec) == expected


# --- Custom channel and chained handlers ---


@pytest.mark.parametrize(("style", "fmt"), by_style(_CUSTOM))
def test_custom_entry_reads_restores_and_round_trips(style, fmt):
    fmtter = StateFormatter(fmt=fmt, style=style, entry="custom")
    rec = make_record(custom=VAL_STATE)
    assert fmtter.format(rec) == "[loss: 1.5]"
    assert rec.__dict__["custom"] is VAL_STATE

    logger = make_root("custom-entry", entry="custom")
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.setFormatter(fmtter)
    logger.logger.addHandler(handler)
    logger.update("loss", 1.5)
    logger.log_state(logging.INFO, [("loss", ["val"])])
    assert stream.getvalue() == "[loss: 1.5]\n"


def test_format_restores_the_payload_for_chained_handlers():
    logger = make_root("chained")
    stream = io.StringIO()
    first = logging.StreamHandler(stream)
    first.setFormatter(StateFormatter(fmt="%(states_ext)s"))
    second = _PayloadHandler()
    logger.logger.addHandler(first)
    logger.logger.addHandler(second)
    logger.update("loss", 1.5)
    logger.log_state(logging.INFO, [("loss", ["last"], "[%(last).1f]")])

    assert stream.getvalue() == "[1.5]\n"
    payload = second.payloads[0]
    assert isinstance(payload, StateRecord)
    assert payload.states[LOSS] == SeriesRecord({"last": 1.5}, "[%(last).1f]")


def test_chained_handlers_with_different_styles():
    logger = make_root("chained-styles")
    streams: dict[Style, io.StringIO] = {"%": io.StringIO(), "{": io.StringIO()}
    for style, stream in streams.items():
        handler = logging.StreamHandler(stream)
        handler.setFormatter(formatter(style))
        logger.logger.addHandler(handler)
    logger.update("loss", 1.5)
    logger.log_state(logging.INFO, [("loss", ["val"])])
    assert [s.getvalue() for s in streams.values()] == ["[loss: 1.5]\n"] * 2
