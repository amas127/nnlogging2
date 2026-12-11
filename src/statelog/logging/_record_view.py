import logging

import statelog._typings as tp


class _RecordView(logging.LogRecord):
    """Shallow non-mutating copy of a `LogRecord` for handler/formatter overrides.

    Copies `record.__dict__` so callers can replace `levelname` or the state
    channel without touching the original `LogRecord`, while delegating
    `getMessage()` and non-dict attributes (such as subclass slots or
    properties) to the wrapped record.
    """

    __slots__ = ("_record",)
    _record: logging.LogRecord

    def __init__(self, record: logging.LogRecord) -> None:
        object.__setattr__(self, "_record", record)
        object.__setattr__(self, "__dict__", record.__dict__.copy())

    @tp.override
    def getMessage(self) -> str:
        return self._record.getMessage()

    def __getattr__(self, name: str) -> tp.Any:
        return getattr(self._record, name)
