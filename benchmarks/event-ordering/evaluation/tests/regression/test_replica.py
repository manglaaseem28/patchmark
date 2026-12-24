from replica.customers import CustomerReplica
from replica.events import ChangeEvent


def test_applies_events_in_order():
    replica = CustomerReplica()
    assert replica.apply(ChangeEvent("c1", 1, "upsert", {"email": "a"})) is True
    assert replica.apply(ChangeEvent("c1", 2, "upsert", {"email": "b"})) is True
    assert replica.get("c1") == {"email": "b"}


def test_an_update_replaces_the_whole_record():
    replica = CustomerReplica()
    replica.apply(ChangeEvent("c1", 1, "upsert", {"email": "a", "name": "Ada"}))
    replica.apply(ChangeEvent("c1", 2, "upsert", {"email": "b"}))
    assert replica.get("c1") == {"email": "b"}


def test_delete_removes_the_record():
    replica = CustomerReplica()
    replica.apply(ChangeEvent("c1", 1, "upsert", {"email": "a"}))
    replica.apply(ChangeEvent("c1", 2, "delete"))
    assert replica.get("c1") is None
    assert len(replica) == 0


def test_unknown_customer():
    assert CustomerReplica().get("nope") is None


def test_stored_records_are_isolated_from_callers():
    data = {"email": "a"}
    replica = CustomerReplica()
    replica.apply(ChangeEvent("c1", 1, "upsert", data))
    data["email"] = "changed"
    replica.get("c1")["email"] = "changed"
    assert replica.get("c1") == {"email": "a"}


def test_len_counts_customers():
    replica = CustomerReplica()
    for customer in ("c1", "c2"):
        replica.apply(ChangeEvent(customer, 1, "upsert", {}))
    assert len(replica) == 2
