import statelog._helpers as hp


def test_all_exports_are_exact_and_resolvable():
    # `check_*` helpers are used by `_series_id` but deliberately unexported.
    assert set(hp.__all__) == {
        "assert_never",
        "assert_never_type",
        "get_logger",
        "is_style",
        "is_true_collection",
        "to_levelname",
        "to_levelno",
        "typename",
    }
    assert all(hasattr(hp, name) for name in hp.__all__)
