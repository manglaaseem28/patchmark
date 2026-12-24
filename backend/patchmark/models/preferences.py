import uuid

from sqlalchemy import CheckConstraint, ForeignKey, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from patchmark.models.base import Base, CreatedAt, UuidPk, enum_column
from patchmark.models.benchmarks import BenchmarkRun
from patchmark.models.enums import PreferenceChoice


class Comparison(Base):
    """Two runs of one benchmark, in the order shown to the evaluator."""

    __tablename__ = "comparisons"
    __table_args__ = (CheckConstraint("left_run_id <> right_run_id", name="distinct_runs"),)

    id: Mapped[UuidPk]
    left_run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("benchmark_runs.id"), index=True)
    right_run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("benchmark_runs.id"), index=True)
    created_at: Mapped[CreatedAt]

    left_run: Mapped[BenchmarkRun] = relationship(foreign_keys=[left_run_id])
    right_run: Mapped[BenchmarkRun] = relationship(foreign_keys=[right_run_id])
    preference: Mapped["HumanPreference | None"] = relationship(back_populates="comparison")


class HumanPreference(Base):
    """A subjective judgement. One per comparison, enforced by the database."""

    __tablename__ = "human_preferences"
    __table_args__ = (UniqueConstraint("comparison_id"),)

    id: Mapped[UuidPk]
    comparison_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("comparisons.id"))
    choice: Mapped[PreferenceChoice] = mapped_column(enum_column(PreferenceChoice, "choice"))
    reasons: Mapped[list[str]] = mapped_column(default=list)
    comment: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[CreatedAt]

    comparison: Mapped[Comparison] = relationship(back_populates="preference")
