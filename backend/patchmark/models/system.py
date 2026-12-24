from datetime import datetime

from sqlalchemy import String
from sqlalchemy.orm import Mapped, mapped_column

from patchmark.models.base import Base, Json


class ComponentStatus(Base):
    """Status reported by a component the API cannot inspect itself. The worker
    reports Docker and credential availability here, so the API needs neither."""

    __tablename__ = "component_statuses"

    component: Mapped[str] = mapped_column(String(40), primary_key=True)
    details: Mapped[Json]
    reported_at: Mapped[datetime]
