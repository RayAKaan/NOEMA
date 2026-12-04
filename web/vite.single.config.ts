import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

/**
 * Single-file build: one classic-script IIFE plus one stylesheet, emitted to `dist/` under
 * stable names. This is what `web/index.html` loads and what `web/static_server.py` serves,
 * so no bundler or module loader is needed at runtime.
 */
export default defineConfig({
  plugins: [react()],
  // Vite does not define process.env.NODE_ENV in library mode, so React ships *both* builds.
  // That was the 540 kB bundle. Defining it here keeps only the production runtime.
  define: { "process.env.NODE_ENV": JSON.stringify("production") },
  build: {
    outDir: "dist",
    emptyOutDir: false,
    minify: "esbuild",
    lib: {
      entry: "src/main.tsx",
      name: "NOEMA",
      formats: ["iife"],
      fileName: () => "noema.js",
    },
    rollupOptions: {
      output: {
        extend: true,
        // `index.html` points at exactly these two names, so they must not be content-hashed.
        assetFileNames: (info) =>
          (info.name ?? "").endsWith(".css") ? "noema.css" : "assets/[name][extname]",
      },
    },
  },
});
