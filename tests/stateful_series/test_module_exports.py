import pytest

import statelog.stateful_series as ss
import statelog.stateful_series.series as series_pkg
import statelog.stateful_series.states as states_pkg

_SERIES = {
    "BuiltinDataRouter",
    "DataRouter",
    "SeriesProvider",
    "StatefulSeries",
    "WindowedFloatingSeries",
    "default_router",
}
_STATES = {
    "StateMaintainer",
    "StateMaintainerFactory",
    "WindowedFloatLast",
    "WindowedFloatMax",
    "WindowedFloatMean",
    "WindowedFloatMedian",
    "WindowedFloatMin",
    "WindowedFloatSum",
}


@pytest.mark.parametrize(
    ("pkg", "expected"),
    [
        pytest.param(ss, _SERIES | _STATES, id="package"),
        pytest.param(series_pkg, _SERIES, id="series"),
        pytest.param(states_pkg, _STATES, id="states"),
    ],
)
def test_exports_are_exact_and_resolvable(pkg, expected):
    assert set(pkg.__all__) == expected
    for name in pkg.__all__:
        assert hasattr(pkg, name), name
