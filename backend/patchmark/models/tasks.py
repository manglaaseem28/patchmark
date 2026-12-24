import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, ForeignKey, Index, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from patchmark.models.base import Base, CreatedAt, Json, UpdatedAt, UuidPk, enum_column
from patchmark.models.enums import Category, Difficulty


class BenchmarkTask(Base):
    """Task identity and descriptive metadata. Editable."""

    __tablename__ = "benchmark_tasks"
    __table_args__ = (Index("ix_benchmark_tasks_filters", "language", "difficulty", "category"),)

    id: Mapped[UuidPk]
    slug: Mapped[str] = mapped_column(String(100), unique=True)
    name: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text)
    language: Mapped[str] = mapped_column(String(40))
    difficulty: Mapped[Difficulty] = mapped_column(enum_column(Difficulty, "difficulty"))
    category: Mapped[Category] = mapped_column(enum_column(Category, "category"))
    tags: Mapped[list[str]] = mapped_column(default=list)
    archived_at: Mapped[datetime | None]
    created_at: Mapped[CreatedAt]
    updated_at: Mapped[UpdatedAt]

    versions: Mapped[list["BenchmarkTaskVersion"]] = relationship(
        back_populates="task", order_by="BenchmarkTaskVersion.version.desc()"
    )


class BenchmarkTaskVersion(Base):
    """Everything that affects evaluation. Immutable: a database trigger rejects
    updates, so changes need a new version."""

    __tablename__ = "benchmark_task_versions"
    __table_args__ = (
        UniqueConstraint("task_id", "version"),
        CheckConstraint("version >= 1", name="version_positive"),
    )

    id: Mapped[UuidPk]
    task_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("benchmark_tasks.id"))
    version: Mapped[int]
    problem_statement: Mapped[str] = mapped_column(Text)
    expected_behavior: Mapped[str] = mapped_column(Text)
    # Evaluation config, resources and allowed paths, as validated by TaskDefinition.
    definition: Mapped[Json]
    source_files: Mapped[dict[str, str]]
    evaluation_files: Mapped[dict[str, str]]
    # Patches the mock provider replays, including the reference solution.
    # Never sent to a model and never returned by the API.
    mock_patches: Mapped[dict[str, str]]
    source_checksum: Mapped[str] = mapped_column(String(64))
    checksum: Mapped[str] = mapped_column(String(64))
    source_reference: Mapped[str | None] = mapped_column(String(200))
    created_at: Mapped[CreatedAt]

    task: Mapped[BenchmarkTask] = relationship(back_populates="versions")
