import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    // Backend serves /api/v1/*; forward /api unchanged.
    // API_TARGET lets a second dev stack run on other ports (default: local backend on :8000).
    proxy: { "/api": { target: process.env.API_TARGET || "http://localhost:8000" } },
  },
});
