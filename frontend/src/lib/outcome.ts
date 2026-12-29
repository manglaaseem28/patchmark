import type { Schemas } from "../api/client";

type Outcome = Schemas["Outcome"];

/** Excluded runs ended for a reason that says nothing about the model. */
export type RunState = "passed" | "failed" | "excluded" | "open";

export const STATES: Record<RunState, { label: string; glyph: string }> = {
  passed: { label: "Passed", glyph: "✓" },
  failed: { label: "Failed", glyph: "✕" },
  excluded: { label: "Not counted: outage, budget or cancelled", glyph: "–" },
  open: { label: "Not finished", glyph: "" },
};

export function stateOf(run: Schemas["RunRead"]): RunState {
  if (!run.outcome) return "open";
  if (run.outcome === "passed") return "passed";
  return run.counts_towards_success_rate ? "failed" : "excluded";
}

export function countStates(model: Schemas["ModelSummary"]): Record<RunState, number> {
  const passed = model.outcomes.passed ?? 0;
  return {
    passed,
    failed: model.finished_runs - passed - model.excluded_runs,
    excluded: model.excluded_runs,
    open: model.planned_runs - model.finished_runs,
  };
}

export const OUTCOMES: Record<Outcome, { label: string; meaning: string }> = {
  passed: {
    label: "Passed",
    meaning: "The patch passed every hidden test. That is evidence, not proof, of a correct fix.",
  },
  tests_failed: {
    label: "Tests failed",
    meaning: "The patch was applied, but it does not fix the problem: hidden tests fail.",
  },
  regression_detected: {
    label: "Broke existing behaviour",
    meaning: "The patch fixes the problem but breaks something that worked before.",
  },
  no_tests_collected: {
    label: "No tests could run",
    meaning: "No hidden test ran to a result, usually because the changed code cannot be loaded.",
  },
  patch_missing: {
    label: "No patch",
    meaning: "The answer did not contain a patch.",
  },
  patch_malformed: {
    label: "Unreadable patch",
    meaning: "The answer contained a patch with a broken format.",
  },
  patch_rejected: {
    label: "Patch not allowed",
    meaning: "The patch did something the task does not allow, such as changing a test.",
  },
  patch_apply_failed: {
    label: "Patch did not fit",
    meaning: "The patch did not match the source code it was meant to change.",
  },
  evaluation_timeout: {
    label: "Tests timed out",
    meaning: "The tests did not finish in time, for example because of an endless loop.",
  },
  resource_limit_exceeded: {
    label: "Out of memory",
    meaning: "The changed code used more memory than the task allows.",
  },
  provider_network: {
    label: "Provider not reachable",
    meaning: "The request to the provider failed. This says nothing about the model.",
  },
  provider_rate_limit: {
    label: "Rate limited",
    meaning: "The provider refused further requests. This says nothing about the model.",
  },
  provider_timeout: {
    label: "Provider timed out",
    meaning: "The provider did not answer in time. This says nothing about the model.",
  },
  provider_server_error: {
    label: "Provider error",
    meaning: "The provider had a fault of its own. This says nothing about the model.",
  },
  provider_auth: {
    label: "API key refused",
    meaning: "The API key is missing or not accepted. Check `.env` and restart the worker.",
  },
  provider_invalid_request: {
    label: "Request refused",
    meaning: "The provider did not accept the request. Check the model ID and its settings.",
  },
  sandbox_infrastructure: {
    label: "Sandbox problem",
    meaning: "The container could not run. This says nothing about the model.",
  },
  budget_exceeded: {
    label: "Stopped by the budget",
    meaning: "The next request could have cost more than the budget had left.",
  },
  worker_lost: {
    label: "Worker lost",
    meaning: "The worker stopped too often during this run.",
  },
  internal_error: {
    label: "Internal error",
    meaning: "Patchmark itself failed. The worker's log says why.",
  },
  cancelled: {
    label: "Cancelled",
    meaning: "The benchmark was cancelled before this run finished.",
  },
};
