"""Cost estimates from user-configured prices. Unknown prices stay unknown."""

from datetime import datetime
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from patchmark.models import PricingConfiguration

_MILLION = Decimal(1_000_000)


def current_price(
    session: Session, provider: str, model: str, at: datetime
) -> PricingConfiguration | None:
    return session.scalar(
        select(PricingConfiguration)
        .where(
            PricingConfiguration.provider == provider,
            PricingConfiguration.model == model,
            PricingConfiguration.effective_from <= at,
        )
        .order_by(PricingConfiguration.effective_from.desc(), PricingConfiguration.id)
        .limit(1)
    )


def token_cost(tokens: int, per_million: Decimal) -> Decimal:
    return tokens * per_million / _MILLION


def worst_case_cost(price: PricingConfiguration, prompt: str, max_output_tokens: int) -> Decimal:
    """An upper bound for one request. A token covers at least one byte of text, so
    the prompt's byte length bounds its token count."""
    return token_cost(len(prompt.encode()), price.input_per_million) + token_cost(
        max_output_tokens, price.output_per_million
    )
