import pytest

from statelog.series_library._series_id import NOTAG, ATag, _coerce_tags


@pytest.mark.parametrize(
    "tags",
    [pytest.param(None, id="none"), pytest.param(([], {}), id="empty-pair")],
)
def test_empty_forms_return_notag(tags):
    assert _coerce_tags(tags) is NOTAG


@pytest.mark.parametrize(
    "tags",
    [
        pytest.param("loss", id="bare-string"),
        pytest.param("ab", id="two-char-string"),
        pytest.param((tag for tag in ["loss"]), id="generator"),
        pytest.param({"split": 1}, id="mapping-non-str-value"),
        pytest.param({1: "train"}, id="mapping-non-str-key"),
        pytest.param(
            frozenset({ATag(None, "loss"), "loss"}), id="mixed-atag-str"
        ),
        pytest.param(("loss", {"split": "train"}, "extra"), id="three-tuple"),
    ],
)
def test_unsupported_objects_raise_typeerror(tags):
    with pytest.raises(TypeError, match="Expected tags like object"):
        _coerce_tags(tags)  # type: ignore[bad-argument-type]


@pytest.mark.parametrize(
    "tags",
    [
        pytest.param(({"split": "train"}, ["loss"]), id="swapped-sides"),
        pytest.param(range(2), id="range"),
        pytest.param(("loss", {"split": "train"}), id="bare-string-anons"),
        pytest.param((["loss"], {"split": 1}), id="non-str-named-value"),
        pytest.param((["loss"], ["train"]), id="list-instead-of-mapping"),
    ],
)
def test_bad_pairs_raise_typeerror(tags):
    with pytest.raises(
        TypeError, match="Expected anonymous tags followed by named tags"
    ):
        _coerce_tags(tags)  # type: ignore[bad-argument-type]
