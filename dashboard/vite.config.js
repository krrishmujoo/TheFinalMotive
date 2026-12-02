import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// The owner dashboard is its own site, separate from the shopper page
// (frontend/) and the mock store (store/). In development, /analytics and
// /stores are forwarded to the backend, so the backend's CORS settings stay as they are:
//   MOTIVE_API_URL  where the Motive backend runs (default http://127.0.0.1:8000)
// A production build calls VITE_MOTIVE_API + the path (empty: same origin).
const MOTIVE_API_URL = process.env.MOTIVE_API_URL || "http://127.0.0.1:8000";

// Forward a path to the backend. Answer 502 (bad gateway) when the backend
// isn't running, so the dashboard can say Motive can't be reached.
function backend() {
  return {
    target: MOTIVE_API_URL,
    changeOrigin: true,
    configure(proxy) {
      proxy.on("error", (_err, _req, res) => {
        if (res && !res.headersSent && typeof res.writeHead === "function") {
          res.writeHead(502, { "Content-Type": "application/json" });
          res.end(JSON.stringify({ detail: "Motive backend is not reachable." }));
        }
      });
    },
  };
}

export default defineConfig({
  plugins: [react()],
  base: "./",
  build: {
    outDir: "dist",
    emptyOutDir: true,
  },
  server: {
    port: 5175,
    proxy: {
      "/analytics": backend(),
      "/stores": backend(),
    },
  },
});
