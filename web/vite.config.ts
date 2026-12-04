import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

/**
 * Two build targets, one source tree.
 *
 * `vite build` emits a hashed, module-split bundle into `dist/` and is what a real deployment
 * serves. `npm run build:single` emits the classic single-file IIFE that `web/index.html`
 * points at, because `web/static_server.py` deliberately serves plain files with no bundler at
 * runtime. Keeping both means the app the tests exercise and the app a deployment serves are
 * built from the identical source.
 */
export default defineConfig({
  plugins: [react()],
  // The static server proxies /api/* on the same origin, so no dev proxy rewrite is needed
  // for production. `vite dev` needs the same behaviour, hence the proxy below.
  server: {
    host: "0.0.0.0",
    port: 5173,
    proxy: {
      "/api": { target: "http://127.0.0.1:8001", changeOrigin: true },
    },
  },
  build: {
    outDir: "dist",
    emptyOutDir: false,
    manifest: true,
    rollupOptions: {
      input: "src/main.tsx",
      output: {
        entryFileNames: "assets/app-[hash].js",
        chunkFileNames: "assets/[name]-[hash].js",
        assetFileNames: "assets/[name]-[hash][extname]",
      },
    },
  },
});
