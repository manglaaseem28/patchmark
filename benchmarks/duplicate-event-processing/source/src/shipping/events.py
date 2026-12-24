from dataclasses import dataclass


@dataclass(frozen=True)
class Event:
    """A message from the broker. `id` is unique per event and stays the same when
    the event is delivered again."""

    id: str
    type: str
    order_id: str
    items: tuple[str, ...] = ()
