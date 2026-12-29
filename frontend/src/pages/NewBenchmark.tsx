import {
  Alert,
  Autocomplete,
  Box,
  Button,
  Checkbox,
  FormControlLabel,
  InputAdornment,
  Stack,
  TextField,
  Typography,
} from "@mui/material";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useRef, useState } from "react";
import { useNavigate, useSearchParams } from "react-router";
import { api, read, type Schemas } from "../api/client";
import { queries } from "../api/queries";
import { Loaded, PageHeader, Panel } from "../components/Page";
import { InlineCode, To } from "../components/Text";
import { percent, plural, usd, wilson } from "../lib/format";

type Model = Schemas["ModelRead"];
type Task = Schemas["TaskRead"];

export function NewBenchmarkPage() {
  const tasks = useQuery(queries.tasks());
  const models = useQuery(queries.models());
  return (
    <>
      <PageHeader title="New benchmark" parents={[["/benchmarks", "Benchmarks"]]}>
        Every model gets the same prompt. Its patch runs against hidden tests in a container.
      </PageHeader>
      <Loaded query={tasks} height={400}>
        {(tasks) => (
          <Loaded query={models} height={400}>
            {(models) => <Form tasks={tasks} models={models} />}
          </Loaded>
        )}
      </Loaded>
    </>
  );
}

function Form({ tasks, models }: { tasks: Task[]; models: Model[] }) {
  const [params] = useSearchParams();
  const known = new Set(models.map((model) => model.name));
  const [task, setTask] = useState(() => tasks.find((task) => task.id === params.get("task")));
  const [selected, setSelected] = useState(() =>
    params.getAll("model").filter((name) => known.has(name)),
  );
  const [runs, setRuns] = useState(params.get("runs") ?? "5");
  const [maxTokens, setMaxTokens] = useState("");
  const [budget, setBudget] = useState("");
  const [name, setName] = useState("");

  const { data: status } = useQuery(queries.status());
  const maxRuns = status?.limits.max_runs_per_model ?? 50;
  const runCount = Number(runs);
  const runsAreValid = Number.isInteger(runCount) && runCount >= 1 && runCount <= maxRuns;
  const ready = Boolean(task) && selected.length > 0 && runsAreValid;

  const plan: Schemas["BenchmarkPlan"] = {
    task: task?.id ?? "",
    models: selected,
    runs_per_model: runsAreValid ? runCount : 1,
    ...(maxTokens && { max_output_tokens: Number(maxTokens) }),
  };
  const estimate = useQuery(queries.estimate(plan));
  const start = useStart();
  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (ready)
      start.mutate({ ...plan, ...(budget && { budget_usd: budget }), ...(name && { name }) });
  };
  const toggle = (model: string) =>
    setSelected((now) =>
      now.includes(model) ? now.filter((other) => other !== model) : [...now, model],
    );

  return (
    <Box
      component="form"
      onSubmit={submit}
      sx={{
        display: "grid",
        gridTemplateColumns: { xs: "minmax(0, 1fr)", lg: "minmax(0, 1fr) 320px" },
        columnGap: 3,
        alignItems: "start",
      }}
    >
      <div>
        <Panel title="Task">
          <Autocomplete
            options={tasks}
            value={task ?? null}
            onChange={(_, value) => setTask(value ?? undefined)}
            getOptionLabel={(option) => option.name}
            isOptionEqualToValue={(option, value) => option.id === value.id}
            renderInput={(props) => <TextField {...props} label="Task" />}
          />
          {task && (
            <Typography color="textSecondary" sx={{ mt: 1.5 }}>
              <InlineCode text={task.description} /> <To to={`/tasks/${task.id}`}>Read the task</To>
            </Typography>
          )}
        </Panel>
        <Panel title="Models" description="Choose several to compare them.">
          <ModelChoice models={models} selected={selected} onToggle={toggle} />
        </Panel>
        <Panel title="Runs and limits">
          <Box
            sx={{
              display: "grid",
              gridTemplateColumns: { xs: "1fr", sm: "1fr 1fr" },
              gap: 2.5,
            }}
          >
            <TextField
              label="Runs per model"
              type="number"
              value={runs}
              onChange={(event) => setRuns(event.target.value)}
              error={!runsAreValid}
              helperText={runsAreValid ? rangeHint(runCount) : `Enter 1 to ${maxRuns}`}
              slotProps={{ htmlInput: { min: 1, max: maxRuns } }}
            />
            <TextField
              label="Budget (optional)"
              type="number"
              value={budget}
              onChange={(event) => setBudget(event.target.value)}
              helperText="Requests stop before the estimated cost can exceed it."
              slotProps={{
                htmlInput: { min: 0, step: "any" },
                input: { startAdornment: <InputAdornment position="start">$</InputAdornment> },
              }}
            />
            <TextField
              label="Output limit per request (optional)"
              type="number"
              value={maxTokens}
              onChange={(event) => setMaxTokens(event.target.value)}
              placeholder="Each model's own limit"
              helperText="In tokens. A low limit can cut answers off."
              slotProps={{ htmlInput: { min: 1 }, inputLabel: { shrink: true } }}
            />
            <TextField
              label="Name (optional)"
              value={name}
              onChange={(event) => setName(event.target.value)}
              helperText="By default the name of the task."
              slotProps={{ htmlInput: { maxLength: 200 } }}
            />
          </Box>
        </Panel>
      </div>
      <Box sx={{ position: { lg: "sticky" }, top: 24 }}>
        <Panel title="Summary">
          <Stack sx={{ gap: 2 }}>
            <Summary ready={ready} runs={selected.length * runCount} estimate={estimate.data} />
            {ready && estimate.error && <Alert severity="error">{estimate.error.message}</Alert>}
            {start.error && <Alert severity="error">{start.error.message}</Alert>}
            <Button
              type="submit"
              variant="contained"
              size="large"
              disabled={!ready}
              loading={start.isPending}
            >
              {ready ? `Start ${plural(selected.length * runCount, "run")}` : "Start"}
            </Button>
          </Stack>
        </Panel>
      </Box>
    </Box>
  );
}

/** Starts a benchmark once, even if the request has to be repeated after a lost reply. */
function useStart() {
  const navigate = useNavigate();
  const client = useQueryClient();
  const last = useRef({ content: "", key: "" });
  return useMutation({
    mutationFn: (body: Schemas["BenchmarkCreate"]) => {
      const content = JSON.stringify(body);
      // The same key returns the same benchmark, so a changed form needs a new one.
      if (last.current.content !== content) last.current = { content, key: crypto.randomUUID() };
      return read(
        api.POST("/api/v1/benchmarks", {
          body,
          params: { header: { "idempotency-key": last.current.key } },
        }),
      );
    },
    onSuccess: (benchmark) => {
      client.invalidateQueries({ queryKey: ["benchmarks"] });
      navigate(`/benchmarks/${benchmark.id}`);
    },
  });
}

function rangeHint(runs: number): string {
  const [low] = wilson(runs, runs);
  const runsText = runs === 1 ? "one successful run" : `${runs} of ${runs} successes`;
  return `Even ${runsText} would only show that the real rate is above about ${percent(low)}.`;
}

type SummaryProps = {
  ready: boolean;
  runs: number;
  estimate: Schemas["CostEstimate"] | undefined;
};

function Summary({ ready, runs, estimate }: SummaryProps) {
  if (!ready) {
    return (
      <Typography color="textSecondary">Choose a task and at least one model to go on.</Typography>
    );
  }
  const unpriced = estimate?.models.filter((model) => model.worst_case_usd == null) ?? [];
  return (
    <>
      <div>
        <Typography variant="body2" color="textSecondary">
          Highest possible cost
        </Typography>
        <Typography sx={{ fontSize: 26, fontWeight: 700, letterSpacing: "-0.02em" }}>
          {estimate ? usd(estimate.worst_case_usd) : "…"}
        </Typography>
        <Typography variant="body2" color="textSecondary">
          For {plural(runs, "run")}, if every answer uses the whole output limit. Requests repeated
          after a failure can add to it; a budget is a hard limit.
        </Typography>
      </div>
      {unpriced.length > 0 && (
        <Typography variant="body2" color="textSecondary">
          No price for {unpriced.map((model) => model.configuration_name).join(", ")}.{" "}
          <To to="/models">Add prices</To>
        </Typography>
      )}
    </>
  );
}

type ChoiceProps = { models: Model[]; selected: string[]; onToggle: (name: string) => void };

function ModelChoice({ models, selected, onToggle }: ChoiceProps) {
  const { data: providers } = useQuery(queries.providers());
  const withoutKey = new Set(
    providers?.filter((provider) => provider.credential_set === false).map(({ name }) => name),
  );
  const groups: [string, Model[]][] = [
    ["Real", models.filter((model) => !model.is_simulated)],
    ["Simulated: free, for trying Patchmark", models.filter((model) => model.is_simulated)],
  ];
  return groups.map(([title, group]) => (
    <Box key={title} component="fieldset" sx={{ border: 0, p: 0, m: 0, "& + &": { mt: 2 } }}>
      <Typography component="legend" variant="h3" sx={{ p: 0, mb: 0.5 }}>
        {title}
      </Typography>
      {group.length === 0 && (
        <Typography variant="body2" color="textSecondary">
          None yet. <To to="/models">Add a model</To>
        </Typography>
      )}
      <Box sx={{ display: "grid", gridTemplateColumns: { xs: "1fr", sm: "1fr 1fr" } }}>
        {group.map((model) => (
          <FormControlLabel
            key={model.name}
            control={
              <Checkbox
                checked={selected.includes(model.name)}
                onChange={() => onToggle(model.name)}
              />
            }
            sx={{ alignItems: "flex-start", mr: 1, "& .MuiCheckbox-root": { pt: 0.5 } }}
            label={
              <Box sx={{ py: 0.5 }}>
                {model.name}
                <Typography variant="body2" color="textSecondary">
                  {withoutKey.has(model.provider)
                    ? "The worker has no API key for this provider"
                    : (model.behaviour ?? model.model)}
                </Typography>
              </Box>
            }
          />
        ))}
      </Box>
    </Box>
  ));
}
