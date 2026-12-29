import createClient from "openapi-fetch";
import type { components, paths } from "./schema";

export type Schemas = components["schemas"];

export const api = createClient<paths>({
  baseUrl: window.location.origin,
  fetch: (request) => globalThis.fetch(request),
});

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
  }
}

type Result<T> = { data?: T; error?: unknown; response: Response };

/** The body of a successful reply. Anything else becomes an ApiError with a readable message. */
export async function read<T>(request: Promise<Result<T>>): Promise<T> {
  let result: Result<T>;
  try {
    result = await request;
  } catch {
    throw new ApiError("The API does not answer. Start it with `make start`.", 0);
  }
  if (result.response.ok) return result.data as T;
  throw new ApiError(messageOf(result.error), result.response.status);
}

function messageOf(body: unknown): string {
  const error = (body as Partial<Schemas["ErrorResponse"]> | undefined)?.error;
  if (!error) return "The API sent a reply that the dashboard does not understand.";
  const problems = error.details?.problems;
  if (!Array.isArray(problems)) return sentence(error.message);
  return problems
    .map(({ field, message }) => `${String(field).replace(/^(body|query|path)\./, "")}: ${message}`)
    .join("; ");
}

function sentence(text: string): string {
  return `${text.charAt(0).toUpperCase()}${text.slice(1)}.`;
}
