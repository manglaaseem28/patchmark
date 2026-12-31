import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, test } from "vitest";
import type { Schemas } from "./api/client";
import { failure, openPage, page, RUN } from "./test/app";

function solution(line: string, passed: boolean): Schemas["Solution"] {
  return {
    patch: `--- a/x.py\n+++ b/x.py\n@@ -1 +1 @@\n-x = 1\n+${line}\n`,
    outcome: passed ? "passed" : "tests_failed",
    tests: [
      { suite: "target", name: "t::fixed", outcome: passed ? "passed" : "failed", message: "" },
      { suite: "regression", name: "t::old", outcome: "passed", message: "" },
    ],
    run: null,
  };
}

const BLIND: Schemas["ComparisonRead"] = {
  id: "c1",
  task: "set-x",
  task_name: "Set x",
  task_version: 1,
  problem_statement: "`x` should be 2",
  expected_behavior: "It is 2",
  is_simulated: false,
  left: solution("x = 2", true),
  right: solution("x = 3", false),
  preference: null,
  created_at: "2026-01-01T00:00:00Z",
};

const JUDGED: Schemas["ComparisonRead"] = {
  ...BLIND,
  left: { ...BLIND.left, run: { ...RUN, configuration_name: "opus" } },
  right: { ...BLIND.right, run: { ...RUN, id: "r2", configuration_name: "haiku" } },
  preference: {
    choice: "left",
    reasons: ["error_handling"],
    comment: "Shorter",
    created_at: "2026-01-01T00:00:00Z",
  },
};

const PREFERENCE = "POST /api/v1/comparisons/c1/preference";

test("a judgement is saved and then the models are shown", async () => {
  const requests = openPage("/compare/c1", {
    "GET /api/v1/comparisons/c1": BLIND,
    [PREFERENCE]: JUDGED,
  });
  const a = await screen.findByRole("region", { name: "Solution A" });
  expect(within(a).getByText("x = 2")).toBeVisible();
  expect(within(a).getByText(/tests of the fix 1 of 1/)).toBeVisible();
  const save = screen.getByRole("button", { name: "Save and show the models" });
  expect(save).toBeDisabled();
  expect(screen.queryByText(/opus|haiku/)).toBeNull();

  await userEvent.click(screen.getByRole("button", { name: "A is better" }));
  await userEvent.click(screen.getByRole("button", { name: "Error handling" }));
  await userEvent.click(screen.getByRole("button", { name: "Simplicity" }));
  await userEvent.click(screen.getByRole("button", { name: "Simplicity" }));
  await userEvent.type(screen.getByRole("textbox", { name: /Comment/ }), " Shorter ");
  await userEvent.click(save);

  expect(await screen.findByRole("heading", { name: "Solution A: opus" })).toBeVisible();
  expect(screen.getByRole("heading", { name: "Solution B: haiku" })).toBeVisible();
  expect(screen.queryByRole("button", { name: "Save and show the models" })).toBeNull();
  const sent = requests.find((request) => request.method === "POST");
  expect(await sent?.json()).toEqual({
    choice: "left",
    reasons: ["error_handling"],
    comment: "Shorter",
  });
});

test("a comparison that was already judged shows what was saved", async () => {
  let judged = false;
  openPage("/compare/c1", {
    "GET /api/v1/comparisons/c1": () => (judged ? JUDGED : BLIND),
    [PREFERENCE]: () => {
      judged = true;
      return failure(409, "conflict", "this comparison has already been judged");
    },
  });
  await userEvent.click(await screen.findByRole("button", { name: "B is better" }));
  await userEvent.click(screen.getByRole("button", { name: "Save and show the models" }));
  expect(await screen.findByRole("heading", { name: "You preferred solution A" })).toBeVisible();
});

test("skipping asks for another pair of the same benchmark with an empty form", async () => {
  const requests = openPage("/compare/c1?benchmark=b1", {
    "GET /api/v1/comparisons/c1": BLIND,
    "GET /api/v1/comparisons/c2": { ...BLIND, id: "c2", task_name: "Set y" },
    "POST /api/v1/comparisons": { ...BLIND, id: "c2", task_name: "Set y" },
  });
  await userEvent.click(await screen.findByRole("button", { name: "A is better" }));
  await userEvent.click(screen.getByRole("button", { name: "Skip this pair" }));
  expect(await screen.findByRole("region", { name: "The task: Set y" })).toBeVisible();
  expect(screen.getByRole("button", { name: "Save and show the models" })).toBeDisabled();
  const sent = requests.find((request) => request.method === "POST");
  expect(await sent?.json()).toEqual({ benchmark_id: "b1", skip: "c1" });
});

test("the results never mix real and simulated models", async () => {
  const model = (name: string, simulated: boolean): Schemas["ModelPreference"] => ({
    configuration_name: name,
    model: `${name}-id`,
    is_simulated: simulated,
    behaviour: null,
    wins: 3,
    losses: 1,
    ties: 0,
    neither: 0,
    win_rate: { value: 0.75, sample_size: 4, low: 0.3, high: 0.95 },
    reasons: { simplicity: 3 },
  });
  openPage("/compare", {
    "GET /api/v1/preferences/summary": (request: Request) =>
      request.url.includes("both_passed=true")
        ? { judged: 1, models: [model("mock-success", true)], matchups: [] }
        : { judged: 2, models: [model("opus", false), model("mock-success", true)], matchups: [] },
    "GET /api/v1/comparisons": page([]),
    "POST /api/v1/comparisons": () => failure(409, "conflict", "nothing is left"),
  });
  const chart = await screen.findByRole("region", { name: "How often each model was preferred" });
  expect(within(chart).getByText("opus")).toBeVisible();
  expect(within(chart).queryByText("mock-success")).toBeNull();

  // The filter leaves no real model, and must not fall back to simulated ones.
  await userEvent.click(screen.getByRole("button", { name: "Both passed" }));
  expect(await within(chart).findByText(/No judgements of two solutions/)).toBeVisible();
  expect(within(chart).queryByText("mock-success")).toBeNull();

  await userEvent.click(screen.getByRole("button", { name: "Compare two solutions" }));
  await waitFor(() => expect(screen.getByText("Nothing is left.")).toBeVisible());
});
