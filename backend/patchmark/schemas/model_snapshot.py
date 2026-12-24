from typing import Any

from pydantic import BaseModel


class ModelSnapshot(BaseModel):
    """Everything about a model that affects a run, frozen at benchmark creation."""

    configuration_name: str
    provider: str
    model: str
    is_simulated: bool
    max_output_tokens: int
    temperature: float | None
    system_prompt: str
    timeout_seconds: int
    provider_settings: dict[str, Any]
