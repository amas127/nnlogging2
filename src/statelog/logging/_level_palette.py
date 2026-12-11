import threading
from logging import _levelToName as _level2name, _nameToLevel as _name2level

import statelog._typings as tp
from statelog._helpers import assert_never_type, typename

__all__ = ["BuiltinLevelPalette", "LevelPalette", "default_palette"]


class LevelPalette(tp.Protocol):
    def format(self, level: tp.LogLevel, /) -> str: ...


class BuiltinLevelPalette(LevelPalette):
    """ANSI color palette for stdlib logging levels.

    Map logging level names to ANSI color templates. Any level without an
    explicit template defaults to a fallback color.

    Notes:
      - Instantiation returns the process-wide instance.
      - *Thread-Safe*: Read-write ops are synchronized with an internal lock.
    """

    _singleton: tp.ClassVar[tp.Self]
    _init_lock: tp.ClassVar[threading.Lock] = threading.Lock()

    _lock: threading.Lock
    _templates: dict[str, str]
    _fallback: str

    def __new__(
        cls,
        templates: tp.Mapping[tp.LogLevel, str] | None = None,
        fallback: str | None = None,
    ) -> tp.Self:
        """Return the singleton, optionally overwriting templates and/or fallback.

        Untouched entries in the shared palette are preserved. All inputs are
        validated before acquiring any lock, so a rejected call never mutates
        the palette.
        """

        validated: dict[str, str] = {}
        if templates is not None:
            if not isinstance(templates, tp.Mapping):
                emsg = f"Expected a Mapping of templates, but got {typename(templates)!r}"
                raise TypeError(emsg)
            for level, template in templates.items():
                cls._validate_level(level)
                cls._validate_template(template)
                levelname = cls._to_levelname(level)
                if levelname is None:
                    levelname = tp.cast(str, level)
                validated[levelname] = template

        if fallback is not None:
            cls._validate_template(fallback)

        with cls._init_lock:
            if not hasattr(cls, "_singleton"):
                obj = super().__new__(cls)
                cls._singleton = obj

                obj._lock = threading.Lock()
                obj._templates = {
                    "CRITICAL": "\033[41m%s\033[0m",
                    "ERROR": "\033[31m%s\033[0m",
                    "WARNING": "\033[33m%s\033[0m",
                    "INFO": "\033[32m%s\033[0m",
                    "DEBUG": "\033[37m%s\033[0m",
                }
                obj._fallback = "\033[36m%s\033[0m"
            else:
                obj = cls._singleton

        if validated or fallback is not None:
            with obj._lock:
                if validated:
                    obj._templates.update(validated)
                if fallback is not None:
                    obj._fallback = fallback

        return obj

    @staticmethod
    def _validate_level(level: object) -> None:
        # `bool` is an `int` subclass but is never a meaningful level number.
        if isinstance(level, bool) or not isinstance(level, (int, str)):
            emsg = (
                f"Expected a LogLevel like object, but got {typename(level)!r}"
            )
            raise TypeError(emsg)

    @staticmethod
    def _validate_template(template: object) -> None:
        if not isinstance(template, str):
            emsg = f"Expected a str template, but got {typename(template)!r}"
            raise TypeError(emsg)
        try:
            template % ""
        except (TypeError, ValueError) as exc:
            emsg = f"Invalid level template: {template!r}"
            raise ValueError(emsg) from exc

    @staticmethod
    def _to_levelno(level: tp.LogLevel) -> int | None:
        if isinstance(level, int):
            return level
        elif isinstance(level, str):
            return _name2level.get(level)
        assert_never_type(level)

    @staticmethod
    def _to_levelname(level: tp.LogLevel) -> str | None:
        if isinstance(level, str):  # Return None if unregistered
            return level if level in _name2level else None
        elif isinstance(level, int):
            return _level2name.get(level, f"Level {level}")
        assert_never_type(level)

    def format(self, level: tp.LogLevel) -> str:
        """Return a colored display string for a level.

        `level` can be a level name or an integer level number. A level
        number is rendered even when it is not registered; an unregistered
        name is rendered as given. A level without its own template is
        rendered with the fallback template. A type other than `int` or `str`
        raises `TypeError`; `bool` is rejected despite being an `int`
        subclass.
        """

        self._validate_level(level)

        templates = self._templates
        with self._lock:
            levelname_reg = self._to_levelname(level)
            if levelname_reg is None:  # Unregistered level name
                levelname = tp.cast(str, level)
                template = templates.get(levelname, self._fallback)
            else:
                levelname = levelname_reg
                template = templates.get(levelname)
                if template is None:  # Not found in palette
                    levelname_no = f"Level {self._to_levelno(level)}"
                    if levelname_no in templates:  # Found levelno
                        template = templates.pop(levelname_no)
                        templates[levelname] = template
                    else:  # Cannot found both levelname and levelno
                        template = self._fallback

        return template % levelname

    def set(self, level: tp.LogLevel, template: str) -> None:
        """Set the color template for one level.

        The template is `%`-formatted with the level name. The level accepts
        an integer or a name; an unregistered name is stored as given, so it
        can be configured before the name is registered. `bool` is rejected
        despite being an `int` subclass. A non-`str` template raises
        `TypeError`; an invalid `%` template raises `ValueError`.
        """

        self._validate_level(level)
        self._validate_template(template)

        levelname = self._to_levelname(level)
        if levelname is None:
            levelname = tp.cast(str, level)

        with self._lock:
            self._templates[levelname] = template

    def set_fallback(self, template: str) -> None:
        """Set the color template for levels without one of their own.

        A non-`str` template raises `TypeError`; an invalid `%` template
        raises `ValueError`.
        """

        self._validate_template(template)
        with self._lock:
            self._fallback = template


default_palette = BuiltinLevelPalette()
