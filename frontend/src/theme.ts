import { createTheme } from "@mui/material/styles";

/** Colours that carry meaning. Blue and red are used for results only, so buttons and
 * navigation stay neutral. The pair is distinguishable with colour blindness. */
type DataColors = {
  passed: string;
  range: string;
  failed: string;
  excluded: string;
  grid: string;
  axis: string;
  added: string;
  removed: string;
  notice: string;
  code: string;
};

declare module "@mui/material/styles" {
  interface Palette {
    data: DataColors;
  }
  interface PaletteOptions {
    data?: DataColors;
  }
}

const FONT = 'system-ui, -apple-system, "Segoe UI", Roboto, sans-serif';
export const MONO = "ui-monospace, SFMono-Regular, Menlo, Consolas, monospace";

export const theme = createTheme({
  cssVariables: { colorSchemeSelector: "data-theme" },
  colorSchemes: {
    light: {
      palette: {
        primary: { main: "#191919", contrastText: "#ffffff" },
        error: { main: "#c22f30" },
        background: { default: "#f7f7f6", paper: "#ffffff" },
        text: { primary: "#191919", secondary: "#636363" },
        divider: "#e4e4e2",
        data: {
          passed: "#257de0",
          range: "#84b9f3",
          failed: "#dc3c3d",
          excluded: "#767676",
          grid: "#e7e7e7",
          axis: "#c2c2c2",
          added: "#e4f6e6",
          removed: "#fce8e8",
          notice: "#fff4d9",
          code: "#f7f7f6",
        },
      },
    },
    dark: {
      palette: {
        primary: { main: "#efefef", contrastText: "#191919" },
        error: { main: "#f07372" },
        background: { default: "#0e0e0e", paper: "#191919" },
        text: { primary: "#efefef", secondary: "#a3a3a3" },
        divider: "#303030",
        data: {
          passed: "#338ced",
          range: "#1757ac",
          failed: "#dc3c3d",
          excluded: "#767676",
          grid: "#303030",
          axis: "#474747",
          added: "#12331a",
          removed: "#3d1b1c",
          notice: "#362a0d",
          code: "#111111",
        },
      },
    },
  },
  shape: { borderRadius: 8 },
  typography: {
    fontFamily: FONT,
    h1: { fontSize: 28, fontWeight: 700, lineHeight: 1.2, letterSpacing: "-0.02em" },
    h2: { fontSize: 17, fontWeight: 650, lineHeight: 1.35, letterSpacing: "-0.005em" },
    h3: { fontSize: 15, fontWeight: 600, lineHeight: 1.4 },
    body1: { fontSize: 15, lineHeight: 1.55 },
    body2: { fontSize: 13.5, lineHeight: 1.5 },
    button: { textTransform: "none", fontWeight: 600, fontSize: 14 },
  },
  components: {
    MuiCssBaseline: {
      styleOverrides: {
        "code, pre": { fontFamily: MONO },
        code: { fontSize: "0.92em" },
        ":focus-visible": { outline: "2px solid var(--mui-palette-data-passed)", outlineOffset: 2 },
      },
    },
    MuiButton: { defaultProps: { disableElevation: true } },
    MuiPaper: { styleOverrides: { root: { backgroundImage: "none" } } },
    MuiTooltip: {
      styleOverrides: {
        tooltip: ({ theme }) => ({
          backgroundColor: theme.vars?.palette.text.primary,
          color: theme.vars?.palette.background.paper,
          fontSize: 13,
          fontWeight: 400,
          lineHeight: 1.45,
          padding: "8px 12px",
          whiteSpace: "pre-line",
        }),
      },
    },
    MuiTableCell: {
      styleOverrides: {
        root: ({ theme }) => ({ fontSize: 14, borderColor: theme.vars?.palette.divider }),
        head: { fontWeight: 600, paddingTop: 4, paddingBottom: 10, whiteSpace: "nowrap" },
      },
    },
    MuiTableRow: { styleOverrides: { root: { "tbody > &:last-child > *": { border: 0 } } } },
    MuiTab: { styleOverrides: { root: { minHeight: 44, minWidth: 0, paddingInline: 14 } } },
  },
});
