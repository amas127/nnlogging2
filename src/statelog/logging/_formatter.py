import itertools
import logging

import statelog._typings as tp
from statelog._helpers import is_style, typename
from statelog.series_library import SeriesId

from ._config import validate_entry
from ._record_view import _RecordView
from ._styles import (
    render_template as _render_template,
    unknown_style as _unknown_style,
    validate_template as _validate_template,
)
from ._typings import Fields, StateRecord, Style

__all__ = ["StateFormatter"]


_FMT_FALLBACKS: dict[Style, str] = {
    "%": "%({})s",
    "{": "{{{}}}",
    "$": "${{{}}}",
}
# `val` resolves to the series' `val` label, the sole state value when
# `len(states) == 1`, or `None` when empty or multi-state. Keep the built-in
# series template on that field.
_SERIESFMT_FALLBACKS: dict[Style, str] = {
    "%": "[%(seriesname)s: %(val)s]",
    "{": "[{seriesname}: {val}]",
    "$": "[${seriesname}: ${val}]",
}


_UNSET = tp.sentinel("_UNSET")


class _BuiltinFieldRegistry[FT](dict[str, FT]):
    type _Registrar[T] = tp.Callable[[T], T]

    def register(self, key: str) -> _Registrar[FT]:
        def decorator(fn: FT) -> FT:
            self[key] = fn
            return fn

        return decorator


@tp.final
class _SeriesFieldsView(tp.Mapping[str, tp.Any]):
    __slots__ = ("_fields", "_sid")

    builtins: tp.ClassVar[_BuiltinFieldRegistry] = _BuiltinFieldRegistry()
    _fields: Fields
    _sid: SeriesId

    def __init__(self, fields: Fields, *, sid: SeriesId) -> None:
        self._fields = fields if type(fields) is dict else dict(fields.items())
        self._sid = sid

    @builtins.register("seriesid")
    def _get_seriesid(self) -> str:
        return repr(self._sid)

    @builtins.register("seriesname")
    def _get_seriesname(self) -> str:
        return self._sid.name

    @builtins.register("seriestags")
    def _get_seriestags(self) -> str:
        return repr(self._sid.tags)

    @builtins.register("val")
    def _get_val(self) -> tp.Any:
        # `val` is a field name specifically required by users.
        # Considering this field name is so common, we allow it
        # to be default as the only value (`len(fields) == 1`) /
        # `None` (`len(fields) > 1`).
        f = self._fields
        return None if len(f) > 1 else next(iter(f.values()), None)

    def __getitem__(self, key: str) -> tp.Any:
        val = self._fields.get(key, _UNSET)
        if val is not _UNSET:
            return val

        getter = self.builtins.get(key)
        if getter is not None:
            return getter(self)

        raise KeyError(f"unknown key: {key!r}")

    def __contains__(self, obj: object) -> bool:
        return obj in self._fields or obj in self.builtins

    def __iter__(self) -> tp.Iterator[str]:
        return itertools.chain(
            self._fields,
            itertools.filterfalse(self._fields.__contains__, self.builtins),
        )

    def __len__(self) -> int:
        b = self.builtins
        f = self._fields
        return len(f) + len(b) - len(b.keys() & f.keys())


del _BuiltinFieldRegistry


class StateFormatter(logging.Formatter):
    _entry: str
    _delim: str
    _validate: bool
    _style_fb: Style

    def __init__(
        self,
        fmt: str | None = None,
        datefmt: str | None = None,
        style: Style = "%",
        validate: bool = True,  # noqa: FBT001, FBT002
        *,
        defaults: tp.Mapping[str, tp.Any] | None = None,
        delim: str | None = None,
        entry: str | None = None,
    ) -> None:
        self._delim = " " if delim is None else delim
        if not isinstance(self._delim, str):
            raise TypeError("delim should be a str")
        self._entry = "states_ext" if entry is None else entry
        validate_entry(self._entry)
        if not is_style(style):
            raise ValueError(_unknown_style(style))
        if fmt is None:
            fmt = _FMT_FALLBACKS[style].format(self._entry)

        defaults = (
            {self._entry: ""}
            if defaults is None
            else {self._entry: "", **defaults}
        )
        # Let `logging.Formatter` validate the main `fmt`: `_validate_template`
        # enforces nested series flat-identifier rules and would reject valid
        # stdlib `LogRecord` formats (e.g. `{levelname[0]}` or dotted `extra`).
        super().__init__(
            fmt, datefmt, style, validate=validate, defaults=defaults
        )
        self._validate = validate
        self._style_fb = style

    @tp.override
    def formatMessage(self, record: logging.LogRecord) -> str:
        state_record = getattr(record, self._entry, _UNSET)
        if state_record is _UNSET:
            return super().formatMessage(record)

        if type(state_record) is not StateRecord:
            emsg = f"expected StateRecord at {self._entry!r}, got {typename(state_record)!r}"
            raise TypeError(emsg)

        if (style := state_record.style) is None:
            # if `style` not specified, follow `StateFormatter` style
            style = self._style_fb
        elif not is_style(style):
            raise ValueError(_unknown_style(style))

        renderings = []
        fmt_fb = _SERIESFMT_FALLBACKS[style]
        for sid, (states, fmt) in state_record.states.items():
            fields = _SeriesFieldsView(states, sid=sid)
            if fmt is None:
                # if `fmt` not specified, follow format fallbacks
                fmt = fmt_fb
            elif self._validate:
                _validate_template(style, fmt, fields)
            renderings.append(_render_template(style, fmt, fields))

        state_text = self._delim.join(renderings)
        record = _RecordView(record)
        setattr(record, self._entry, state_text)
        return super().formatMessage(record)
