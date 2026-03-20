import logging
from typing import TextIO, override

from ._helpers import level_to_colorname


__all__ = ["ColorAwareStreamHandler"]


class ColorAwareStreamHandler(logging.StreamHandler[TextIO]):
    @override
    def __init__(
        self,
        stream: TextIO | None = None,
        use_color: bool | None = None,
    ) -> None:
        super().__init__(stream)
        isatty: bool = hasattr(self.stream, "isatty") and self.stream.isatty()
        self._use_color: bool = isatty if use_color is None else use_color

    @override
    def format(self, record: logging.LogRecord) -> str:
        levelname_orig = record.levelname

        try:
            record.levelname = level_to_colorname(
                record.levelno,
                colored=self._use_color,
            )
            return super().format(record)

        finally:
            record.levelname = levelname_orig
