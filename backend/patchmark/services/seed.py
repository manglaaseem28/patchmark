from pathlib import Path

from sqlalchemy.orm import Session

from patchmark.core.config import Settings
from patchmark.services.model_configs import seed_providers
from patchmark.services.tasks import import_bundle


def seed(session: Session, settings: Settings) -> list[tuple[str, int, bool]]:
    """Create providers, mock models and the built-in tasks. Safe to repeat.
    Returns (task, version, created) for each built-in task."""
    seed_providers(session, settings)
    results = []
    for path in task_directories(settings.benchmarks_dir):
        version, created = import_bundle(session, path)
        results.append((version.task.slug, version.version, created))
    return results


def task_directories(root: Path) -> list[Path]:
    return sorted(manifest.parent for manifest in root.glob("*/task.yaml"))
