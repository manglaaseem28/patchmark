from collections.abc import Iterable

from orders.models import Order, Page

MAX_LIMIT = 100


def list_orders(
    orders: Iterable[Order],
    *,
    status: str | None = None,
    cursor: str | None = None,
    limit: int = 20,
) -> Page:
    """Return one page of orders, newest first."""
    if not 1 <= limit <= MAX_LIMIT:
        raise ValueError(f"limit must be between 1 and {MAX_LIMIT}")
    rows = sorted(orders, key=lambda order: order.created_at, reverse=True)
    if cursor is not None:
        position = int(cursor)
        rows = [order for order in rows if order.created_at < position]
    page = rows[:limit]
    next_cursor = str(page[-1].created_at) if len(rows) > limit else None
    if status is not None:
        page = [order for order in page if order.status == status]
    return Page(items=page, next_cursor=next_cursor)
