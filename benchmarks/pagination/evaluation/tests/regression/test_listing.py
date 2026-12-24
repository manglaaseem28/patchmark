import pytest
from orders.listing import list_orders
from orders.models import Order

ORDERS = [Order(1, 10, "open"), Order(2, 30, "paid"), Order(3, 20, "open")]


def test_newest_first():
    assert [order.id for order in list_orders(ORDERS).items] == [2, 3, 1]


def test_distinct_timestamps_page_correctly():
    first = list_orders(ORDERS, limit=2)
    second = list_orders(ORDERS, limit=2, cursor=first.next_cursor)
    assert [order.id for order in first.items + second.items] == [2, 3, 1]
    assert second.next_cursor is None


def test_filter_on_a_single_page():
    assert [order.id for order in list_orders(ORDERS, status="open").items] == [3, 1]


def test_no_orders():
    page = list_orders([])
    assert (page.items, page.next_cursor) == ([], None)


@pytest.mark.parametrize("limit", [0, -1, 101])
def test_invalid_limit(limit):
    with pytest.raises(ValueError):
        list_orders(ORDERS, limit=limit)


@pytest.mark.parametrize("cursor", ["", "abc", "10:x"])
def test_invalid_cursor(cursor):
    with pytest.raises(ValueError):
        list_orders(ORDERS, cursor=cursor)


def test_input_is_not_modified():
    orders = list(ORDERS)
    list_orders(orders, limit=1)
    assert orders == ORDERS
