"""Behavior of `SeriesLibrary`, the cancellation-aware series table."""

import threading

import pytest

from statelog._typings import WILDCARD
from statelog.series_library._series_id import SeriesId
from statelog.series_library._series_registry import (
    ASeriesWithMeta,
    SeriesLibrary,
)
from statelog.stateful_series import WindowedFloatingSeries


def _sid(name: str = "loss") -> SeriesId:
    return SeriesId(name, None)


def _spawn(target, *args, errors, name=None):
    def run():
        try:
            target(*args)
        except BaseException as exc:  # noqa: BLE001 - surfaced by the test
            errors.append(exc)

    return threading.Thread(target=run, daemon=True, name=name)


def _join(*threads: threading.Thread) -> None:
    for thread in threads:
        thread.join(timeout=5)
        assert not thread.is_alive()


def _parked_factory(entered: threading.Event, release: threading.Event):
    def factory():
        entered.set()
        assert release.wait(timeout=5)
        return WindowedFloatingSeries()

    return factory


class _Fatal(BaseException):
    """Non-`Exception` error standing in for interpreter-level failures."""


class _BlockingSeries(WindowedFloatingSeries):
    def __init__(self) -> None:
        super().__init__()
        self.seen: list[float] = []
        self.block = False
        self.started = threading.Event()
        self.release = threading.Event()

    def update(self, data, /) -> None:
        self.seen.append(data)
        if self.block:
            self.started.set()
            self.release.wait(timeout=5)
        super().update(data)


# --- Single-threaded lifecycle ---


def test_update_snapshot_contains_get_state_and_drop_lifecycle():
    library = SeriesLibrary()
    sid = _sid()
    acc = _sid("acc")
    assert sid not in library

    library.update(sid, 0.5, WindowedFloatingSeries)
    assert sid in library
    library.update(sid, 1.0)
    library.update(sid, 2.0, lambda: (_ for _ in ()).throw(AssertionError()))
    assert library.snapshot(sid) == (0.5, 1.0, 2.0)
    assert library.get_state(sid, ("last",)) == {"last": 2.0}
    assert library._creation_status == {}

    snap = library.snapshot()
    del snap[sid]
    assert library.snapshot() == {sid: (0.5, 1.0, 2.0)}

    library.drop(sid)
    assert sid not in library
    assert library.snapshot(sid) is None

    library.update(sid, 1.0, WindowedFloatingSeries)
    library.update(acc, 0.9, WindowedFloatingSeries)
    library.drop(WILDCARD)
    assert library.snapshot() == {}


def test_get_state_missing_and_rejects_factory_argument():
    library = SeriesLibrary()
    sid = _sid()
    with pytest.raises(ValueError, match="call update"):
        library.get_state(sid, ("last",))
    with pytest.raises(TypeError):
        library.get_state(sid, ("last",), WindowedFloatingSeries)  # type: ignore
    with pytest.raises(TypeError):
        library.get_state(
            sid,
            ("last",),
            sfactory=WindowedFloatingSeries,  # type: ignore[unexpected-keyword]
        )
    assert library.snapshot() == {}
    assert library._creation_status == {}


def test_missing_series_without_factory_raises_valueerror():
    library = SeriesLibrary()
    with pytest.raises(ValueError, match="pass a factory"):
        library.update(_sid(), 0.5)
    assert library.snapshot(_sid()) is None


def test_drop_exact_for_absent_series_raises_keyerror():
    library = SeriesLibrary()
    sid = _sid()
    with pytest.raises(KeyError):
        library.drop(sid)
    library.update(sid, 1.0, WindowedFloatingSeries)
    assert library.snapshot(sid) == (1.0,)


@pytest.mark.parametrize("method", ["snapshot", "drop"])
@pytest.mark.parametrize(
    "selector",
    [
        pytest.param("loss", id="str"),
        pytest.param(None, id="none"),
        pytest.param(object(), id="object"),
    ],
)
def test_selector_rejects_unknown_type(method, selector):
    with pytest.raises(TypeError):
        getattr(SeriesLibrary(), method)(selector)


def test_provider_may_return_a_wrapped_series():
    library = SeriesLibrary()
    sid = _sid()
    wrapped = ASeriesWithMeta(WindowedFloatingSeries(), meta="tag")
    library.update(sid, 0.5, lambda: wrapped)
    assert library.snapshot(sid) == (0.5,)


@pytest.mark.parametrize(
    ("provider", "match"),
    [
        pytest.param(
            lambda: object(),
            "Expected ASeries or ASeriesWithMeta, but got 'object'",
            id="plain-object",
        ),
        pytest.param(
            lambda: WindowedFloatingSeries,
            "Expected ASeries or ASeriesWithMeta, but got "
            "'WindowedFloatingSeries'",
            id="class-not-instance",
        ),
    ],
)
def test_invalid_provider_result_raises_typeerror(provider, match):
    library = SeriesLibrary()
    sid = _sid()
    with pytest.raises(TypeError, match=match):
        library.update(sid, 0.5, provider)  # type: ignore[bad-argument-type]
    assert library.snapshot() == {}
    library.update(sid, 1.0, WindowedFloatingSeries)
    assert library.snapshot(sid) == (1.0,)


@pytest.mark.parametrize(
    "exc_type",
    [
        pytest.param(RuntimeError, id="runtime-error"),
        pytest.param(KeyboardInterrupt, id="keyboard-interrupt"),
        pytest.param(SystemExit, id="system-exit"),
        pytest.param(_Fatal, id="custom-baseexception"),
    ],
)
def test_failed_first_update_rolls_back_cell(exc_type):
    # ADR-0003 D7: a failed first update installs nothing, BaseException too.
    library = SeriesLibrary()
    sid = _sid()

    class _FailingUpdateSeries(WindowedFloatingSeries):
        def update(self, data, /) -> None:
            raise exc_type("boom")

    with pytest.raises(exc_type, match="boom"):
        library.update(sid, 1.0, _FailingUpdateSeries)

    assert library.snapshot() == {}
    assert library._creation_status == {}
    with pytest.raises(ValueError, match="pass a factory"):
        library.update(sid, 1.0)
    library.update(sid, 1.0, WindowedFloatingSeries)
    assert library.snapshot(sid) == (1.0,)


@pytest.mark.parametrize(
    "exc_type",
    [
        pytest.param(RuntimeError, id="runtime-error"),
        pytest.param(KeyboardInterrupt, id="keyboard-interrupt"),
    ],
)
def test_provider_failure_releases_creation_token(exc_type):
    library = SeriesLibrary()

    def broken():
        raise exc_type("boom")

    with pytest.raises(exc_type, match="boom"):
        library.update(_sid(), 1.0, broken)
    assert library._creation_status == {}


# --- Concurrency and cancellation ---


def test_failed_baseexception_winner_leaves_the_loser_its_own_cell():
    # ADR-0003 D7 / AUD-03: winner installs and fails with SystemExit while
    # loser is parked in its provider; loser must reach setdefault after rollback.
    library = SeriesLibrary()
    sid = _sid()
    loser_in_factory = threading.Event()
    winner_failed = threading.Event()
    errors: list[BaseException] = []

    class _FailingWinner(WindowedFloatingSeries):
        def update(self, data, /) -> None:
            raise SystemExit("boom")

    def loser_factory():
        loser_in_factory.set()
        assert winner_failed.wait(timeout=5)
        return WindowedFloatingSeries()

    def winner() -> None:
        try:
            library.update(sid, 2.0, _FailingWinner)
        finally:
            winner_failed.set()

    loser_t = _spawn(library.update, sid, 1.0, loser_factory, errors=errors)
    winner_t = _spawn(winner, errors=errors)
    loser_t.start()
    assert loser_in_factory.wait(timeout=5)
    winner_t.start()
    _join(loser_t, winner_t)

    assert [type(exc) for exc in errors] == [SystemExit]
    assert library.snapshot(sid) == (1.0,)
    assert library._creation_status == {}


def test_concurrent_first_update_keeps_both_values():
    library = SeriesLibrary()
    sid = _sid()
    barrier = threading.Barrier(2)
    created: list[WindowedFloatingSeries] = []
    created_lock = threading.Lock()
    errors: list[BaseException] = []

    def factory():
        barrier.wait(timeout=5)
        series = WindowedFloatingSeries()
        with created_lock:
            created.append(series)
        return series

    threads = [
        _spawn(library.update, sid, v, factory, errors=errors)
        for v in (1.0, 2.0)
    ]
    for t in threads:
        t.start()
    _join(*threads)

    assert errors == []
    assert len(created) == 2
    values = library.snapshot(sid)
    assert values is not None and set(values) == {1.0, 2.0}


@pytest.mark.parametrize(
    ("action", "expected"),
    [
        pytest.param(
            lambda lib: lib.snapshot(), {_sid(): (0.5,)}, id="snapshot"
        ),
        pytest.param(lambda lib: lib.drop(WILDCARD), {}, id="drop-wildcard"),
    ],
)
def test_factory_may_reenter_library_without_deadlock(action, expected):
    library = SeriesLibrary()
    sid = _sid()
    entered = threading.Event()
    errors: list[BaseException] = []

    def factory():
        entered.set()
        action(library)
        return WindowedFloatingSeries()

    t = _spawn(library.update, sid, 0.5, factory, errors=errors)
    t.start()
    _join(t)

    assert entered.is_set()
    assert errors == []
    assert library.snapshot() == expected
    assert library._creation_status == {}


def test_drop_wildcard_cancels_in_flight_creators_and_allows_next_first_use():
    library = SeriesLibrary()
    sids = [_sid("loss"), _sid("acc")]
    entered = [threading.Event(), threading.Event()]
    release = [threading.Event(), threading.Event()]
    errors: list[BaseException] = []

    threads = [
        _spawn(
            library.update,
            sids[i],
            float(i),
            _parked_factory(entered[i], release[i]),
            errors=errors,
        )
        for i in range(2)
    ]
    for t in threads:
        t.start()
    for e in entered:
        assert e.wait(timeout=5)

    library.drop(WILDCARD)
    for r in release:
        r.set()
    _join(*threads)

    assert errors == []
    assert library.snapshot() == {}
    assert library._creation_status == {}

    library.update(sids[0], 2.0, WindowedFloatingSeries)
    assert library.snapshot(sids[0]) == (2.0,)
    assert library._creation_status == {}


def test_exact_drop_cancels_in_flight_creator_after_cell_exists():
    library = SeriesLibrary()
    sid = _sid()
    barrier = threading.Barrier(2)
    release_second = threading.Event()
    errors: list[BaseException] = []

    def factory():
        barrier.wait(timeout=5)
        if threading.current_thread().name == "first":
            return WindowedFloatingSeries()
        assert release_second.wait(timeout=5)
        return WindowedFloatingSeries()

    first = _spawn(
        library.update, sid, 1.0, factory, errors=errors, name="first"
    )
    second = _spawn(
        library.update, sid, 2.0, factory, errors=errors, name="second"
    )
    first.start()
    second.start()
    _join(first)
    assert errors == [] and library.snapshot(sid) == (1.0,)

    library.drop(sid)
    release_second.set()
    _join(second)
    assert errors == [] and library.snapshot(sid) is None


def test_exact_drop_leaves_unrelated_in_flight_creator():
    library = SeriesLibrary()
    dropped, kept = _sid("dropped"), _sid("kept")
    entered, release = threading.Event(), threading.Event()
    errors: list[BaseException] = []
    library.update(dropped, 0.0, WindowedFloatingSeries)

    updater = _spawn(
        library.update,
        kept,
        1.0,
        _parked_factory(entered, release),
        errors=errors,
    )
    updater.start()
    assert entered.wait(timeout=5)

    library.drop(dropped)
    release.set()
    _join(updater)
    assert errors == []
    assert library.snapshot(dropped) is None
    assert library.snapshot(kept) == (1.0,)


def test_in_flight_creator_survives_missing_get_state_and_absent_drop():
    library = SeriesLibrary()
    sid = _sid()
    entered, release = threading.Event(), threading.Event()
    errors: list[BaseException] = []

    updater = _spawn(
        library.update,
        sid,
        1.0,
        _parked_factory(entered, release),
        errors=errors,
    )
    updater.start()
    assert entered.wait(timeout=5)

    with pytest.raises(ValueError, match="call update"):
        library.get_state(sid, ("last",))
    with pytest.raises(KeyError):
        library.drop(sid)

    release.set()
    _join(updater)
    assert errors == []
    assert library.snapshot(sid) == (1.0,)
    assert library._creation_status == {}


def test_drop_waits_for_an_in_flight_update():
    library = SeriesLibrary()
    sid = _sid()
    created: list[_BlockingSeries] = []
    errors: list[BaseException] = []

    def factory():
        series = _BlockingSeries()
        created.append(series)
        return series

    library.update(sid, 0.0, factory)
    raw = created[0]
    raw.block = True

    updater = _spawn(library.update, sid, 1.0, errors=errors)
    updater.start()
    assert raw.started.wait(timeout=5)

    drop_attempted = threading.Event()
    dropper = _spawn(
        lambda: (drop_attempted.set(), library.drop(sid)), errors=errors
    )
    dropper.start()
    assert drop_attempted.wait(timeout=5)
    dropper.join(timeout=0.1)
    assert dropper.is_alive()

    raw.release.set()
    _join(updater, dropper)
    assert errors == []
    assert raw.seen == [0.0, 1.0]
    assert library.snapshot(sid) is None
