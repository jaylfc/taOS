import type { CatalogApp } from "./types";

/* ------------------------------------------------------------------
   Homelab catalog additions with real star counts + dashboard-icons
   ------------------------------------------------------------------ */

export const HOMELAB_APPS: CatalogApp[] = [
  {
    id: "home-assistant", name: "Home Assistant", type: "home",
    version: "latest", description: "Run your whole smart home locally. 2,000+ integrations, no cloud.",
    tagline: "Open-source home automation platform",
    installed: false, compat: "green",
    repo: "home-assistant/core", iconSlug: "home-assistant", stars: 72400,
    cover: "radial-gradient(120% 120% at 30% 20%,#16607a,transparent 60%),linear-gradient(140deg,#0e2230,#0a1620)",
    coverImage: "/desktop/store-covers/home-assistant.webp",
    category: "home",
  },
  {
    id: "immich", name: "Immich", type: "home",
    version: "latest", description: "Your own Google Photos. AI search, face grouping, phone backup.",
    tagline: "Self-hosted photo and video library",
    installed: false, compat: "green",
    repo: "immich-app/immich", iconSlug: "immich", stars: 50100,
    cover: "radial-gradient(120% 120% at 70% 30%,#5a2f7a,transparent 60%),linear-gradient(140deg,#21142b,#150d1a)",
    coverImage: "/desktop/store-covers/immich.webp",
    category: "home",
  },
  {
    id: "jellyfin", name: "Jellyfin", type: "home",
    version: "latest", description: "Stream your movies, shows and music to any device. Zero fees.",
    tagline: "Free and open source media server",
    installed: false, compat: "green",
    repo: "jellyfin/jellyfin", iconSlug: "jellyfin", stars: 35000,
    cover: "radial-gradient(120% 120% at 40% 30%,#1f4d63,transparent 60%),linear-gradient(140deg,#10222a,#0b161b)",
    coverImage: "/desktop/store-covers/jellyfin.webp",
    category: "home",
  },
  {
    id: "vaultwarden", name: "Vaultwarden", type: "home",
    version: "latest", description: "Self-hosted Bitwarden. Your passwords never leave the house.",
    tagline: "Unofficial Bitwarden-compatible server",
    installed: false, compat: "green",
    repo: "dani-garcia/vaultwarden", iconSlug: "vaultwarden", stars: 42000,
    cover: "radial-gradient(120% 120% at 60% 25%,#1f5a3a,transparent 60%),linear-gradient(140deg,#12261b,#0c1712)",
    coverImage: "/desktop/store-covers/vaultwarden.webp",
    category: "home",
  },
  {
    id: "sonarr", name: "Sonarr", type: "home",
    version: "latest", description: "TV series library manager and downloader automation.",
    tagline: "Smart PVR for Usenet and BitTorrent users",
    installed: false, compat: "green",
    repo: "Sonarr/Sonarr", iconSlug: "sonarr", stars: 11200,
    coverImage: "/desktop/store-covers/sonarr.webp",
    category: "home",
  },
  {
    id: "radarr", name: "Radarr", type: "home",
    version: "latest", description: "Movie collection manager and download automator.",
    tagline: "Fork of Sonarr to work with movies",
    installed: false, compat: "green",
    repo: "Radarr/Radarr", iconSlug: "radarr", stars: 9600,
    coverImage: "/desktop/store-covers/radarr.webp",
    category: "home",
  },
  {
    id: "qbittorrent", name: "qBittorrent", type: "home",
    version: "latest", description: "Fast and lightweight BitTorrent client with web UI.",
    tagline: "Open-source software alternative to uTorrent",
    installed: false, compat: "green",
    repo: "qbittorrent/qBittorrent", iconSlug: "qbittorrent", stars: 27600,
    category: "home",
  },
  {
    id: "sabnzbd", name: "SABnzbd", type: "home",
    version: "latest", description: "The automated Usenet download application.",
    tagline: "Open source binary newsreader",
    installed: false, compat: "green",
    repo: "sabnzbd/sabnzbd", iconSlug: "sabnzbd", stars: 2600,
    category: "home",
  },
  {
    id: "homebridge", name: "Homebridge", type: "home",
    version: "latest", description: "Bring non-native devices into Apple Home via HomeKit.",
    tagline: "HomeKit support for non-native accessories",
    installed: false, compat: "green",
    repo: "homebridge/homebridge", iconSlug: "homebridge", stars: 24500,
    category: "home",
  },
  {
    id: "adguard-home", name: "AdGuard Home", type: "infrastructure",
    version: "latest", description: "Network-wide ad and tracker blocking. No cloud dependency.",
    tagline: "Network-wide software for blocking ads",
    installed: false, compat: "green",
    repo: "AdguardTeam/AdGuardHome", iconSlug: "adguard-home", stars: 26800,
    category: "infrastructure",
  },
  {
    id: "uptime-kuma", name: "Uptime Kuma", type: "monitoring",
    version: "latest", description: "Self-hosted monitoring tool -- track uptime for services and APIs.",
    tagline: "Fancy self-hosted monitoring tool",
    installed: false, compat: "green",
    repo: "louislam/uptime-kuma", iconSlug: "uptime-kuma", stars: 60300,
    coverImage: "/desktop/store-covers/uptime-kuma.webp",
    category: "monitoring",
  },
  {
    id: "nextcloud", name: "Nextcloud", type: "productivity",
    version: "latest", description: "Files, calendar, contacts and office suite in one open-source platform.",
    tagline: "The most popular self-hosted collaboration platform",
    installed: false, compat: "green",
    repo: "nextcloud/server", iconSlug: "nextcloud", stars: 28100,
    coverImage: "/desktop/store-covers/nextcloud.webp",
    category: "productivity",
  },
];

/* ------------------------------------------------------------------
   Mock catalog (used when /api/store/catalog is unreachable)
   ------------------------------------------------------------------ */

export const MOCK_APPS: CatalogApp[] = [
  // Agent Frameworks
  { id: "smolagents",       name: "SmolAgents",        type: "agent-framework", version: "1.0.0", description: "HuggingFace code-based agents -- well-documented, 26k stars", installed: false, compat: "green", stars: 26000 },
  { id: "pocketflow",       name: "PocketFlow",        type: "agent-framework", version: "1.0.0", description: "Minimal 100-line framework, zero deps, graph-based", installed: false, compat: "green" },
  { id: "openclaw",         name: "OpenClaw",          type: "agent-framework", version: "1.0.0", description: "Full-featured multi-channel agent framework", installed: true,  compat: "green" },
  { id: "langroid",         name: "Langroid",          type: "agent-framework", version: "1.0.0", description: "Multi-agent message-passing framework", installed: false, compat: "green" },
  { id: "openai-agents-sdk",name: "OpenAI Agents SDK", type: "agent-framework", version: "1.0.0", description: "Provider-agnostic agent SDK from OpenAI", installed: false, compat: "green" },
  // Models
  { id: "qwen3-4b",  name: "Qwen3 4B",  type: "model", version: "3.0.0", description: "Good balance of speed and capability for most tasks", installed: true,  compat: "green" },
  { id: "qwen3-1.7b",name: "Qwen3 1.7B",type: "model", version: "3.0.0", description: "Fast, fits comfortably in 8GB RAM", installed: false, compat: "green" },
  { id: "qwen3-8b",  name: "Qwen3 8B",  type: "model", version: "3.0.0", description: "Most capable local model for 16GB devices", installed: false, compat: "yellow" },
  // MCP Servers
  { id: "mcp-pandoc",       name: "MCP Pandoc",      type: "mcp", version: "0.1.0", description: "Document format conversion -- markdown, docx, pdf, 30+ formats", installed: false, compat: "green" },
  { id: "mcp-server-office",name: "MCP Office Docs", type: "mcp", version: "0.1.0", description: "Read, write, and edit .docx files programmatically", installed: false, compat: "green" },
  { id: "playwright-mcp",   name: "Playwright MCP",  type: "mcp", version: "1.0.0", description: "Browser automation for agents via Playwright", installed: false, compat: "green" },
  { id: "github-mcp-server",name: "GitHub MCP",      type: "mcp", version: "1.0.0", description: "Issues, PRs, repos, search -- official GitHub MCP", installed: false, compat: "green" },
  { id: "mcp-memory",       name: "MCP Memory",      type: "mcp", version: "1.0.0", description: "Knowledge graph memory for persistent context", installed: false, compat: "green" },
  // Plugins
  { id: "web-search",          name: "Web Search",       type: "plugin", version: "0.3.0", description: "Search the web via SearXNG or Perplexica", installed: false, compat: "green" },
  { id: "image-generation-tool",name: "Image Generation", type: "plugin", version: "0.1.0", description: "Generate images via Stable Diffusion", installed: false, compat: "green" },
  // Services
  { id: "searxng", name: "SearXNG", type: "service", category: "infrastructure", version: "latest", description: "Privacy-respecting metasearch engine", installed: false, compat: "green" },
  { id: "gitea",   name: "Gitea",   type: "service", category: "dev-tool",       version: "latest", description: "Lightweight self-hosted Git service", installed: false, compat: "green" },
  { id: "n8n",     name: "n8n",     type: "service", category: "automation",     version: "latest", description: "Workflow automation platform", installed: false, compat: "green", iconSlug: "n8n", coverImage: "/desktop/store-covers/n8n.webp" },
  // Streaming apps
  { id: "code-server-kasm", name: "Code Server (Streamed)", type: "streaming-app", version: "latest", description: "VS Code in the browser via KasmVNC", installed: false, compat: "green" },
  { id: "blender",           name: "Blender",               type: "streaming-app", version: "latest", description: "3D creation suite streamed via KasmVNC", installed: false, compat: "yellow" },
  { id: "libreoffice",       name: "LibreOffice",           type: "streaming-app", version: "latest", description: "Full office suite streamed via KasmVNC", installed: false, compat: "green" },
  // Image gen
  {
    id: "comfyui", name: "ComfyUI", type: "image-gen", version: "latest",
    description: "Node-based visual pipelines for image, video and audio generation. Runs on your cluster, drives any model you've installed.",
    tagline: "Node-based Stable Diffusion workflow editor",
    installed: false, compat: "yellow",
    iconSlug: "comfyui",
    cover: "radial-gradient(120% 140% at 12% 18%,#3a2d5e,transparent 55%),radial-gradient(120% 130% at 85% 80%,#1e4d63,transparent 55%),linear-gradient(120deg,#20202a,#14141a)",
    coverImage: "/desktop/store-covers/comfyui.webp",
  },
  { id: "fooocus", name: "Fooocus", type: "image-gen", version: "latest", description: "Simple Stable Diffusion with minimal setup", installed: false, compat: "yellow" },
  // Audio / video / devtools / infra
  { id: "kokoro-tts",    name: "Kokoro TTS",    type: "voice",    version: "latest", description: "High-quality text-to-speech", installed: false, compat: "green" },
  { id: "whisper-stt",   name: "Whisper STT",   type: "voice",    version: "latest", description: "OpenAI Whisper speech-to-text", installed: false, compat: "green" },
  { id: "animatediff",   name: "AnimateDiff",   type: "video-gen",version: "latest", description: "AI video generation from text and images", installed: false, compat: "yellow" },
  { id: "corridorkey",   name: "CorridorKey",   type: "video-gen",version: "latest", description: "AI video generation via ComfyUI workflows", installed: false, compat: "yellow" },
  { id: "code-server",   name: "Code Server",   type: "dev-tool", version: "latest", description: "VS Code in the browser -- remote development environment", installed: false, compat: "green", coverImage: "/desktop/store-covers/code-server.webp" },
  { id: "jupyter-lab",   name: "JupyterLab",    type: "dev-tool", version: "latest", description: "Interactive notebooks for data science and experimentation", installed: false, compat: "green" },
  { id: "tailscale",     name: "Tailscale",     type: "infrastructure", version: "latest", description: "Zero-config mesh VPN for secure networking between devices", installed: false, compat: "green", iconSlug: "tailscale" },
  { id: "caddy",         name: "Caddy",         type: "infrastructure", version: "latest", description: "Automatic HTTPS reverse proxy and web server", installed: false, compat: "green" },
  ...HOMELAB_APPS,
];

/* Static cover art keyed by app id, so the designed gradient and the
   real cover photo survive a live `/api/store/catalog` response that
   doesn't carry them. Derived from the curated catalog above. */
export const COVER_BY_ID: Record<string, { cover?: string; coverImage?: string }> = {
  ...Object.fromEntries(
    MOCK_APPS
      .filter((a) => a.cover || a.coverImage)
      .map((a) => [a.id, { cover: a.cover, coverImage: a.coverImage }]),
  ),
  // taOS agent frameworks: official banners (no dashboard-icons logo upstream),
  // keyed by id so they resolve for both the curated and the backend-sourced rows.
  openclaw: { coverImage: "/desktop/store-covers/openclaw.webp" },
  hermes: { coverImage: "/desktop/store-covers/hermes.webp" },
  ollama: { coverImage: "/desktop/store-covers/ollama.webp" },
  // Both Stable Diffusion WebUI cards share one banner; the AUTOMATIC1111
  // build (sd-webui) gets a grayscale cut so the two read as distinct.
  "stable-diffusion-webui": { coverImage: "/desktop/store-covers/stable-diffusion.webp" },
  "sd-webui": { coverImage: "/desktop/store-covers/stable-diffusion-bw.webp" },
};
