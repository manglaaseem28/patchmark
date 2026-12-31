# REST API

`make start` serves the API at `http://127.0.0.1:8000/api/v1`. Every endpoint, with its
fields and a form to try it, is in the interactive documentation at
[`/docs`](http://127.0.0.1:8000/docs). This page shows how the parts fit together.

The API has no login and is meant for your own machine only
([why](decisions/0008-local-api-without-login.md)).

## A benchmark from start to finish

Ask what it can cost at most. This starts nothing:

```bash
API=http://127.0.0.1:8000/api/v1
curl $API/benchmarks/estimate \
  --header "Content-Type: application/json" \
  --data '{"task": "pagination", "models": ["mock-success"], "runs_per_model": 2}'
```

Start it:

```bash
curl $API/benchmarks \
  --header "Content-Type: application/json" \
  --header "Idempotency-Key: my-first-benchmark" \
  --data '{"task": "pagination", "models": ["mock-success"], "runs_per_model": 2}'
```

The reply is the benchmark with its `id`. The status code is 201 for a new benchmark.
Sending the same `Idempotency-Key` again returns the same benchmark with 200, so a
repeated request never pays twice.

Ask for its `status` until it is `completed` or `cancelled`, then read the results:

```bash
curl $API/benchmarks/ID
curl $API/benchmarks/ID/summary
curl "$API/benchmarks/ID/export?format=html" --output results.html
```

## A blind comparison

Ask for two solutions to the same prompt. Add `"benchmark_id"` to use one benchmark only:

```bash
curl $API/comparisons --header "Content-Type: application/json" --data '{}'
```

`left` and `right` each hold a patch and its test results. `run` is `null` in both, and
nothing else in the reply says which model wrote them. Judge with `left`, `right`, `tie` or
`neither`:

```bash
curl $API/comparisons/ID/preference \
  --header "Content-Type: application/json" \
  --data '{"choice": "left", "reasons": ["readability"], "comment": "Easier to follow"}'
```

The reply now includes both runs with their models. A second judgement is refused with 409.
Asking for a pair when none is left also replies 409.

## Endpoints

| Path under `/api/v1` | Purpose |
|---|---|
| `/tasks`, `/tasks/{id}` | List, read, add, describe and archive tasks |
| `/tasks/{id}/versions`, `/tasks/{id}/versions/{n}` | Read a version, or add the next one |
| `/providers`, `/models`, `/prices` | Models, their settings and the prices behind costs |
| `/benchmarks`, `/benchmarks/estimate` | List and start benchmarks; know the cost before |
| `/benchmarks/{id}`, also with `/cancel` | Follow or cancel one |
| `/benchmarks/{id}/summary` | Every metric for every model |
| `/benchmarks/{id}/runs`, `/benchmarks/{id}/export` | Every run, as JSON, CSV or a results page |
| `/runs/{id}`, also with `/artifacts` or `/evaluation` | One run: requests, patch and tests |
| `/results` | Every model on every task, over all benchmarks |
| `/comparisons`, `/comparisons/{id}` | Get two solutions to judge; list past judgements |
| `/comparisons/{id}/preference` | Save a judgement and learn who wrote what |
| `/preferences/summary` | What people preferred |
| `/metrics` | What each number means |
| `/system/status` | Worker, queue and limits |

`/health` says that the process answers. `/ready` says whether the database is ready, and
replies 503 if it is not.

## Conventions

- **Lists** take `limit` (up to 200) and `offset`, and return `items` and `total`.
- **Unknown is `null`**, never zero. This matters most for costs.
- **Errors** have one format. `details.problems` names each invalid field:

  ```json
  {"error": {"code": "not_found", "message": "task 'x' does not exist", "details": {}}}
  ```

- **Every reply** has an `X-Request-ID` that also appears in the log.
- **Hidden tests** can be uploaded with a task but are not returned with it. The test
  output of a run can quote them.
- **Artifacts** are untrusted model output. Show them as text, never as HTML.
