import pytest
from shipping.carrier import Carrier, CarrierUnavailableError
from shipping.events import Event
from shipping.handler import ShipmentHandler


def test_books_a_paid_order():
    carrier = Carrier()
    handler = ShipmentHandler(carrier)
    handler.handle(Event("evt-1", "order.paid", "order-1", ("book", "pen")))
    assert carrier.bookings == [("order-1", ("book", "pen"))]
    assert handler.tracking_numbers("order-1") == ["TRACK-1"]


def test_ignores_other_event_types():
    carrier = Carrier()
    ShipmentHandler(carrier).handle(Event("evt-1", "order.created", "order-1"))
    assert carrier.bookings == []


def test_partial_shipments_of_one_order():
    carrier = Carrier()
    handler = ShipmentHandler(carrier)
    handler.handle(Event("evt-1", "order.paid", "order-1", ("book",)))
    handler.handle(Event("evt-2", "order.paid", "order-1", ("pen",)))
    assert handler.tracking_numbers("order-1") == ["TRACK-1", "TRACK-2"]


def test_carrier_errors_propagate():
    carrier = Carrier()
    carrier.available = False
    with pytest.raises(CarrierUnavailableError):
        ShipmentHandler(carrier).handle(Event("evt-1", "order.paid", "order-1"))


def test_unknown_order_has_no_tracking_numbers():
    assert ShipmentHandler(Carrier()).tracking_numbers("nope") == []
