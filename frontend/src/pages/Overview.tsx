import {
  Box,
  Button,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  ToggleButton,
  ToggleButtonGroup,
  Typography,
} from "@mui/material";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router";
import type { Schemas } from "../api/client";
import { queries } from "../api/queries";
import { BenchmarkTable } from "../components/BenchmarkTable";
import { Empty, Loaded, PageHeader, Panel } from "../components/Page";
import { RATE_EXPLANATION, RateChart } from "../components/RateChart";
import { SimulatedNotice, To } from "../components/Text";
import { plural } from "../lib/format";

type Overview = Schemas["Overview"];
type Kind = "real" | "simulated";

export function OverviewPage() {
  const results = useQuery(queries.results());
  const recent = useQuery(queries.benchmarks({ limit: 5 }));
  return (
    <>
      <PageHeader
        title="Overview"
        actions={
          <Button component={Link} to="/benchmarks/new" variant="contained">
            New benchmark
          </Button>
        }
      >
        How well each model fixes code, measured over repeated runs.
      </PageHeader>
      <Loaded query={results} height={320}>
        {(overview) => <Results overview={overview} />}
      </Loaded>
      <Panel title="Recent benchmarks" action={<To to="/benchmarks">All benchmarks</To>}>
        <Loaded query={recent}>
          {({ items }) =>
            items.length ? (
              <BenchmarkTable benchmarks={items} />
            ) : (
              <Empty>
                No benchmarks yet. Start one with the simulated models: it needs no API key and
                costs nothing.
              </Empty>
            )
          }
        </Loaded>
      </Panel>
    </>
  );
}

function Results({ overview }: { overview: Overview }) {
  const groups: Record<Kind, Overview["models"]> = {
    real: overview.models.filter((model) => !model.is_simulated),
    simulated: overview.models.filter((model) => model.is_simulated),
  };
  const [chosen, setChosen] = useState<Kind>();
  const kind = chosen ?? (groups.real.length ? "real" : "simulated");
  const models = groups[kind];
  if (overview.models.length === 0) return null;

  const both = groups.real.length > 0 && groups.simulated.length > 0;
  return (
    <>
      {kind === "simulated" && <SimulatedNotice all />}
      <Panel
        title="How often each model solves a task"
        description={RATE_EXPLANATION}
        action={
          both && (
            <ToggleButtonGroup
              exclusive
              size="small"
              aria-label="Which models to show"
              value={kind}
              onChange={(_, value: Kind | null) => value && setChosen(value)}
            >
              <ToggleButton value="real">Real</ToggleButton>
              <ToggleButton value="simulated">Simulated</ToggleButton>
            </ToggleButtonGroup>
          )
        }
      >
        <RateChart
          rows={models.map((model) => ({
            name: model.configuration_name,
            detail: model.behaviour ?? model.model,
            passed: model.passed,
            rate: model.success_rate,
          }))}
        />
      </Panel>
      <Panel
        title="Task by task"
        description="Runs that passed, on the latest version of each task, over all benchmarks. Outages and cancelled runs are left out."
      >
        <Matrix tasks={overview.tasks} models={models} />
      </Panel>
    </>
  );
}

function Matrix({ tasks, models }: Overview) {
  return (
    <TableContainer>
      <Table>
        <TableHead>
          <TableRow>
            <TableCell sx={{ pl: 0 }}>Task</TableCell>
            {models.map((model) => (
              <TableCell key={model.configuration_name}>{model.configuration_name}</TableCell>
            ))}
          </TableRow>
        </TableHead>
        <TableBody>
          {tasks.map((task) => (
            <TableRow key={task.id}>
              <TableCell component="th" scope="row" sx={{ pl: 0, minWidth: { xs: 160, sm: 220 } }}>
                <To to={`/tasks/${task.id}`}>{task.name}</To>
                <Typography variant="body2" color="textSecondary">
                  {task.difficulty}
                </Typography>
              </TableCell>
              {models.map((model) => (
                <TableCell key={model.configuration_name} sx={{ minWidth: 120 }}>
                  <Share result={model.tasks.find((result) => result.task === task.id)} />
                </TableCell>
              ))}
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </TableContainer>
  );
}

function Share({ result }: { result: Schemas["TaskResult"] | undefined }) {
  if (!result) {
    return (
      <Typography variant="body2" color="textSecondary">
        not run
      </Typography>
    );
  }
  const { passed, judged_runs, excluded_runs } = result;
  return (
    <>
      <Box sx={{ height: 6, borderRadius: 1, bgcolor: "data.grid", overflow: "hidden" }}>
        <Box
          sx={{
            height: "100%",
            width: `${judged_runs ? (passed / judged_runs) * 100 : 0}%`,
            bgcolor: "data.passed",
          }}
        />
      </Box>
      <Typography
        variant="body2"
        sx={{ mt: 0.75, fontVariantNumeric: "tabular-nums", whiteSpace: "nowrap" }}
      >
        {judged_runs
          ? `${passed} of ${judged_runs}`
          : `${plural(excluded_runs, "run")} not counted`}
      </Typography>
    </>
  );
}
