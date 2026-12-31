import { Alert, Box, Link, type LinkProps, Typography } from "@mui/material";
import { Fragment } from "react";
import { Link as RouterLink } from "react-router";
import { ago, date, unwrap } from "../lib/format";

/** Shows `quoted` words as code. */
export function InlineCode({ text }: { text: string }) {
  const parts = text.split("`");
  if (parts.length % 2 === 0) return text; // A backtick without a partner.
  return parts.map((part, index) =>
    // The parts never change their order.
    // biome-ignore lint/suspicious/noArrayIndexKey: see above
    index % 2 ? <code key={index}>{part}</code> : <Fragment key={index}>{part}</Fragment>,
  );
}

export function To({ to, sx, ...props }: { to: string } & LinkProps) {
  return (
    <Link
      component={RouterLink}
      to={to}
      color="inherit"
      {...props}
      sx={[
        { textDecorationColor: "var(--mui-palette-data-axis)", textUnderlineOffset: 3 },
        ...(Array.isArray(sx) ? sx : [sx]),
      ]}
    />
  );
}

export function Time({ value }: { value: string }) {
  return (
    <time dateTime={value} title={date(value)}>
      {ago(value)}
    </time>
  );
}

export function SimulatedNotice({ all }: { all: boolean }) {
  return (
    <Alert
      icon={false}
      severity="warning"
      sx={{ mb: 3, bgcolor: "data.notice", color: "text.primary" }}
    >
      <strong>
        {all ? "These results are simulated." : "Some of these results are simulated."}
      </strong>{" "}
      Simulated models replay stored patches. They show how Patchmark works, not how a real model
      performs. Some fail on purpose, to show that the hidden tests catch a wrong fix.
    </Alert>
  );
}

/** A part of a task, as its author wrote it. */
export function Statement({ title, text }: { title: string; text: string }) {
  return (
    <Box>
      <Typography variant="h3">{title}</Typography>
      <Typography sx={{ whiteSpace: "pre-line", maxWidth: "76ch" }}>
        <InlineCode text={unwrap(text.trim())} />
      </Typography>
    </Box>
  );
}

/** A label next to a value, for facts that need no table. */
export function Facts({ items }: { items: [label: string, value: React.ReactNode][] }) {
  return (
    <Box
      component="dl"
      sx={{
        display: "grid",
        gridTemplateColumns: "repeat(auto-fit, minmax(120px, 1fr))",
        gap: 2,
        m: 0,
      }}
    >
      {items.map(([label, value]) => (
        <div key={label}>
          <Box component="dt" sx={{ fontSize: 13, color: "text.secondary" }}>
            {label}
          </Box>
          <Box
            component="dd"
            sx={{ m: 0, fontSize: 18, fontWeight: 600, overflowWrap: "anywhere" }}
          >
            {value}
          </Box>
        </div>
      ))}
    </Box>
  );
}
