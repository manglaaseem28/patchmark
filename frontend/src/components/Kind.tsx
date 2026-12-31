import { ToggleButton, ToggleButtonGroup } from "@mui/material";
import { useState } from "react";

/** Real and simulated models are never shown together. Real ones come first; the choice
 * appears only if there are both. */
export function useKind<T extends { is_simulated: boolean }>(models: T[]) {
  const [chosen, setChosen] = useState<boolean>();
  const [real, pretend] = [
    models.filter((model) => !model.is_simulated),
    models.filter((model) => model.is_simulated),
  ];
  const simulated = chosen ?? real.length === 0;
  const choice = real.length > 0 && pretend.length > 0 && (
    <ToggleButtonGroup
      exclusive
      size="small"
      aria-label="Which models to show"
      value={simulated}
      onChange={(_, value: boolean | null) => value !== null && setChosen(value)}
    >
      <ToggleButton value={false}>Real</ToggleButton>
      <ToggleButton value={true}>Simulated</ToggleButton>
    </ToggleButtonGroup>
  );
  return { simulated, shown: simulated ? pretend : real, choice };
}
