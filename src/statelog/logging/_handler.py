"""The atty-aware stream handler.

`AnsiStreamHandler` only adds colored level names; everything else is the
stdlib `logging.StreamHandler`. ANSI escapes occupy no visible width, so
increase the level field width when colors are known to apply, for example
`%(levelname)-8s` -> `%(levelname)-17s`.
"""

import logging

import statelog._typings as tp

from ._level_palette import LevelPalette, default_palette
from ._record_view import _RecordView

__all__ = ["AnsiStreamHandler"]


class AnsiStreamHandler(logging.StreamHandler[tp.SupportsWriteAndFlush]):
    """A `StreamHandler` that colors the level name when
    the stream is ansi compatible tty."""

    enabled: bool
    palette: LevelPalette

    @tp.override
    def __init__(
        self,
        stream: tp.SupportsWriteAndFlush | None = None,
        *,
        enabled: bool | None = None,
        palette: LevelPalette = default_palette,
    ) -> None:
        # `StreamHandler.__init__` is overloaded on `None` / `Sink`, so the
        # union is rejected; it accepts either at runtime.
        super().__init__(stream)  # type: ignore
        self.enabled = (
            (
                isinstance(self.stream, tp.SupportsCheckAtty)
                and self.stream.isatty()
            )
            if enabled is None
            else enabled
        )
        self.palette = palette

    @tp.override
    def format(self, record: logging.LogRecord) -> str:
        if not self.enabled:
            return super().format(record)
        levelname = self.palette.format(record.levelno)
        view = _RecordView(record)
        view.levelname = levelname
        return super().format(view)
