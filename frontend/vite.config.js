import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    // Backend serves /api/v1/*; forward /api unchanged.
    proxy: { "/api": { target: "http://localhost:8000" } },
  },
});
