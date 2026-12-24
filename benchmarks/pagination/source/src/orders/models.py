from dataclasses import dataclass


@dataclass(frozen=True)
class Order:
    id: int
    created_at: int  # Unix seconds
    status: str


@dataclass(frozen=True)
class Page:
    items: list[Order]
    next_cursor: str | None
