# Contributing to Patchmark

Thank you for helping. Bug reports, new benchmark tasks and code are all welcome.

## Before you start

- **Bug:** open an issue with the command you ran, what happened, and the output of
  `make doctor`. Remove anything private first.
- **Larger change:** open an issue before writing code, so we can agree on the
  approach. The [roadmap](docs/roadmap.md) shows what is planned.
- **Security problem:** follow [SECURITY.md](SECURITY.md) instead of describing it in
  an issue.

## Set up

Follow the [quick start](README.md#quick-start). You do not need an API key: the tests
never call a live provider.

For work on the dashboard, keep `make start` running and run `make dashboard-dev` in a
second terminal. <http://127.0.0.1:5173> then updates as you type.

## Make a change

1. Read [AGENTS.md](AGENTS.md). It holds the architecture and the rules, for people and
   coding assistants alike.
2. Add a test for new behaviour.
3. Run the checks:

   ```bash
   make format
   make lint
   make test
   make dashboard-check   # if you changed the dashboard
   ```

   If you changed the API, run `make api-types` as well and commit the result.

4. Open a pull request that says what changed and why. CI runs the same checks on
   Python 3.12 and 3.13, and checks the dashboard.

Keep commits small and start each message with `feat:`, `fix:`, `docs:`, `test:`,
`chore:` or `ci:`.

## Add a benchmark task

[Benchmark tasks](docs/benchmark-tasks.md) explains the format. A good task:

- describes a realistic bug or feature, in code you wrote yourself. Never use an
  employer's or a client's code.
- states every behaviour that the hidden tests check
- passes `patchmark tasks verify path/to/task`

## License

Contributions are released under the project's [MIT license](LICENSE).
