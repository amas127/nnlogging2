"""Tests for the ANSI stream handler."""

import io
import logging

import pytest

from statelog.logging import AnsiStreamHandler


class _TtyStringIO(io.StringIO):
    def isatty(self) -> bool:
        return True


@pytest.mark.parametrize(
    ("stream_cls", "kwargs", "expected"),
    [
        pytest.param(io.StringIO, {}, False, id="non-tty"),
        pytest.param(_TtyStringIO, {}, True, id="tty"),
        pytest.param(io.StringIO, {"enabled": True}, True, id="forced-true"),
        pytest.param(
            _TtyStringIO, {"enabled": False}, False, id="forced-false"
        ),
    ],
)
def test_enabled_follows_stream_or_override(stream_cls, kwargs, expected):
    assert AnsiStreamHandler(stream_cls(), **kwargs).enabled is expected


@pytest.mark.parametrize(
    ("stream_cls", "colored"),
    [
        pytest.param(io.StringIO, False, id="non-tty"),
        pytest.param(_TtyStringIO, True, id="tty"),
    ],
)
def test_emit_adds_ansi_only_when_enabled_and_restores_record(
    stream_cls, colored
):
    stream = stream_cls()
    handler = AnsiStreamHandler(stream)
    handler.setFormatter(logging.Formatter("%(levelname)s %(message)s"))
    record = logging.LogRecord("t", logging.INFO, "p", 1, "hi", (), None)

    handler.emit(record)

    text = stream.getvalue()
    assert text.endswith("INFO\033[0m hi\n" if colored else "INFO hi\n")
    assert ("\033[" in text) is colored
    assert record.levelname == "INFO"


def test_unregistered_level_uses_levelno_and_passes_int_to_palette():
    stream = _TtyStringIO()
    handler = AnsiStreamHandler(stream)
    handler.setFormatter(logging.Formatter("%(levelname)s %(message)s"))
    handler.emit(logging.LogRecord("t", 25, "p", 1, "hi", (), None))
    assert stream.getvalue().endswith("\033[36mLevel 25\033[0m hi\n")

    class _RecordingPalette:
        def __init__(self) -> None:
            self.levels: list[int | str] = []

        def format(self, level: int | str, /) -> str:
            self.levels.append(level)
            return f"L{level}"

    palette = _RecordingPalette()
    custom_stream = _TtyStringIO()
    custom = AnsiStreamHandler(custom_stream, enabled=True, palette=palette)
    custom.setFormatter(logging.Formatter("%(levelname)s %(message)s"))
    custom.emit(logging.LogRecord("t", 25, "p", 1, "hi", (), None))
    assert palette.levels == [25]
    assert custom_stream.getvalue().endswith("L25 hi\n")


def test_format_never_mutates_record_and_forwards_subclass_hooks():
    class _CustomRecord(logging.LogRecord):
        __slots__ = ("slot_tag",)

        def __init__(self) -> None:
            super().__init__("t", logging.INFO, "p", 1, "raw", (), None)
            self.slot_tag = "S1"

        def getMessage(self) -> str:
            return "custom-msg"

    original = _CustomRecord()
    observed_during_format: list[tuple[str, str, str]] = []
    slot_attr = "slot_tag"

    class _InspectingFormatter(logging.Formatter):
        def format(self, record: logging.LogRecord) -> str:
            observed_during_format.append((
                original.levelname,
                record.levelname,
                getattr(record, slot_attr),
            ))
            return super().format(record)

    stream = _TtyStringIO()
    handler = AnsiStreamHandler(stream, enabled=True)
    handler.setFormatter(_InspectingFormatter("%(levelname)s %(message)s"))
    handler.emit(original)

    assert observed_during_format == [("INFO", "\033[32mINFO\033[0m", "S1")]
    assert original.levelname == "INFO"
    assert stream.getvalue() == "\033[32mINFO\033[0m custom-msg\n"
