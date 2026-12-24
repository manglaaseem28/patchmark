import pytest
from inventory.service import OutOfStockError, ReservationService
from inventory.store import StockStore


@pytest.fixture
def store():
    return StockStore({"book": 3, "pen": 1})


def test_reserve_returns_the_remaining_level(store):
    assert ReservationService(store).reserve("book", 2) == 1
    assert store.get("book") == 1


def test_the_last_unit_can_be_reserved(store):
    assert ReservationService(store).reserve("pen", 1) == 0


def test_refuses_more_than_available(store):
    with pytest.raises(OutOfStockError):
        ReservationService(store).reserve("book", 4)
    assert store.get("book") == 3


def test_release_returns_the_new_level(store):
    assert ReservationService(store).release("pen", 5) == 6


def test_products_are_independent(store):
    service = ReservationService(store)
    service.reserve("book", 3)
    assert store.get("pen") == 1


@pytest.mark.parametrize("quantity", [0, -1])
def test_invalid_quantities(store, quantity):
    service = ReservationService(store)
    for method in (service.reserve, service.release):
        with pytest.raises(ValueError):
            method("book", quantity)
    assert store.get("book") == 3


def test_unknown_product(store):
    with pytest.raises(KeyError):
        ReservationService(store).reserve("nope", 1)
