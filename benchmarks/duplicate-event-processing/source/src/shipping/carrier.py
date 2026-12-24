class CarrierUnavailableError(Exception):
    """The carrier could not be reached. Nothing was booked."""


class Carrier:
    """In-memory stand-in for a carrier's booking API."""

    def __init__(self) -> None:
        self.bookings: list[tuple[str, tuple[str, ...]]] = []
        self.available = True

    def book(self, order_id: str, items: tuple[str, ...]) -> str:
        if not self.available:
            raise CarrierUnavailableError(order_id)
        self.bookings.append((order_id, items))
        return f"TRACK-{len(self.bookings)}"
