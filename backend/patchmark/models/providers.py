import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import CheckConstraint, ForeignKey, Index, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from patchmark.models.base import Base, CreatedAt, Json, Money, UpdatedAt, UuidPk


class ProviderConfiguration(Base):
    """Provider metadata. Credentials are never stored, only the name of the
    environment variable that holds them."""

    __tablename__ = "provider_configurations"

    id: Mapped[UuidPk]
    name: Mapped[str] = mapped_column(String(40), unique=True)
    display_name: Mapped[str] = mapped_column(String(100))
    is_simulated: Mapped[bool] = mapped_column(default=False)
    credential_env_var: Mapped[str | None] = mapped_column(String(100))
    created_at: Mapped[CreatedAt]


class ModelConfiguration(Base):
    __tablename__ = "model_configurations"
    __table_args__ = (
        CheckConstraint("max_output_tokens > 0", name="max_output_tokens_positive"),
        CheckConstraint("temperature IS NULL OR temperature BETWEEN 0 AND 2", name="temperature"),
    )

    id: Mapped[UuidPk]
    name: Mapped[str] = mapped_column(String(100), unique=True)
    provider_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("provider_configurations.id"))
    model: Mapped[str] = mapped_column(String(200))
    max_output_tokens: Mapped[int]
    temperature: Mapped[float | None]
    # Replaces the default system instructions, to compare prompting strategies.
    system_prompt: Mapped[str | None] = mapped_column(Text)
    provider_settings: Mapped[Json] = mapped_column(default=dict)
    archived_at: Mapped[datetime | None]
    created_at: Mapped[CreatedAt]
    updated_at: Mapped[UpdatedAt]

    provider: Mapped[ProviderConfiguration] = relationship(lazy="joined")


class PricingConfiguration(Base):
    """User-entered prices. New prices are new rows, so old costs stay explainable."""

    __tablename__ = "pricing_configurations"
    __table_args__ = (
        CheckConstraint("input_per_million >= 0 AND output_per_million >= 0", name="non_negative"),
        Index("ix_pricing_lookup", "provider", "model", "effective_from"),
    )

    id: Mapped[UuidPk]
    provider: Mapped[str] = mapped_column(String(40))
    model: Mapped[str] = mapped_column(String(200))
    input_per_million: Mapped[Decimal] = mapped_column(Money)
    output_per_million: Mapped[Decimal] = mapped_column(Money)
    currency: Mapped[str] = mapped_column(String(3), default="USD")
    source_note: Mapped[str | None] = mapped_column(String(300))
    effective_from: Mapped[datetime]
    created_at: Mapped[CreatedAt]
