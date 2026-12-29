from uuid import UUID

from fastapi import APIRouter

from patchmark.api.dependencies import Injected
from patchmark.api.schemas import ArtifactRead, EvaluationRead, RunDetail
from patchmark.core.errors import NotFoundError
from patchmark.services.results import get_run

router = APIRouter(prefix="/runs", tags=["runs"])


@router.get("/{run_id}")
def read_run(services: Injected, run_id: UUID) -> RunDetail:
    with services.sessions() as session:
        return RunDetail.of(get_run(session, run_id))


@router.get("/{run_id}/artifacts")
def list_artifacts(services: Injected, run_id: UUID) -> list[ArtifactRead]:
    """The model's answer, its patch and the test output. All of it is untrusted text."""
    with services.sessions() as session:
        artifacts = sorted(get_run(session, run_id).artifacts, key=lambda item: item.kind)
        return [ArtifactRead.model_validate(artifact) for artifact in artifacts]


@router.get("/{run_id}/evaluation")
def get_evaluation(services: Injected, run_id: UUID) -> EvaluationRead:
    with services.sessions() as session:
        evaluation = get_run(session, run_id).evaluation
        if evaluation is None:
            raise NotFoundError(f"run {run_id} has no evaluation")
        return EvaluationRead.model_validate(evaluation)
