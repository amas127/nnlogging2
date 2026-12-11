import threading

from statelog.series_library._series_registry import (
    SeriesLibrary,
    SeriesLibraryRegistry,
)


def test_library_lookup_by_name():
    registry = SeriesLibraryRegistry()
    loss = registry.get_or_create_library("loss")
    assert isinstance(loss, SeriesLibrary)
    assert registry.get_or_create_library("loss") is loss
    assert registry.get_or_create_library("acc") is not loss


def test_concurrent_first_calls_return_one_library():
    registry = SeriesLibraryRegistry()
    barrier = threading.Barrier(8)
    seen: list[SeriesLibrary] = []
    seen_lock = threading.Lock()
    errors: list[BaseException] = []

    def worker() -> None:
        try:
            barrier.wait(timeout=5)
            library = registry.get_or_create_library("loss")
            with seen_lock:
                seen.append(library)
        except BaseException as exc:  # noqa: BLE001
            errors.append(exc)

    threads = [threading.Thread(target=worker) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert errors == []
    assert len(seen) == 8
    assert len({id(lib) for lib in seen}) == 1
