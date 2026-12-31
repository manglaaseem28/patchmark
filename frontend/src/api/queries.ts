import { keepPreviousData, queryOptions } from "@tanstack/react-query";
import { api, read, type Schemas } from "./client";

export type Benchmark = Schemas["BenchmarkRead"];
export type BenchmarkStatus = Schemas["BenchmarkStatus"];
export type Run = Schemas["RunRead"];
export type Comparison = Schemas["ComparisonRead"];
type Plan = Schemas["BenchmarkPlan"];

const PAGE = 200;
const LIVE = 1500;

export function isOpen(status: BenchmarkStatus | undefined): boolean {
  return status === "pending" || status === "running" || status === "cancelling";
}

async function everything<T>(
  page: (offset: number) => Promise<{ items: T[]; total: number }>,
): Promise<T[]> {
  const items: T[] = [];
  for (;;) {
    const next = await page(items.length);
    items.push(...next.items);
    if (items.length >= next.total || next.items.length === 0) return items;
  }
}

export const queries = {
  status: () =>
    queryOptions({
      queryKey: ["status"],
      queryFn: () => read(api.GET("/api/v1/system/status")),
      refetchInterval: 10_000,
    }),

  readiness: () =>
    queryOptions({
      queryKey: ["readiness"],
      // A database that is not ready is an answer here, not an error.
      queryFn: async () => {
        const { data, error } = await api.GET("/ready");
        return data ?? error;
      },
      refetchInterval: 10_000,
    }),

  results: () =>
    queryOptions({
      queryKey: ["results"],
      queryFn: () => read(api.GET("/api/v1/results")),
    }),

  metrics: () =>
    queryOptions({
      queryKey: ["metrics"],
      queryFn: () => read(api.GET("/api/v1/metrics")),
      staleTime: Number.POSITIVE_INFINITY,
    }),

  tasks: (archived = false) =>
    queryOptions({
      queryKey: ["tasks", { archived }],
      queryFn: () =>
        everything((offset) =>
          read(api.GET("/api/v1/tasks", { params: { query: { archived, limit: PAGE, offset } } })),
        ),
    }),

  task: (id: string) =>
    queryOptions({
      queryKey: ["tasks", id],
      queryFn: () =>
        read(api.GET("/api/v1/tasks/{task_id}", { params: { path: { task_id: id } } })),
    }),

  versions: (id: string) =>
    queryOptions({
      queryKey: ["tasks", id, "versions"],
      queryFn: () =>
        read(api.GET("/api/v1/tasks/{task_id}/versions", { params: { path: { task_id: id } } })),
    }),

  version: (id: string, version: number) =>
    queryOptions({
      queryKey: ["tasks", id, "versions", version],
      queryFn: () =>
        read(
          api.GET("/api/v1/tasks/{task_id}/versions/{version}", {
            params: { path: { task_id: id, version } },
          }),
        ),
      // A version never changes.
      staleTime: Number.POSITIVE_INFINITY,
    }),

  providers: () =>
    queryOptions({
      queryKey: ["providers"],
      queryFn: () => read(api.GET("/api/v1/providers")),
    }),

  models: () =>
    queryOptions({
      queryKey: ["models"],
      queryFn: () =>
        everything((offset) =>
          read(api.GET("/api/v1/models", { params: { query: { limit: PAGE, offset } } })),
        ),
    }),

  prices: () =>
    queryOptions({
      queryKey: ["prices"],
      queryFn: () =>
        everything((offset) =>
          read(api.GET("/api/v1/prices", { params: { query: { limit: PAGE, offset } } })),
        ),
    }),

  estimate: (plan: Plan) =>
    queryOptions({
      queryKey: ["estimate", plan],
      queryFn: () => read(api.POST("/api/v1/benchmarks/estimate", { body: plan })),
      enabled: Boolean(plan.task) && plan.models.length > 0,
      placeholderData: keepPreviousData,
    }),

  benchmarks: (query: {
    status?: BenchmarkStatus;
    task?: string;
    limit: number;
    offset?: number;
  }) =>
    queryOptions({
      queryKey: ["benchmarks", query],
      queryFn: () => read(api.GET("/api/v1/benchmarks", { params: { query } })),
      placeholderData: keepPreviousData,
      refetchInterval: ({ state }) =>
        state.data?.items.some((item) => isOpen(item.status)) ? LIVE : false,
    }),

  benchmark: (id: string) =>
    queryOptions({
      queryKey: ["benchmarks", id],
      queryFn: () =>
        read(
          api.GET("/api/v1/benchmarks/{benchmark_id}", { params: { path: { benchmark_id: id } } }),
        ),
      refetchInterval: ({ state }) => (isOpen(state.data?.status) ? LIVE : false),
    }),

  // The number of finished runs is part of the key, so these are read again only when a
  // run has finished.
  summary: (benchmark: Benchmark) =>
    queryOptions({
      queryKey: ["benchmarks", benchmark.id, "summary", progressOf(benchmark)],
      queryFn: () =>
        read(
          api.GET("/api/v1/benchmarks/{benchmark_id}/summary", {
            params: { path: { benchmark_id: benchmark.id } },
          }),
        ),
      placeholderData: keepPreviousData,
      staleTime: Number.POSITIVE_INFINITY,
    }),

  runs: (benchmark: Benchmark) =>
    queryOptions({
      queryKey: ["benchmarks", benchmark.id, "runs", progressOf(benchmark)],
      queryFn: () =>
        everything((offset) =>
          read(
            api.GET("/api/v1/benchmarks/{benchmark_id}/runs", {
              params: { path: { benchmark_id: benchmark.id }, query: { limit: PAGE, offset } },
            }),
          ),
        ),
      placeholderData: keepPreviousData,
      staleTime: Number.POSITIVE_INFINITY,
    }),

  run: (id: string) =>
    queryOptions({
      queryKey: ["runs", id],
      queryFn: () => read(api.GET("/api/v1/runs/{run_id}", { params: { path: { run_id: id } } })),
      refetchInterval: ({ state }) => (state.data && !state.data.outcome ? LIVE : false),
    }),

  artifacts: (run: Run) =>
    queryOptions({
      queryKey: ["runs", run.id, "artifacts", run.status],
      queryFn: () =>
        read(api.GET("/api/v1/runs/{run_id}/artifacts", { params: { path: { run_id: run.id } } })),
    }),

  evaluation: (run: Run) =>
    queryOptions({
      queryKey: ["runs", run.id, "evaluation"],
      queryFn: () =>
        read(api.GET("/api/v1/runs/{run_id}/evaluation", { params: { path: { run_id: run.id } } })),
      // A run whose tests never started has no evaluation.
      enabled: run.tests_total !== null || run.regression_detected !== null,
    }),

  comparison: (id: string) =>
    queryOptions({
      queryKey: ["comparisons", id],
      queryFn: () =>
        read(
          api.GET("/api/v1/comparisons/{comparison_id}", {
            params: { path: { comparison_id: id } },
          }),
        ),
    }),

  judged: (limit: number, offset: number) =>
    queryOptions({
      queryKey: ["judged", { limit, offset }],
      queryFn: () => read(api.GET("/api/v1/comparisons", { params: { query: { limit, offset } } })),
      placeholderData: keepPreviousData,
    }),

  preferences: (bothPassed: boolean) =>
    queryOptions({
      queryKey: ["preferences", { bothPassed }],
      queryFn: () =>
        read(
          api.GET("/api/v1/preferences/summary", {
            params: { query: { both_passed: bothPassed } },
          }),
        ),
      placeholderData: keepPreviousData,
    }),
};

function progressOf(benchmark: Benchmark): string {
  const finished = benchmark.completed_run_count + benchmark.failed_run_count;
  return `${benchmark.status} ${finished}`;
}

export function exportUrl(benchmarkId: string, format: "html" | "csv" | "json"): string {
  return `/api/v1/benchmarks/${benchmarkId}/export?format=${format}`;
}
