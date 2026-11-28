import react from "@vitejs/plugin-react";
import { defineConfig, loadEnv } from "vite";

const backend = "http://127.0.0.1:8000";

export default defineConfig(({ mode }) => ({
  base: loadEnv(mode, ".", "").VITE_BASE_PATH || "/",
  plugins: [react()],
  server: {
    proxy: {
      "/api": backend,
      "/health": backend,
    },
  },
}));
