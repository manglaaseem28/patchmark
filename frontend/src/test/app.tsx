import { ThemeProvider } from "@mui/material/styles";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { vi } from "vitest";
import { App } from "../App";
import type { Schemas } from "../api/client";
import { theme } from "../theme";

type Reply = object | ((request: Request) => Response | object | Promise<Response | object>);

/** Opens a page of the app. Replies are keyed by "METHOD path"; a request without a reply
 * fails the way an unknown address does. */
export function openPage(address: string, replies: Record<string, Reply>) {
  const all: Record<string, Reply> = { "GET /api/v1/system/status": STATUS, ...replies };
  const requests: Request[] = [];
  vi.stubGlobal("fetch", async (request: Request) => {
    requests.push(request.clone());
    const reply = all[`${request.method} ${new URL(request.url).pathname}`];
    if (!reply) return failure(404, "not_found", `no reply for ${request.method} ${request.url}`);
    const body = typeof reply === "function" ? await reply(request) : reply;
    return body instanceof Response ? body : Response.json(body);
  });
  render(
    <ThemeProvider theme={theme}>
      <QueryClientProvider
        client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}
      >
        <MemoryRouter initialEntries={[address]}>
          <App />
        </MemoryRouter>
      </QueryClientProvider>
    </ThemeProvider>,
  );
  return requests;
}

export function failure(status: number, code: string, message: string): Response {
  return Response.json({ error: { code, message, details: {} } }, { status });
}

export const page = <T,>(items: T[]) => ({ items, total: items.length, limit: 200, offset: 0 });

export const STATUS: Schemas["SystemStatus"] = {
  version: "0.1.0",
  queue_reachable: true,
  worker: { running: true, last_seen: "2026-01-01T00:00:00Z", details: {} },
  activity: { running_benchmarks: 0, pending_runs: 0, active_runs: 0 },
  limits: {
    max_runs_per_model: 50,
    default_max_output_tokens: 8192,
    generation_timeout_seconds: 300,
  },
};

export const TASK: Schemas["TaskRead"] = {
  id: "set-x",
  name: "Set x",
  description: "A tiny task",
  language: "python",
  difficulty: "easy",
  category: "bug_fixing",
  tags: [],
  archived: false,
  latest_version: 1,
  created_at: "2026-01-01T00:00:00Z",
  updated_at: "2026-01-01T00:00:00Z",
};

export function model(name: string, simulated: boolean): Schemas["ModelRead"] {
  return {
    name,
    provider: simulated ? "mock" : "anthropic",
    model: name,
    is_simulated: simulated,
    behaviour: simulated ? "Always gives the correct fix" : null,
    max_output_tokens: 8192,
    temperature: null,
    system_prompt: null,
    provider_settings: {},
    archived: false,
    created_at: "2026-01-01T00:00:00Z",
  };
}

export const BENCHMARK: Schemas["BenchmarkRead"] = {
  id: "b1",
  name: "Set x v1",
  status: "completed",
  task: "set-x",
  task_version: 1,
  runs_per_model: 2,
  expected_run_count: 2,
  completed_run_count: 2,
  failed_run_count: 0,
  budget_usd: null,
  created_at: "2026-01-01T00:00:00Z",
  started_at: "2026-01-01T00:00:00Z",
  finished_at: "2026-01-01T00:01:00Z",
};

export const RUN: Schemas["RunDetail"] = {
  id: "r1",
  benchmark_id: "b1",
  configuration_name: "mock-success",
  model: "mock-success",
  is_simulated: true,
  run_index: 1,
  status: "completed",
  outcome: "passed",
  counts_towards_success_rate: true,
  error: null,
  attempt_count: 1,
  latency_ms: 1200,
  total_tokens: 1000,
  estimated_cost_usd: null,
  tests_total: 2,
  tests_passed: 2,
  regression_detected: false,
  started_at: "2026-01-01T00:00:00Z",
  finished_at: "2026-01-01T00:01:00Z",
  correlation_id: "c1",
  model_snapshot: {},
  attempts: [],
};

export function summary(finished: number): Schemas["BenchmarkSummary"] {
  return {
    benchmark_id: "b1",
    status: finished === 2 ? "completed" : "running",
    models: [
      {
        configuration_name: "mock-success",
        provider: "mock",
        model: "mock-success",
        is_simulated: true,
        behaviour: "Always gives the correct fix",
        planned_runs: 2,
        finished_runs: finished,
        excluded_runs: 0,
        outcomes: { passed: finished },
        metrics: {
          success_rate: { value: 1, sample_size: finished, low: 0.34, high: 1 },
          cost_mean: { value: null, sample_size: 0 },
        },
      },
    ],
  };
}
