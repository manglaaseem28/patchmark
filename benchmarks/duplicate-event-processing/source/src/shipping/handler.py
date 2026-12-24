from shipping.carrier import Carrier
from shipping.events import Event


class ShipmentHandler:
    """Books shipments for paid orders."""

    def __init__(self, carrier: Carrier) -> None:
        self._carrier = carrier
        self._tracking: dict[str, list[str]] = {}

    def handle(self, event: Event) -> None:
        if event.type != "order.paid":
            return
        tracking_number = self._carrier.book(event.order_id, event.items)
        self._tracking.setdefault(event.order_id, []).append(tracking_number)

    def tracking_numbers(self, order_id: str) -> list[str]:
        return list(self._tracking.get(order_id, []))
