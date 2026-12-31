import { Alert, Box, Breadcrumbs, Button, Paper, Skeleton, Stack, Typography } from "@mui/material";
import type { UseQueryResult } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { InlineCode, To } from "./Text";

type HeaderProps = {
  title: string;
  /** The pages above this one. */
  parents?: [to: string, label: string][];
  badge?: ReactNode;
  children?: ReactNode;
  actions?: ReactNode;
};

export function PageHeader({ title, parents, badge, children, actions }: HeaderProps) {
  return (
    <Stack
      component="header"
      direction={{ xs: "column", sm: "row" }}
      sx={{ gap: 2, mb: 3, alignItems: { sm: "flex-start" }, justifyContent: "space-between" }}
    >
      <title>{`${title} · Patchmark`}</title>
      <Box sx={{ minWidth: 0 }}>
        {parents && (
          <Breadcrumbs sx={{ mb: 1, fontSize: 13.5 }}>
            {parents.map(([to, label]) => (
              <To key={to} to={to}>
                {label}
              </To>
            ))}
          </Breadcrumbs>
        )}
        <Stack direction="row" sx={{ alignItems: "center", gap: 1.5, flexWrap: "wrap" }}>
          <Typography variant="h1">{title}</Typography>
          {badge}
        </Stack>
        {children && (
          <Typography component="div" color="textSecondary" sx={{ mt: 0.75, maxWidth: "72ch" }}>
            {children}
          </Typography>
        )}
      </Box>
      {actions && (
        <Stack direction="row" sx={{ gap: 1, flex: "none", flexWrap: "wrap" }}>
          {actions}
        </Stack>
      )}
    </Stack>
  );
}

type PanelProps = {
  title: string;
  description?: ReactNode;
  action?: ReactNode;
  children: ReactNode;
};

export function Panel({ title, description, action, children }: PanelProps) {
  return (
    <Paper
      component="section"
      aria-label={title}
      variant="outlined"
      sx={{ p: { xs: 2, sm: 3 }, mb: 3, borderRadius: 1.25 }}
    >
      <Stack
        direction="row"
        sx={{
          flexWrap: { xs: "wrap", sm: "nowrap" },
          justifyContent: "space-between",
          alignItems: "flex-start",
          gap: 2,
          mb: 2,
        }}
      >
        <div>
          <Typography variant="h2">{title}</Typography>
          {description && (
            <Typography variant="body2" color="textSecondary" sx={{ mt: 0.25, maxWidth: "76ch" }}>
              {typeof description === "string" ? <InlineCode text={description} /> : description}
            </Typography>
          )}
        </div>
        {action}
      </Stack>
      {children}
    </Paper>
  );
}

type LoadedProps<T> = {
  query: UseQueryResult<T>;
  height?: number;
  children: (data: T) => ReactNode;
};

/** Shows a query's data, or why there is none. Data that is on screen stays there if a
 * later refresh fails. */
export function Loaded<T>({ query, height = 120, children }: LoadedProps<T>) {
  if (query.data !== undefined) return children(query.data);
  if (query.isError) {
    return (
      <Alert
        severity="error"
        action={
          <Button color="inherit" size="small" onClick={() => query.refetch()}>
            Try again
          </Button>
        }
      >
        <InlineCode text={query.error.message} />
      </Alert>
    );
  }
  return <Skeleton variant="rounded" height={height} aria-label="Loading" />;
}

export function Empty({ children }: { children: ReactNode }) {
  return (
    <Typography color="textSecondary" sx={{ py: 1 }}>
      {children}
    </Typography>
  );
}
