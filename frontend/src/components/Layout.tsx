import DarkModeOutlined from "@mui/icons-material/DarkModeOutlined";
import LightModeOutlined from "@mui/icons-material/LightModeOutlined";
import MenuIcon from "@mui/icons-material/Menu";
import { Alert, Box, Drawer, IconButton, Link, Stack, Tooltip, Typography } from "@mui/material";
import { useColorScheme } from "@mui/material/styles";
import useMediaQuery from "@mui/material/useMediaQuery";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Outlet, Link as RouterLink, useLocation, useMatch } from "react-router";
import { queries } from "../api/queries";
import { InlineCode } from "./Text";

const PAGES = [
  ["/", "Overview"],
  ["/benchmarks", "Benchmarks"],
  ["/compare", "Blind comparison"],
  ["/tasks", "Tasks"],
  ["/models", "Models"],
  ["/system", "System"],
] as const;
const WIDTH = 216;

export function Layout() {
  const [open, setOpen] = useState(false);
  const close = () => setOpen(false);
  // Two solutions next to each other need more room than anything else.
  const wide = useMatch("/compare/:id") !== null;
  return (
    <Box sx={{ display: "flex", flexDirection: { xs: "column", md: "row" }, minHeight: "100vh" }}>
      <Link
        href="#main"
        sx={{ position: "absolute", left: -9999, "&:focus": { left: 16, top: 16, zIndex: 2000 } }}
      >
        Skip to the content
      </Link>
      <Stack
        component="header"
        direction="row"
        sx={{
          display: { xs: "flex", md: "none" },
          alignItems: "center",
          gap: 1,
          px: 1,
          py: 1,
          borderBottom: 1,
          borderColor: "divider",
          bgcolor: "background.paper",
        }}
      >
        <IconButton aria-label="Open the menu" onClick={() => setOpen(true)}>
          <MenuIcon />
        </IconButton>
        <Brand />
      </Stack>
      <Drawer open={open} onClose={close} sx={{ display: { md: "none" } }}>
        <Navigation onNavigate={close} />
      </Drawer>
      <Box
        sx={{
          display: { xs: "none", md: "block" },
          flex: "none",
          borderRight: 1,
          borderColor: "divider",
          bgcolor: "background.paper",
        }}
      >
        <Box sx={{ position: "sticky", top: 0 }}>
          <Navigation />
        </Box>
      </Box>
      <Box component="main" id="main" sx={{ flex: 1, minWidth: 0 }}>
        <Box
          sx={{
            maxWidth: wide ? 1760 : 1120,
            mx: "auto",
            px: { xs: 2, sm: 4 },
            py: { xs: 3, sm: 5 },
          }}
        >
          <WorkerWarning />
          <Outlet />
        </Box>
      </Box>
    </Box>
  );
}

function Brand() {
  return (
    <Stack
      component={RouterLink}
      to="/"
      direction="row"
      sx={{ alignItems: "center", gap: 1.25, color: "text.primary", textDecoration: "none" }}
    >
      <img src="/logo.svg" alt="" width={24} height={24} />
      <Typography component="span" sx={{ fontWeight: 700, letterSpacing: "-0.01em" }}>
        Patchmark
      </Typography>
    </Stack>
  );
}

/** The menu entry that an address belongs to. Runs are part of a benchmark. */
function sectionOf(path: string): string {
  const section = `/${path.split("/")[1] ?? ""}`;
  return section === "/runs" ? "/benchmarks" : section;
}

function Navigation({ onNavigate }: { onNavigate?: () => void }) {
  const { pathname } = useLocation();
  return (
    <Stack sx={{ width: WIDTH, height: "100vh", px: 1.5, py: 2.5 }}>
      <Box sx={{ px: 1.5, mb: 3 }}>
        <Brand />
      </Box>
      <Stack component="nav" aria-label="Pages" sx={{ gap: 0.25 }}>
        {PAGES.map(([to, label]) => (
          <Box
            key={to}
            component={RouterLink}
            to={to}
            aria-current={sectionOf(pathname) === to ? "page" : undefined}
            onClick={onNavigate}
            sx={{
              px: 1.5,
              py: 0.9,
              borderRadius: 1,
              fontSize: 14.5,
              color: "text.secondary",
              textDecoration: "none",
              "&:hover": { bgcolor: "action.hover" },
              "&[aria-current]": {
                bgcolor: "action.selected",
                color: "text.primary",
                fontWeight: 600,
              },
            }}
          >
            {label}
          </Box>
        ))}
      </Stack>
      <Stack direction="row" sx={{ mt: "auto", alignItems: "center", pl: 1.5 }}>
        <WorkerState />
        <ThemeSwitch />
      </Stack>
    </Stack>
  );
}

function WorkerState() {
  const { data, isError } = useQuery(queries.status());
  if (!data && !isError) return <Box sx={{ flex: 1 }} />;
  const running = !isError && data?.worker.running === true && data.queue_reachable;
  const busy = data?.activity.active_runs ?? 0;
  const label = running ? (busy ? `Working on ${busy}` : "Worker ready") : "Not running";
  return (
    <Stack direction="row" sx={{ flex: 1, alignItems: "center", gap: 1 }}>
      <Box
        sx={{
          width: 8,
          height: 8,
          borderRadius: "50%",
          bgcolor: running ? "data.passed" : "data.failed",
        }}
      />
      <Link component={RouterLink} to="/system" variant="body2" color="textSecondary">
        {label}
      </Link>
    </Stack>
  );
}

function ThemeSwitch() {
  const { mode, setMode } = useColorScheme();
  const systemIsDark = useMediaQuery("(prefers-color-scheme: dark)");
  const dark = mode === "dark" || (mode === "system" && systemIsDark);
  const label = dark ? "Use light colours" : "Use dark colours";
  return (
    <Tooltip title={label}>
      <IconButton size="small" aria-label={label} onClick={() => setMode(dark ? "light" : "dark")}>
        {dark ? <LightModeOutlined fontSize="small" /> : <DarkModeOutlined fontSize="small" />}
      </IconButton>
    </Tooltip>
  );
}

/** Without the worker a benchmark waits silently, so say it on every page. */
function WorkerWarning() {
  const { data, error } = useQuery(queries.status());
  let problem: string | undefined;
  if (error) problem = error.message;
  else if (data && !data.queue_reachable)
    problem = "The queue does not answer, so no benchmark can run. Start it with `make infra`.";
  else if (data && !data.worker.running)
    problem = "The worker is not running, so benchmarks wait. Start it with `make start`.";
  if (!problem) return null;
  return (
    <Alert severity="warning" sx={{ mb: 3 }}>
      <InlineCode text={problem} />
    </Alert>
  );
}
