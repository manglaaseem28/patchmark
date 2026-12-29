import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

export default defineConfig({
  plugins: [react()],
  server: {
    host: "127.0.0.1",
    port: 5173,
    strictPort: true,
    proxy: { "^/(api|health|ready)": "http://127.0.0.1:8000" },
  },
  // One bundle: it is loaded from this machine, so splitting would gain nothing.
  build: { chunkSizeWarningLimit: 1200 },
  test: { environment: "jsdom", setupFiles: ["src/test/setup.ts"] },
});
