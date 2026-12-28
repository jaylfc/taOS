// Standalone vite config for the window-frame harness (tsk-ujycpe). Serves
// frame-harness/index.html with the real Window component over a wallpaper so
// Playwright can drive it. Kept separate from the app's vite.config.ts so the
// service-worker, excalidraw and version plugins (which need the backend build)
// stay out of the harness. Run from the desktop/ directory:
//   npx vite --config frame-harness/vite.config.ts --port 5199
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";
import path from "path";

// This config lives in desktop/frame-harness/, so the desktop root is one level
// up. __dirname here is desktop/frame-harness.
const DESKTOP = path.resolve(__dirname, "..");

export default defineConfig({
  plugins: [react(), tailwindcss()],
  base: "./",
  resolve: {
    alias: { "@": path.resolve(DESKTOP, "src") },
  },
  server: {
    fs: { allow: [DESKTOP] },
  },
  build: {
    outDir: path.resolve(DESKTOP, "frame-harness-dist"),
    emptyOutDir: true,
  },
});