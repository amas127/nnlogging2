import pytest

import statelog.series_library as sl
import statelog.series_library._series_id as sid_mod

_SID_EXPORTS = {
    "NOTAG",
    "ATag",
    "SeriesId",
    "SeriesIdLike",
    "SeriesIdName",
    "SeriesIdNameLike",
    "SeriesIdTags",
    "SeriesIdTagsLike",
    "coerce_series_id",
    "is_series_id",
}


@pytest.mark.parametrize(
    ("mod", "expected"),
    [
        pytest.param(sid_mod, _SID_EXPORTS, id="series-id"),
        pytest.param(
            sl,
            _SID_EXPORTS
            | {
                "WILDCARD",
                "ASeriesWithMeta",
                "SeriesLibrary",
                "SeriesLibraryRegistry",
                "default_registry",
            },
            id="package",
        ),
    ],
)
def test_all_exports_are_exact_and_resolvable(mod, expected):
    assert set(mod.__all__) == expected
    for name in mod.__all__:
        assert hasattr(mod, name), name
