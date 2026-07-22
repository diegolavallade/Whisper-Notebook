import { defineConfig } from "vite";

// Vite solo sirve/compila la SPA. En desarrollo, /api se delega al host Python.
export default defineConfig({
  base: "./",
  server: {
    port: 5173,
    strictPort: false,
    proxy: {
      "/api": "http://127.0.0.1:8765",
    },
  },
  build: {
    // ES2022 coincide con los navegadores de escritorio soportados por la app.
    target: "es2022",
    sourcemap: false,
  },
});
