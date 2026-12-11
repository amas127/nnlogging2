"""Shared helpers and fixtures-free data for `StateFormatter` tests."""

from collections.abc import Iterator, Mapping

import pytest

from statelog.logging import StateFormatter, Style
from statelog.logging._typings import SeriesRecord, StateRecord
from statelog.series_library import coerce_series_id

from .._records import make_record

LOSS = coerce_series_id("loss")
ACC = coerce_series_id("acc")

STYLES: tuple[Style, ...] = ("%", "{", "$")
NAMES = ("percent", "brace", "dollar")
MAIN_FMT: dict[Style, str] = {
    "%": "%(states_ext)s",
    "{": "{states_ext}",
    "$": "${states_ext}",
}
COMPOSITE = (
    "%(message)s|%(states_ext)s",
    "{message}|{states_ext}",
    "${message}|${states_ext}",
)
VAL_STATE = StateRecord({LOSS: SeriesRecord({"val": 1.5})})
FACTORY = "statelog.logging.StateFormatter"


def by_style(*cols, tag: str = "") -> list:
    """Expand rows over the three styles; a 3-tuple column varies by style."""
    return [
        pytest.param(
            style,
            *(col[i] if isinstance(col, tuple) else col for col in cols),
            id=f"{tag}-{name}" if tag else name,
        )
        for i, (style, name) in enumerate(zip(STYLES, NAMES, strict=True))
    ]


class Styled:
    """A value whose `str()` and `format()` differ."""

    def __str__(self) -> str:
        return "str"

    def __format__(self, spec: str) -> str:
        return "format"


class OneShotValues(Mapping[str, float]):
    """A values mapping whose iterator can be consumed once."""

    def __init__(self, values: Mapping[str, float]) -> None:
        self._values = dict(values)
        self._it = iter(self._values)

    def __getitem__(self, label: str, /) -> float:
        return self._values[label]

    def __iter__(self) -> Iterator[str]:
        return self._it

    def __len__(self) -> int:
        return len(self._values)


class LyingLenValues(Mapping[str, float]):
    """A values mapping whose length disagrees with its items."""

    def __getitem__(self, label: str, /) -> float:
        raise KeyError(label)

    def __iter__(self) -> Iterator[str]:
        return iter(())

    def __len__(self) -> int:
        return 1


def formatter(style: Style = "%", **kwargs) -> StateFormatter:
    return StateFormatter(fmt=MAIN_FMT[style], style=style, **kwargs)


def record(values: Mapping[str, float], fmt: str | None):
    return make_record(
        states_ext=StateRecord({LOSS: SeriesRecord(values, fmt)})
    )


def render(
    style: Style, values: Mapping[str, float] | None, fmt: str | None, **kwargs
) -> str:
    if values is None:
        values = {"last": 1.5}
    return formatter(style, **kwargs).format(record(values, fmt))
