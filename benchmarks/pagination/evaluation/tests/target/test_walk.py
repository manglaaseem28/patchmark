import random

import pytest
from orders.listing import list_orders
from orders.models import Order


def walk(orders, limit, status=None):
    pages, cursor = [], None
    while True:
        page = list_orders(orders, status=status, cursor=cursor, limit=limit)
        pages.append(page.items)
        if page.next_cursor is None:
            return pages
        cursor = page.next_cursor
        assert len(pages) <= len(orders) + 1, "pagination does not end"


def expected(orders, status=None):
    matching = [o for o in orders if status in (None, o.status)]
    return sorted(matching, key=lambda o: (o.created_at, o.id), reverse=True)


def sample(count, timestamps, seed=7):
    rng = random.Random(seed)
    orders = [
        Order(i, rng.randrange(timestamps), rng.choice(["open", "paid", "paid", "void"]))
        for i in range(1, count + 1)
    ]
    rng.shuffle(orders)
    return orders


@pytest.mark.parametrize("limit", [1, 2, 3, 7, 50])
@pytest.mark.parametrize("status", [None, "open", "paid"])
def test_every_order_appears_exactly_once_in_order(limit, status):
    orders = sample(50, timestamps=6)
    pages = walk(orders, limit, status)
    assert [order for page in pages for order in page] == expected(orders, status)
    assert all(len(page) == limit for page in pages[:-1])


def test_all_orders_share_one_timestamp():
    orders = [Order(i, 100, "open") for i in range(1, 8)]
    assert [[o.id for o in page] for page in walk(orders, 3)] == [[7, 6, 5], [4, 3, 2], [1]]


def test_full_last_page_has_no_cursor():
    orders = [Order(i, 100, "open") for i in range(1, 5)]
    assert [len(page) for page in walk(orders, 2)] == [2, 2]


def test_no_empty_page_after_the_last_match():
    orders = [Order(1, 10, "void"), Order(2, 20, "open"), Order(3, 30, "open")]
    page = list_orders(orders, status="open", limit=2)
    assert ([o.id for o in page.items], page.next_cursor) == ([3, 2], None)


def test_new_orders_do_not_shift_later_pages():
    orders = [Order(i, 100, "open") for i in range(1, 6)]
    first = list_orders(orders, limit=2)
    grown = [*orders, Order(6, 100, "open"), Order(7, 200, "open")]
    second = list_orders(grown, cursor=first.next_cursor, limit=2)
    assert [o.id for o in first.items + second.items] == [5, 4, 3, 2]
