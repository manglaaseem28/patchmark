import {
  Chip,
  MenuItem,
  Stack,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  TextField,
  Typography,
} from "@mui/material";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import type { Schemas } from "../api/client";
import { queries } from "../api/queries";
import { Empty, Loaded, PageHeader, Panel } from "../components/Page";
import { InlineCode, To } from "../components/Text";
import { words } from "../lib/format";

type Task = Schemas["TaskRead"];

export function TasksPage() {
  const [archived, setArchived] = useState(false);
  const [search, setSearch] = useState("");
  const tasks = useQuery(queries.tasks(archived));
  return (
    <>
      <PageHeader title="Tasks">
        A task is a small project with a real bug, a description of the problem and hidden tests.
      </PageHeader>
      <Panel
        title={archived ? "Archived tasks" : "Available tasks"}
        action={
          <Stack direction="row" sx={{ gap: 1.5 }}>
            <TextField
              size="small"
              type="search"
              label="Search"
              value={search}
              onChange={(event) => setSearch(event.target.value)}
            />
            <TextField
              select
              size="small"
              label="Show"
              value={archived ? "archived" : "available"}
              onChange={(event) => setArchived(event.target.value === "archived")}
              sx={{ width: 130 }}
            >
              <MenuItem value="available">Available</MenuItem>
              <MenuItem value="archived">Archived</MenuItem>
            </TextField>
          </Stack>
        }
      >
        <Loaded query={tasks} height={400}>
          {(tasks) => <TaskTable tasks={tasks.filter((task) => matches(task, search))} />}
        </Loaded>
      </Panel>
    </>
  );
}

function matches(task: Task, search: string): boolean {
  const text = [task.id, task.name, task.description, ...task.tags].join(" ").toLowerCase();
  return text.includes(search.trim().toLowerCase());
}

function TaskTable({ tasks }: { tasks: Task[] }) {
  if (tasks.length === 0) return <Empty>None found.</Empty>;
  return (
    <TableContainer>
      <Table>
        <TableHead>
          <TableRow>
            <TableCell sx={{ pl: 0 }}>Task</TableCell>
            <TableCell>Kind</TableCell>
            <TableCell>Difficulty</TableCell>
            <TableCell sx={{ pr: 0 }}>Version</TableCell>
          </TableRow>
        </TableHead>
        <TableBody>
          {tasks.map((task) => (
            <TableRow key={task.id}>
              <TableCell sx={{ pl: 0, minWidth: 260 }}>
                <To to={`/tasks/${task.id}`} sx={{ fontWeight: 600 }}>
                  {task.name}
                </To>
                <Typography variant="body2" color="textSecondary" sx={{ maxWidth: "64ch" }}>
                  <InlineCode text={task.description} />
                </Typography>
              </TableCell>
              <TableCell sx={{ whiteSpace: "nowrap" }}>{words(task.category)}</TableCell>
              <TableCell>
                <Chip size="small" variant="outlined" label={words(task.difficulty)} />
              </TableCell>
              <TableCell sx={{ pr: 0 }}>{task.latest_version}</TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </TableContainer>
  );
}
