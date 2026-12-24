import threading
from concurrent.futures import ThreadPoolExecutor

from inventory.service import OutOfStockError, ReservationService
from inventory.store import StockStore

# Long enough that unprotected threads always overlap between read and write.
LATENCY = 0.005


def run_together(count, work):
    """Call work(i) from `count` threads that start at the same moment."""
    barrier = threading.Barrier(count)

    def start(index):
        barrier.wait()
        try:
            return work(index)
        except OutOfStockError:
            return None

    with ThreadPoolExecutor(count) as pool:
        return list(pool.map(start, range(count)))


def test_never_oversells():
    store = StockStore({"book": 5}, LATENCY)
    service = ReservationService(store)
    results = run_together(12, lambda _: service.reserve("book", 1))
    assert sum(result is not None for result in results) == 5
    assert store.get("book") == 0


def test_no_reservation_is_lost_or_wrongly_refused():
    store = StockStore({"book": 10}, LATENCY)
    service = ReservationService(store)
    results = run_together(10, lambda _: service.reserve("book", 1))
    assert sorted(results, key=str) == sorted(range(10), key=str)
    assert store.get("book") == 0


def test_concurrent_releases_all_count():
    store = StockStore({"book": 0}, LATENCY)
    service = ReservationService(store)
    run_together(10, lambda _: service.release("book", 2))
    assert store.get("book") == 20


def test_reserve_and_release_together():
    store = StockStore({"book": 20}, LATENCY)
    service = ReservationService(store)

    def work(index):
        return (service.reserve if index % 2 else service.release)("book", 1)

    run_together(12, work)
    assert store.get("book") == 20


def test_changes_by_another_process_are_respected():
    """A second service on the same store behaves like another process."""
    store = StockStore({"book": 6}, LATENCY)
    services = [ReservationService(store), ReservationService(store)]
    results = run_together(12, lambda index: services[index % 2].reserve("book", 1))
    assert sum(result is not None for result in results) == 6
    assert store.get("book") == 0
