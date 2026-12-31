"""Which two solutions a person is asked to judge next."""

import random
from uuid import UUID, uuid4

from patchmark.services.comparisons import Candidate, Pair, choose_pair

BENCHMARK, OPUS, HAIKU, SONNET = uuid4(), uuid4(), uuid4(), uuid4()


def run(
    model: UUID,
    patch: str,
    *,
    passed: bool = True,
    benchmark: UUID = BENCHMARK,
    simulated: bool = False,
) -> Candidate:
    return Candidate(uuid4(), benchmark, model, simulated, passed, patch)


def choose(runs: list[Candidate], compared: list[Pair] | None = None, seed: int = 0) -> Pair | None:
    ids = [(one.run_id, other.run_id) for one, other in compared or []]
    return choose_pair(runs, ids, random.Random(seed))


def judge_everything(runs: list[Candidate]) -> list[Pair]:
    compared: list[Pair] = []
    while pair := choose(runs, compared, seed=len(compared)):
        compared.append(pair)
    return compared


def test_only_comparable_solutions_are_paired() -> None:
    assert choose([]) is None
    assert choose([run(OPUS, "a"), run(OPUS, "b")]) is None, "one model against itself"
    assert choose([run(OPUS, "a"), run(HAIKU, "a")]) is None, "the same patch twice"
    assert choose([run(OPUS, "a"), run(HAIKU, "b", benchmark=uuid4())]) is None, "other prompt"
    assert choose([run(OPUS, "a"), run(HAIKU, "b", simulated=True)]) is None, "real and simulated"
    pair = choose([run(OPUS, "a"), run(HAIKU, "b")])
    assert pair is not None
    assert {each.model_id for each in pair} == {OPUS, HAIKU}


def test_pairs_that_the_tests_cannot_decide_come_first() -> None:
    runs = [run(OPUS, f"bad {i}", passed=False) for i in range(9)]
    runs += [run(HAIKU, f"good {i}") for i in range(9)]
    runs.append(run(OPUS, "good"))
    for seed in range(20):
        pair = choose(runs, seed=seed)
        assert pair is not None
        assert all(each.passed for each in pair)


def test_a_solution_meets_each_other_model_once() -> None:
    runs = [run(model, f"{model} {i}") for model in (OPUS, HAIKU, SONNET) for i in range(4)]
    compared = judge_everything(runs)
    assert len(compared) == 3 * 4, "every run of a model is used once against each other model"
    meetings = [(a.run_id, b.model_id) for a, b in compared]
    meetings += [(b.run_id, a.model_id) for a, b in compared]
    assert len(set(meetings)) == len(meetings)


def test_models_are_compared_equally_often() -> None:
    runs = [run(model, f"{model} {i}") for model in (OPUS, HAIKU, SONNET) for i in range(4)]
    first_three = judge_everything(runs)[:3]
    assert len({frozenset(each.model_id for each in pair) for pair in first_three}) == 3
