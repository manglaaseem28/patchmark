from inventory.store import StockStore


class OutOfStockError(Exception):
    pass


class ReservationService:
    """Reserves and releases stock. One instance is shared by many threads."""

    def __init__(self, store: StockStore) -> None:
        self._store = store

    def reserve(self, sku: str, quantity: int) -> int:
        """Take `quantity` units and return the remaining stock level."""
        _check_quantity(quantity)
        level = self._store.get(sku)
        if level < quantity:
            raise OutOfStockError(f"{sku}: wanted {quantity}, have {level}")
        self._store.set(sku, level - quantity)
        return level - quantity

    def release(self, sku: str, quantity: int) -> int:
        """Return `quantity` units and return the new stock level."""
        _check_quantity(quantity)
        level = self._store.get(sku)
        self._store.set(sku, level + quantity)
        return level + quantity


def _check_quantity(quantity: int) -> None:
    if quantity < 1:
        raise ValueError("quantity must be at least 1")
