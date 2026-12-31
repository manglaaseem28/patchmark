import {
  Box,
  Button,
  Stack,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TablePagination,
  TableRow,
  ToggleButton,
  ToggleButtonGroup,
  Typography,
} from "@mui/material";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import type { Schemas } from "../api/client";
import { queries } from "../api/queries";
import { CompareError, useCompare } from "../components/Compare";
import { useKind } from "../components/Kind";
import { Empty, Loaded, PageHeader, Panel } from "../components/Page";
import { RateChart } from "../components/RateChart";
import { SimulatedNotice, Time, To } from "../components/Text";
import { words } from "../lib/format";
import { reasonList, resultOf } from "../lib/preference";

type Summary = Schemas["PreferenceSummary"];
const PER_PAGE = 10;

export function ComparisonsPage() {
  const compare = useCompare();
  const summary = useQuery(queries.preferences(false));
  return (
    <>
      <PageHeader
        title="Blind comparison"
        actions={
          <Button
            variant="contained"
            onClick={() => compare.mutate(undefined)}
            loading={compare.isPending}
          >
            Compare two solutions
          </Button>
        }
      >
        Judge two solutions to the same task before you know which models wrote them. Tests say
        whether code works; this says which code people would rather keep.
      </PageHeader>
      <CompareError error={compare.error} />
      <Loaded query={summary} height={320}>
        {(summary) => <Results all={summary} />}
      </Loaded>
      <History />
    </>
  );
}

function Results({ all }: { all: Summary }) {
  const [bothPassed, setBothPassed] = useState(false);
  const filtered = useQuery(queries.preferences(bothPassed)).data ?? all;
  // Taken from all pairs, so that the filter never switches between real and simulated.
  const { simulated, choice } = useKind(all.models);
  const models = filtered.models.filter((model) => model.is_simulated === simulated);
  const matchups = filtered.matchups.filter((matchup) => matchup.is_simulated === simulated);
  return (
    <>
      {simulated && all.judged > 0 && <SimulatedNotice all />}
      <Panel
        title="How often each model was preferred"
        description="The dot is the share of decided pairs that the model won. The line is the 95% range: where two lines overlap, these judgements do not show which model people prefer."
        action={
          <Stack sx={{ gap: 1, alignItems: { sm: "flex-end" }, flex: "none" }}>
            <ToggleButtonGroup
              exclusive
              size="small"
              aria-label="Which pairs to count"
              value={bothPassed}
              onChange={(_, value: boolean | null) => value !== null && setBothPassed(value)}
            >
              <ToggleButton value={false}>All pairs</ToggleButton>
              <ToggleButton value={true}>Both passed</ToggleButton>
            </ToggleButtonGroup>
            {choice}
          </Stack>
        }
      >
        {models.length ? (
          <RateChart
            meaning="preferred"
            rows={models.map((model) => ({
              name: model.configuration_name,
              detail: model.behaviour ?? model.model,
              count: model.wins,
              rate: model.win_rate,
            }))}
          />
        ) : (
          <Empty>
            {bothPassed
              ? "No judgements of two solutions that both passed every test yet."
              : "No judgements yet. You need a finished benchmark with two or more models."}
          </Empty>
        )}
      </Panel>
      {models.length > 0 && (
        <>
          <Panel title="Model against model">
            <Matchups matchups={matchups} />
          </Panel>
          <Panel
            title="Why people chose a model"
            description="Reasons given for the solutions that were preferred."
          >
            <Reasons models={models} />
          </Panel>
        </>
      )}
    </>
  );
}

function Matchups({ matchups }: { matchups: Summary["matchups"] }) {
  return (
    <TableContainer>
      <Table>
        <TableHead>
          <TableRow>
            <TableCell sx={{ pl: 0 }}>Models</TableCell>
            <TableCell align="right">Preferred</TableCell>
            <TableCell align="right">Equally good</TableCell>
            <TableCell align="right">Neither acceptable</TableCell>
          </TableRow>
        </TableHead>
        <TableBody sx={{ fontVariantNumeric: "tabular-nums" }}>
          {matchups.map(({ first, second, wins, losses, ties, neither }) => {
            // Who was preferred more often comes first.
            const [ahead, behind] = wins >= losses ? [first, second] : [second, first];
            return (
              <TableRow key={`${first} ${second}`}>
                <TableCell sx={{ pl: 0, minWidth: 150 }}>
                  <Box component="span" sx={{ fontWeight: wins === losses ? 400 : 650 }}>
                    {ahead}
                  </Box>{" "}
                  vs {behind}
                </TableCell>
                <TableCell align="right" sx={{ whiteSpace: "nowrap" }}>
                  {Math.max(wins, losses)} – {Math.min(wins, losses)}
                </TableCell>
                <TableCell align="right">{ties}</TableCell>
                <TableCell align="right">{neither}</TableCell>
              </TableRow>
            );
          })}
        </TableBody>
      </Table>
    </TableContainer>
  );
}

function Reasons({ models }: { models: Summary["models"] }) {
  const explained = models.filter((model) => Object.keys(model.reasons).length > 0);
  if (explained.length === 0) return <Empty>No reasons were given.</Empty>;
  return explained.map((model) => (
    <Typography key={model.configuration_name} sx={{ "& + &": { mt: 1 } }}>
      <strong>{model.configuration_name}</strong>:{" "}
      {Object.entries(model.reasons)
        .map(([reason, count]) => `${words(reason).toLowerCase()} (${count})`)
        .join(", ")}
    </Typography>
  ));
}

function History() {
  const [page, setPage] = useState(0);
  const judged = useQuery(queries.judged(PER_PAGE, page * PER_PAGE));
  return (
    <Panel title="Past judgements">
      <Loaded query={judged}>
        {({ items, total }) =>
          total === 0 ? (
            <Empty>None yet.</Empty>
          ) : (
            <>
              <TableContainer>
                <Table>
                  <TableHead>
                    <TableRow>
                      <TableCell sx={{ pl: 0 }}>Judgement</TableCell>
                      <TableCell>Benchmark</TableCell>
                      <TableCell>Why</TableCell>
                      <TableCell sx={{ pr: 0 }}>When</TableCell>
                    </TableRow>
                  </TableHead>
                  <TableBody>
                    {items.map((item) => (
                      <Judged key={item.id} item={item} />
                    ))}
                  </TableBody>
                </Table>
              </TableContainer>
              {total > PER_PAGE && (
                <TablePagination
                  component="div"
                  count={total}
                  page={page}
                  rowsPerPage={PER_PAGE}
                  rowsPerPageOptions={[PER_PAGE]}
                  onPageChange={(_, next) => setPage(next)}
                />
              )}
            </>
          )
        }
      </Loaded>
    </Panel>
  );
}

function Judged({ item }: { item: Schemas["JudgedComparison"] }) {
  return (
    <TableRow>
      <TableCell sx={{ pl: 0, minWidth: 200 }}>
        <To to={`/compare/${item.id}`}>{resultOf(item)}</To>
        {item.is_simulated && (
          <Typography variant="body2" color="textSecondary">
            simulated
          </Typography>
        )}
      </TableCell>
      <TableCell sx={{ minWidth: 150 }}>{item.benchmark}</TableCell>
      <TableCell sx={{ minWidth: 200, maxWidth: 340, overflowWrap: "anywhere" }}>
        {reasonList(item.reasons)}
        {item.comment && (
          <Typography variant="body2" color="textSecondary" noWrap title={item.comment}>
            {item.comment}
          </Typography>
        )}
      </TableCell>
      <TableCell sx={{ pr: 0, whiteSpace: "nowrap", color: "text.secondary" }}>
        <Time value={item.created_at} />
      </TableCell>
    </TableRow>
  );
}
