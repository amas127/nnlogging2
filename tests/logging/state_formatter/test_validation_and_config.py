"""Tests for `StateFormatter` template validation, errors, and config."""

import io
import logging
import logging.config

import pytest

from statelog.logging import StateFormatter
from statelog.logging._styles import render_template, validate_template
from statelog.logging._typings import SeriesRecord, StateRecord

from .._records import make_record, make_root, unique_logger_name
from ._shared import (
    FACTORY,
    LOSS,
    MAIN_FMT,
    NAMES,
    STYLES,
    by_style,
    formatter,
    record,
    render,
)

_MISSING = ("[%(missing)s]", "[{missing}]", "[${missing}]")


# --- Nested template validation ---


def test_validate_template_static_mode_skips_field_presence():
    assert validate_template("%", "[%(last)s]") is None
    with pytest.raises(ValueError, match="missing fields"):
        validate_template("%", "[%(last)s]", {})


@pytest.mark.parametrize(
    ("style", "fmt", "message"),
    [
        *by_style(_MISSING, "missing", tag="missing-field"),
        pytest.param("%", "[%(last", "unclosed placeholder", id="pct-unclosed"),
        pytest.param("{", "[{last", "expected '}'", id="brace-unclosed"),
        pytest.param(
            "$", "[${last", "unclosed placeholder", id="dollar-unclosed"
        ),
        pytest.param("{", "{0}", "positional fields", id="brace-positional"),
        pytest.param("%", "%s", "positional fields", id="pct-positional"),
        pytest.param("%", "[%()s]", "empty field name", id="pct-empty-key"),
        pytest.param(
            "%", "[%(last)q]", "unsupported conversion: 'q'", id="pct-keyed-q"
        ),
        pytest.param(
            "%",
            "[%q]",
            "positional fields are not supported",
            id="pct-unkeyed-q",
        ),
        pytest.param(
            "%", "[%(last)", "incomplete placeholder", id="pct-incomplete"
        ),
        pytest.param(
            "%", "[%", "incomplete placeholder", id="pct-trailing-percent"
        ),
        pytest.param(
            "%",
            "[%q %(last)s]",
            "positional fields are not supported",
            id="pct-stray-before-valid",
        ),
        pytest.param("{", "[{last:q}]", "bad specifier", id="brace-spec"),
        pytest.param(
            "{", "[{last.a}]", "invalid field name", id="brace-attribute"
        ),
        pytest.param(
            "{", "[{last[0]}]", "invalid field name", id="brace-index"
        ),
        pytest.param(
            "{", "[{last!z}]", "invalid conversion", id="brace-conversion"
        ),
        pytest.param(
            "{", "{last:,d}", "Unknown format code", id="brace-render-error"
        ),
        pytest.param(
            "$", "[$]", "invalid placeholder near", id="dollar-trailing"
        ),
        pytest.param("$", "[$-]", "invalid placeholder near", id="dollar-bare"),
        pytest.param(
            "$", "x$", "incomplete placeholder", id="dollar-incomplete"
        ),
        pytest.param("$", "${}", "empty placeholder", id="dollar-empty"),
        pytest.param(
            "$", "${0}", "positional fields", id="dollar-braced-positional"
        ),
        pytest.param(
            "$", "$1", "positional fields", id="dollar-bare-positional"
        ),
        pytest.param(
            "$", "${x.y}", "invalid field name", id="dollar-attribute"
        ),
        pytest.param(
            "{",
            "[{last:{{}}}]",
            "bad specifier",
            id="brace-spec-escaped-braces",
        ),
        pytest.param(
            "{",
            "[{last:{width!z}}]",
            "invalid conversion",
            id="brace-spec-nested-conversion",
        ),
        pytest.param(
            "{",
            "[{last:{width:{inner}}}]",
            "nested format spec too deep",
            id="brace-spec-level-3-nesting",
        ),
        pytest.param(
            "{",
            "[{last:{width:q}}]",
            "bad specifier",
            id="brace-spec-nested-bad-subspec",
        ),
    ],
)
def test_series_fmt_raises_valueerror(style, fmt, message):
    with pytest.raises(ValueError, match=message):
        render(style, {"last": 1.5, "": 7}, fmt)


@pytest.mark.parametrize(
    "style",
    [pytest.param("!", id="unknown"), pytest.param("{}", id="brace-pair")],
)
def test_styles_helpers_reject_unknown_style(style):
    with pytest.raises(ValueError, match="unknown style"):
        validate_template(style, "x")
    with pytest.raises(ValueError, match="unknown style"):
        render_template(style, "x", {})


def test_series_fmt_field_check_is_per_record():
    fmtter = formatter("%")
    with pytest.raises(ValueError, match="missing fields"):
        fmtter.format(record({"last": 1.5}, "[%(last)s %(acc)s]"))
    assert (
        fmtter.format(record({"last": 1.5, "acc": 2.0}, "[%(last)s %(acc)s]"))
        == "[1.5 2.0]"
    )


def test_validate_false_behavior():
    assert render("{", None, "[%(seriesname)s]", validate=False) == (
        "[%(seriesname)s]"
    )
    with pytest.raises(ValueError, match="Unknown conversion"):
        render("{", None, "[{seriesname!z}]", validate=False)


@pytest.mark.parametrize(("style", "fmt"), by_style(_MISSING))
def test_validate_false_missing_field_raises_keyerror(style, fmt):
    with pytest.raises(KeyError) as info:
        render(style, None, fmt, validate=False)
    assert info.value.args == ("unknown key: 'missing'",)


# --- Construction and format errors ---


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        *(
            pytest.param({"entry": entry}, "entry", id=f"entry-{name}")
            for entry, name in [
                ("", "empty"),
                ("message", "message"),
                ("levelname", "levelname"),
                ("__dict__", "dunder"),
                ("a b", "space"),
                ("{x}", "brace"),
            ]
        ),
        *(
            pytest.param({"style": style}, "unknown style", id=f"style-{name}")
            for style, name in [
                ("!", "unknown"),
                ("{}", "brace-pair"),
                ({}, "unhashable-dict"),
            ]
        ),
        *(
            pytest.param(
                {"fmt": fmt, "style": style},
                r"(?i)invalid format",
                id=f"malformed-fmt-{name}",
            )
            for style, fmt, name in zip(
                STYLES, ("[%(last", "[{last", "[${last"), NAMES, strict=True
            )
        ),
    ],
)
def test_formatter_raises_valueerror(kwargs, message):
    with pytest.raises(ValueError, match=message):
        StateFormatter(**kwargs)


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        pytest.param({"series_delm": "X"}, None, id="misspelled-attribute"),
        pytest.param(
            {"format": "%(message)s"}, None, id="format-instead-of-fmt"
        ),
        pytest.param({"unknown": 1}, None, id="unknown-attribute"),
        pytest.param({"delim": 1}, "delim", id="non-string-delim"),
    ],
)
def test_formatter_raises_typeerror(kwargs, message):
    with pytest.raises(TypeError, match=message):
        StateFormatter(**kwargs)


@pytest.mark.parametrize(
    ("style", "fmt", "extra", "message"),
    [
        *by_style(
            (
                "%(message)s|%(missing)s",
                "{message}|{missing}",
                "${message}|${missing}",
            ),
            {},
            "Formatting field not found",
            tag="main-missing-field",
        ),
        pytest.param(
            "%",
            "%(states_ext)s",
            {
                "states_ext": StateRecord(
                    {LOSS: SeriesRecord({"last": 1.5})},
                    style="!",  # type: ignore[bad-argument-type]
                )
            },
            "unknown style",
            id="unknown-payload-style",
        ),
    ],
)
def test_format_raises_valueerror(style, fmt, extra, message):
    fmtter = StateFormatter(fmt=fmt, style=style)
    with pytest.raises(ValueError, match=message):
        fmtter.format(make_record(msg="hello", **extra))


@pytest.mark.parametrize(
    "extra",
    [
        pytest.param({"states_ext": None}, id="explicit-none"),
        pytest.param(
            {"states_ext": {LOSS: ({"last": 1.5}, None)}}, id="plain-mapping"
        ),
    ],
)
def test_format_raises_typeerror_for_a_non_state_record_payload(extra):
    fmtter = StateFormatter(
        fmt="%(states_ext)s", defaults={"states_ext": "none"}
    )
    with pytest.raises(TypeError, match="expected StateRecord"):
        fmtter.format(make_record(**extra))


# --- dictConfig and fileConfig ---


def _emit(logger) -> None:
    logger.update("loss", 0.5)
    logger.log_state(logging.INFO, [("loss", ["val"])])


def _configure(name: str, formatter_cfg: dict) -> tuple[io.StringIO, object]:
    stream = io.StringIO()
    logger = make_root("dictconfig", name=name)
    logging.config.dictConfig({
        "version": 1,
        "disable_existing_loggers": False,
        "formatters": {"state": formatter_cfg},
        "handlers": {
            "capture": {
                "class": "logging.StreamHandler",
                "formatter": "state",
                "stream": stream,
            }
        },
        "loggers": {
            name: {"handlers": ["capture"], "level": "INFO", "propagate": False}
        },
    })
    _emit(logger)
    return stream, logging.getLogger(name).handlers[0].formatter


@pytest.mark.parametrize(
    ("formatter_cfg", "attrs", "expected"),
    [
        pytest.param(
            {"()": FACTORY, "fmt": "%(message)s|%(states_ext)s"},
            {},
            "|[loss: 0.5]\n",
            id="factory-percent",
        ),
        pytest.param(
            {"()": FACTORY, "fmt": "{message}|{states_ext}", "style": "{"},
            {"_style_fb": "{"},
            "|[loss: 0.5]\n",
            id="factory-brace",
        ),
        pytest.param(
            {"()": FACTORY, "fmt": "%(states_ext)s", "validate": False},
            {"_validate": False},
            "[loss: 0.5]\n",
            id="factory-validate-false",
        ),
        *(
            pytest.param(
                {"class": FACTORY, "format": MAIN_FMT[style], "style": style},
                {"_style_fb": style},
                "[loss: 0.5]\n",
                id=f"class-path-{name}",
            )
            for style, name in zip(STYLES, NAMES, strict=True)
        ),
        pytest.param(
            {
                "class": FACTORY,
                "format": "%(message)s|%(states_ext)s",
                "validate": False,
            },
            {"_validate": False},
            "|[loss: 0.5]\n",
            id="class-path-validate-positional",
        ),
    ],
)
def test_dict_config_configures_the_formatter(formatter_cfg, attrs, expected):
    stream, fmtter = _configure(unique_logger_name("dictconfig"), formatter_cfg)
    assert isinstance(fmtter, StateFormatter)
    for attr, value in attrs.items():
        assert getattr(fmtter, attr) == value
    assert stream.getvalue() == expected


def test_file_config_class_path_configures_the_formatter(tmp_path):
    name = unique_logger_name("fileconfig-class")
    logger = make_root("fileconfig-class", name=name)
    config = tmp_path / "logging.ini"
    output = tmp_path / "out.log"
    config.write_text(f"""
[loggers]
keys=root,{name}

[handlers]
keys=capture

[formatters]
keys=state

[logger_root]
level=WARNING
handlers=

[logger_{name}]
level=INFO
handlers=capture
qualname={name}
propagate=0

[handler_capture]
class=FileHandler
level=INFO
formatter=state
args=({str(output)!r},)

[formatter_state]
class={FACTORY}
format=%(states_ext)s
style=%
""")
    logging.config.fileConfig(config, disable_existing_loggers=False)
    _emit(logger)
    assert output.read_text() == "[loss: 0.5]\n"
