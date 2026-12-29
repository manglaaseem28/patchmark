import {
  Alert,
  Button,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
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
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { type FormEvent, type ReactNode, useState } from "react";
import { api, read, type Schemas } from "../api/client";
import { queries } from "../api/queries";
import { Empty, Loaded, PageHeader, Panel } from "../components/Page";
import { InlineCode, Time } from "../components/Text";
import { number, usd, words } from "../lib/format";

type Model = Schemas["ModelRead"];
type Price = Schemas["PriceRead"];
type Provider = Schemas["ProviderRead"];

export function ModelsPage() {
  const models = useQuery(queries.models());
  const prices = useQuery(queries.prices());
  const providers = useQuery(queries.providers());
  const [dialog, setDialog] = useState<"model" | "price">();
  const close = () => setDialog(undefined);
  const list = providers.data ?? [];
  return (
    <>
      <PageHeader
        title="Models"
        actions={
          <>
            <Button variant="outlined" onClick={() => setDialog("price")} disabled={!list.length}>
              Set a price
            </Button>
            <Button variant="contained" onClick={() => setDialog("model")} disabled={!list.length}>
              Add a model
            </Button>
          </>
        }
      >
        A model with its settings. API keys stay in <code>.env</code> and are never shown here.
      </PageHeader>
      <Loaded query={models} height={400}>
        {(models) => (
          <>
            <Panel title="Real models" description={<KeyState providers={list} />}>
              <ModelTable
                models={models.filter((model) => !model.is_simulated)}
                prices={prices.data ?? []}
                empty="None yet. Add a model to compare it with others."
              />
            </Panel>
            <Panel
              title="Simulated models"
              description="They replay stored patches, so you can try everything without an API key. Several fail on purpose."
            >
              <ModelTable
                models={models.filter((model) => model.is_simulated)}
                prices={prices.data ?? []}
                empty="None. Add them with `make seed`."
              />
            </Panel>
          </>
        )}
      </Loaded>
      <Panel
        title="Prices"
        description="You enter these from the provider's price list. Each run uses the newest price at the time, and earlier costs do not change."
      >
        <Loaded query={prices}>{(prices) => <PriceTable prices={prices} />}</Loaded>
      </Panel>
      {dialog === "model" && <ModelDialog providers={list} onClose={close} />}
      {dialog === "price" && (
        <PriceDialog providers={list} models={models.data ?? []} onClose={close} />
      )}
    </>
  );
}

function KeyState({ providers }: { providers: Provider[] }) {
  return providers
    .filter((provider) => provider.credential_env_var)
    .map((provider) => {
      const state = { true: "key found", false: "no key", null: "not known until the worker runs" };
      return `${provider.display_name}: ${state[`${provider.credential_set}`]}`;
    })
    .join(" · ");
}

type ModelTableProps = { models: Model[]; prices: Price[]; empty: string };

function ModelTable({ models, prices, empty }: ModelTableProps) {
  if (models.length === 0) {
    return (
      <Empty>
        <InlineCode text={empty} />
      </Empty>
    );
  }
  return (
    <TableContainer>
      <Table>
        <TableHead>
          <TableRow>
            <TableCell sx={{ pl: 0 }}>Name</TableCell>
            <TableCell>Settings</TableCell>
            <TableCell>Output limit</TableCell>
            <TableCell sx={{ pr: 0 }}>Price per million tokens</TableCell>
          </TableRow>
        </TableHead>
        <TableBody>
          {models.map((model) => {
            // Newest first.
            const price = prices.find(
              (price) => price.provider === model.provider && price.model === model.model,
            );
            return (
              <TableRow key={model.name}>
                <TableCell sx={{ pl: 0, minWidth: 200 }}>
                  <strong>{model.name}</strong>
                  <Typography variant="body2" color="textSecondary">
                    {model.behaviour ?? `${words(model.provider)}, ${model.model}`}
                  </Typography>
                </TableCell>
                <TableCell>{settingsOf(model) || "Default"}</TableCell>
                <TableCell sx={{ whiteSpace: "nowrap" }}>
                  {number(model.max_output_tokens)} tokens
                </TableCell>
                <TableCell sx={{ pr: 0, whiteSpace: "nowrap" }}>
                  {price
                    ? `${usd(price.input_per_million)} in, ${usd(price.output_per_million)} out`
                    : "not set"}
                </TableCell>
              </TableRow>
            );
          })}
        </TableBody>
      </Table>
    </TableContainer>
  );
}

function settingsOf(model: Model): string {
  const settings = Object.entries(model.provider_settings).map(
    ([name, value]) => `${words(name)}: ${value}`,
  );
  if (model.temperature !== null) settings.push(`Temperature: ${model.temperature}`);
  if (model.system_prompt) settings.push("Own system prompt");
  return settings.join(", ");
}

function PriceTable({ prices }: { prices: Price[] }) {
  if (prices.length === 0) {
    return <Empty>None yet. Without a price, the cost of a run stays unknown.</Empty>;
  }
  return (
    <TableContainer>
      <Table>
        <TableHead>
          <TableRow>
            <TableCell sx={{ pl: 0 }}>Model ID</TableCell>
            <TableCell>Input</TableCell>
            <TableCell>Output</TableCell>
            <TableCell>Source</TableCell>
            <TableCell sx={{ pr: 0 }}>In effect since</TableCell>
          </TableRow>
        </TableHead>
        <TableBody>
          {prices.map((price) => (
            <TableRow key={price.id}>
              <TableCell sx={{ pl: 0 }}>{price.model}</TableCell>
              <TableCell>{usd(price.input_per_million)}</TableCell>
              <TableCell>{usd(price.output_per_million)}</TableCell>
              <TableCell>{price.source_note ?? "–"}</TableCell>
              <TableCell sx={{ pr: 0 }}>
                <Time value={price.effective_from} />
              </TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </TableContainer>
  );
}

// --- dialogs -------------------------------------------------------------------------

type FormDialogProps = {
  title: string;
  submit: string;
  refresh: string;
  save: () => Promise<unknown>;
  onClose: () => void;
  children: ReactNode;
};

function FormDialog({ title, submit, refresh, save, onClose, children }: FormDialogProps) {
  const client = useQueryClient();
  const change = useMutation({
    mutationFn: save,
    onSuccess: async () => {
      await client.invalidateQueries({ queryKey: [refresh] });
      onClose();
    },
  });
  const send = (event: FormEvent) => {
    event.preventDefault();
    change.mutate();
  };
  return (
    <Dialog open onClose={onClose} fullWidth maxWidth="xs" aria-labelledby="dialog-title">
      <form onSubmit={send}>
        <DialogTitle id="dialog-title">{title}</DialogTitle>
        <DialogContent>
          <Stack sx={{ gap: 2.5, pt: 1 }}>
            {children}
            {change.error && <Alert severity="error">{change.error.message}</Alert>}
          </Stack>
        </DialogContent>
        <DialogActions sx={{ px: 3, pb: 2.5 }}>
          <Button onClick={onClose}>Close</Button>
          <Button type="submit" variant="contained" loading={change.isPending}>
            {submit}
          </Button>
        </DialogActions>
      </form>
    </Dialog>
  );
}

type FieldProps = {
  label: string;
  value: string;
  onChange: (value: string) => void;
  options?: [value: string, label: string][];
  help?: string;
  optional?: boolean;
  type?: string;
};

function Field({ label, value, onChange, options, help, optional, type }: FieldProps) {
  return (
    <TextField
      label={label}
      value={value}
      onChange={(event) => onChange(event.target.value)}
      select={Boolean(options)}
      helperText={help}
      required={!optional}
      type={type}
      slotProps={{ htmlInput: type === "number" ? { min: 0, step: "any" } : {} }}
    >
      {options?.map(([option, text]) => (
        <MenuItem key={option} value={option}>
          {text}
        </MenuItem>
      ))}
    </TextField>
  );
}

function ModelDialog({ providers, onClose }: { providers: Provider[]; onClose: () => void }) {
  const real = providers.filter((provider) => !provider.is_simulated);
  const [name, setName] = useState("");
  const [providerName, setProvider] = useState(real[0]?.name ?? "");
  const [model, setModel] = useState("");
  const [limit, setLimit] = useState("");
  const [settings, setSettings] = useState<Record<string, string>>({});
  const provider = real.find((provider) => provider.name === providerName);
  const chosen = Object.fromEntries(Object.entries(settings).filter(([, value]) => value));
  return (
    <FormDialog
      title="Add a model"
      submit="Add model"
      refresh="models"
      onClose={onClose}
      save={() =>
        read(
          api.POST("/api/v1/models", {
            body: {
              name: name || model,
              provider: providerName,
              model,
              provider_settings: chosen,
              ...(limit && { max_output_tokens: Number(limit) }),
            },
          }),
        )
      }
    >
      <Field
        label="Provider"
        value={providerName}
        onChange={(value) => {
          setProvider(value);
          setSettings({});
        }}
        options={real.map((provider) => [provider.name, provider.display_name])}
      />
      <Field
        label="Model ID"
        value={model}
        onChange={setModel}
        help="Exactly as in the provider's documentation."
      />
      <Field
        label="Name"
        value={name}
        onChange={setName}
        optional
        help="Shown in results. The model ID if left empty."
      />
      {Object.entries(provider?.settings ?? {}).map(([setting, values]) => (
        <Field
          key={setting}
          label={words(setting)}
          value={settings[setting] ?? ""}
          onChange={(value) => setSettings({ ...settings, [setting]: value })}
          options={[["", "The provider's default"], ...values.map((v): [string, string] => [v, v])]}
          optional
        />
      ))}
      <Field
        label="Output limit in tokens"
        type="number"
        value={limit}
        onChange={setLimit}
        optional
        help="For one answer, including the model's thinking."
      />
    </FormDialog>
  );
}

type PriceDialogProps = { providers: Provider[]; models: Model[]; onClose: () => void };

function PriceDialog({ providers, models, onClose }: PriceDialogProps) {
  // Several configurations can share a model ID, and with it the price.
  const options = new Map(
    models
      .toSorted((a, b) => Number(a.is_simulated) - Number(b.is_simulated))
      .map((model) => [`${model.provider}/${model.model}`, model]),
  );
  const [key, setKey] = useState([...options.keys()][0] ?? "");
  const [input, setInput] = useState("");
  const [output, setOutput] = useState("");
  const [source, setSource] = useState("");
  const model = options.get(key);
  const provider = providers.find((provider) => provider.name === model?.provider);
  return (
    <FormDialog
      title="Set a price"
      submit="Save price"
      refresh="prices"
      onClose={onClose}
      save={() =>
        read(
          api.POST("/api/v1/prices", {
            body: {
              provider: model?.provider ?? "",
              model: model?.model ?? "",
              input_per_million: input,
              output_per_million: output,
              ...(source && { source_note: source }),
            },
          }),
        )
      }
    >
      <Field
        label="Model"
        value={key}
        onChange={setKey}
        options={[...options].map(([key, model]) => [key, model.model])}
        help={provider?.display_name}
      />
      <Field
        label="Input, USD per million tokens"
        type="number"
        value={input}
        onChange={setInput}
      />
      <Field
        label="Output, USD per million tokens"
        type="number"
        value={output}
        onChange={setOutput}
      />
      <Field
        label="Source"
        value={source}
        onChange={setSource}
        optional
        help="For example a link to the price list and the date."
      />
    </FormDialog>
  );
}
