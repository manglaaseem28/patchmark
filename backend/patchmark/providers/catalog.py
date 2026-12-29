"""Static facts about each provider. Safe for the API to import: no SDKs, no
credentials."""

from dataclasses import dataclass
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict


class ProviderSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")


class AnthropicSettings(ProviderSettings):
    effort: Literal["low", "medium", "high", "xhigh", "max"] | None = None


class OpenAISettings(ProviderSettings):
    reasoning_effort: Literal["none", "minimal", "low", "medium", "high", "xhigh"] | None = None


@dataclass(frozen=True)
class ProviderInfo:
    name: str
    display_name: str
    settings_model: type[ProviderSettings]
    credential_env_var: str | None = None
    is_simulated: bool = False
    supports_temperature: bool = True
    # None means any model identifier is accepted.
    models: tuple[str, ...] | None = None

    def validate_settings(self, settings: dict[str, Any]) -> dict[str, Any]:
        return self.settings_model.model_validate(settings).model_dump(exclude_none=True)


# Shown on the results page, so readers know which failures are intended.
MOCK_MODELS = {
    "mock-success": "Always gives the correct fix",
    "mock-incorrect": "Always gives a wrong fix that looks right",
    "mock-mixed": "Gets every second run wrong",
    "mock-malformed": "Always answers without a usable patch",
    "mock-forbidden": "Always tries to change a protected test file",
    "mock-flaky": "Rate-limited once, then gives the correct fix",
    "mock-rate-limit": "Always rate-limited",
    "mock-timeout": "Always times out",
    "mock-error": "Always fails with a server error",
}

PROVIDERS = {
    info.name: info
    for info in (
        ProviderInfo(
            name="mock",
            display_name="Mock (simulated)",
            settings_model=ProviderSettings,
            is_simulated=True,
            models=tuple(MOCK_MODELS),
        ),
        ProviderInfo(
            name="anthropic",
            display_name="Anthropic",
            settings_model=AnthropicSettings,
            credential_env_var="ANTHROPIC_API_KEY",
            # The Messages API rejects sampling parameters on current versions.
            supports_temperature=False,
        ),
        ProviderInfo(
            name="openai",
            display_name="OpenAI",
            settings_model=OpenAISettings,
            credential_env_var="OPENAI_API_KEY",
        ),
    )
}
