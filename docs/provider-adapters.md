# Provider adapters

An adapter turns a normalised `GenerationRequest` into one API call and the reply
into a `GenerationResult`. The rest of Patchmark never sees a provider's SDK.

## Rules every adapter follows

- **One request per call.** SDK retries are off. The orchestrator retries, so every
  attempt is recorded with its own usage and cost.
- **Expected failures are returned, not raised.** Set `error` to a
  `ProviderFailure`. `failure_from_status()` classifies HTTP errors consistently.
- **Say when a failed request may have been billed.** With `possibly_billed`, the
  worst-case cost stays reserved against the benchmark's budget.
- **Unknown usage is `None`, never zero.**
- **Never put a credential in an error message.** Messages for rejected
  credentials are replaced, because providers may echo part of the key.

## Built-in providers

| Provider | API | Extra settings | Temperature |
|---|---|---|---|
| `mock` | None; replays patches stored with the task | – | Ignored |
| `anthropic` | Messages API, streamed | `effort` | Not accepted by current API versions |
| `openai` | Responses API, `store: false` | `reasoning_effort` | Supported by some models |

The Anthropic and OpenAI adapters are tested against a simulated HTTP transport.
They have not been verified against the live APIs.

If a model declines to answer, the run is recorded as having no patch. Automatic
fallback to another model is deliberately not used: it would credit one model with
another model's work.

## Mock models

| Model | Behaviour |
|---|---|
| `mock-success` | Returns the task's reference patch |
| `mock-incorrect` | Returns a valid patch that does not solve the task |
| `mock-mixed` | Solves odd-numbered runs only |
| `mock-malformed` | Returns something that is not a usable diff |
| `mock-forbidden` | Tries to modify a protected test file |
| `mock-flaky` | Rate-limited once, then succeeds |
| `mock-rate-limit`, `mock-timeout`, `mock-error` | Always fail in that way |

## Adding a provider

1. Describe it in `providers/catalog.py`: name, settings, credential variable.
2. Implement `ModelProvider` in its own module.
3. Register a factory in `providers/registry.py`, and add the credential to
   `ProviderSecrets` in `core/config.py`.
4. Extend `tests/unit/test_providers.py`; the error-mapping tests are parametrised
   by provider.
5. Run `make seed` to add its database row. It is safe to repeat.
