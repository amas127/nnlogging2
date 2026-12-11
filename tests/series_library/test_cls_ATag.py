import dataclasses
import operator

import pytest

from statelog.series_library._series_id import ATag

_CASES = [
    pytest.param("phase", "train", id="named"),
    pytest.param(None, "acc", id="anonymous"),
    pytest.param("", "acc", id="empty-dim"),
    pytest.param(None, "", id="empty-val"),
    pytest.param(None, "a\nb", id="newline-val"),
    pytest.param(None, "λ", id="unicode-val"),
]


@pytest.mark.parametrize(("dim", "val"), _CASES)
def test_construction_and_repr(dim, val):
    tag = ATag(dim=dim, val=val)
    assert (tag.dim, tag.val) == (dim, val)
    assert str(tag) == repr(tag) == f"ATag(dim={dim!r}, val={val!r})"


@pytest.mark.parametrize(
    ("kwargs", "match"),
    [
        pytest.param({"dim": 1, "val": "train"}, r"ATag\.dim", id="dim-int"),
        pytest.param(
            {"dim": b"phase", "val": "train"}, r"ATag\.dim", id="dim-bytes"
        ),
        pytest.param({"dim": None, "val": None}, r"ATag\.val", id="val-none"),
        pytest.param({"dim": None, "val": 1}, r"ATag\.val", id="val-int"),
        pytest.param(
            {"dim": None, "val": b"acc"}, r"ATag\.val", id="val-bytes"
        ),
    ],
)
def test_invalid_fields_raise_typeerror(kwargs, match):
    with pytest.raises(TypeError, match=match):
        ATag(**kwargs)  # type: ignore


def test_eq_hash_and_str_subclass():
    tag = ATag(type("Dim", (str,), {})("phase"), "train")
    same = ATag("phase", "train")
    assert tag is not same
    assert tag == same
    assert hash(tag) == hash(same)
    assert tag != ATag("other-dim", "train")
    assert tag != ATag("phase", "other-val")
    assert tag != ("phase", "train")


@pytest.mark.parametrize(
    "field", [pytest.param("dim", id="dim"), pytest.param("val", id="val")]
)
def test_frozen_raises_frozeninstanceerror(field):
    with pytest.raises(dataclasses.FrozenInstanceError):
        setattr(ATag("phase", "train"), field, "other")


def test_unorderable_raises_typeerror():
    with pytest.raises(TypeError):
        operator.lt(ATag("phase", "train"), ATag("phase", "train"))  # type: ignore[bad-argument-type]
