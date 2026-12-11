import logging

import pytest

from statelog.logging._level_palette import BuiltinLevelPalette, default_palette


@pytest.fixture(autouse=True)
def _restore_palette():
    """Snapshot and restore `default_palette` around each test."""
    saved_templates = dict(default_palette._templates)
    saved_fallback = default_palette._fallback
    yield
    default_palette._templates.clear()
    default_palette._templates.update(saved_templates)
    default_palette._fallback = saved_fallback


# --- Singleton construction ---


def test_construction_returns_shared_instance_without_resetting():
    assert BuiltinLevelPalette() is default_palette
    default_palette.set(20, "\033[42m%s\033[0m")
    assert BuiltinLevelPalette() is default_palette
    assert default_palette.format(20) == "\033[42mINFO\033[0m"


def test_init_overwrites_templates_and_fallback_on_singleton():
    before_error = default_palette.format("ERROR")
    before_fallback = default_palette.format(80)

    inst = BuiltinLevelPalette(
        templates={
            "INFO": "\033[42m%s\033[0m",
            10: "\033[47m%s\033[0m",
            "CUSTOM_UNREGISTERED": "\033[44m%s\033[0m",
        }
    )
    assert inst is default_palette
    assert default_palette.format("INFO") == "\033[42mINFO\033[0m"
    assert default_palette.format("DEBUG") == "\033[47mDEBUG\033[0m"
    assert (
        default_palette.format("CUSTOM_UNREGISTERED")
        == "\033[44mCUSTOM_UNREGISTERED\033[0m"
    )
    assert default_palette.format("ERROR") == before_error
    assert default_palette.format(80) == before_fallback

    BuiltinLevelPalette(fallback="\033[38m%s\033[0m")
    assert default_palette.format(80) == "\033[38mLevel 80\033[0m"
    assert default_palette.format("INFO") == "\033[42mINFO\033[0m"

    BuiltinLevelPalette(
        templates={"ERROR": "\033[41m%s\033[0m"}, fallback="\033[35m%s\033[0m"
    )
    assert default_palette.format("ERROR") == "\033[41mERROR\033[0m"
    assert default_palette.format(80) == "\033[35mLevel 80\033[0m"

    BuiltinLevelPalette(templates={})
    assert default_palette.format("ERROR") == "\033[41mERROR\033[0m"
    assert default_palette.format(80) == "\033[35mLevel 80\033[0m"


@pytest.mark.parametrize(
    "templates",
    [
        pytest.param([("INFO", "%s")], id="list-of-pairs"),
        pytest.param("INFO", id="str"),
        pytest.param(123, id="int"),
    ],
)
def test_init_rejects_non_mapping_templates(templates):
    with pytest.raises(TypeError, match="Mapping"):
        BuiltinLevelPalette(templates=templates)


@pytest.mark.parametrize(
    ("kwargs", "exc_type"),
    [
        pytest.param(
            {"templates": {"INFO": "\033[42m%s\033[0m", True: "%s"}},
            TypeError,
            id="bad-level-bool",
        ),
        pytest.param(
            {"templates": {"INFO": "\033[42m%s\033[0m", None: "%s"}},
            TypeError,
            id="bad-level-none",
        ),
        pytest.param(
            {
                "templates": {
                    "INFO": "\033[42m%s\033[0m",
                    "DEBUG": "no placeholder",
                }
            },
            ValueError,
            id="bad-template",
        ),
        pytest.param(
            {"templates": {"INFO": "\033[42m%s\033[0m"}, "fallback": 123},
            TypeError,
            id="bad-fallback-type",
        ),
        pytest.param(
            {
                "templates": {"INFO": "\033[42m%s\033[0m"},
                "fallback": "no placeholder",
            },
            ValueError,
            id="bad-fallback-template",
        ),
    ],
)
def test_init_validates_atomically_without_partial_mutation(kwargs, exc_type):
    before_info = default_palette.format("INFO")
    before_debug = default_palette.format("DEBUG")
    before_fallback = default_palette.format(80)

    with pytest.raises(exc_type):
        BuiltinLevelPalette(**kwargs)

    assert default_palette.format("INFO") == before_info
    assert default_palette.format("DEBUG") == before_debug
    assert default_palette.format(80) == before_fallback


# --- format ---


@pytest.mark.parametrize(
    ("level", "expected"),
    [
        pytest.param("INFO", "\033[32mINFO\033[0m", id="info-by-name"),
        pytest.param("DEBUG", "\033[37mDEBUG\033[0m", id="debug-by-name"),
        pytest.param(
            "CRITICAL", "\033[41mCRITICAL\033[0m", id="critical-by-name"
        ),
        pytest.param(20, "\033[32mINFO\033[0m", id="info-by-levelno"),
        pytest.param(10, "\033[37mDEBUG\033[0m", id="debug-by-levelno"),
        pytest.param(80, "\033[36mLevel 80\033[0m", id="unknown-levelno"),
        pytest.param(
            "NOT_A_LEVEL", "\033[36mNOT_A_LEVEL\033[0m", id="unregistered-name"
        ),
    ],
)
def test_format_level(level, expected):
    assert default_palette.format(level) == expected


@pytest.mark.parametrize(
    "level",
    [
        pytest.param(True, id="bool-true"),
        pytest.param(False, id="bool-false"),
        pytest.param(3.5, id="float"),
        pytest.param(None, id="none"),
        pytest.param(b"INFO", id="bytes"),
    ],
)
def test_format_raises_typeerror_for_non_log_level(level):
    with pytest.raises(TypeError):
        default_palette.format(level)


# --- set and set_fallback ---


@pytest.mark.parametrize(
    ("level", "expected"),
    [
        pytest.param(20, "\033[42mINFO\033[0m", id="by-levelno"),
        pytest.param("INFO", "\033[42mINFO\033[0m", id="by-name"),
        pytest.param(
            "NOT_A_LEVEL", "\033[42mNOT_A_LEVEL\033[0m", id="unregistered-name"
        ),
    ],
)
def test_set_recolors(level, expected):
    default_palette.set(level, "\033[42m%s\033[0m")
    assert default_palette.format(level) == expected


@pytest.mark.parametrize(
    ("level", "template"),
    [
        pytest.param(True, "\033[42m%s\033[0m", id="bool-true"),
        pytest.param(False, "\033[42m%s\033[0m", id="bool-false"),
        pytest.param("INFO", 123, id="template-int"),
        pytest.param("INFO", None, id="template-none"),
        pytest.param("INFO", b"%s", id="template-bytes"),
    ],
)
def test_set_raises_typeerror(level, template):
    with pytest.raises(TypeError):
        default_palette.set(level, template)


def test_custom_level_registered_via_stdlib():
    logging.addLevelName(70, "ULTRA_CRITICAL")
    default_palette.set(70, "\033[45m%s\033[0m")
    assert default_palette.format(70) == "\033[45mULTRA_CRITICAL\033[0m"
    assert (
        default_palette.format("ULTRA_CRITICAL")
        == "\033[45mULTRA_CRITICAL\033[0m"
    )


def test_set_before_register_promotes_levelno_template_on_format(monkeypatch):
    default_palette.set(75, "\033[45m%s\033[0m")
    monkeypatch.setitem(logging._levelToName, 75, "PROMOTED_BY_NAME")
    monkeypatch.setitem(logging._nameToLevel, "PROMOTED_BY_NAME", 75)

    assert (
        default_palette.format("PROMOTED_BY_NAME")
        == "\033[45mPROMOTED_BY_NAME\033[0m"
    )
    assert "Level 75" not in default_palette._templates
    assert "PROMOTED_BY_NAME" in default_palette._templates
    assert default_palette.format(75) == "\033[45mPROMOTED_BY_NAME\033[0m"


def test_registered_custom_level_without_template_uses_fallback(monkeypatch):
    monkeypatch.setitem(logging._levelToName, 76, "REGISTERED_FALLBACK")
    monkeypatch.setitem(logging._nameToLevel, "REGISTERED_FALLBACK", 76)

    assert (
        default_palette.format("REGISTERED_FALLBACK")
        == "\033[36mREGISTERED_FALLBACK\033[0m"
    )


@pytest.mark.parametrize(
    "level", [pytest.param(None, id="none"), pytest.param(3.5, id="float")]
)
def test_level_coercion_helpers_reject_non_log_level(level):
    with pytest.raises(TypeError):
        BuiltinLevelPalette._to_levelno(level)
    with pytest.raises(TypeError):
        BuiltinLevelPalette._to_levelname(level)


def test_set_fallback():
    default_palette.set_fallback("\033[38m%s\033[0m")
    assert default_palette.format(80) == "\033[38mLevel 80\033[0m"


def test_set_fallback_raises_typeerror_for_non_str():
    with pytest.raises(TypeError):
        default_palette.set_fallback(123)  # type: ignore[bad-argument-type]


@pytest.mark.parametrize(
    "template",
    [
        pytest.param("no placeholder", id="no-placeholder"),
        pytest.param("%s %s", id="two-placeholders"),
        pytest.param("%d", id="numeric-conversion"),
        pytest.param("%", id="incomplete-placeholder"),
        pytest.param("%(name)s", id="mapping-placeholder"),
    ],
)
def test_set_and_set_fallback_reject_invalid_template_without_mutating(
    template,
):
    before_info = default_palette.format("INFO")
    before_fallback = default_palette.format(80)

    with pytest.raises(ValueError, match="Invalid level template"):
        default_palette.set("INFO", template)
    with pytest.raises(ValueError, match="Invalid level template"):
        default_palette.set_fallback(template)

    assert default_palette.format("INFO") == before_info
    assert default_palette.format(80) == before_fallback
