import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// The mock store is its own site. It reaches Motive only through the snippet
// script tag in index.html, whose host and store key are filled in here:
//   MOTIVE_HOST       where Motive serves snippet.js (default http://127.0.0.1:8000)
//   MOTIVE_STORE_KEY  this store's key (default "mock"; real API keys arrive in Sprint 3)
const MOTIVE_HOST = process.env.MOTIVE_HOST || "http://127.0.0.1:8000";
const MOTIVE_STORE_KEY = process.env.MOTIVE_STORE_KEY || "mock";

function motiveSnippetTag() {
  return {
    name: "motive-snippet-tag",
    transformIndexHtml(html) {
      return html
        .replaceAll("%MOTIVE_HOST%", MOTIVE_HOST)
        .replaceAll("%MOTIVE_STORE_KEY%", MOTIVE_STORE_KEY);
    },
  };
}

export default defineConfig({
  plugins: [react(), motiveSnippetTag()],
  base: "./",
  build: {
    outDir: "dist",
    emptyOutDir: true,
  },
  server: {
    port: 5174,
  },
});
