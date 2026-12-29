"""Providers, model configurations and prices."""

from datetime import datetime
from decimal import Decimal
from typing import Any

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from patchmark.core.config import Settings
from patchmark.core.database import count
from patchmark.core.errors import ConflictError, InvalidRequestError, NotFoundError
from patchmark.models import ModelConfiguration, PricingConfiguration, ProviderConfiguration
from patchmark.models.base import utcnow
from patchmark.providers.catalog import MOCK_MODELS, PROVIDERS


def seed_providers(session: Session, settings: Settings) -> None:
    """Create the built-in providers and one configuration per mock model."""
    existing = set(session.scalars(select(ProviderConfiguration.name)))
    for info in PROVIDERS.values():
        if info.name not in existing:
            session.add(
                ProviderConfiguration(
                    name=info.name,
                    display_name=info.display_name,
                    is_simulated=info.is_simulated,
                    credential_env_var=info.credential_env_var,
                )
            )
    session.flush()
    names = set(session.scalars(select(ModelConfiguration.name)))
    for model in MOCK_MODELS.keys() - names:
        create_model(
            session,
            name=model,
            provider="mock",
            model=model,
            max_output_tokens=settings.default_max_output_tokens,
        )


def list_models(
    session: Session, *, archived: bool = False, limit: int = 50, offset: int = 0
) -> tuple[list[ModelConfiguration], int]:
    archived_at = ModelConfiguration.archived_at
    query = (
        select(ModelConfiguration)
        .where(archived_at.is_not(None) if archived else archived_at.is_(None))
        .order_by(ModelConfiguration.name)
    )
    return list(session.scalars(query.limit(limit).offset(offset))), count(session, query)


def list_prices(
    session: Session, *, limit: int = 50, offset: int = 0
) -> tuple[list[PricingConfiguration], int]:
    """Newest first. The newest price of a model that is already in effect is used."""
    query = select(PricingConfiguration).order_by(
        PricingConfiguration.effective_from.desc(), PricingConfiguration.id
    )
    return list(session.scalars(query.limit(limit).offset(offset))), count(session, query)


def get_model(session: Session, name: str) -> ModelConfiguration:
    model = session.scalar(select(ModelConfiguration).where(ModelConfiguration.name == name))
    if model is None:
        raise NotFoundError(f"model configuration {name!r} does not exist")
    return model


def check_parameters(
    provider: str, model: str, temperature: float | None, settings: dict[str, Any]
) -> dict[str, Any]:
    """Reject parameters the provider would refuse, before anything is spent."""
    info = PROVIDERS.get(provider)
    if info is None:
        raise InvalidRequestError(f"unknown provider {provider!r}")
    if info.models is not None and model not in info.models:
        raise InvalidRequestError(f"{provider} has no model {model!r}")
    if temperature is not None and not info.supports_temperature:
        raise InvalidRequestError(f"{info.display_name} does not accept a temperature")
    try:
        return info.validate_settings(settings)
    except ValidationError as error:
        detail = "; ".join(f"{e['loc'][0]}: {e['msg']}" for e in error.errors())
        raise InvalidRequestError(f"invalid provider settings: {detail}") from error


def create_model(
    session: Session,
    *,
    name: str,
    provider: str,
    model: str,
    max_output_tokens: int,
    temperature: float | None = None,
    system_prompt: str | None = None,
    provider_settings: dict[str, Any] | None = None,
) -> ModelConfiguration:
    provider_settings = check_parameters(provider, model, temperature, provider_settings or {})
    if session.scalar(select(ModelConfiguration.id).where(ModelConfiguration.name == name)):
        raise ConflictError(f"model configuration {name!r} already exists")
    provider_row = session.scalar(
        select(ProviderConfiguration).where(ProviderConfiguration.name == provider)
    )
    if provider_row is None:
        raise InvalidRequestError(f"provider {provider!r} is not set up; run `make seed`")
    configuration = ModelConfiguration(
        name=name,
        provider=provider_row,
        model=model,
        max_output_tokens=max_output_tokens,
        temperature=temperature,
        system_prompt=system_prompt,
        provider_settings=provider_settings,
    )
    session.add(configuration)
    session.flush()
    return configuration


def add_price(
    session: Session,
    *,
    provider: str,
    model: str,
    input_per_million: Decimal,
    output_per_million: Decimal,
    source_note: str | None = None,
    effective_from: datetime | None = None,
) -> PricingConfiguration:
    if provider not in PROVIDERS:
        raise InvalidRequestError(f"unknown provider {provider!r}")
    price = PricingConfiguration(
        provider=provider,
        model=model,
        input_per_million=input_per_million,
        output_per_million=output_per_million,
        source_note=source_note,
        effective_from=effective_from or utcnow(),
    )
    session.add(price)
    session.flush()
    return price
