import { expect, test } from "vitest";
import type { Schemas } from "../api/client";
import { resultOf } from "./preference";

test("a judgement names the preferred model first, whichever side it was on", () => {
  const judged: Schemas["JudgedComparison"] = {
    id: "c1",
    benchmark: "Set x v1",
    left_model: "opus",
    right_model: "haiku",
    is_simulated: false,
    choice: "left",
    reasons: [],
    comment: null,
    created_at: "2026-01-01T00:00:00Z",
  };
  expect(resultOf(judged)).toBe("opus over haiku");
  expect(resultOf({ ...judged, choice: "right" })).toBe("haiku over opus");
  expect(resultOf({ ...judged, choice: "tie" })).toBe("opus and haiku equally good");
  expect(resultOf({ ...judged, choice: "neither" })).toBe("Neither opus nor haiku");
});
