import { Button, MenuItem, TablePagination, TextField } from "@mui/material";
import { useQuery } from "@tanstack/react-query";
import { Link, useSearchParams } from "react-router";
import { type BenchmarkStatus, queries } from "../api/queries";
import { BenchmarkTable } from "../components/BenchmarkTable";
import { Empty, Loaded, PageHeader, Panel } from "../components/Page";
import { words } from "../lib/format";

const STATUSES: BenchmarkStatus[] = ["pending", "running", "cancelling", "completed", "cancelled"];
const PER_PAGE = 15;

export function BenchmarksPage() {
  // Kept in the address, so going back from a benchmark returns to the same list.
  const [params, setParams] = useSearchParams();
  const status = STATUSES.find((value) => value === params.get("status"));
  const page = Math.max(0, Number(params.get("page") ?? 1) - 1) || 0;
  const benchmarks = useQuery(
    queries.benchmarks({ ...(status && { status }), limit: PER_PAGE, offset: page * PER_PAGE }),
  );
  const show = (next: { status?: string; page?: number }) => {
    const query = new URLSearchParams();
    if (next.status) query.set("status", next.status);
    if (next.page) query.set("page", String(next.page + 1));
    setParams(query);
  };

  return (
    <>
      <PageHeader
        title="Benchmarks"
        actions={
          <Button component={Link} to="/benchmarks/new" variant="contained">
            New benchmark
          </Button>
        }
      >
        A benchmark gives the same task to one or more models, several times.
      </PageHeader>
      <Panel
        title={status ? `${words(status)} benchmarks` : "All benchmarks"}
        action={
          <TextField
            select
            size="small"
            label="Status"
            value={status ?? ""}
            onChange={(event) => show({ status: event.target.value })}
            sx={{ width: 150 }}
          >
            <MenuItem value="">Any</MenuItem>
            {STATUSES.map((value) => (
              <MenuItem key={value} value={value}>
                {words(value)}
              </MenuItem>
            ))}
          </TextField>
        }
      >
        <Loaded query={benchmarks} height={400}>
          {({ items, total }) => (
            <>
              {items.length ? <BenchmarkTable benchmarks={items} /> : <Empty>None found.</Empty>}
              {total > PER_PAGE && (
                <TablePagination
                  component="div"
                  count={total}
                  page={page}
                  rowsPerPage={PER_PAGE}
                  rowsPerPageOptions={[PER_PAGE]}
                  onPageChange={(_, next) => show({ ...(status && { status }), page: next })}
                />
              )}
            </>
          )}
        </Loaded>
      </Panel>
    </>
  );
}
