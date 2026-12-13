import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// Dev: proxy the API (and the /admin/live WebSocket) to a local backend, e.g.
//   FOCUSTAG_COOKIE_SECURE=0 uvicorn app.main:app --port 8000
// Prod: `npm run build` writes dist/, which the Pi backend serves from the same origin.
const target = process.env.FOCUSTAG_API ?? "http://127.0.0.1:8000";

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      "/api": { target, changeOrigin: true, ws: true, secure: false },
    },
  },
  build: { outDir: "dist", sourcemap: false, chunkSizeWarningLimit: 800 },
});
