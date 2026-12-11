import pytest

from statelog._helpers import assert_never_type


@pytest.mark.parametrize(
    ("obj", "expected"),
    [
        pytest.param(3, "'int'", id="int-instance"),
        pytest.param(int, "'int'", id="int-class"),
        pytest.param(None, "'NoneType'", id="none"),
        pytest.param("text", "'str'", id="str-instance"),
    ],
)
def test_default_message_is_the_typename(obj, expected):
    with pytest.raises(TypeError) as ei:
        assert_never_type(obj)
    assert str(ei.value) == expected


def test_custom_message_wins():
    with pytest.raises(TypeError, match="custom message"):
        assert_never_type(3, "custom message")  # type: ignore[bad-argument-type]
