"""Blind comparison over the REST API and a real database."""

import json
from concurrent.futures import ThreadPoolExecutor
from typing import Any
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from patchmark.api.app import create_app
from patchmark.api.dependencies import Services
from patchmark.core.config import Settings
from patchmark.core.database import SessionFactory
from tests.support import Harness

V1 = "/api/v1"


@pytest.fixture
def harness(sessions: SessionFactory, settings: Settings) -> Harness:
    return Harness(sessions, settings)


@pytest.fixture
def api(harness: Harness) -> TestClient:
    services = Services(harness.settings, harness.sessions, harness.send)
    return TestClient(create_app(services), base_url="http://127.0.0.1")


def benchmark(harness: Harness, *models: str, runs: int = 1) -> UUID:
    benchmark_id = harness.create(*(models or ("mock-success", "mock-incorrect")), runs=runs)
    harness.drain()
    return benchmark_id


def start(api: TestClient, **body: Any) -> Any:
    return api.post(f"{V1}/comparisons", json=body)


def judge(api: TestClient, comparison: Any, choice: str, **body: Any) -> Any:
    url = f"{V1}/comparisons/{comparison['id']}/preference"
    return api.post(url, json={"choice": choice, **body})


def side_of(comparison: Any, outcome: str) -> str:
    return next(side for side in ("left", "right") if comparison[side]["outcome"] == outcome)


def error(response: Any, status: int) -> str:
    assert response.status_code == status, response.text
    return str(response.json()["error"]["message"])


def test_models_stay_hidden_until_a_judgement_is_saved(api: TestClient, harness: Harness) -> None:
    benchmark_id = benchmark(harness)
    created = start(api)
    assert created.status_code == 201
    comparison = created.json()
    url = f"{V1}/comparisons/{comparison['id']}"

    secrets = [str(benchmark_id), "mock", "latency", "token", "cost", "duration"]
    for run in harness.runs(benchmark_id):
        secrets += [str(run.id), str(run.correlation_id)]
    for blind in (created, api.get(url)):
        assert blind.json() == comparison
        assert [name for name in secrets if name in blind.text] == []
    assert api.get(f"{V1}/comparisons").json()["total"] == 0, "the list would name the models"

    assert (comparison["task_name"], comparison["task_version"]) == ("Set x", 1)
    assert comparison["is_simulated"] is True
    assert comparison["preference"] is None
    passed = side_of(comparison, "passed")
    solution = comparison[passed]
    assert "+x = 2" in solution["patch"]
    assert solution["tests"] == [
        {"suite": suite, "name": "t", "outcome": "passed", "message": ""}
        for suite in ("target", "regression")
    ]

    judged = judge(
        api, comparison, passed, reasons=["simplicity", "correctness", "simplicity"], comment=" ok "
    )
    assert judged.status_code == 201
    result = judged.json()
    assert result[passed]["run"]["configuration_name"] == "mock-success"
    assert result[side_of(comparison, "tests_failed")]["run"]["model"] == "mock-incorrect"
    assert result["preference"]["reasons"] == ["correctness", "simplicity"]
    assert result["preference"]["comment"] == "ok"
    assert api.get(url).json() == result

    (line,) = api.get(f"{V1}/comparisons").json()["items"]
    assert (line["id"], line["choice"]) == (comparison["id"], passed)
    assert line[f"{passed}_model"] == "mock-success"


def test_a_judgement_is_final(api: TestClient, harness: Harness) -> None:
    benchmark(harness)
    comparison = start(api).json()
    with ThreadPoolExecutor(4) as pool:
        replies = list(pool.map(lambda _: judge(api, comparison, "tie"), range(4)))
    assert sorted(reply.status_code for reply in replies) == [201, 409, 409, 409]
    assert "already" in error(judge(api, comparison, "left"), 409)
    assert api.get(f"{V1}/comparisons/{comparison['id']}").json()["preference"]["choice"] == "tie"


def test_the_order_is_random(api: TestClient, harness: Harness) -> None:
    benchmark(harness, runs=20)
    sides = [side_of(start(api).json(), "passed") for _ in range(20)]
    # The chance that a fair order gives one side only is two in a million.
    assert set(sides) == {"left", "right"}


def test_skipped_pairs_come_back_after_all_new_ones(api: TestClient, harness: Harness) -> None:
    benchmark(harness, runs=2)
    first = start(api).json()
    second = start(api, skip=first["id"])
    assert second.status_code == 201
    third = start(api, skip=second.json()["id"])
    assert (third.status_code, third.json()) == (200, first)

    judge(api, first, "tie")
    assert "no more" in error(start(api, skip=second.json()["id"]), 409)
    assert start(api).json() == second.json()
    judge(api, second.json(), "tie")
    assert "no more" in error(start(api), 409)


def test_simultaneous_requests_never_share_a_solution(api: TestClient, harness: Harness) -> None:
    benchmark(harness, runs=4)
    with ThreadPoolExecutor(4) as pool:
        replies = list(pool.map(lambda _: start(api), range(4)))
    assert [reply.status_code for reply in replies] == [201] * 4
    runs = []
    for reply in replies:
        result = judge(api, reply.json(), "tie").json()
        runs += [result["left"]["run"]["id"], result["right"]["run"]["id"]]
    assert len(set(runs)) == 8


def test_only_one_benchmark_can_be_compared(api: TestClient, harness: Harness) -> None:
    alone = benchmark(harness, "mock-success", runs=2)
    both = benchmark(harness)
    error(start(api, benchmark_id=str(alone)), 409)
    comparison = start(api, benchmark_id=str(both)).json()
    result = judge(api, comparison, "neither").json()
    assert result["left"]["run"]["benchmark_id"] == str(both)


def test_runs_that_say_nothing_about_a_model_are_left_out(
    api: TestClient, harness: Harness
) -> None:
    # An outage and an answer without a usable patch.
    benchmark(harness, "mock-success", "mock-error", "mock-malformed")
    error(start(api), 409)


def test_summary_counts_from_each_side(api: TestClient, harness: Harness) -> None:
    empty = api.get(f"{V1}/preferences/summary").json()
    assert empty == {"judged": 0, "models": [], "matchups": []}

    benchmark(harness, runs=5)
    for vote in ("passed", "passed", "tests_failed", "tie", "neither"):
        comparison = start(api).json()
        choice = vote if vote in ("tie", "neither") else side_of(comparison, vote)
        reasons = ["readability"] if vote == "tie" else ["correctness", "simplicity"]
        assert judge(api, comparison, choice, reasons=reasons).status_code == 201

    summary = api.get(f"{V1}/preferences/summary").json()
    assert summary["judged"] == 5
    best, other = summary["models"]
    counts = ("wins", "losses", "ties", "neither")
    assert (best["configuration_name"], other["configuration_name"]) == (
        "mock-success",
        "mock-incorrect",
    )
    assert [best[key] for key in counts] == [2, 1, 1, 1]
    assert [other[key] for key in counts] == [1, 2, 1, 1]
    assert best["reasons"] == {"correctness": 2, "simplicity": 2}, "a tie has no winner to credit"
    assert (best["win_rate"]["value"], best["win_rate"]["sample_size"]) == (pytest.approx(2 / 3), 3)
    (matchup,) = summary["matchups"]
    assert (matchup["first"], matchup["second"]) == ("mock-incorrect", "mock-success")
    assert [matchup[key] for key in counts] == [1, 2, 1, 1]

    decided_by_tests = api.get(f"{V1}/preferences/summary", params={"both_passed": True})
    assert decided_by_tests.json() == empty


def test_invalid_requests_are_refused(api: TestClient, harness: Harness) -> None:
    unknown = "00000000-0000-4000-8000-000000000000"
    error(api.get(f"{V1}/comparisons/{unknown}"), 404)
    error(judge(api, {"id": unknown}, "left"), 404)
    error(start(api, benchmark_id=unknown), 404)
    benchmark(harness)
    comparison = start(api).json()
    error(judge(api, comparison, "both"), 422)
    error(judge(api, comparison, "left", reasons=["luck"]), 422)
    error(judge(api, comparison, "left", comment="x" * 5_001), 422)
    assert json.loads(api.get(f"{V1}/comparisons/{comparison['id']}").text)["preference"] is None
