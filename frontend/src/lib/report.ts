import type { Schemas } from "../api/client";

export type TestCase = { suite: SuiteName; name: string; passed: boolean; message: string };
type SuiteName = "fix" | "regression";

type Suite = { tests?: { name: string; outcome: string; message?: string }[] } | null;
type Report = {
  functional?: { target?: Suite } | null;
  regression?: { existing?: Suite } | null;
};

/** The tests in an evaluation report. Its format can grow, so nothing is assumed. */
export function testsOf(evaluation: Schemas["EvaluationRead"] | undefined): TestCase[] {
  const report = (evaluation?.report ?? {}) as Report;
  const suites: [SuiteName, Suite | undefined][] = [
    ["fix", report.functional?.target],
    ["regression", report.regression?.existing],
  ];
  return suites.flatMap(([suite, result]) =>
    (result?.tests ?? []).map((test) => caseOf(suite, test.name, test.outcome, test.message)),
  );
}

/** The same for a solution in a blind comparison. */
export function casesOf(solution: Schemas["Solution"]): TestCase[] {
  return solution.tests.map((test) =>
    caseOf(test.suite === "target" ? "fix" : "regression", test.name, test.outcome, test.message),
  );
}

function caseOf(suite: SuiteName, name: string, outcome: string, message = ""): TestCase {
  return {
    suite,
    name: name.split("::").at(-1) ?? name,
    passed: outcome === "passed" || outcome === "skipped",
    message,
  };
}

/** For example "4 of 19", or a dash if the suite did not run. */
export function score(tests: TestCase[], suite: SuiteName): string {
  const cases = tests.filter((test) => test.suite === suite);
  return cases.length ? `${cases.filter((test) => test.passed).length} of ${cases.length}` : "–";
}
