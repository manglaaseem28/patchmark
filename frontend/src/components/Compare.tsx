import { Alert } from "@mui/material";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router";
import { ApiError, api, read } from "../api/client";
import { queries } from "../api/queries";

/** Opens the next pair to judge. With a benchmark, only its solutions are used. Pass the
 * comparison that is being skipped, so that it does not come back at once. */
export function useCompare(benchmarkId?: string | null) {
  const navigate = useNavigate();
  const client = useQueryClient();
  return useMutation({
    mutationFn: (skip: string | undefined) =>
      read(
        api.POST("/api/v1/comparisons", {
          body: { ...(benchmarkId && { benchmark_id: benchmarkId }), ...(skip && { skip }) },
        }),
      ),
    onSuccess: (comparison) => {
      client.setQueryData(queries.comparison(comparison.id).queryKey, comparison);
      navigate(`/compare/${comparison.id}${benchmarkId ? `?benchmark=${benchmarkId}` : ""}`);
      window.scrollTo(0, 0);
    },
  });
}

export function CompareError({ error }: { error: Error | null }) {
  if (!error) return null;
  // Having judged everything is not a fault.
  const done = error instanceof ApiError && error.status === 409;
  return (
    <Alert severity={done ? "info" : "error"} sx={{ mb: 3 }}>
      {error.message}
    </Alert>
  );
}
