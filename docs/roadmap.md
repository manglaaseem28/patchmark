# Roadmap

## Done

- [x] Task format, immutable versions and five verified built-in tasks
- [x] Patch validation and Docker sandbox
- [x] Orchestration: leases, retries, budgets, cancellation and crash recovery
- [x] Mock provider; Anthropic and OpenAI adapters (tested without the live APIs)
- [x] Metrics with sample sizes and confidence intervals
- [x] Command line: run, status, cancel, report, export, doctor, verify
- [x] Results page that compares models over several benchmarks
- [x] REST API for tasks, models, prices, benchmarks, runs and export
- [x] Dashboard: start benchmarks with their cost shown first, results, single runs, tasks,
      models, prices and system state
- [x] Continuous integration for the backend, the dashboard and the container tests
- [x] Guides for users and contributors, including architecture and security

## Next: show real results

- [ ] **Measure real models.** First one small run against each live API with a budget
      set, comparing the recorded usage with the provider's own numbers. Then compare
      two or three models on every task and publish the results page.
- [ ] **Harder tasks.** The current five are small. If strong models pass them all, add
      tasks that need changes in several files.

## Then: finish the first release

- [ ] **Blind comparison.** The tables exist (`comparisons`, `human_preferences`), but
      no code uses them yet. Do not reveal models before a choice is saved.

## Known gaps

- [ ] A provider request in progress cannot be interrupted. Cancelling takes effect
      after it returns.
- [ ] If a worker dies, its run waits for the lease to expire before it restarts: up
      to six minutes during a model request with the default settings.
- [ ] Tasks can be archived in the dashboard and the API, but not from the command line.
      Models cannot be archived yet.
- [ ] The dashboard cannot create or edit a task. Use `patchmark tasks import` or the API.
- [ ] The sandbox image is not pinned by digest. Each result records the image ID.

## Later

- **Providers:** Gemini, local models through Ollama, per-provider concurrency limits
- **Agents:** multi-step runs with tools, traces and stopping conditions
- **Statistics:** paired comparisons, bootstrap intervals, flaky task detection
- **GitHub:** import tasks from repositories, evaluate pull requests in CI
- **Security:** VM-based isolation, artifact retention, access control
- **Authoring:** other languages, custom evaluators, plugins
