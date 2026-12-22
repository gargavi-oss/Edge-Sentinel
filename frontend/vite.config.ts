import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// Set this when the API runs on another port.
const api = process.env.EDGESENTINEL_API ?? "http://127.0.0.1:8000";

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    // Same origin in development and production, so the API needs no CORS.
    proxy: { "/api": api },
  },
});
