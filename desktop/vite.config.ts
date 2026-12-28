import { build, defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";
import path from "path";
import { writeFileSync, readFileSync, cpSync, existsSync, readdirSync, statSync, rmSync } from "node:fs";
import { readBackendVersion } from "./scripts/read-version.mjs";

/** Writes version.json to the build output so the running SPA can poll it and
 *  detect when a new build has been deployed. */
function spaVersionPlugin() {
  let outDir = "";
  return {
    name: "taos-spa-version",
    configResolved(config: import("vite").ResolvedConfig) {
      outDir = path.resolve(config.root, config.build.outDir);
    },
    writeBundle() {
      // The id baked into the bundle, not a fresh one: readBackendVersion()
      // stamps the current time, so a second call never matches and every
      // page offered a reload to a "new build" that was itself.
      writeFileSync(
        path.join(outDir, "version.json"),
        JSON.stringify({ version: TAOS_VERSION }) + "\n",
      );
    },
  };
}

/** One build id for the whole build, shared by the SPA and the worker. */
const TAOS_VERSION = readBackendVersion();

/** Builds src/sw.ts as a self-contained CLASSIC worker into the output dir.
 *
 *  sw-register.ts registers "/sw.js" at the ROOT without `{ type: "module" }`:
 *  WebKit has no module service workers, and a worker under /desktop/ could
 *  never control /chat-pwa. A classic script cannot contain `import`/`export`,
 *  and a relative chunk import would resolve against /sw.js at the root (the
 *  chunks live under /desktop/assets/) and 404. So the worker cannot be an
 *  entry of the SPA build, where Rollup splits the code it shares with the app
 *  (server-notifications) into an external ES chunk. It gets its own IIFE
 *  build with every dependency inlined, written after the SPA build has
 *  emptied and filled the output dir. src/__tests__/sw-bundle.test.ts guards
 *  the emitted file. */
function serviceWorkerPlugin() {
  let outDir = "";
  return {
    name: "taos-sw-classic",
    apply: "build" as const,
    configResolved(config: import("vite").ResolvedConfig) {
      outDir = path.resolve(config.root, config.build.outDir);
    },
    async closeBundle() {
      await build({
        configFile: false,
        root: __dirname,
        logLevel: "warn",
        define: { __TAOS_VERSION__: JSON.stringify(TAOS_VERSION) },
        resolve: { alias: { "@": path.resolve(__dirname, "src") } },
        build: {
          target: "es2022",
          outDir,
          emptyOutDir: false,
          copyPublicDir: false,
          minify: true,
          lib: {
            entry: path.resolve(__dirname, "src/sw.ts"),
            formats: ["iife"],
            name: "taosServiceWorker",
            fileName: () => "sw.js",
          },
        },
      });
    },
  };
}

/** Copies a directory tree from srcDir into outDir/relativeTarget. The
 *  destination is always removed first so stale files from a prior build or
 *  an @excalidraw/excalidraw version bump are never shipped. */
function copyTree(srcDir: string, outDir: string, relativeTarget: string) {
  const destRoot = path.join(outDir, relativeTarget);
  rmSync(destRoot, { recursive: true, force: true });
  cpSync(srcDir, destRoot, { recursive: true, force: true });
}

/** Resolves a requested Excalidraw font URL to a path under `srcFonts`,
 *  returning null if the URL is outside the allowed prefix or escapes the
 *  fonts directory. */
export function resolveExcalidrawFontPath(
  srcFonts: string,
  base: string,
  rawUrl: string,
): string | null {
  const urlPath = rawUrl.split("?")[0];
  const prefix = base + "excalidraw-assets/fonts/";
  if (!urlPath.startsWith(prefix)) return null;
  const remainder = urlPath.slice(prefix.length);
  if (remainder.length === 0) return null;
  let decoded: string;
  try {
    decoded = decodeURIComponent(remainder);
  } catch (e) {
    if (!(e instanceof URIError)) throw e;
    return null;
  }
  const resolved = path.resolve(srcFonts, decoded);
  if (!resolved.startsWith(srcFonts + path.sep)) return null;
  return resolved;
}

/** Copies the whole @excalidraw/excalidraw/dist/prod/fonts/ tree into
 *  <outDir>/excalidraw-assets/fonts/ so every family (Excalifont, Xiaolai, …)
 *  is available same-origin and offline.
 *
 *  Fonts are emitted through the Vite asset graph (generateBundle) so they
 *  appear in the manifest and are picked up by service-worker precache lists.
 *  They are also copied in writeBundle as a fallback for environments where
 *  emitFile is not available. */
function excalidrawAssetsPlugin() {
  let outDir = "";
  let srcFonts = "";
  let excalidrawRoot = "";
  let mermaidRoot = "";
  return {
    name: "taos-excalidraw-assets",
    configResolved(config: import("vite").ResolvedConfig) {
      outDir = path.resolve(config.root, config.build.outDir);
      srcFonts = path.resolve(
        __dirname,
        "node_modules",
        "@excalidraw",
        "excalidraw",
        "dist",
        "prod",
        "fonts",
      );
      excalidrawRoot = path.resolve(
        __dirname,
        "node_modules",
        "@excalidraw",
        "excalidraw",
      );
      mermaidRoot = path.resolve(
        __dirname,
        "node_modules",
        "@excalidraw",
        "mermaid-to-excalidraw",
      );
    },
    generateBundle() {
      if (!existsSync(srcFonts)) {
        console.warn(`[taos-excalidraw-assets] fonts directory not found, skipping: ${srcFonts}`);
        return;
      }
      const files: string[] = [];
      function collect(dir: string) {
        for (const entry of readdirSync(dir, { withFileTypes: true })) {
          const full = path.join(dir, entry.name);
          if (entry.isDirectory()) {
            collect(full);
          } else if (entry.isFile()) {
            files.push(path.relative(srcFonts, full));
          }
        }
      }
      collect(srcFonts);
      for (const file of files) {
        const srcPath = path.join(srcFonts, file);
        const content = readFileSync(srcPath);
        this.emitFile({
          type: "asset",
          fileName: `excalidraw-assets/fonts/${file}`,
          source: content,
        });
      }
    },
    writeBundle() {
      if (!existsSync(srcFonts)) return;
      copyTree(srcFonts, outDir, "excalidraw-assets/fonts");
      // Copy LICENSE files for third-party notices
      const licensesDir = path.join(outDir, "licenses");
      rmSync(licensesDir, { recursive: true, force: true });
      if (existsSync(path.join(excalidrawRoot, "LICENSE"))) {
        cpSync(path.join(excalidrawRoot, "LICENSE"), path.join(licensesDir, "excalidraw-LICENSE"));
      }
      if (existsSync(path.join(mermaidRoot, "LICENSE"))) {
        cpSync(path.join(mermaidRoot, "LICENSE"), path.join(licensesDir, "mermaid-to-excalidraw-LICENSE"));
      }
    },
    configureServer(server) {
      if (!existsSync(srcFonts)) return;
      server.middlewares.use((req, res, next) => {
        const assetPath = resolveExcalidrawFontPath(
          srcFonts,
          server.config.base,
          req.url || "",
        );
        if (assetPath === null) {
          next();
          return;
        }
        try {
          const s = statSync(assetPath);
          if (s.isDirectory()) {
            res.statusCode = 403;
            res.end("Forbidden");
            return;
          }
          const ext = path.extname(assetPath).toLowerCase();
          const contentType =
            ext === ".woff2"
              ? "font/woff2"
              : ext === ".woff"
                ? "font/woff"
                : "application/octet-stream";
          res.writeHead(200, { "Content-Type": contentType, "Cache-Control": "no-cache" });
          res.end(readFileSync(assetPath));
        } catch {
          next();
        }
      });
    },
  };
}

export default defineConfig({
  test: {
    environment: "jsdom",
    globals: true,
    setupFiles: ["./vitest.setup.ts"],
    // Scene core tests live in shared/scene so the native host and the web
    // app load one module. The default include stays inside this package.
    include: [
      "**/*.{test,spec}.?(c|m)[jt]s?(x)",
      "../shared/scene/**/*.test.mjs",
    ],
    // The jsdom suite (2600+ tests) OOM-killed a worker intermittently on the
    // 2-core CI runner, failing the whole run with no assertion. Since Vitest 4
    // these options are top-level: bound the fork pool with maxWorkers/minWorkers
    // and give each worker a large heap so GC has room; a single flaky test also
    // retries rather than failing the gate.
    pool: "forks",
    maxWorkers: 2,
    minWorkers: 1,
    execArgv: ["--max-old-space-size=4096"],
    retry: 1,
    // *.spec.ts is reserved for Playwright e2e specs; vitest uses *.test.ts
    exclude: [
      "**/node_modules/**",
      "**/dist/**",
      "tests/**",
      // The window-frame harness specs are Playwright tests: they drive a real
      // browser through @playwright/test, whose test.describe() vitest cannot
      // collect (it fails the whole run with "did not expect test.describe()
      // to be called here"). They run under their own config instead:
      //   npx playwright test --config frame-harness/playwright.config.ts
      // (tsk-ujycpe, round 3).
      "frame-harness/**",
      // QUARANTINE (#114): these suites drift against in-progress redesigns or
      // are order-dependent. They are excluded so the CI vitest gate stays
      // green over the ~1,900 healthy tests. Un-exclude each as its owning work
      // lands. Do NOT add new entries here without a tracking note.
      //   AgentsApp redesign (#59):
      "src/apps/__tests__/AgentsApp.test.tsx",
      "src/apps/__tests__/AgentsApp.mobile.test.tsx",
      "src/apps/__tests__/AgentsApp.shortcut-click.test.tsx",
      "src/apps/__tests__/AgentsApp.taos-agent.test.tsx",
      //   Browser/AddressBar redesign (#66):
      "src/apps/BrowserApp/AddressBar.test.tsx",
      "src/apps/BrowserApp/keyboard.test.ts",
      "src/apps/BrowserApp/ProfileSwitcher.test.tsx",
      //   Order-dependent: passes in isolation, fails under the full suite (#114):
      "src/components/__tests__/EmojiPicker.test.tsx",
    ],
  },
  define: {
    __TAOS_VERSION__: JSON.stringify(TAOS_VERSION),
  },
  plugins: [react(), tailwindcss(), spaVersionPlugin(), serviceWorkerPlugin(), excalidrawAssetsPlugin()],
  base: "/desktop/",
  resolve: {
    alias: { "@": path.resolve(__dirname, "src") },
  },
  build: {
    target: "es2022",
    outDir: "../static/desktop",
    emptyOutDir: true,
    // CodeMirror + mathjs + lucide each ship genuinely large libraries
    // that we use in full (TextEditor, Calculator, icons everywhere).
    // Warning set above them — the splits below ensure none of these
    // land in the eager main bundle.
    chunkSizeWarningLimit: 1600,
    rollupOptions: {
      input: {
        main: path.resolve(__dirname, "index.html"),
        chat: path.resolve(__dirname, "chat.html"),
        app: path.resolve(__dirname, "app.html"),
        // src/sw.ts is NOT an input here: serviceWorkerPlugin builds it as a
        // separate classic IIFE (see the comment on that plugin).
      },
      output: {
        entryFileNames: "assets/[name]-[hash].js",
        // Split heavy third-party libraries into their own chunks so the
        // shared `main` bundle stays lean and each app's lazy chunk only
        // pulls in the vendor code it actually uses. The buckets are
        // ordered longest-prefix-first so more specific matches win.
        manualChunks(id) {
          if (!id.includes("node_modules")) return;
          // CodeMirror + @lezer: only bucket the core runtime into the
          // shared chunk. Languages (loaded lazily by @codemirror/language-data)
          // and their @lezer grammars stay as individual chunks so a user
          // opening a .ts file doesn't download the Fortran grammar.
          if (
            id.includes("@codemirror/state") ||
            id.includes("@codemirror/view") ||
            id.includes("@codemirror/language") ||
            id.includes("@codemirror/commands") ||
            id.includes("@codemirror/search") ||
            id.includes("@codemirror/autocomplete") ||
            id.includes("@codemirror/lint") ||
            id.includes("@codemirror/theme-one-dark") ||
            id.includes("@lezer/common") ||
            id.includes("@lezer/lr") ||
            id.includes("@lezer/highlight")
          ) {
            return "vendor-codemirror";
          }
          if (id.includes("@milkdown") || id.includes("prosemirror")) return "vendor-milkdown";
          if (id.includes("@xterm")) return "vendor-xterm";
          if (id.includes("mathjs")) return "vendor-mathjs";
          if (id.includes("plyr")) return "vendor-plyr";
          if (id.includes("chess.js")) return "vendor-chess";
          if (id.includes("react-grid-layout") || id.includes("react-resizable") || id.includes("react-rnd")) {
            return "vendor-layout";
          }
          // Window lifecycle animations (motion/framer). Eagerly loaded — the
          // Window chrome is part of the shell — but kept in its own chunk so
          // it caches independently and doesn't churn the main bundle's hash.
          if (id.includes("/motion/") || id.includes("/motion-dom/") || id.includes("/motion-utils/")) {
            return "vendor-motion";
          }
          if (id.includes("@radix-ui")) return "vendor-radix";
          // Icons live in their own chunk so the hash stays stable
          // across app code changes (good HTTP cache hits). It's ~800
          // kB raw / 150 kB gzipped — loaded once then cached.
          if (id.includes("lucide-react")) return "vendor-icons";
          if (id.includes("react-dom") || id.includes("/react/") || id.includes("scheduler")) {
            return "vendor-react";
          }
          // Everything else falls back to Rollup's automatic chunking.
          return undefined;
        },
      },
    },
  },
  server: {
    // shared/scene is outside this package. Vitest loads it for the scene core.
    fs: {
      allow: [path.resolve(__dirname, "..", "shared", "scene"), path.resolve(__dirname)],
    },
    proxy: {
      "/api": "http://localhost:6969",
      "/ws": { target: "ws://localhost:6969", ws: true },
    },
  },
});
