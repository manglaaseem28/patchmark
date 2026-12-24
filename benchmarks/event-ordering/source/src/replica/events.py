from dataclasses import dataclass, field
from typing import Literal


@dataclass(frozen=True)
class ChangeEvent:
    customer_id: str
    version: int
    kind: Literal["upsert", "delete"]
    data: dict[str, str] = field(default_factory=dict)
