import {
  Alert,
  Box,
  Button,
  Chip,
  MenuItem,
  Stack,
  Tab,
  Tabs,
  TextField,
  Typography,
} from "@mui/material";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useParams } from "react-router";
import { api, read, type Schemas } from "../api/client";
import { queries } from "../api/queries";
import { BenchmarkTable } from "../components/BenchmarkTable";
import { Code } from "../components/Code";
import { Empty, Loaded, PageHeader, Panel } from "../components/Page";
import { Facts, InlineCode, Time } from "../components/Text";
import { number, words } from "../lib/format";
import { MONO } from "../theme";

type Task = Schemas["TaskRead"];

export function TaskPage() {
  const { id = "" } = useParams();
  const task = useQuery(queries.task(id));
  return (
    <Loaded query={task} height={400}>
      {(task) => <Details key={task.id} task={task} />}
    </Loaded>
  );
}

function Details({ task }: { task: Task }) {
  const [chosen, setChosen] = useState<number>();
  const number = chosen ?? task.latest_version;
  const version = useQuery(queries.version(task.id, number));
  const versions = useQuery(queries.versions(task.id));
  const benchmarks = useQuery(queries.benchmarks({ task: task.id, limit: 5 }));
  return (
    <>
      <PageHeader
        title={task.name}
        parents={[["/tasks", "Tasks"]]}
        actions={
          <>
            <ArchiveButton task={task} />
            {!task.archived && (
              <Button component={Link} to={`/benchmarks/new?task=${task.id}`} variant="contained">
                Benchmark this task
              </Button>
            )}
          </>
        }
      >
        <InlineCode text={task.description} />
        <Stack direction="row" sx={{ gap: 1, mt: 1.5 }}>
          <Chip size="small" variant="outlined" label={words(task.difficulty)} />
          <Chip size="small" variant="outlined" label={words(task.category)} />
          <Chip size="small" variant="outlined" label={words(task.language)} />
        </Stack>
      </PageHeader>
      {task.archived && (
        <Alert severity="info" sx={{ mb: 3 }}>
          This task is archived. Its results are kept, but it cannot be used in new benchmarks.
        </Alert>
      )}
      <Loaded query={version} height={500}>
        {(version) => (
          <>
            <Panel
              title="What the model is told"
              action={
                (versions.data?.length ?? 0) > 1 && (
                  <TextField
                    select
                    size="small"
                    label="Version"
                    value={number}
                    onChange={(event) => setChosen(Number(event.target.value))}
                    sx={{ width: 110 }}
                  >
                    {versions.data?.map((item) => (
                      <MenuItem key={item.version} value={item.version}>
                        {item.version}
                      </MenuItem>
                    ))}
                  </TextField>
                )
              }
            >
              <Statement title="Problem" text={version.problem_statement} />
              <Statement title="Expected behaviour" text={version.expected_behavior} />
            </Panel>
            <Panel
              title="Source code"
              description={
                <>
                  The model sees every file and may change those in{" "}
                  <InlineCode
                    text={version.definition.allowed_paths.map((path) => `\`${path}\``).join(", ")}
                  />
                  .
                </>
              }
            >
              <Files files={version.source_files} />
            </Panel>
            <Panel
              title="How the patch is judged"
              description="The model never sees these tests or their names."
            >
              <Conditions version={version} />
            </Panel>
          </>
        )}
      </Loaded>
      <Panel title="Recent benchmarks of this task">
        <Loaded query={benchmarks}>
          {({ items }) =>
            items.length ? <BenchmarkTable benchmarks={items} /> : <Empty>None yet.</Empty>
          }
        </Loaded>
      </Panel>
    </>
  );
}

function Statement({ title, text }: { title: string; text: string }) {
  return (
    <Box sx={{ "& + &": { mt: 2.5 } }}>
      <Typography variant="h3">{title}</Typography>
      <Typography sx={{ whiteSpace: "pre-line", maxWidth: "76ch" }}>
        <InlineCode text={text.trim()} />
      </Typography>
    </Box>
  );
}

function Files({ files }: { files: Record<string, string> }) {
  const paths = Object.keys(files).sort();
  const [chosen, setChosen] = useState<string>();
  const path = chosen !== undefined && chosen in files ? chosen : (longest(files) ?? "");
  return (
    <>
      <Tabs
        value={path}
        onChange={(_, value: string) => setChosen(value)}
        variant="scrollable"
        aria-label="Files"
        sx={{ mb: 1.5 }}
      >
        {paths.map((name) => (
          <Tab key={name} value={name} label={name} sx={{ fontFamily: MONO, fontSize: 12.5 }} />
        ))}
      </Tabs>
      <Code numbered text={files[path] ?? ""} />
    </>
  );
}

/** Opens the file with the most code, not an empty `__init__.py`. */
function longest(files: Record<string, string>): string | undefined {
  return Object.keys(files).sort((a, b) => (files[b]?.length ?? 0) - (files[a]?.length ?? 0))[0];
}

function Conditions({ version }: { version: Schemas["TaskVersionRead"] }) {
  const { evaluation, resources, environment } = version.definition;
  return (
    <Stack sx={{ gap: 2.5 }}>
      <Facts
        items={[
          ["Environment", environment],
          ["Time limit", `${evaluation.timeout_seconds} s`],
          ["Memory limit", `${number(resources.memory_mb)} MB`],
          ["Processor cores", resources.cpu_limit],
        ]}
      />
      <Box component="ul" sx={{ m: 0, pl: 2.25, fontSize: 14 }}>
        {version.evaluation_paths.map((path) => (
          <li key={path}>
            <code>{path}</code>
          </li>
        ))}
      </Box>
      <Typography variant="body2" color="textSecondary" sx={{ overflowWrap: "anywhere" }}>
        Version {version.version}, added <Time value={version.created_at} />. Checksum{" "}
        <code>{version.checksum}</code>
      </Typography>
    </Stack>
  );
}

function ArchiveButton({ task }: { task: Task }) {
  const client = useQueryClient();
  const change = useMutation({
    mutationFn: () =>
      read(
        api.PATCH("/api/v1/tasks/{task_id}", {
          params: { path: { task_id: task.id } },
          body: { archived: !task.archived },
        }),
      ),
    onSuccess: () =>
      Promise.all(["tasks", "results"].map((key) => client.invalidateQueries({ queryKey: [key] }))),
  });
  return (
    <>
      {change.error && <Alert severity="error">{change.error.message}</Alert>}
      <Button onClick={() => change.mutate()} loading={change.isPending}>
        {task.archived ? "Restore" : "Archive"}
      </Button>
    </>
  );
}
