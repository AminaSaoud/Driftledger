import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";

// En développement, /api est relayé vers l'API FastAPI (uvicorn, port 8001 par
// défaut ; DRIFTLEDGER_API_URL pour en changer) : le navigateur ne parle qu'à
// une seule origine, sans configuration CORS.
const API_URL = process.env.DRIFTLEDGER_API_URL ?? "http://127.0.0.1:8001";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    port: 5173,
    strictPort: true,
    proxy: {
      "/api": { target: API_URL, changeOrigin: true },
    },
  },
});
