"""Nested template rendering for `StateFormatter`'s three styles.

The main record format is rendered by `logging.Formatter`; this module owns
the formatter's nested strings: each series' suggested `fmt`.
The mapping carries `seriesname`, not `name`, so it
cannot be confused with the record's logger name.

`validate_template` performs the cached static parse; when given a record
mapping it also checks the fields a template names. `render_template` only
renders; the formatter decides when to validate.
"""

import re
from functools import lru_cache
from string import Template as _StrTemplate

import statelog._typings as tp

from ._typings import (
    Fieldnames as _Fieldnames,
    Fields as _Fields,
    Style as _Style,
)

__all__ = ["render_template", "validate_template"]


class _Parser(tp.Protocol):
    """Parse field names with limited static check."""

    def __call__(self, tpl: str, /) -> _Fieldnames: ...


class _Renderer(tp.Protocol):
    """Render template with fields."""

    def __call__(self, tpl: str, fields: _Fields, /) -> str: ...


def _check_field_name(name: str) -> None:
    """Field name rule across `%` / `{` / `$` styles.

    Restricting placeholders to Python identifiers keeps all three styles
    aligned on flat mapping keys, rejecting positional indices (`{0}`, `%s`),
    attribute traversal (`{a.b}`), and subscripting (`{a[0]}`). Keywords
    such as `class` are valid mapping keys and are intentionally allowed.
    Note that `$` style is further restricted to ASCII by `string.Template`.
    """

    if not len(name):
        raise ValueError("empty field name")
    if name.isdecimal():
        raise ValueError("positional fields are not supported")
    if not name.isidentifier():
        raise ValueError(f"invalid field name: {name!r}")


class _PercentTemplateParser(_Parser):
    __slots__ = ("_re_prefix", "_re_token")

    def __init__(self) -> None:
        # CPython supports nested balanced parens in mapping keys, e.g.
        # `%(a(b))s`, but such keys are invalid identifiers anyway and will
        # fail either here or in `_check_field_name`.
        head = r"\([^)]*\)"
        head_captured = r"\((?P<field>[^)]*)\)"
        # Dynamic width/precision via `*` is omitted: `tpl % mapping` cannot
        # supply positional `*` arguments and always raises `TypeError`.
        tail = r"[#0+ -]*[0-9]*(?:\.[0-9]*)?"
        # CPython accepts at most one legacy C length modifier and ignores it.
        ignoreds = r"hlL"
        cvts = r"diouxXeEfFgGcrsa"

        # `_re_prefix` matches up to (not including) the conversion char so
        # `_diagnose` can pinpoint unclosed vs. truncated vs. bad conversions.
        prefix = rf"%{head}{tail}[{ignoreds}]?"
        # Match literal `%%` as a valid token so `find("%", cursor, ...)`
        # only ever trips on stray or malformed `%` placeholders.
        token = rf"%(?:%|{head_captured}{tail}[{ignoreds}]?[{cvts}])"

        self._re_token = re.compile(token)
        self._re_prefix = re.compile(prefix)

    @tp.override
    def __call__(self, tpl: str, /) -> _Fieldnames:
        fieldnames = set()
        cursor = 0
        for matched in self._re_token.finditer(tpl):
            # Any `%` skipped between valid tokens must be malformed.
            if (at := tpl.find("%", cursor, matched.start())) != -1:
                self._diagnose(tpl, at)

            if (name := matched.group("field")) is not None:
                _check_field_name(name)
                fieldnames.add(name)

            cursor = matched.end()

        if (at := tpl.find("%", cursor, len(tpl))) != -1:
            self._diagnose(tpl, at)

        return frozenset(fieldnames)

    def _diagnose(self, tpl: str, at: int) -> tp.Never:
        if at == len(tpl) - 1:
            raise ValueError("incomplete placeholder")

        # Anything after `%` other than `%%` or `%(...)` is treated as a
        # disallowed positional placeholder (or stray `%`).
        if not tpl.startswith("%(", at):
            raise ValueError("positional fields are not supported")

        if (matched := self._re_prefix.match(tpl, at)) is None:
            raise ValueError("unclosed placeholder")

        if (end := matched.end()) == len(tpl):
            raise ValueError("incomplete placeholder")

        raise ValueError(f"unsupported conversion: {tpl[end]!r}")


class _BraceTemplateParser(_Parser):
    __slots__ = ("_formatter", "_re_spec")

    def __init__(self) -> None:
        from string import Formatter

        # Python Format Specification Mini-Language (3.11+ with `z`):
        #   [[fill]align][sign]["z"]["#"]["0"][width][grouping]["." prec][type]
        # Note: custom `__format__` specs (e.g. `datetime` `%Y-%m-%d`) are
        # intentionally rejected by this static check.
        fill = r"."
        aligns = r"<>=^"
        signs = r"-+ "
        width = r"\d*"
        seps = r",_"
        prec = r"\.\d+"
        cvts = r"bcdeEfFgGnosxX%"

        spec = (
            rf"(?:{fill}?[{aligns}])?[{signs}]?"
            r"z?#?0?"
            rf"{width}[{seps}]?(?:{prec})?[{cvts}]?"
        )

        self._formatter = Formatter()
        # `DOTALL` allows `\n` as a fill char; `\d` (without `re.ASCII`)
        # matches CPython `str.format`, which accepts Unicode decimal digits.
        self._re_spec = re.compile(spec, re.DOTALL)

    @tp.override
    def __call__(self, tpl: str, /) -> _Fieldnames:
        fieldnames = set()
        for _, field, spec, cvt in self._formatter.parse(tpl):
            if field is None:
                continue

            _check_field_name(field)

            if cvt is not None and cvt not in {"r", "s", "a"}:
                raise ValueError(f"invalid conversion: {cvt!r}")

            if spec is not None:
                if "{" in spec:
                    self._parse_nested_spec(spec, fieldnames)
                else:
                    self._check_static_spec(spec)

            fieldnames.add(field)

        return frozenset(fieldnames)

    def _check_static_spec(self, spec: str) -> None:
        if self._re_spec.fullmatch(spec) is None:
            raise ValueError(f"bad specifier: {spec!r}")

    def _parse_nested_spec(self, spec: str, fieldnames: set[str]) -> None:
        """`str.format()` / `str.format_map()` support level 2 nesting."""

        for lit, sub_field, sub_spec, sub_cvt in self._formatter.parse(spec):
            # Escaped braces (`{{` / `}}`) in `spec` yield `{`/`}` in `lit`,
            # which are never valid inside a Python format specifier.
            if "{" in lit or "}" in lit:
                raise ValueError(f"bad specifier: {spec!r}")
            if sub_field is None:
                continue

            # Other literal chars in `lit` (like `:` or `<`) are not regex-
            # checked here because nested fields can supply adjacent pieces
            # of the spec dynamically (e.g. `"{x::{w}}"` or `"{x:{f}<{w}}"`).
            _check_field_name(sub_field)

            if sub_cvt is not None and sub_cvt not in {"r", "s", "a"}:
                raise ValueError(f"invalid conversion: {sub_cvt!r}")

            if sub_spec:
                # CPython rejects level-3 nesting (`Max string recursion exceeded`).
                if "{" in sub_spec:
                    raise ValueError("nested format spec too deep")
                self._check_static_spec(sub_spec)

            fieldnames.add(sub_field)


class _DollarTemplateParser(_Parser):
    __slots__ = ("_re_token",)

    def __init__(self) -> None:
        # `Template.pattern` enforces ASCII identifiers `[_a-z][_a-z0-9]*`
        # and emits a zero-width `invalid` group match on malformed `$`.
        self._re_token = _StrTemplate.pattern

    @tp.override
    def __call__(self, tpl: str, /) -> _Fieldnames:
        fieldnames = set()
        for matched in self._re_token.finditer(tpl):
            if matched.group("invalid") is not None:
                self._diagnose(tpl, matched.start())

            name = matched.group("named") or matched.group("braced")
            if name is not None:
                fieldnames.add(name)

        return frozenset(fieldnames)

    def _diagnose(self, tpl: str, at: int) -> tp.Never:
        if at == len(tpl) - 1:
            raise ValueError("incomplete placeholder")

        nxt = tpl[at + 1]
        if nxt == "{":
            if (end := tpl.find("}", at + 2)) == -1:
                raise ValueError("unclosed placeholder")

            field = tpl[at + 2 : end]
            if not len(field):
                raise ValueError("empty placeholder")

            if field.isdecimal():
                raise ValueError("positional fields are not supported")

            raise ValueError(f"invalid field name: {field!r}")

        if nxt.isdigit():
            raise ValueError("positional fields are not supported")

        raise ValueError(f"invalid placeholder near {tpl[at : at + 2]!r}")


def _render_percent_style(tpl: str, fields: _Fields, /) -> str:
    return tpl % fields


def _render_brace_style(tpl: str, fields: _Fields, /) -> str:
    return tpl.format_map(fields)


def _render_dollar_style(tpl: str, fields: _Fields, /) -> str:
    return _StrTemplate(tpl).substitute(fields)


_PARSERS: dict[_Style, _Parser] = {
    "%": _PercentTemplateParser(),
    "{": _BraceTemplateParser(),
    "$": _DollarTemplateParser(),
}


_RENDERERS: dict[_Style, _Renderer] = {
    "%": _render_percent_style,
    "{": _render_brace_style,
    "$": _render_dollar_style,
}


# Concrete parser classes are singletons owned by `_PARSERS`; hide them from
# the module namespace after instantiation.
del _PercentTemplateParser, _BraceTemplateParser, _DollarTemplateParser
del _render_percent_style, _render_brace_style, _render_dollar_style


def unknown_style(sty: object, /) -> str:
    """Return the `ValueError` message for an unsupported style."""

    return f"unknown style: {sty!r}"


def _get_parser(sty: _Style) -> _Parser:
    try:
        return _PARSERS[sty]
    except KeyError:
        emsg = unknown_style(sty)
        raise ValueError(emsg) from None


def _get_renderer(sty: _Style) -> _Renderer:
    try:
        return _RENDERERS[sty]
    except KeyError:
        emsg = unknown_style(sty)
        raise ValueError(emsg) from None


@lru_cache(maxsize=1024)
def _parse_fields(sty: _Style, tpl: str) -> _Fieldnames:
    """Return the fields a template names, parsing it once.

    The cached value is immutable, so callers can share it safely.
    """

    parse = _get_parser(sty)
    return parse(tpl) if len(tpl) else frozenset()


def validate_template(
    sty: _Style, tpl: str, fields: _Fields | None = None
) -> None:
    """Parse a template and optionally check its fields.

    The static parse is cached by `(style, template)`. With `fields=None`,
    only syntax and field-name grammar are checked. With a mapping, every
    named field must be present; `fields={}` therefore requires a template
    with no fields. Only key presence, not runtime value types, is checked.
    """

    tpl_fields = _parse_fields(sty, tpl)

    if fields is not None:
        missings = [name for name in tpl_fields if name not in fields]
        if missings:
            raise ValueError(f"missing fields: {sorted(missings)!r}")


def render_template(sty: _Style, tpl: str, fields: _Fields) -> str:
    """Render one nested template; this does not validate it."""

    return _get_renderer(sty)(tpl, fields)
