import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, test } from "vitest";
import type { Schemas } from "./api/client";
import { BENCHMARK, failure, model, openPage, page, RUN, STATUS, summary, TASK } from "./test/app";

const RATE = { value: 1, sample_size: 5, low: 0.57, high: 1 };

function result(name: string, simulated: boolean): Schemas["ModelResult"] {
  const { provider, behaviour } = model(name, simulated);
  return {
    configuration_name: name,
    provider,
    model: `${name}-id`,
    is_simulated: simulated,
    behaviour,
    passed: 5,
    excluded_runs: 0,
    success_rate: RATE,
    tasks: [{ task: "set-x", passed: 5, judged_runs: 5, excluded_runs: 0 }],
  };
}

const HEADING = { id: "set-x", name: "Set x", version: 1, difficulty: "easy" as const };

test("the overview prefers real models and labels simulated ones", async () => {
  openPage("/", {
    "GET /api/v1/results": {
      tasks: [HEADING],
      models: [result("opus", false), result("mock-success", true)],
    },
    "GET /api/v1/benchmarks": page([]),
  });
  const chart = await screen.findByRole("region", { name: "How often each model solves a task" });
  expect(within(chart).getByText("opus")).toBeVisible();
  expect(within(chart).queryByText("mock-success")).toBeNull();
  expect(screen.queryByText("These results are simulated.")).toBeNull();

  await userEvent.click(screen.getByRole("button", { name: "Simulated" }));
  expect(within(chart).getByText("mock-success")).toBeVisible();
  expect(within(chart).getByText("Always gives the correct fix")).toBeVisible();
  expect(screen.getByText("These results are simulated.")).toBeVisible();
});

test("a benchmark is started once, even if the first reply is lost", async () => {
  let attempts = 0;
  const requests = openPage("/benchmarks/new?task=set-x&model=mock-success&runs=5", {
    "GET /api/v1/tasks": page([TASK]),
    "GET /api/v1/models": page([model("mock-success", true)]),
    "GET /api/v1/providers": [],
    "POST /api/v1/benchmarks/estimate": {
      run_count: 5,
      worst_case_usd: 0.41,
      models: [{ configuration_name: "mock-success", worst_case_usd: 0.41 }],
    },
    "POST /api/v1/benchmarks": () => {
      attempts++;
      if (attempts === 1) throw new TypeError("connection lost");
      return BENCHMARK;
    },
    "GET /api/v1/benchmarks/b1": BENCHMARK,
    "GET /api/v1/benchmarks/b1/summary": summary(2),
    "GET /api/v1/benchmarks/b1/runs": page([RUN]),
    "GET /api/v1/metrics": [],
  });
  expect(await screen.findByText("$0.41")).toBeVisible();
  expect(screen.getByText(/real rate is above about 57%/)).toBeVisible();

  await userEvent.click(screen.getByRole("button", { name: "Start 5 runs" }));
  expect(await screen.findByText(/The API does not answer/)).toBeVisible();
  await userEvent.click(screen.getByRole("button", { name: "Start 5 runs" }));
  expect(await screen.findByRole("heading", { name: "Set x v1" })).toBeVisible();

  const sent = requests.filter((r) => r.method === "POST" && r.url.endsWith("/benchmarks"));
  const keys = sent.map((request) => request.headers.get("Idempotency-Key"));
  expect(keys).toHaveLength(2);
  expect(keys[0]).toBeTruthy();
  expect(keys[1]).toBe(keys[0]);
  expect(await sent[1]?.json()).toEqual({
    task: "set-x",
    models: ["mock-success"],
    runs_per_model: 5,
  });
});

test("a changed form is a new benchmark", async () => {
  const requests = openPage("/benchmarks/new?task=set-x&model=mock-success", {
    "GET /api/v1/tasks": page([TASK]),
    "GET /api/v1/models": page([model("mock-success", true)]),
    "GET /api/v1/providers": [],
    "POST /api/v1/benchmarks/estimate": { run_count: 5, worst_case_usd: null, models: [] },
    "POST /api/v1/benchmarks": () => failure(422, "invalid_request", "a budget needs a price"),
  });
  await userEvent.click(await screen.findByRole("button", { name: "Start 5 runs" }));
  expect(await screen.findByText("A budget needs a price.")).toBeVisible();
  await userEvent.type(screen.getByRole("textbox", { name: /Name/ }), "Second try");
  await userEvent.click(screen.getByRole("button", { name: "Start 5 runs" }));

  const sent = () => requests.filter((r) => r.method === "POST" && r.url.endsWith("/benchmarks"));
  await waitFor(() => expect(sent()).toHaveLength(2));
  const keys = sent().map((request) => request.headers.get("Idempotency-Key"));
  expect(keys[0]).not.toBe(keys[1]);
});

test("a running benchmark updates until it has finished", async () => {
  let finished = 1;
  openPage("/benchmarks/b1", {
    "GET /api/v1/benchmarks/b1": () => ({
      ...BENCHMARK,
      status: finished === 2 ? "completed" : "running",
      completed_run_count: finished,
    }),
    "GET /api/v1/benchmarks/b1/summary": () => summary(finished),
    "GET /api/v1/benchmarks/b1/runs": () =>
      page([RUN, { ...RUN, id: "r2", run_index: 2, ...(finished < 2 && { outcome: null }) }]),
    "GET /api/v1/metrics": [],
  });
  expect(await screen.findByText("1 of 2 runs finished")).toBeVisible();
  expect(await screen.findByText("Not finished")).toBeVisible();
  finished = 2;
  expect(await screen.findByText("Completed", {}, { timeout: 4000 })).toBeVisible();
  await waitFor(() => expect(screen.queryByText("Not finished")).toBeNull());
  expect(screen.queryByText("1 of 2 runs finished")).toBeNull();
});

test("what a model wrote is shown as text, never as part of the page", async () => {
  const attack = '<img src=x onerror="alert(1)">';
  openPage("/runs/r1", {
    "GET /api/v1/runs/r1": RUN,
    "GET /api/v1/benchmarks/b1": BENCHMARK,
    "GET /api/v1/benchmarks/b1/runs": page([RUN]),
    "GET /api/v1/runs/r1/evaluation": {
      patch_applied: true,
      report: { functional: { target: { tests: [{ name: `t::${attack}`, outcome: "passed" }] } } },
    },
    "GET /api/v1/runs/r1/artifacts": [
      { kind: "patch", content: `--- a/x\n+++ b/x\n@@ -0,0 +1 @@\n+${attack}\n` },
      { kind: "response", content: attack },
    ],
  });
  expect(await screen.findByText(attack)).toBeVisible();
  await userEvent.click(screen.getByRole("tab", { name: "Tests (1)" }));
  expect(await screen.findByText(attack)).toBeVisible();
  await userEvent.click(screen.getByRole("tab", { name: "Full answer" }));
  expect(await screen.findByText(attack)).toBeVisible();
  expect(document.querySelector("img[src=x]")).toBeNull();
  // An unknown cost is said to be unknown.
  expect(screen.getByText("unknown")).toBeVisible();
});

test("problems are explained", async () => {
  openPage("/benchmarks/missing", {
    "GET /api/v1/system/status": { ...STATUS, worker: { running: false, details: {} } },
    "GET /api/v1/benchmarks/missing": () => failure(404, "not_found", "it does not exist"),
  });
  expect(await screen.findByText("It does not exist.")).toBeVisible();
  expect(screen.getByRole("button", { name: "Try again" })).toBeVisible();
  expect(await screen.findByText(/The worker is not running/)).toBeVisible();
});
