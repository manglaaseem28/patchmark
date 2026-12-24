import itertools

import pytest
from replica.customers import CustomerReplica
from replica.events import ChangeEvent


def upsert(version, email, customer="c1"):
    return ChangeEvent(customer, version, "upsert", {"email": email})


def delete(version, customer="c1"):
    return ChangeEvent(customer, version, "delete")


def test_older_update_is_ignored():
    replica = CustomerReplica()
    assert replica.apply(upsert(5, "new")) is True
    assert replica.apply(upsert(3, "old")) is False
    assert replica.get("c1") == {"email": "new"}


def test_duplicate_is_ignored():
    replica = CustomerReplica()
    replica.apply(upsert(2, "a"))
    assert replica.apply(upsert(2, "a")) is False
    assert replica.get("c1") == {"email": "a"}


def test_late_update_does_not_revive_a_deleted_customer():
    replica = CustomerReplica()
    replica.apply(upsert(1, "a"))
    assert replica.apply(delete(3)) is True
    assert replica.apply(upsert(2, "b")) is False
    assert replica.get("c1") is None
    assert len(replica) == 0


def test_delete_can_be_the_first_event_seen():
    replica = CustomerReplica()
    assert replica.apply(delete(4)) is True
    assert replica.apply(upsert(3, "a")) is False
    assert replica.get("c1") is None


def test_late_delete_is_ignored():
    replica = CustomerReplica()
    replica.apply(upsert(5, "new"))
    assert replica.apply(delete(4)) is False
    assert replica.get("c1") == {"email": "new"}


def test_customer_can_be_created_again():
    replica = CustomerReplica()
    for event in (upsert(1, "a"), delete(2), upsert(3, "back")):
        assert replica.apply(event) is True
    assert replica.get("c1") == {"email": "back"}


def test_customers_have_independent_versions():
    replica = CustomerReplica()
    replica.apply(upsert(9, "a", "c1"))
    assert replica.apply(upsert(1, "b", "c2")) is True
    assert replica.get("c2") == {"email": "b"}


@pytest.mark.parametrize(
    ("events", "final"),
    [
        ([upsert(1, "a"), upsert(2, "b"), delete(4), upsert(7, "c")], {"email": "c"}),
        ([upsert(1, "a"), delete(2), upsert(3, "b"), delete(5)], None),
    ],
)
def test_every_arrival_order_converges(events, final):
    for order in itertools.permutations(events):
        replica = CustomerReplica()
        for event in (*order, *order):
            replica.apply(event)
        assert replica.get("c1") == final
        assert len(replica) == (final is not None)
