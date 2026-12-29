import { Box, Stack, Typography } from "@mui/material";
import { useQuery } from "@tanstack/react-query";
import type { Schemas } from "../api/client";
import { queries } from "../api/queries";
import { Loaded, PageHeader, Panel } from "../components/Page";
import { Mark } from "../components/Runs";
import { Facts, InlineCode, Time } from "../components/Text";
import { number, plural } from "../lib/format";
import type { RunState } from "../lib/outcome";

/** What the worker reports about its surroundings. Missing until it has run once. */
type WorkerDetails = {
  docker_available?: boolean;
  images?: Record<string, boolean>;
  error?: string | null;
};

type Check = { name: string; state: RunState; text: React.ReactNode };

export function SystemPage() {
  const status = useQuery(queries.status());
  const readiness = useQuery(queries.readiness());
  const providers = useQuery(queries.providers());
  return (
    <>
      <PageHeader title="System">
        What Patchmark needs to run benchmarks, checked every few seconds.
      </PageHeader>
      <Loaded query={status} height={400}>
        {(status) => (
          <>
            <Panel title="Checks">
              <Stack component="ul" sx={{ gap: 2, m: 0, p: 0, listStyle: "none" }}>
                {[...checks(status, readiness.data), ...keys(providers.data ?? [])].map((check) => (
                  <Stack key={check.name} component="li" direction="row" sx={{ gap: 1.75 }}>
                    <Mark state={check.state} />
                    <Box>
                      <Typography sx={{ fontWeight: 600 }}>{check.name}</Typography>
                      <Typography variant="body2" color="textSecondary">
                        {check.text}
                      </Typography>
                    </Box>
                  </Stack>
                ))}
              </Stack>
            </Panel>
            <Panel title="Now">
              <Facts
                items={[
                  ["Open benchmarks", number(status.activity.running_benchmarks)],
                  ["Runs in progress", number(status.activity.active_runs)],
                  ["Runs waiting", number(status.activity.pending_runs)],
                ]}
              />
            </Panel>
            <Panel title="Limits" description="Set in `.env`; see `.env.example`.">
              <Facts
                items={[
                  ["Runs per model", number(status.limits.max_runs_per_model)],
                  [
                    "Default output limit",
                    `${number(status.limits.default_max_output_tokens)} tokens`,
                  ],
                  ["Time for an answer", `${number(status.limits.generation_timeout_seconds)} s`],
                  ["Version", status.version],
                ]}
              />
            </Panel>
          </>
        )}
      </Loaded>
    </>
  );
}

function checks(
  status: Schemas["SystemStatus"],
  readiness: Schemas["Readiness"] | undefined,
): Check[] {
  const { worker } = status;
  const details = worker.details as WorkerDetails;
  const images = Object.entries(details.images ?? {});
  const missing = images.filter(([, present]) => !present).map(([name]) => name);
  const database = {
    ok: "Reachable and up to date",
    outdated: "The schema is out of date. Run `make migrate`",
    unreachable: "Does not answer. Run `make infra`",
  };
  return [
    {
      name: "Database",
      state: !readiness ? "open" : readiness.database === "ok" ? "passed" : "failed",
      text: readiness && <InlineCode text={database[readiness.database]} />,
    },
    {
      name: "Queue",
      state: status.queue_reachable ? "passed" : "failed",
      text: status.queue_reachable ? (
        "Reachable"
      ) : (
        <InlineCode text="Does not answer. Run `make infra`" />
      ),
    },
    {
      name: "Worker",
      state: worker.running ? "passed" : "failed",
      text: (
        <>
          {!worker.running && <InlineCode text="Not running. Run `make start`. " />}
          {worker.last_seen ? (
            <>
              Last seen <Time value={worker.last_seen} />
            </>
          ) : (
            "It has never reported."
          )}
        </>
      ),
    },
    {
      name: "Docker and the sandbox image",
      // An old report says nothing about now.
      state: !worker.running
        ? "open"
        : details.docker_available && images.length > 0 && missing.length === 0
          ? "passed"
          : "failed",
      text: !worker.running ? (
        "Not known while the worker is not running"
      ) : !details.docker_available ? (
        "The worker cannot reach Docker"
      ) : missing.length ? (
        <InlineCode text={`Missing: ${missing.join(", ")}. Run \`make sandbox-build\``} />
      ) : (
        `${plural(images.length, "environment")} ready: ${images.map(([name]) => name).join(", ")}`
      ),
    },
  ];
}

function keys(providers: Schemas["ProviderRead"][]): Check[] {
  return providers
    .filter((provider) => provider.credential_env_var)
    .map((provider) => ({
      name: `${provider.display_name} API key`,
      state: provider.credential_set ? "passed" : "excluded",
      text: provider.credential_set ? (
        "Found by the worker"
      ) : (
        <InlineCode
          text={`Optional. Add \`${provider.credential_env_var}\` to \`.env\` and restart the worker`}
        />
      ),
    }));
}
