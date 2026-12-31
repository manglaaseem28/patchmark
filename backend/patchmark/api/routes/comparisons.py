from uuid import UUID

from fastapi import APIRouter, Response

from patchmark.api.dependencies import Injected, Limit, Offset
from patchmark.api.schemas import (
    ComparisonCreate,
    ComparisonRead,
    JudgedComparison,
    PreferenceCreate,
)
from patchmark.schemas.common import Page
from patchmark.services import benchmarks, comparisons
from patchmark.services.comparisons import PreferenceSummary

router = APIRouter(tags=["blind comparisons"])


@router.post(
    "/comparisons",
    status_code=201,
    responses={200: {"description": "A pair that was opened before but never judged"}},
)
def start_comparison(
    services: Injected, body: ComparisonCreate, response: Response
) -> ComparisonRead:
    """Two solutions to the same prompt, in random order. Replies 409 if none are left."""
    with services.sessions.begin() as session:
        if body.benchmark_id:
            benchmarks.get_benchmark(session, body.benchmark_id)
        comparison, created = comparisons.start_comparison(
            session, benchmark_id=body.benchmark_id, skip=body.skip
        )
        result = ComparisonRead.of(comparison)
    if not created:
        response.status_code = 200
    return result


@router.get("/comparisons")
def list_judged_comparisons(
    services: Injected, limit: Limit = 50, offset: Offset = 0
) -> Page[JudgedComparison]:
    """Past judgements, newest first. Comparisons without one are left out."""
    with services.sessions() as session:
        rows, total = comparisons.list_judged(session, limit=limit, offset=offset)
        items = [JudgedComparison.of_comparison(comparison) for comparison in rows]
    return Page(items=items, total=total, limit=limit, offset=offset)


@router.get("/comparisons/{comparison_id}")
def get_comparison(services: Injected, comparison_id: UUID) -> ComparisonRead:
    """Who wrote the solutions is included once the comparison has been judged."""
    with services.sessions() as session:
        return ComparisonRead.of(comparisons.get_comparison(session, comparison_id))


@router.post("/comparisons/{comparison_id}/preference", status_code=201)
def record_preference(
    services: Injected, comparison_id: UUID, body: PreferenceCreate
) -> ComparisonRead:
    """Judge a comparison and learn who wrote what. A judgement is final."""
    with services.sessions.begin() as session:
        comparison = comparisons.record_preference(
            session,
            comparison_id,
            choice=body.choice,
            reasons=body.reasons,
            comment=body.comment,
        )
        return ComparisonRead.of(comparison)


@router.get("/preferences/summary")
def get_preference_summary(services: Injected, both_passed: bool = False) -> PreferenceSummary:
    """What people preferred, over all benchmarks. `both_passed` counts only pairs in which
    both solutions passed every test."""
    with services.sessions() as session:
        return comparisons.summarize_preferences(session, both_passed=both_passed)
