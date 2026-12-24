# Roadmap

## Done

- [x] Task format, immutable versions and five verified built-in tasks
- [x] Patch validation and Docker sandbox
- [x] Orchestration: leases, retries, budgets, cancellation and crash recovery
- [x] Mock provider; Anthropic and OpenAI adapters (tested without the live APIs)
- [x] Metrics with sample sizes and confidence intervals
- [x] Command line: run, status, cancel, report, export, doctor, verify

## Next: finish the first release

- [ ] **Continuous integration.** GitHub Actions for lint, types and tests, with a
      separate job for the tests that need Docker.
- [ ] **Check the real providers.** Run one small benchmark against each live API with
      a budget set. Compare the recorded usage with the provider's own numbers.
- [ ] **REST API** under `/api/v1`: tasks, models, prices, benchmarks, runs, export,
      `/health` and `/ready`. Build it on the existing services. It must not import
      Docker or provider code; `tests/unit/test_architecture.py` checks this.
- [ ] **Dashboard** in React and TypeScript: overview, tasks, new benchmark, results,
      run details with the patch and logs, settings.
- [ ] **Blind comparison.** The tables exist (`comparisons`, `human_preferences`), but
      no code uses them yet. Do not reveal models before a choice is saved.
- [ ] `docs/architecture.md`, `docs/security.md`, `SECURITY.md` and `CONTRIBUTING.md`.

## Known gaps

- [ ] A provider request in progress cannot be interrupted. Cancelling takes effect
      after it returns.
- [ ] If a worker dies, its run waits for the lease to expire before it restarts: up
      to six minutes during a model request with the default settings.
- [ ] Tasks can only be archived by editing the database.
- [ ] The sandbox image is not pinned by digest. Each result records the image ID.

## Later

- **Providers:** Gemini, local models through Ollama, per-provider concurrency limits
- **Agents:** multi-step runs with tools, traces and stopping conditions
- **Statistics:** paired comparisons, bootstrap intervals, flaky task detection
- **GitHub:** import tasks from repositories, evaluate pull requests in CI
- **Security:** VM-based isolation, artifact retention, access control
- **Authoring:** other languages, custom evaluators, plugins
