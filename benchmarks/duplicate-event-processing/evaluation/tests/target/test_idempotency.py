import pytest
from shipping.carrier import Carrier, CarrierUnavailableError
from shipping.events import Event
from shipping.handler import ShipmentHandler

PAID = Event("evt-1", "order.paid", "order-1", ("book",))


def test_repeated_delivery_books_once():
    carrier = Carrier()
    handler = ShipmentHandler(carrier)
    for _ in range(3):
        handler.handle(PAID)
    assert carrier.bookings == [("order-1", ("book",))]
    assert handler.tracking_numbers("order-1") == ["TRACK-1"]


def test_an_equal_copy_of_the_event_is_a_duplicate():
    carrier = Carrier()
    handler = ShipmentHandler(carrier)
    handler.handle(PAID)
    handler.handle(Event("evt-1", "order.paid", "order-1", ("book",)))
    assert len(carrier.bookings) == 1


def test_duplicates_mixed_with_other_events():
    carrier = Carrier()
    handler = ShipmentHandler(carrier)
    other = Event("evt-2", "order.paid", "order-2", ("pen",))
    for event in (PAID, other, PAID, other, PAID):
        handler.handle(event)
    assert [order for order, _ in carrier.bookings] == ["order-1", "order-2"]


def test_redelivery_after_a_failure_books_exactly_once():
    carrier = Carrier()
    handler = ShipmentHandler(carrier)
    carrier.available = False
    with pytest.raises(CarrierUnavailableError):
        handler.handle(PAID)
    carrier.available = True
    handler.handle(PAID)
    handler.handle(PAID)
    assert len(carrier.bookings) == 1
