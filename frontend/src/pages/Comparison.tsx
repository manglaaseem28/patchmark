import {
  Alert,
  Box,
  Button,
  Chip,
  Paper,
  Stack,
  TextField,
  type Theme,
  ToggleButton,
  ToggleButtonGroup,
  Typography,
  useMediaQuery,
} from "@mui/material";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useParams, useSearchParams } from "react-router";
import { ApiError, api, read, type Schemas } from "../api/client";
import { type Comparison, queries } from "../api/queries";
import { Diff } from "../components/Code";
import { CompareError, useCompare } from "../components/Compare";
import { Loaded, PageHeader, Panel } from "../components/Page";
import { Mark } from "../components/Runs";
import { Tests } from "../components/Tests";
import { Facts, Statement, To } from "../components/Text";
import { duration, plural, tokens, usd, words } from "../lib/format";
import { OUTCOMES } from "../lib/outcome";
import { CHOICES, REASONS, reasonList } from "../lib/preference";
import { casesOf, score } from "../lib/report";

type Judgement = Schemas["PreferenceCreate"];
type Choice = Judgement["choice"];
type Reason = Schemas["PreferenceReason"];

export function ComparisonPage() {
  const { id = "" } = useParams();
  const comparison = useQuery(queries.comparison(id));
  return (
    <Loaded query={comparison} height={500}>
      {/* The key empties the form when moving to the next pair. */}
      {(comparison) => <Details key={comparison.id} comparison={comparison} />}
    </Loaded>
  );
}

function Details({ comparison }: { comparison: Comparison }) {
  const { preference, left, right } = comparison;
  const [params] = useSearchParams();
  const next = useCompare(params.get("benchmark"));
  return (
    <>
      <PageHeader
        title={preference ? CHOICES[preference.choice].verdict : "Which solution is better?"}
        parents={[["/compare", "Blind comparison"]]}
      >
        {preference
          ? "The models are shown below. This judgement is final."
          : "Two models answered the same prompt. You will see which ones after you have judged."}
        {comparison.is_simulated && " Both are simulated: they replay stored patches."}
      </PageHeader>
      <Panel title={`The task: ${comparison.task_name}`}>
        <Box
          sx={{
            display: "grid",
            gridTemplateColumns: { xs: "minmax(0, 1fr)", lg: "repeat(2, minmax(0, 1fr))" },
            gap: 3,
          }}
        >
          <Statement title="Problem" text={comparison.problem_statement} />
          <Statement title="Expected behaviour" text={comparison.expected_behavior} />
        </Box>
      </Panel>
      <Box
        sx={{
          display: "grid",
          gridTemplateColumns: { xs: "minmax(0, 1fr)", lg: "repeat(2, minmax(0, 1fr))" },
          gap: 3,
          mb: 3,
          alignItems: "start",
        }}
      >
        <Solution name="A" solution={left} chosen={preference?.choice === "left"} />
        <Solution name="B" solution={right} chosen={preference?.choice === "right"} />
      </Box>
      {preference ? (
        <Result comparison={comparison} preference={preference} />
      ) : (
        <Judge comparison={comparison} onSkip={() => next.mutate(comparison.id)} />
      )}
      <CompareError error={next.error} />
      {preference && (
        <Stack direction="row" sx={{ gap: 2, alignItems: "center" }}>
          <Button
            variant="contained"
            onClick={() => next.mutate(undefined)}
            loading={next.isPending}
          >
            Next comparison
          </Button>
          <To to="/compare">All results</To>
        </Stack>
      )}
    </>
  );
}

type SolutionProps = { name: "A" | "B"; solution: Schemas["Solution"]; chosen: boolean };

function Solution({ name, solution, chosen }: SolutionProps) {
  const { outcome, patch, run } = solution;
  const tests = casesOf(solution);
  return (
    <Paper
      component="section"
      aria-label={`Solution ${name}`}
      variant="outlined"
      sx={{
        p: { xs: 2, sm: 3 },
        borderRadius: 1.25,
        ...(chosen && { borderColor: "text.primary", outline: "1px solid", outlineOffset: -2 }),
      }}
    >
      <Stack direction="row" sx={{ alignItems: "center", gap: 1.5, flexWrap: "wrap", mb: 1.5 }}>
        <Typography variant="h2">
          Solution {name}
          {run && `: ${run.configuration_name}`}
        </Typography>
        {chosen && <Chip size="small" color="primary" label="Your choice" />}
        {run && (
          <To to={`/runs/${run.id}`} variant="body2" sx={{ ml: "auto" }}>
            Open this run
          </To>
        )}
      </Stack>
      <Stack direction="row" sx={{ gap: 1, mb: 2 }}>
        <Mark state={outcome === "passed" ? "passed" : "failed"} size={18} />
        <Typography variant="body2">
          <strong>{OUTCOMES[outcome].label}</strong>
          {tests.length > 0 &&
            ` · tests of the fix ${score(tests, "fix")} · regression tests ${score(tests, "regression")}`}
        </Typography>
      </Stack>
      {run && (
        <Box sx={{ mb: 2.5 }}>
          <Facts
            items={[
              ["Latency", run.latency_ms === null ? "–" : duration(run.latency_ms)],
              ["Tokens", tokens(run.total_tokens)],
              ["Cost (estimate)", usd(run.estimated_cost_usd)],
            ]}
          />
        </Box>
      )}
      <Diff patch={patch} />
      {tests.length > 0 && (
        <Box component="details" sx={{ "& > summary": { cursor: "pointer", fontSize: 14 } }}>
          <summary>Show {plural(tests.length, "test")}</summary>
          <Box sx={{ mt: 2 }}>
            <Tests tests={tests} />
          </Box>
        </Box>
      )}
    </Paper>
  );
}

function Judge({ comparison, onSkip }: { comparison: Comparison; onSkip: () => void }) {
  const [choice, setChoice] = useState<Choice>();
  const [reasons, setReasons] = useState<Reason[]>([]);
  const [comment, setComment] = useState("");
  const narrow = useMediaQuery<Theme>((theme) => theme.breakpoints.down("sm"));
  const save = useSave(comparison.id);
  const toggle = (reason: Reason) =>
    setReasons((now) =>
      now.includes(reason) ? now.filter((other) => other !== reason) : [...now, reason],
    );
  return (
    <Panel
      title="Your judgement"
      description="Judge the code as if you had to maintain it. The tests already say whether it works."
    >
      <Stack
        component="form"
        onSubmit={(event) => {
          event.preventDefault();
          const text = comment.trim();
          if (choice) save.mutate({ choice, reasons, ...(text && { comment: text }) });
        }}
        sx={{ gap: 2.5, alignItems: "flex-start" }}
      >
        <ToggleButtonGroup
          exclusive
          orientation={narrow ? "vertical" : "horizontal"}
          aria-label="Which solution is better?"
          value={choice ?? null}
          onChange={(_, value: Choice | null) => value && setChoice(value)}
        >
          {(Object.keys(CHOICES) as Choice[]).map((value) => (
            <ToggleButton key={value} value={value} sx={{ px: 2.5 }}>
              {CHOICES[value].label}
            </ToggleButton>
          ))}
        </ToggleButtonGroup>
        <Box role="group" aria-labelledby="reasons">
          <Typography id="reasons" variant="h3" sx={{ mb: 1 }}>
            What decided it? (optional)
          </Typography>
          <Stack direction="row" sx={{ gap: 1, flexWrap: "wrap" }}>
            {REASONS.map((reason) => {
              const selected = reasons.includes(reason);
              return (
                <Chip
                  key={reason}
                  label={words(reason)}
                  onClick={() => toggle(reason)}
                  aria-pressed={selected}
                  color={selected ? "primary" : "default"}
                  variant={selected ? "filled" : "outlined"}
                />
              );
            })}
          </Stack>
        </Box>
        <TextField
          label="Comment (optional)"
          multiline
          minRows={2}
          fullWidth
          value={comment}
          onChange={(event) => setComment(event.target.value)}
          slotProps={{ htmlInput: { maxLength: 5000 } }}
          sx={{ maxWidth: 720 }}
        />
        {save.error && <Alert severity="error">{save.error.message}</Alert>}
        <Stack direction="row" sx={{ gap: 1 }}>
          <Button type="submit" variant="contained" disabled={!choice} loading={save.isPending}>
            Save and show the models
          </Button>
          <Button onClick={onSkip}>Skip this pair</Button>
        </Stack>
      </Stack>
    </Panel>
  );
}

function useSave(id: string) {
  const client = useQueryClient();
  const { queryKey } = queries.comparison(id);
  return useMutation({
    mutationFn: (body: Judgement) =>
      read(
        api.POST("/api/v1/comparisons/{comparison_id}/preference", {
          params: { path: { comparison_id: id } },
          body,
        }),
      ),
    onSuccess: (judged) => {
      client.setQueryData(queryKey, judged);
      for (const key of ["judged", "preferences"]) client.invalidateQueries({ queryKey: [key] });
    },
    onError: (error) => {
      // Already judged, perhaps because an earlier reply was lost: show what was saved.
      if (error instanceof ApiError && error.status === 409)
        return client.invalidateQueries({ queryKey });
    },
  });
}

type ResultProps = { comparison: Comparison; preference: Schemas["PreferenceRead"] };

function Result({ comparison, preference }: ResultProps) {
  const { left, right } = comparison;
  return (
    <Panel title="Who wrote them">
      <Box role="status">
        <Typography>
          Solution A is from <strong>{left.run?.configuration_name}</strong>, solution B from{" "}
          <strong>{right.run?.configuration_name}</strong>.
        </Typography>
        {preference.reasons.length > 0 && (
          <Typography color="textSecondary" sx={{ mt: 1 }}>
            What decided it: {reasonList(preference.reasons).toLowerCase()}
          </Typography>
        )}
        {preference.comment && (
          <Typography
            color="textSecondary"
            sx={{ mt: 1, whiteSpace: "pre-line", overflowWrap: "anywhere" }}
          >
            “{preference.comment}”
          </Typography>
        )}
      </Box>
    </Panel>
  );
}
