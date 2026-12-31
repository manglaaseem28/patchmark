import type { Schemas } from "../api/client";
import { words } from "./format";

type Choice = Schemas["PreferenceChoice"];
type Reason = Schemas["PreferenceReason"];

export const CHOICES: Record<Choice, { label: string; verdict: string }> = {
  left: { label: "A is better", verdict: "You preferred solution A" },
  right: { label: "B is better", verdict: "You preferred solution B" },
  tie: { label: "Both are equally good", verdict: "You judged both equally good" },
  neither: { label: "Neither is acceptable", verdict: "You judged neither acceptable" },
};

export const REASONS: Reason[] = [
  "correctness",
  "readability",
  "maintainability",
  "architectural_fit",
  "simplicity",
  "error_handling",
  "performance",
  "completeness",
];

/** For example "Correctness, error handling". */
export const reasonList = (reasons: Reason[]) => words(reasons.join(", "));

/** A past judgement in one line, such as "opus over haiku". */
export function resultOf(judged: Schemas["JudgedComparison"]): string {
  const { choice, left_model: left, right_model: right } = judged;
  if (choice === "left") return `${left} over ${right}`;
  if (choice === "right") return `${right} over ${left}`;
  return choice === "tie" ? `${left} and ${right} equally good` : `Neither ${left} nor ${right}`;
}
