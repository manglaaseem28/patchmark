# Roadmap

## Done

- [x] Task format, immutable versions and five verified built-in tasks
- [x] Patch validation and Docker sandbox
- [x] Orchestration: leases, retries, budgets, cancellation and crash recovery
- [x] Mock provider; Anthropic and OpenAI adapters (tested without the live APIs)
- [x] Metrics with sample sizes and confidence intervals
- [x] Command line: run, status, cancel, report, export, doctor, verify
- [x] Results page that compares models over several benchmarks
- [x] Continuous integration on Python 3.12 and 3.13, including the container tests
- [x] `CONTRIBUTING.md` and `SECURITY.md`

## Next: show real results

- [ ] **Measure real models.** First one small run against each live API with a budget
      set, comparing the recorded usage with the provider's own numbers. Then compare
      two or three models on every task and publish the results page.
- [ ] **Harder tasks.** The current five are small. If strong models pass them all, add
      tasks that need changes in several files.

## Then: finish the first release

- [ ] **REST API** under `/api/v1`: tasks, models, prices, benchmarks, runs, export,
      `/health` and `/ready`. Build it on the existing services. It must not import
      Docker or provider code; `tests/unit/test_architecture.py` checks this.
- [ ] **Dashboard** in React and TypeScript: overview, tasks, new benchmark, results,
      run details with the patch and logs, settings.
- [ ] **Blind comparison.** The tables exist (`comparisons`, `human_preferences`), but
      no code uses them yet. Do not reveal models before a choice is saved.
- [ ] `docs/architecture.md` and `docs/security.md`.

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
