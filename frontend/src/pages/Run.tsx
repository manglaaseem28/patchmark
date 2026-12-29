import { Box, Button, Paper, Stack, Tab, Tabs, Typography } from "@mui/material";
import { useQuery } from "@tanstack/react-query";
import { type ReactNode, useState } from "react";
import { Link, useParams } from "react-router";
import type { Schemas } from "../api/client";
import { type Benchmark, queries, type Run } from "../api/queries";
import { Code, Diff } from "../components/Code";
import { Empty, Loaded, PageHeader } from "../components/Page";
import { Mark, titleOf } from "../components/Runs";
import { Facts, InlineCode } from "../components/Text";
import { duration, number, tokens, usd, words } from "../lib/format";
import { OUTCOMES, stateOf } from "../lib/outcome";
import { score, type TestCase, testsOf } from "../lib/report";

type RunDetail = Schemas["RunDetail"];
type Artifacts = Schemas["ArtifactRead"][];
type TabId = "patch" | "tests" | "answer" | "log" | "details";

export function RunPage() {
  const { id = "" } = useParams();
  const run = useQuery(queries.run(id));
  const benchmark = useQuery({
    ...queries.benchmark(run.data?.benchmark_id ?? ""),
    enabled: Boolean(run.data),
  });
  return (
    <Loaded query={run} height={400}>
      {(run) => (
        <Loaded query={benchmark} height={400}>
          {/* The key resets the open tab when moving to another run. */}
          {(benchmark) => <Details key={run.id} run={run} benchmark={benchmark} />}
        </Loaded>
      )}
    </Loaded>
  );
}

function Details({ run, benchmark }: { run: RunDetail; benchmark: Benchmark }) {
  const outcome = run.outcome && OUTCOMES[run.outcome];
  const evaluation = useQuery(queries.evaluation(run)).data;
  const tests = testsOf(evaluation);
  return (
    <>
      <PageHeader
        title={`${run.configuration_name}, run ${run.run_index}`}
        parents={[
          ["/benchmarks", "Benchmarks"],
          [`/benchmarks/${benchmark.id}`, benchmark.name],
        ]}
        actions={<Neighbours run={run} benchmark={benchmark} />}
      />
      <Paper variant="outlined" sx={{ p: { xs: 2, sm: 3 }, mb: 3, borderRadius: 1.25 }}>
        <Stack direction="row" sx={{ gap: 2, alignItems: "flex-start", mb: 3 }}>
          <Mark state={stateOf(run)} size={40} />
          <div>
            <Typography variant="h2">{titleOf(run)}</Typography>
            <Typography color="textSecondary" sx={{ maxWidth: "72ch" }}>
              <InlineCode text={outcome ? outcome.meaning : "This run has not finished yet."} />
            </Typography>
            {run.error && (
              <Typography variant="body2" sx={{ mt: 1, overflowWrap: "anywhere" }}>
                {run.error}
              </Typography>
            )}
          </div>
        </Stack>
        <Facts
          items={[
            ["Tests of the fix", score(tests, "fix")],
            ["Regression tests", score(tests, "regression")],
            ["Latency", run.latency_ms === null ? "–" : duration(run.latency_ms)],
            ["Tokens", run.outcome ? tokens(run.total_tokens) : "–"],
            ["Cost (estimate)", run.outcome ? usd(run.estimated_cost_usd) : "–"],
            ["Requests", number(run.attempt_count)],
          ]}
        />
      </Paper>
      <Output run={run} evaluation={evaluation} tests={tests} />
    </>
  );
}

function Neighbours({ run, benchmark }: { run: RunDetail; benchmark: Benchmark }) {
  const { data: runs = [] } = useQuery(queries.runs(benchmark));
  const own = runs.filter((other) => other.configuration_name === run.configuration_name);
  const position = own.findIndex((other) => other.id === run.id);
  const links: [string, Run | undefined][] = [
    ["Previous run", own[position - 1]],
    ["Next run", own[position + 1]],
  ];
  if (own.length < 2) return null;
  return links.map(([label, target]) =>
    target ? (
      <Button key={label} component={Link} to={`/runs/${target.id}`} variant="outlined">
        {label}
      </Button>
    ) : (
      <Button key={label} variant="outlined" disabled>
        {label}
      </Button>
    ),
  );
}

type OutputProps = {
  run: RunDetail;
  evaluation: Schemas["EvaluationRead"] | undefined;
  tests: TestCase[];
};

function Output({ run, evaluation, tests }: OutputProps) {
  const artifacts = useQuery(queries.artifacts(run));
  const [selected, setSelected] = useState<TabId>("patch");
  const text = (kind: Schemas["ArtifactKind"], missing: string) => (
    <Loaded query={artifacts} height={300}>
      {(artifacts) => <Text artifacts={artifacts} kind={kind} missing={missing} />}
    </Loaded>
  );
  const tabs: Record<TabId, [label: string, content: () => ReactNode]> = {
    patch: [
      "Patch",
      () => (
        <Loaded query={artifacts} height={300}>
          {(artifacts) => <Patch run={run} artifacts={artifacts} />}
        </Loaded>
      ),
    ],
    tests: [tests.length ? `Tests (${tests.length})` : "Tests", () => <Tests tests={tests} />],
    answer: ["Full answer", () => text("response", "The model sent no answer.")],
    log: ["Test output", () => text("sandbox_log", "No tests ran.")],
    details: ["Details", () => <Technical run={run} evaluation={evaluation} />],
  };
  return (
    <Paper variant="outlined" sx={{ borderRadius: 1.25 }}>
      <Tabs
        value={selected}
        onChange={(_, value: TabId) => setSelected(value)}
        variant="scrollable"
        aria-label="What this run produced"
        sx={{ borderBottom: 1, borderColor: "divider", px: { xs: 0, sm: 1.5 } }}
      >
        {(Object.keys(tabs) as TabId[]).map((id) => (
          <Tab
            key={id}
            value={id}
            label={tabs[id][0]}
            id={`tab-${id}`}
            aria-controls="run-output"
          />
        ))}
      </Tabs>
      <Box
        role="tabpanel"
        id="run-output"
        aria-labelledby={`tab-${selected}`}
        sx={{ p: { xs: 2, sm: 3 } }}
      >
        {tabs[selected][1]()}
      </Box>
    </Paper>
  );
}

function Patch({ run, artifacts }: { run: RunDetail; artifacts: Artifacts }) {
  const patch = artifacts.find((artifact) => artifact.kind === "patch");
  if (patch) return <Diff patch={patch.content} />;
  return (
    <Empty>
      {run.outcome ? "This run produced no usable patch." : "The model has not answered yet."}
    </Empty>
  );
}

type TextProps = { artifacts: Artifacts; kind: Schemas["ArtifactKind"]; missing: string };

function Text({ artifacts, kind, missing }: TextProps) {
  const artifact = artifacts.find((artifact) => artifact.kind === kind);
  if (!artifact?.content) return <Empty>{missing}</Empty>;
  return (
    <>
      <Code text={artifact.content} />
      {artifact.truncated && (
        <Typography variant="body2" color="textSecondary" sx={{ mt: 1 }}>
          The rest was too long to keep.
        </Typography>
      )}
    </>
  );
}

const SUITES = {
  fix: "Does the patch fix the problem?",
  regression: "Does everything else still work?",
};

function Tests({ tests }: { tests: TestCase[] }) {
  if (tests.length === 0) return <Empty>No tests ran.</Empty>;
  const suites = Map.groupBy(tests, (test) => test.suite);
  return [...suites].map(([suite, cases]) => (
    <Box key={suite} component="section" sx={{ "& + &": { mt: 3 } }}>
      <Typography variant="h3" sx={{ mb: 1 }}>
        {SUITES[suite]}
      </Typography>
      <Stack component="ul" sx={{ gap: 1, m: 0, p: 0, listStyle: "none" }}>
        {/* What failed is what people look for. */}
        {cases
          .toSorted((a, b) => Number(a.passed) - Number(b.passed))
          .map((test) => (
            <Stack key={test.name} component="li" direction="row" sx={{ gap: 1.5 }}>
              <Mark state={test.passed ? "passed" : "failed"} size={18} />
              <Box sx={{ minWidth: 0, flex: 1 }}>
                <Typography variant="body2" sx={{ overflowWrap: "anywhere" }}>
                  <code>{test.name}</code>
                </Typography>
                {test.message && (
                  <Box
                    component="details"
                    sx={{
                      fontSize: 13,
                      color: "text.secondary",
                      "& summary": { cursor: "pointer" },
                    }}
                  >
                    <summary>Why it failed</summary>
                    <Code text={test.message} />
                  </Box>
                )}
              </Box>
            </Stack>
          ))}
      </Stack>
    </Box>
  ));
}

type TechnicalProps = { run: RunDetail; evaluation: Schemas["EvaluationRead"] | undefined };

function Technical({ run, evaluation }: TechnicalProps) {
  return (
    <>
      <Typography variant="h3" sx={{ mb: 1 }}>
        Requests to the provider
      </Typography>
      {run.attempts.length === 0 && <Empty>None yet.</Empty>}
      {run.attempts.map((attempt) => (
        <Typography key={attempt.attempt_number} variant="body2" sx={{ mb: 0.5 }}>
          {attempt.attempt_number}. {words(attempt.status)}
          {attempt.latency_ms !== null && ` in ${duration(attempt.latency_ms)}`}
          {attempt.input_tokens !== null &&
            `, ${number(attempt.input_tokens)} tokens in and ${number(attempt.output_tokens ?? 0)} out`}
          {attempt.finish_reason && `, stopped because of ${attempt.finish_reason}`}
          {attempt.error_message && `: ${attempt.error_message}`}
        </Typography>
      ))}
      <Typography variant="h3" sx={{ mt: 3, mb: 1 }}>
        What reproduces this run
      </Typography>
      <Code
        text={JSON.stringify(
          {
            run_id: run.id,
            correlation_id: run.correlation_id,
            sandbox_image: evaluation?.sandbox_image,
            sandbox_image_id: evaluation?.sandbox_image_id,
            model: run.model_snapshot,
          },
          null,
          2,
        )}
      />
    </>
  );
}
