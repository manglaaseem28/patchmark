"""Blind comparisons: a person judges two solutions before learning who wrote them (ADR 0009)."""

import random
from collections import Counter, defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from itertools import combinations, product
from typing import Self
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session, aliased, joinedload

from patchmark.analytics.metrics import MetricValue, proportion
from patchmark.core.database import count
from patchmark.core.errors import ConflictError, NotFoundError
from patchmark.models import (
    BenchmarkRun,
    Comparison,
    GeneratedArtifact,
    HumanPreference,
    ModelConfiguration,
)
from patchmark.models.enums import ArtifactKind, Outcome, PreferenceChoice, PreferenceReason
from patchmark.orchestration.state_machine import MODEL_ATTRIBUTABLE
from patchmark.providers.catalog import simulated_behaviour

_LOCK = "patchmark.comparisons"


@dataclass(frozen=True)
class Candidate:
    """A run whose patch can be shown to a person."""

    run_id: UUID
    benchmark_id: UUID
    model_id: UUID
    is_simulated: bool
    passed: bool
    patch_sha256: str


Pair = tuple[Candidate, Candidate]


def start_comparison(
    session: Session,
    *,
    benchmark_id: UUID | None = None,
    skip: UUID | None = None,
    rng: random.Random | None = None,
) -> tuple[Comparison, bool]:
    """Two solutions to judge, and whether they are a new pair. Pairs that were opened but
    never judged come back once there is no new one, except the one to `skip`."""
    rng = rng or random.SystemRandom()
    # Requests take turns, so two of them cannot use the same run twice.
    session.execute(select(func.pg_advisory_xact_lock(func.hashtextextended(_LOCK, 0))))
    compared = session.execute(
        _in_benchmark(
            select(Comparison.left_run_id, Comparison.right_run_id).join(Comparison.left_run),
            benchmark_id,
        )
    )
    pair = choose_pair(
        _candidates(session, benchmark_id), [(left, right) for left, right in compared], rng
    )
    if pair:
        # The order must not say anything about the models.
        left, right = rng.sample(pair, 2)
        comparison = Comparison(left_run_id=left.run_id, right_run_id=right.run_id)
        session.add(comparison)
        session.flush()
        return comparison, True

    unjudged = _in_benchmark(
        select(Comparison)
        .join(Comparison.left_run)
        .outerjoin(Comparison.preference)
        .where(HumanPreference.id.is_(None)),
        benchmark_id,
    )
    if waiting := [each for each in session.scalars(unjudged) if each.id != skip]:
        return rng.choice(waiting), False
    raise ConflictError(
        "there are no more pairs to compare: run another benchmark with two or more models"
    )


def _in_benchmark[*T](query: Select[*T], benchmark_id: UUID | None) -> Select[*T]:
    if benchmark_id is None:
        return query
    return query.where(BenchmarkRun.benchmark_id == benchmark_id)


def _candidates(session: Session, benchmark_id: UUID | None) -> list[Candidate]:
    query = _in_benchmark(
        select(
            BenchmarkRun.id,
            BenchmarkRun.benchmark_id,
            BenchmarkRun.model_configuration_id,
            BenchmarkRun.model_snapshot["is_simulated"].as_boolean(),
            BenchmarkRun.outcome == Outcome.PASSED,
            GeneratedArtifact.sha256,
        )
        .join(BenchmarkRun.artifacts)
        .where(
            BenchmarkRun.outcome.in_(MODEL_ATTRIBUTABLE),
            GeneratedArtifact.kind == ArtifactKind.PATCH,
            GeneratedArtifact.truncated.is_(False),
        ),
        benchmark_id,
    )
    return [Candidate(*row) for row in session.execute(query)]


def choose_pair(
    candidates: Iterable[Candidate], compared: Iterable[tuple[UUID, UUID]], rng: random.Random
) -> Pair | None:
    """The most useful pair to judge next: one that passed all tests on both sides if there
    is one, because tests cannot tell those apart, from the models compared least so far.

    Both runs come from one benchmark, so they answered the same prompt. A run meets each
    other model at most once, which keeps the judgements independent."""
    runs = {candidate.run_id: candidate for candidate in candidates}
    met: set[tuple[UUID, UUID]] = set()
    times_compared: Counter[frozenset[UUID]] = Counter()
    for one_id, other_id in compared:
        one, other = runs[one_id], runs[other_id]
        met |= {(one.run_id, other.model_id), (other.run_id, one.model_id)}
        times_compared[frozenset({one.model_id, other.model_id})] += 1

    # A simulated solution next to a real one would say nothing about either.
    groups: defaultdict[tuple[UUID, bool], defaultdict[UUID, list[Candidate]]]
    groups = defaultdict(lambda: defaultdict(list))
    for run in runs.values():
        groups[run.benchmark_id, run.is_simulated][run.model_id].append(run)

    options: list[tuple[tuple[bool, int, float], list[Pair]]] = []
    for models in groups.values():
        for one_model, other_model in combinations(models, 2):
            pairs = _different(
                [run for run in models[one_model] if (run.run_id, other_model) not in met],
                [run for run in models[other_model] if (run.run_id, one_model) not in met],
            )
            if pairs:
                both_passed = _both_passed(pairs)
                times = times_compared[frozenset({one_model, other_model})]
                options.append(((not both_passed, times, rng.random()), both_passed or pairs))
    if not options:
        return None
    return rng.choice(min(options, key=lambda option: option[0])[1])


def _different(ours: Sequence[Candidate], theirs: Sequence[Candidate]) -> list[Pair]:
    return [(a, b) for a, b in product(ours, theirs) if a.patch_sha256 != b.patch_sha256]


def _both_passed(pairs: Iterable[Pair]) -> list[Pair]:
    return [(a, b) for a, b in pairs if a.passed and b.passed]


def get_comparison(session: Session, comparison_id: UUID) -> Comparison:
    comparison = session.get(Comparison, comparison_id)
    if comparison is None:
        raise NotFoundError(f"comparison {comparison_id} does not exist")
    return comparison


def record_preference(
    session: Session,
    comparison_id: UUID,
    *,
    choice: PreferenceChoice,
    reasons: Iterable[PreferenceReason] = (),
    comment: str | None = None,
) -> Comparison:
    """Save a judgement. It is final, because the models are known from then on."""
    comparison = get_comparison(session, comparison_id)
    if comparison.preference:
        raise ConflictError("this comparison has already been judged")
    given = set(reasons)
    comparison.preference = HumanPreference(
        choice=choice,
        reasons=[reason for reason in PreferenceReason if reason in given],
        comment=comment,
    )
    session.flush()
    return comparison


def list_judged(
    session: Session, *, limit: int = 50, offset: int = 0
) -> tuple[list[Comparison], int]:
    """A page of judged comparisons, newest first, and the total."""
    query = (
        select(Comparison)
        .join(Comparison.preference)
        .order_by(HumanPreference.created_at.desc(), Comparison.id)
    )
    page = (
        query.limit(limit)
        .offset(offset)
        .options(
            joinedload(Comparison.preference),
            joinedload(Comparison.left_run),
            joinedload(Comparison.right_run),
        )
    )
    return list(session.scalars(page)), count(session, query)


# --- summary -----------------------------------------------------------------------


class Tally(BaseModel):
    wins: int = 0
    losses: int = 0
    ties: int = 0
    # Judged as "neither is acceptable".
    neither: int = 0

    def add(self, choice: PreferenceChoice, own_side: PreferenceChoice) -> None:
        if choice is PreferenceChoice.TIE:
            self.ties += 1
        elif choice is PreferenceChoice.NEITHER:
            self.neither += 1
        elif choice is own_side:
            self.wins += 1
        else:
            self.losses += 1


class ModelPreference(Tally):
    configuration_name: str
    model: str
    is_simulated: bool
    # What a simulated model is built to do.
    behaviour: str | None
    # Wins out of wins and losses. Ties and "neither" are left out.
    win_rate: MetricValue
    # Why people chose this model's solutions, most frequent first.
    reasons: dict[PreferenceReason, int]


class Matchup(Tally):
    """Counted from the side of the first model."""

    first: str
    second: str
    is_simulated: bool


class PreferenceSummary(BaseModel):
    judged: int
    models: list[ModelPreference]
    matchups: list[Matchup]


@dataclass(frozen=True)
class _Judgement:
    choice: PreferenceChoice
    reasons: list[str]
    left: ModelConfiguration
    right: ModelConfiguration

    @classmethod
    def load(cls, session: Session, *, both_passed: bool) -> list[Self]:
        left, right = aliased(BenchmarkRun), aliased(BenchmarkRun)
        query = (
            select(
                HumanPreference.choice,
                HumanPreference.reasons,
                left.model_configuration_id,
                right.model_configuration_id,
            )
            .join(HumanPreference.comparison)
            .join(left, Comparison.left_run)
            .join(right, Comparison.right_run)
        )
        if both_passed:
            query = query.where(left.outcome == Outcome.PASSED, right.outcome == Outcome.PASSED)
        rows = session.execute(query).all()
        ids = {model_id for row in rows for model_id in row[2:]}
        found = select(ModelConfiguration).where(ModelConfiguration.id.in_(ids))
        models = {model.id: model for model in session.scalars(found)}
        return [
            cls(choice, reasons, models[left_id], models[right_id])
            for choice, reasons, left_id, right_id in rows
        ]


def summarize_preferences(session: Session, *, both_passed: bool = False) -> PreferenceSummary:
    """What people preferred, over all benchmarks. This is an opinion about the code and says
    nothing about whether it works. `both_passed` leaves out pairs that the tests decide."""
    judgements = _Judgement.load(session, both_passed=both_passed)
    tallies: defaultdict[str, Tally] = defaultdict(Tally)
    matchups: dict[tuple[str, str], Matchup] = {}
    reasons: defaultdict[str, Counter[PreferenceReason]] = defaultdict(Counter)
    models: dict[str, ModelConfiguration] = {}
    for judgement in judgements:
        sides = {
            PreferenceChoice.LEFT: judgement.left,
            PreferenceChoice.RIGHT: judgement.right,
        }
        for side, model in sides.items():
            models[model.name] = model
            tallies[model.name].add(judgement.choice, side)
        if winner := sides.get(judgement.choice):
            reasons[winner.name].update(PreferenceReason(name) for name in judgement.reasons)
        (first_side, first), (_, second) = sorted(sides.items(), key=lambda side: side[1].name)
        key = (first.name, second.name)
        if key not in matchups:
            matchups[key] = Matchup(
                first=first.name, second=second.name, is_simulated=first.provider.is_simulated
            )
        matchups[key].add(judgement.choice, first_side)
    summaries = [
        ModelPreference(
            **tally.model_dump(),
            configuration_name=name,
            model=models[name].model,
            is_simulated=models[name].provider.is_simulated,
            behaviour=simulated_behaviour(models[name].provider.name, models[name].model),
            win_rate=proportion(tally.wins, tally.wins + tally.losses),
            reasons=dict(reasons[name].most_common()),
        )
        for name, tally in tallies.items()
    ]
    return PreferenceSummary(
        judged=len(judgements),
        # Best first. A model that never won or lost has no rate and comes last.
        models=sorted(summaries, key=_rank),
        matchups=[matchups[key] for key in sorted(matchups)],
    )


def _rank(model: ModelPreference) -> tuple[bool, float, str]:
    rate = model.win_rate.value
    return rate is None, -(rate or 0), model.configuration_name
