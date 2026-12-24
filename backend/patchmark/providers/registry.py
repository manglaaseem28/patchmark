"""Builds the provider for a run. Used by the worker only."""

from collections.abc import Callable
from dataclasses import dataclass

from pydantic import SecretStr

from patchmark.core.config import ProviderSecrets
from patchmark.providers.base import ModelProvider
from patchmark.providers.mock import MockProvider


class MissingCredentialError(Exception):
    pass


@dataclass(frozen=True)
class RunContext:
    run_index: int
    attempt_number: int
    # Includes the reference solution. Only the mock provider may receive this.
    mock_patches: dict[str, str]


class ProviderRegistry:
    def __init__(self, secrets: ProviderSecrets) -> None:
        self._secrets = secrets
        self._factories: dict[str, Callable[[RunContext], ModelProvider]] = {
            "mock": lambda run: MockProvider(run.mock_patches, run.run_index, run.attempt_number),
            "anthropic": lambda _: self._anthropic(),
            "openai": lambda _: self._openai(),
        }

    def build(self, name: str, run: RunContext) -> ModelProvider:
        return self._factories[name](run)

    def credential_status(self) -> dict[str, bool]:
        return {
            "mock": True,
            "anthropic": bool(self._secrets.anthropic_api_key),
            "openai": bool(self._secrets.openai_api_key),
        }

    # SDKs are imported on first use: they are slow to load and many installations
    # only ever use one of them, or none.
    def _anthropic(self) -> ModelProvider:
        from patchmark.providers.anthropic import AnthropicProvider

        return AnthropicProvider(_require(self._secrets.anthropic_api_key, "ANTHROPIC_API_KEY"))

    def _openai(self) -> ModelProvider:
        from patchmark.providers.openai import OpenAIProvider

        return OpenAIProvider(_require(self._secrets.openai_api_key, "OPENAI_API_KEY"))


def _require(secret: SecretStr | None, variable: str) -> str:
    if not secret or not secret.get_secret_value():
        raise MissingCredentialError(f"{variable} is not set for the worker")
    return secret.get_secret_value()
