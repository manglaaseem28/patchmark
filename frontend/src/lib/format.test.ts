import { expect, test } from "vitest";
import type { Schemas } from "../api/client";
import { ago, duration, metric, plural, unwrap, usd, wilson, words } from "./format";

const definition = (unit: Schemas["MetricDefinition"]["unit"]) => ({
  name: "m",
  label: "M",
  unit,
  estimated: false,
  description: "",
});

test("an unknown cost is never shown as zero", () => {
  expect(usd(null)).toBe("unknown");
  expect(metric(definition("usd"), { value: null, sample_size: 0 })).toBe("unknown");
  expect(usd(0)).toBe("$0.00");
  expect(usd(0.002714)).toBe("$0.0027");
  expect(usd(0.8763)).toBe("$0.88");
});

test("a rate is shown with its range", () => {
  const value = { value: 0.5, sample_size: 4, low: 0.15, high: 0.85 };
  expect(metric(definition("ratio"), value)).toBe("50% (15%–85%)");
});

test("ranges match the ones that the API calculates", () => {
  const [low, high] = wilson(2, 2);
  expect(low).toBeCloseTo(0.34238, 5);
  expect(high).toBe(1);
  expect(wilson(0, 2)[1]).toBeCloseTo(0.65762, 5);
});

test("wording", () => {
  expect(duration(900)).toBe("900 ms");
  expect(duration(1234)).toBe("1.23 s");
  expect(plural(1, "run")).toBe("1 run");
  expect(plural(1200, "run")).toBe("1,200 runs");
  expect(words("bug_fixing")).toBe("Bug fixing");
  expect(words("api_development")).toBe("API development");
  const now = Date.parse("2026-01-02T00:00:00Z");
  expect(ago("2026-01-01T23:59:30Z", now)).toBe("just now");
  expect(ago("2026-01-01T21:00:00Z", now)).toBe("3 hours ago");
  expect(ago("2026-01-01T00:00:00Z", now)).toBe("yesterday");
});

test("lines broken to fit a file are joined, and structure is kept", () => {
  expect(unwrap("One long\nsentence.\n\nNext.")).toBe("One long sentence.\n\nNext.");
  expect(unwrap("- first\n  goes on\n- second")).toBe("- first goes on\n- second");
  expect(unwrap("Steps:\n1. one\n2. two")).toBe("Steps:\n1. one\n2. two");
  const code = "Call it:\n\n    x = 1\n    y = 2";
  expect(unwrap(code)).toBe(code);
  expect(unwrap("```\na\nb\n```")).toBe("```\na\nb\n```");
});
