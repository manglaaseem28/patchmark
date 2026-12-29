"""The REST API over a real database, with a fake queue and a fake sandbox."""

import csv
import io
import logging
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from patchmark.api.app import create_app
from patchmark.api.dependencies import Services
from patchmark.core.config import Settings
from patchmark.core.database import SessionFactory, build_engine, build_session_factory
from patchmark.models import ComponentStatus
from patchmark.models.base import utcnow
from patchmark.models.enums import RunStatus
from patchmark.services import tasks
from tests.support import SUCCESS, Harness, task_content, task_metadata

V1 = "/api/v1"
# Nothing listens on this port.
CLOSED_PORT = 1
UNUSED_ID = "00000000-0000-4000-8000-000000000000"


@pytest.fixture
def harness(sessions: SessionFactory, settings: Settings) -> Harness:
    return Harness(sessions, settings)


@pytest.fixture
def api(harness: Harness) -> Iterator[TestClient]:
    with client(harness.settings, harness.sessions, harness) as api:
        yield api


def client(settings: Settings, sessions: SessionFactory, harness: Harness) -> TestClient:
    return TestClient(
        create_app(Services(settings, sessions, harness.send)), base_url="http://127.0.0.1"
    )


def start(api: TestClient, headers: dict[str, str] | None = None, **body: Any) -> Any:
    request = {"task": "set-x", "models": ["mock-success"], "runs_per_model": 1, **body}
    return api.post(f"{V1}/benchmarks", json=request, headers=headers)


def new_task(slug: str = "new-task") -> dict[str, Any]:
    return {
        "id": slug,
        **task_metadata().model_dump(mode="json"),
        **task_content().model_dump(mode="json"),
    }


def assert_error(response: Any, status: int, code: str) -> dict[str, Any]:
    assert response.status_code == status, response.text
    error: dict[str, Any] = response.json()["error"]
    assert error["code"] == code
    assert error["message"]
    return error


# --- benchmarks and runs ---------------------------------------------------------


def test_benchmark_from_creation_to_export(api: TestClient, harness: Harness) -> None:
    created = start(api, models=["mock-success", "mock-incorrect"], runs_per_model=2)
    assert created.status_code == 201
    benchmark = created.json()
    url = f"{V1}/benchmarks/{benchmark['id']}"
    assert (benchmark["task"], benchmark["task_version"]) == ("set-x", 1)
    assert benchmark["expected_run_count"] == len(harness.queue) == 4

    harness.drain()

    done = api.get(url).json()
    assert (done["status"], done["completed_run_count"]) == ("completed", 4)
    assert api.get(f"{V1}/benchmarks", params={"status": "completed"}).json()["items"] == [done]
    assert api.get(f"{V1}/benchmarks", params={"task": "other"}).json()["total"] == 0

    summary = api.get(f"{url}/summary").json()
    defined = {metric["name"] for metric in api.get(f"{V1}/metrics").json()}
    rates = {}
    for model in summary["models"]:
        assert set(model["metrics"]) <= defined
        rates[model["configuration_name"]] = model["metrics"]["success_rate"]["value"]
    assert rates == {"mock-success": 1.0, "mock-incorrect": 0.0}

    passed = api.get(f"{url}/runs", params={"outcome": "passed"}).json()
    assert passed["total"] == 2
    run = passed["items"][0]
    assert run["configuration_name"] == "mock-success"
    assert (run["tests_passed"], run["tests_total"]) == (1, 1)

    detail = api.get(f"{V1}/runs/{run['id']}").json()
    assert {key: detail[key] for key in run} == run
    assert [attempt["status"] for attempt in detail["attempts"]] == ["succeeded"]
    artifacts = {a["kind"]: a for a in api.get(f"{V1}/runs/{run['id']}/artifacts").json()}
    assert "+x = 2" in artifacts["patch"]["content"]
    evaluation = api.get(f"{V1}/runs/{run['id']}/evaluation").json()
    assert evaluation["patch_applied"] is True

    exported = api.get(f"{url}/export")
    assert len(exported.json()["runs"]) == 4
    assert exported.headers["content-disposition"].endswith(f'{benchmark["id"]}.json"')
    table = api.get(f"{url}/export", params={"format": "csv"})
    assert table.headers["content-type"].startswith("text/csv")
    assert len(list(csv.DictReader(io.StringIO(table.text)))) == 4
    page = api.get(f"{url}/export", params={"format": "html"})
    assert page.headers["content-type"].startswith("text/html")
    assert page.headers["content-disposition"].startswith("attachment")
    assert "Set x v1" in page.text


def test_idempotency_key_creates_one_benchmark(api: TestClient, harness: Harness) -> None:
    key = {"Idempotency-Key": "press-twice"}
    first, second = start(api, key), start(api, key)
    assert (first.status_code, second.status_code) == (201, 200)
    assert first.json()["id"] == second.json()["id"]
    assert len(harness.queue) == 1
    assert start(api, {"Idempotency-Key": "another"}).status_code == 201


def test_simultaneous_requests_with_one_key(api: TestClient, harness: Harness) -> None:
    key = {"Idempotency-Key": "at-once"}
    with ThreadPoolExecutor(4) as pool:
        responses = list(pool.map(lambda _: start(api, key), range(4)))
    assert sorted(response.status_code for response in responses) == [200, 200, 200, 201]
    assert len({response.json()["id"] for response in responses}) == 1
    assert len(harness.queue) == 1


def test_queue_outage_does_not_lose_the_benchmark(api: TestClient, harness: Harness) -> None:
    harness.queue_down = True
    created = start(api)
    assert created.status_code == 201
    runs = api.get(f"{V1}/benchmarks/{created.json()['id']}/runs").json()["items"]
    assert [run["status"] for run in runs] == [RunStatus.PENDING]
    assert runs[0]["outcome"] is None
    assert runs[0]["counts_towards_success_rate"] is False


def test_cancel(api: TestClient, harness: Harness) -> None:
    url = f"{V1}/benchmarks/{start(api).json()['id']}/cancel"
    assert api.post(url).json()["status"] == "cancelled"
    assert api.post(url).json()["status"] == "cancelled"

    finished = start(api).json()["id"]
    harness.drain()
    unchanged = api.post(f"{V1}/benchmarks/{finished}/cancel")
    assert (unchanged.status_code, unchanged.json()["status"]) == (200, "completed")


def test_budget_needs_a_price(api: TestClient) -> None:
    error = assert_error(start(api, budget_usd=1), 422, "invalid_request")
    assert "mock-success" in error["message"]

    price = {"provider": "mock", "model": "mock-success", "output_per_million": 0.5}
    added = api.post(f"{V1}/prices", json={**price, "input_per_million": "0.10"})
    assert added.status_code == 201
    assert added.json()["input_per_million"] == 0.1
    assert api.get(f"{V1}/prices").json()["items"] == [added.json()]
    assert start(api, budget_usd=1).json()["budget_usd"] == 1.0

    too_precise = api.post(f"{V1}/prices", json={**price, "input_per_million": "0.123456789"})
    assert_error(too_precise, 422, "validation_error")


def test_estimate_is_the_worst_case_and_starts_nothing(api: TestClient, harness: Harness) -> None:
    plan = {
        "task": "set-x",
        "models": ["mock-success", "mock-incorrect"],
        "runs_per_model": 3,
        "max_output_tokens": 1000,
    }
    price = {"provider": "mock", "model": "mock-success", "input_per_million": 0}
    api.post(f"{V1}/prices", json={**price, "output_per_million": 50})

    both = api.post(f"{V1}/benchmarks/estimate", json=plan).json()
    assert both["run_count"] == 6
    assert both["worst_case_usd"] is None
    assert both["models"] == [
        # 3 runs of 1,000 tokens at $50 per million.
        {"configuration_name": "mock-success", "worst_case_usd": 0.15},
        {"configuration_name": "mock-incorrect", "worst_case_usd": None},
    ]
    one = api.post(f"{V1}/benchmarks/estimate", json={**plan, "models": ["mock-success"]})
    assert one.json()["worst_case_usd"] == 0.15
    refused = api.post(f"{V1}/benchmarks/estimate", json={**plan, "runs_per_model": 51})
    assert_error(refused, 422, "invalid_request")
    assert not harness.queue
    assert api.get(f"{V1}/benchmarks").json()["total"] == 0


def test_results_over_all_benchmarks(api: TestClient, harness: Harness) -> None:
    api.post(f"{V1}/tasks", json=new_task())
    start(api, models=["mock-mixed", "mock-success"], runs_per_model=2)
    start(api, models=["mock-success"], runs_per_model=1)
    start(api, models=["mock-error", "mock-incorrect"])
    start(api, models=["mock-success"], task="new-task")
    harness.drain()
    start(api, models=["mock-timeout"])  # Not finished, so not a result yet.

    results = api.get(f"{V1}/results").json()
    assert [task["id"] for task in results["tasks"]] == ["new-task", "set-x"]
    models = {model["configuration_name"]: model for model in results["models"]}
    # Never having been judged ranks below 0%.
    assert list(models) == ["mock-success", "mock-mixed", "mock-incorrect", "mock-error"]
    assert models["mock-success"]["tasks"] == [
        {"task": "new-task", "passed": 1, "judged_runs": 1, "excluded_runs": 0},
        {"task": "set-x", "passed": 3, "judged_runs": 3, "excluded_runs": 0},
    ]
    assert models["mock-success"]["success_rate"]["sample_size"] == 4
    assert models["mock-mixed"]["success_rate"]["value"] == 0.5
    assert models["mock-mixed"]["behaviour"] == "Gets every second run wrong"
    # An outage says nothing about the model.
    assert models["mock-error"]["success_rate"]["value"] is None
    assert models["mock-error"]["excluded_runs"] == 1

    # A new version starts again, because its results cannot be compared.
    content = task_content(problem_statement="Changed").model_dump(mode="json")
    api.post(f"{V1}/tasks/set-x/versions", json=content)
    results = api.get(f"{V1}/results").json()
    assert [model["configuration_name"] for model in results["models"]] == ["mock-success"]
    assert results["models"][0]["passed"] == 1


# --- tasks and models ------------------------------------------------------------


def test_task_lifecycle(api: TestClient) -> None:
    created = api.post(f"{V1}/tasks", json=new_task())
    assert created.status_code == 201
    url = f"{V1}/tasks/new-task"
    assert api.get(url).json() == created.json()

    changed = api.patch(url, json={"name": "Better name", "tags": ["small"]}).json()
    assert (changed["name"], changed["tags"]) == ("Better name", ["small"])
    assert changed["description"] == created.json()["description"]

    content = task_content(problem_statement="x should really be 2").model_dump(mode="json")
    assert api.post(f"{url}/versions", json=content).json()["version"] == 2
    assert [item["version"] for item in api.get(f"{url}/versions").json()] == [2, 1]
    assert api.get(f"{url}/versions/1").json()["problem_statement"] == "x should be 2"
    assert api.get(url).json()["latest_version"] == 2

    assert api.patch(url, json={"archived": True}).json()["archived"] is True
    assert [task["id"] for task in api.get(f"{V1}/tasks").json()["items"]] == ["set-x"]
    archived = api.get(f"{V1}/tasks", params={"archived": True}).json()
    assert [task["id"] for task in archived["items"]] == ["new-task"]
    assert_error(start(api, task="new-task"), 422, "invalid_request")


def test_tasks_do_not_reveal_hidden_tests_or_solutions(api: TestClient) -> None:
    api.post(f"{V1}/tasks", json=new_task())
    version = api.post(f"{V1}/tasks/new-task/versions", json=task_content().model_dump(mode="json"))
    paths = ["tests/regression/test_old.py", "tests/target/test_app.py"]
    assert version.json()["evaluation_paths"] == paths
    responses = [version, *(api.get(f"{V1}/tasks{path}") for path in (
        "", "/new-task", "/new-task/versions", "/new-task/versions/1",
    ))]  # fmt: skip
    for response in responses:
        assert response.is_success
        assert "test_hidden_marker" not in response.text
        assert SUCCESS.splitlines()[-1] not in response.text


def test_pages_and_filters(api: TestClient, harness: Harness) -> None:
    with harness.sessions.begin() as session:
        for number in range(3):
            tasks.create_task(session, f"task-{number}", task_metadata(), task_content())
    page = api.get(f"{V1}/tasks", params={"limit": 2, "offset": 1}).json()
    assert [task["id"] for task in page["items"]] == ["task-0", "task-1"]
    assert (page["total"], page["limit"], page["offset"]) == (4, 2, 1)
    assert api.get(f"{V1}/tasks", params={"search": "TASK-2"}).json()["total"] == 1
    # A wildcard is an ordinary character.
    assert api.get(f"{V1}/tasks", params={"search": "%"}).json()["total"] == 0
    assert api.get(f"{V1}/tasks", params={"difficulty": "hard"}).json()["total"] == 0
    for query in ({"limit": 0}, {"limit": 201}, {"offset": -1}, {"difficulty": "extreme"}):
        assert_error(api.get(f"{V1}/tasks", params=query), 422, "validation_error")


def test_models(api: TestClient) -> None:
    body = {"name": "opus", "provider": "anthropic", "model": "claude-opus-5-6"}
    created = api.post(f"{V1}/models", json=body)
    assert created.status_code == 201
    assert created.json()["is_simulated"] is False
    assert created.json()["max_output_tokens"] == 8192
    assert created.json() in api.get(f"{V1}/models").json()["items"]
    assert_error(api.post(f"{V1}/models", json=body), 409, "conflict")

    for change in (
        {"provider": "nobody"},
        {"temperature": 0.5},
        {"provider_settings": {"api_key": "x"}},
    ):
        rejected = api.post(f"{V1}/models", json={**body, "name": "other", **change})
        assert_error(rejected, 422, "invalid_request")


# --- errors ------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("path", "status", "code"),
    [
        ("/tasks/nothing", 404, "not_found"),
        ("/tasks/set-x/versions/9", 404, "not_found"),
        ("/tasks/set-x/versions/99999999999", 422, "invalid_request"),
        (f"/benchmarks/{UNUSED_ID}", 404, "not_found"),
        (f"/benchmarks/{UNUSED_ID}/summary", 404, "not_found"),
        (f"/benchmarks/{UNUSED_ID}/runs", 404, "not_found"),
        (f"/benchmarks/{UNUSED_ID}/export", 404, "not_found"),
        (f"/runs/{UNUSED_ID}", 404, "not_found"),
        ("/nowhere", 404, "not_found"),
        ("/benchmarks/not-a-uuid", 422, "validation_error"),
        ("/tasks?search=%00", 422, "invalid_request"),
    ],
)
def test_reading_what_is_not_there(api: TestClient, path: str, status: int, code: str) -> None:
    assert_error(api.get(V1 + path), status, code)


def test_invalid_changes(api: TestClient) -> None:
    assert_error(api.delete(f"{V1}/tasks"), 405, "method_not_allowed")
    assert_error(api.post(f"{V1}/tasks", json=new_task("set-x")), 409, "conflict")
    assert_error(api.patch(f"{V1}/tasks/set-x", json={"name": None}), 422, "validation_error")
    assert_error(api.patch(f"{V1}/tasks/set-x", json={"language": "go"}), 422, "validation_error")
    assert_error(api.patch(f"{V1}/tasks/set-x", json={"name": "a\0b"}), 422, "invalid_request")
    assert_error(start(api, task="nothing"), 404, "not_found")
    assert_error(start(api, models=["nothing"]), 404, "not_found")
    assert_error(start(api, models=[]), 422, "validation_error")
    assert_error(start(api, models=["mock-success"] * 2), 422, "invalid_request")
    assert_error(start(api, runs_per_model=51), 422, "invalid_request")
    assert_error(start(api, budget_usd=0), 422, "validation_error")


def test_validation_names_the_field_but_not_the_value(api: TestClient) -> None:
    response = start(api, runs_per_model="private text")
    error = assert_error(response, 422, "validation_error")
    assert error["details"]["problems"][0]["field"] == "body.runs_per_model"
    assert "private text" not in response.text


def test_unexpected_error_is_logged_but_not_shown(
    api: TestClient, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    def explode(*_: Any, **__: Any) -> None:
        raise RuntimeError("internal detail")

    monkeypatch.setattr(tasks, "list_tasks", explode)
    with caplog.at_level(logging.INFO, "patchmark"):
        response = api.get(f"{V1}/tasks", params={"search": "search term"})
    error = assert_error(response, 500, "internal_error")
    assert error["details"]["request_id"] == response.headers["x-request-id"]
    assert "internal detail" not in response.text
    assert "internal detail" in caplog.text
    record = vars(caplog.records[-1])
    assert (record["path"], record["status"]) == (f"{V1}/tasks", 500)
    assert "search term" not in str(record)


def test_database_outage(harness: Harness) -> None:
    engine = build_engine(f"postgresql+psycopg://nobody:hunter2@127.0.0.1:{CLOSED_PORT}/none")
    with client(harness.settings, build_session_factory(engine), harness) as api:
        response = api.get(f"{V1}/tasks")
        assert_error(response, 503, "database_unavailable")
        assert "hunter2" not in response.text
        ready = api.get("/ready")
        assert (ready.status_code, ready.json()["database"]) == (503, "unreachable")
        assert api.get("/health").status_code == 200


# --- dashboard ---------------------------------------------------------------------


def test_dashboard_is_served_next_to_the_api(harness: Harness, tmp_path: Path) -> None:
    (tmp_path / "dist" / "assets").mkdir(parents=True)
    (tmp_path / "dist" / "index.html").write_text("<title>Dashboard</title>")
    (tmp_path / "dist" / "assets" / "app-1a2b.js").write_text("1")
    (tmp_path / "secret.txt").write_text("private")
    settings = harness.settings.model_copy(update={"dashboard_dir": tmp_path / "dist"})
    with client(settings, harness.sessions, harness) as api:
        for page in ("/", "/benchmarks/new", f"/runs/{UNUSED_ID}"):
            response = api.get(page)
            assert "Dashboard" in response.text
            assert response.headers["cache-control"] == "no-cache"
            assert "default-src 'self'" in response.headers["content-security-policy"]
        assert "immutable" in api.get("/assets/app-1a2b.js").headers["cache-control"]
        assert_error(api.get("/assets/missing.js"), 404, "not_found")
        assert "private" not in api.get("/%2e%2e/secret.txt").text
        # The API still answers for itself.
        assert api.get("/health").json() == {"status": "ok"}
        assert_error(api.get(f"{V1}/nowhere"), 404, "not_found")
        assert_error(api.delete(f"{V1}/tasks"), 405, "method_not_allowed")


def test_without_a_built_dashboard(harness: Harness, tmp_path: Path) -> None:
    settings = harness.settings.model_copy(update={"dashboard_dir": tmp_path})
    with client(settings, harness.sessions, harness) as api:
        response = api.get("/", follow_redirects=False)
    assert (response.status_code, response.headers["location"]) == (307, "/docs")


# --- system and security ----------------------------------------------------------


def test_status_reports_credentials_only_as_present(api: TestClient, harness: Harness) -> None:
    providers = {item["name"]: item for item in api.get(f"{V1}/providers").json()}
    assert providers["anthropic"]["credential_set"] is None
    assert providers["anthropic"]["settings"] == {
        "effort": ["low", "medium", "high", "xhigh", "max"]
    }
    assert providers["mock"]["settings"] == {}

    details = {"credentials": {"anthropic": True, "openai": False}}
    with harness.sessions.begin() as session:
        session.add(ComponentStatus(component="worker", details=details, reported_at=utcnow()))
    start(api)
    status = api.get(f"{V1}/system/status").json()
    assert status["worker"]["running"] is True
    assert status["activity"]["pending_runs"] == 1
    assert status["limits"]["max_runs_per_model"] == 50
    providers = {item["name"]: item for item in api.get(f"{V1}/providers").json()}
    assert providers["anthropic"]["credential_set"] is True
    assert providers["openai"]["credential_set"] is False
    assert providers["mock"]["credential_set"] is None


def test_ready_without_the_queue(harness: Harness) -> None:
    url = f"redis://127.0.0.1:{CLOSED_PORT}/0"
    settings = harness.settings.model_copy(update={"redis_url": url})
    with client(settings, harness.sessions, harness) as api:
        ready = api.get("/ready")
    assert ready.status_code == 200
    assert ready.json() == {"ready": True, "database": "ok", "queue_reachable": False}


def test_other_websites_cannot_make_changes(api: TestClient, harness: Harness) -> None:
    refused = start(api, {"Origin": "https://evil.example"})
    assert_error(refused, 403, "forbidden")
    assert_error(start(api, {"Origin": "null"}), 403, "forbidden")
    assert not harness.queue
    # A site can point its own name at 127.0.0.1, so the Host header is checked too.
    rebound = {"Origin": "http://evil.example", "Host": "evil.example"}
    assert start(api, rebound).status_code == 400
    assert not harness.queue

    assert start(api, {"Origin": "http://127.0.0.1"}).status_code == 201
    dashboard = harness.settings.cors_origins[0]
    allowed = start(api, {"Origin": dashboard})
    assert allowed.status_code == 201
    assert allowed.headers["access-control-allow-origin"] == dashboard
    read = api.get(f"{V1}/tasks", headers={"Origin": "https://evil.example"})
    assert "access-control-allow-origin" not in read.headers


def test_every_response_has_safe_headers(api: TestClient) -> None:
    for path in ("/health", f"{V1}/tasks", f"{V1}/nowhere"):
        headers = api.get(path).headers
        assert headers["x-content-type-options"] == "nosniff"
        assert headers["x-frame-options"] == "DENY"
        assert headers["cache-control"] == "no-store"
        assert headers["x-request-id"]


def test_openapi_documents_the_error_format(api: TestClient) -> None:
    schema = api.get("/openapi.json").json()
    names = [op["operationId"] for path in schema["paths"].values() for op in path.values()]
    assert len(names) == len(set(names))
    for path, operations in schema["paths"].items():
        if not path.startswith(V1):
            continue
        for operation in operations.values():
            for status, response in operation["responses"].items():
                if int(status) >= 400:
                    reference = response["content"]["application/json"]["schema"]["$ref"]
                    assert reference.endswith("/ErrorResponse"), (path, status)
