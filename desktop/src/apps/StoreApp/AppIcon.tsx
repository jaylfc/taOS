import { useEffect, useMemo, useState } from "react";
import type { CatalogApp } from "./types";
import { avatarColor } from "@/components/look";

/* ------------------------------------------------------------------
   AppIcon - one icon surface for the whole Store (desktop + mobile).

   Resolution order:
     1. An explicit dashboard-icons slug (app.iconSlug), or a known
        per-app icon URL (APP_ICONS), or a derived brand family.
     2. A slug derived from the app name, tried against the CDN.
     3. A monogram tile: the app's initials on a steady per-app colour,
        including the taOS agent frameworks that have no upstream logo.

   The monogram is also the graceful onError target, so a missing or
   rate-limited CDN image never leaves a blank square.
   ------------------------------------------------------------------ */

const di = (slug: string): string =>
  `https://cdn.jsdelivr.net/gh/homarr-labs/dashboard-icons/png/${slug}.png`;
const gh = (owner: string): string => `https://github.com/${owner}.png?size=96`;

/* Per-app icon overrides for catalog entries that ship without an
   iconSlug. dashboard-icons slugs are verified against the upstream
   repo; GitHub-avatar fallbacks cover orgs the icon set does not carry.
   Anything not listed (and the taOS frameworks) resolves to a monogram. */
const APP_ICONS: Record<string, string> = {
  // Agent frameworks with a real upstream mark
  smolagents: di("hugging-face"),
  "openai-agents-sdk": di("openai"),
  // Models
  "qwen3-4b": di("qwen"), "qwen3-1.7b": di("qwen"), "qwen3-8b": di("qwen"),
  "gemma-3-4b": di("google-gemini"),
  // MCP / plugins
  "github-mcp-server": di("github"), "mcp-memory": di("mcp"),
  "playwright-mcp": gh("microsoft"),
  // Services / dev tools / infra
  searxng: di("searxng"), gitea: di("gitea"), n8n: di("n8n"),
  "code-server": di("coder"), "code-server-kasm": di("coder"),
  blender: di("blender"), libreoffice: di("libreoffice"),
  "jupyter-lab": di("jupyter"), tailscale: di("tailscale"),
  caddy: di("caddy"), animatediff: gh("guoyww"),
  comfyui: di("comfyui"), ollama: di("ollama"),
  "kokoro-tts": di("kokoro-web"), "whisper-stt": di("web-whisper"),
  // Homelab (fallbacks for when the API omits iconSlug)
  "home-assistant": di("home-assistant"), "uptime-kuma": di("uptime-kuma"),
};

/* dashboard-icons family fallbacks, derived from the app id prefix. */
function familyIcon(id: string): string | null {
  if (id.startsWith("qwen")) return di("qwen");
  if (id.startsWith("gemma")) return di("google-gemini");
  if (id.startsWith("llama")) return di("meta");
  if (id.startsWith("phi-")) return gh("microsoft");
  if (id.startsWith("whisper")) return di("web-whisper");
  if (id.startsWith("deepseek")) return di("deepseek");
  if (id.startsWith("mistral") || id.startsWith("mixtral")) return di("mistral-ai");
  if (id.startsWith("flux-")) return di("black-forest-labs");
  return null;
}

/* Derive a dashboard-icons-style slug from a display name as a last
   network attempt before the monogram. "Home Assistant" -> "home-assistant". */
function slugFromName(name: string): string {
  return name
    .toLowerCase()
    .replace(/\([^)]*\)/g, " ")       // drop parenthetical notes
    .replace(/[^a-z0-9]+/g, "-")      // punctuation + spaces -> hyphen
    .replace(/^-+|-+$/g, "");
}

/* The first network URL to try for an app, or null to go straight to
   a name-derived slug. */
function primaryIconUrl(app: CatalogApp): string | null {
  if (app.iconSlug) return di(app.iconSlug);
  if (APP_ICONS[app.id]) return APP_ICONS[app.id] ?? null;
  return familyIcon(app.id);
}

/* First 1-2 letters: initials of the first two words, or the first two
   characters of a single word. "Agent Zero" -> "AZ", "OpenClaw" -> "OP". */
function monogramText(name: string): string {
  const words = name.trim().split(/\s+/).filter(Boolean);
  if (words.length >= 2) {
    return (words[0]![0]! + words[1]![0]!).toUpperCase();
  }
  const w = words[0] ?? "?";
  return w.slice(0, 2).toUpperCase();
}

/* The stand-in of an app without a picture: its initials on a steady colour. */
const fill = (app: CatalogApp) => `var(--color-shell-fill-${avatarColor(app.id)})`;

/* The picture behind a featured card. A missing or broken one leaves the app's
   colour, never a broken image. */
export function StoreCover({ app, className = "" }: { app: CatalogApp; className?: string }) {
  const [failed, setFailed] = useState(false);
  // A reused instance must retry the new image.
  useEffect(() => { setFailed(false); }, [app.coverImage]);

  return (
    <div className={`absolute inset-0 overflow-hidden ${className}`} aria-hidden style={{ background: fill(app) }}>
      {app.coverImage && !failed && (
        <img
          src={app.coverImage}
          alt=""
          className="absolute inset-0 h-full w-full object-cover object-left-top"
          loading="lazy"
          decoding="async"
          onError={() => setFailed(true)}
        />
      )}
    </div>
  );
}

/* ------------------------------------------------------------------
   AppIcon
   ------------------------------------------------------------------ */

export function AppIcon({
  app,
  size,
  className = "",
}: {
  app: CatalogApp;
  /** Pixel edge length. Hero ~64, carousel ~56, row ~44. */
  size: number;
  className?: string;
}) {
  // Stage 0: explicit/known URL. Stage 1: name-derived CDN slug.
  // Stage 2+: monogram. `stage` advances on each image load error.
  const [stage, setStage] = useState(0);
  const radius = Math.round(size * 0.23);

  const candidates = useMemo<string[]>(() => {
    const urls: string[] = [];
    const primary = primaryIconUrl(app);
    if (primary) urls.push(primary);
    const derived = di(slugFromName(app.name));
    if (!urls.includes(derived)) urls.push(derived);
    return urls;
  }, [app]);

  // A reused instance must start from the first candidate for a new app:
  // reset the resolution stage whenever the candidate URL set changes, so a
  // stale error stage from a prior app does not skip straight to its monogram.
  const candidateKey = candidates.join("|");
  useEffect(() => { setStage(0); }, [candidateKey]);

  const url = candidates[stage];
  // The initials stand until a picture has really arrived: a slow or blocked
  // source must not leave an empty plate.
  const [loaded, setLoaded] = useState<string | null>(null);
  const showMonogram = !url || loaded !== url;

  return (
    <div
      aria-hidden
      className={`relative flex shrink-0 items-center justify-center overflow-hidden ${showMonogram ? "text-shell-fill-ink" : "bg-shell-fill-ink ring-1 ring-inset ring-shell-border"} ${className}`}
      style={{ width: size, height: size, borderRadius: radius, ...(showMonogram ? { background: fill(app) } : {}) }}
    >
      {showMonogram && (
        <span className="font-bold leading-none" style={{ fontSize: Math.round(size * 0.4) }}>{monogramText(app.name)}</span>
      )}
      {url && (
        <img
          key={url}
          src={url}
          alt=""
          className={`h-full w-full object-contain ${showMonogram ? "absolute inset-0 opacity-0" : ""}`}
          style={{ padding: Math.round(size * 0.15) }}
          loading="lazy"
          onLoad={() => setLoaded(url)}
          onError={() => setStage((s) => s + 1)}
        />
      )}
    </div>
  );
}

export default AppIcon;
