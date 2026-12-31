import type { Schemas } from "../api/client";

const NUMBER = new Intl.NumberFormat("en");
const USD = new Intl.NumberFormat("en", { style: "currency", currency: "USD" });
// A single run often costs less than a cent.
const CENTS = new Intl.NumberFormat("en", {
  style: "currency",
  currency: "USD",
  minimumFractionDigits: 4,
});
const DATE = new Intl.DateTimeFormat("en", { dateStyle: "medium", timeStyle: "short" });
const AGO = new Intl.RelativeTimeFormat("en", { numeric: "auto" });
const UNITS: [Intl.RelativeTimeFormatUnit, number][] = [
  ["day", 86_400],
  ["hour", 3_600],
  ["minute", 60],
];

/** Shown instead of a number that nobody knows. Never show it as zero. */
export const UNKNOWN = "unknown";

export const number = (value: number) => NUMBER.format(value);
export const percent = (value: number) => `${Math.round(value * 100)}%`;
export function usd(value: number | null | undefined): string {
  if (value === null || value === undefined) return UNKNOWN;
  return (value > 0 && value < 0.1 ? CENTS : USD).format(value);
}
export const tokens = (value: number | null) => (value === null ? UNKNOWN : NUMBER.format(value));
export const date = (value: string) => DATE.format(new Date(value));
export const plural = (count: number, noun: string) =>
  `${NUMBER.format(count)} ${noun}${count === 1 ? "" : "s"}`;

export function duration(ms: number): string {
  return ms >= 1000 ? `${(ms / 1000).toFixed(ms >= 10_000 ? 1 : 2)} s` : `${Math.round(ms)} ms`;
}

export function ago(value: string, now = Date.now()): string {
  const seconds = (new Date(value).getTime() - now) / 1000;
  for (const [unit, size] of UNITS) {
    if (Math.abs(seconds) >= size) return AGO.format(Math.round(seconds / size), unit);
  }
  return "just now";
}

/** "bug_fixing" becomes "Bug fixing", and "api_development" becomes "API development". */
export function words(value: string): string {
  const text = value.replaceAll("_", " ").replace(/^api\b/, "API");
  return text.charAt(0).toUpperCase() + text.slice(1);
}

/** Joins lines that were broken only to fit a text file. Paragraphs, lists and indented or
 * fenced code keep their lines. */
export function unwrap(text: string): string {
  if (text.includes("```")) return text;
  return text.replace(/(\S)[ \t]*\n(?!\s*\n| {4}|\t)[ ]*(?![-*] |\d+\. )(?=\S)/g, "$1 ");
}

export function metric(
  definition: Schemas["MetricDefinition"],
  { value, low, high }: Schemas["MetricValue"],
): string {
  if (value === null) return definition.unit === "usd" ? UNKNOWN : "–";
  switch (definition.unit) {
    case "ratio":
      return low == null || high == null
        ? percent(value)
        : `${percent(value)} (${percent(low)}–${percent(high)})`;
    case "ms":
      return duration(value);
    case "usd":
      return usd(value);
    default:
      return number(Math.round(value));
  }
}

/** The 95% range of a share, as in `patchmark/analytics/statistics.py`. */
export function wilson(successes: number, total: number): [low: number, high: number] {
  const z = 1.959964;
  const share = successes / total;
  const scale = 1 + z ** 2 / total;
  const center = (share + z ** 2 / (2 * total)) / scale;
  const margin = (z / scale) * Math.sqrt((share * (1 - share)) / total + z ** 2 / (4 * total ** 2));
  return [Math.max(0, center - margin), Math.min(1, center + margin)];
}
