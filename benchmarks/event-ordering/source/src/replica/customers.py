from replica.events import ChangeEvent


class CustomerReplica:
    """A local copy of customer records, kept up to date by change events."""

    def __init__(self) -> None:
        self._records: dict[str, dict[str, str]] = {}

    def apply(self, event: ChangeEvent) -> bool:
        if event.kind == "delete":
            self._records.pop(event.customer_id, None)
        else:
            self._records[event.customer_id] = dict(event.data)
        return True

    def get(self, customer_id: str) -> dict[str, str] | None:
        record = self._records.get(customer_id)
        return dict(record) if record is not None else None

    def __len__(self) -> int:
        return len(self._records)
