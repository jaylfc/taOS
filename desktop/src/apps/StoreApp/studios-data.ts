import type { CatalogApp } from "./types";

/* The studio catalog card id maps 1:1 to the registry app id, except Images
   Studio whose registry app id is "images". */
export function studioAppId(studioId: string): string {
  return studioId === "images-studio" ? "images" : studioId;
}

/* ------------------------------------------------------------------
   Studio catalog entries (first-party, type "studio")
   ------------------------------------------------------------------ */

export const STUDIOS: CatalogApp[] = [
  {
    id: "images-studio",
    name: "Images Studio",
    type: "studio",
    category: "Creative",
    version: "1.0.0",
    description: "Make and edit images on your own GPU, NPU, or CPU.",
    tagline: "Generate, edit, upscale",
    installed: true,
    compat: "green",
    studioState: "installed",
    cover: "radial-gradient(120% 120% at 30% 20%,#3a3357,transparent 60%),linear-gradient(140deg,#211d30,#14121b)",
  },
  {
    id: "game-studio",
    name: "Game Studio",
    type: "studio",
    category: "Creative",
    version: "1.0.0",
    description: "Describe a 3D game and play it in the browser. Runs entirely offline.",
    tagline: "Offline AI game maker",
    installed: true,
    compat: "green",
    studioState: "installed",
    cover: "radial-gradient(120% 120% at 70% 25%,#1f4a4f,transparent 60%),linear-gradient(140deg,#10242a,#0c181c)",
  },
  {
    id: "coding-studio",
    name: "Coding Studio",
    type: "studio",
    category: "Dev",
    version: "1.0.0",
    description: "An agent writes, runs, and previews your app on the cluster.",
    tagline: "Describe, build, preview",
    installed: false,
    compat: "green",
    studioState: "available",
    cover: "radial-gradient(120% 120% at 35% 25%,#34384a,transparent 60%),linear-gradient(140deg,#1b1d27,#121319)",
  },
  {
    id: "design-studio",
    name: "Design Studio",
    type: "studio",
    category: "Creative",
    version: "0.0.0",
    description: "Canva-style design with AI, on a shared canvas engine.",
    tagline: "Graphics and layouts",
    installed: false,
    compat: "green",
    studioState: "available",
    cover: "radial-gradient(120% 120% at 65% 20%,#4a3a4f,transparent 60%),linear-gradient(140deg,#241a27,#16121a)",
  },
  {
    id: "music-studio",
    name: "Music Studio",
    type: "studio",
    category: "Creative",
    version: "0.0.0",
    description: "Compose, arrange, and generate audio on your hardware.",
    tagline: "Web DAW with AI",
    installed: false,
    compat: "green",
    studioState: "available",
    cover: "radial-gradient(120% 120% at 30% 25%,#2f4a3a,transparent 60%),linear-gradient(140deg,#16271d,#101a14)",
  },
  {
    id: "app-studio",
    name: "App Studio",
    type: "studio",
    category: "Dev",
    version: "0.0.0",
    description: "Build and share new taOS apps, sandboxed and safe.",
    tagline: "taOS app builder",
    installed: false,
    compat: "green",
    studioState: "available",
    cover: "radial-gradient(120% 120% at 70% 25%,#3a4150,transparent 60%),linear-gradient(140deg,#1c1f28,#13151b)",
  },
  {
    id: "office-studio",
    name: "Office Studio",
    type: "studio",
    category: "Productivity",
    version: "0.0.0",
    description: "Documents, spreadsheets, and presentations with AI.",
    tagline: "Write, Calc, Slides",
    installed: false,
    compat: "green",
    studioState: "available",
    cover: "radial-gradient(120% 120% at 35% 20%,#4a4632,transparent 60%),linear-gradient(140deg,#262216,#181610)",
  },
  {
    id: "web-studio",
    name: "Web Studio",
    type: "studio",
    category: "Dev",
    version: "1.0.0",
    description: "Build sites from templates, edit sections visually, export static HTML.",
    tagline: "AI website builder",
    installed: false,
    compat: "green",
    studioState: "available",
    cover: "radial-gradient(120% 120% at 65% 25%,#324a47,transparent 60%),linear-gradient(140deg,#152624,#0f1817)",
  },
  {
    id: "video-studio",
    name: "Video Studio",
    type: "studio",
    category: "Creative",
    version: "1.0.0",
    description: "Generate short video clips from a prompt on your own GPU worker.",
    tagline: "Text-to-video, on your hardware",
    installed: false,
    compat: "green",
    studioState: "available",
    cover: "radial-gradient(120% 120% at 30% 20%,#4a2f3a,transparent 60%),linear-gradient(140deg,#271620,#1a0f16)",
  },
];

/* ------------------------------------------------------------------
   Community studios (static mock)
   ------------------------------------------------------------------ */

export interface CommunityStudio {
  id: string;
  name: string;
  badge: "Fork" | "Layout";
  parent: string;
  description: string;
  stars: number;
  cover: string;
}

export const COMMUNITY_STUDIOS: CommunityStudio[] = [
  {
    id: "pixel-art-studio",
    name: "Pixel Art Studio",
    badge: "Fork",
    parent: "Images Studio fork",
    description: "Palette-locked, grid-snapped sprite workflow.",
    stars: 1200,
    cover: "radial-gradient(120% 120% at 30% 20%,#3f3357,transparent 60%),linear-gradient(140deg,#221c30,#15111b)",
  },
  {
    id: "lofi-beats-kit",
    name: "Lo-fi Beats Kit",
    badge: "Layout",
    parent: "Music Studio layout",
    description: "Boom-bap drum rack, vinyl FX, swing presets.",
    stars: 860,
    cover: "radial-gradient(120% 120% at 70% 25%,#2f4a3a,transparent 60%),linear-gradient(140deg,#16271d,#101a14)",
  },
  {
    id: "api-forge",
    name: "API Forge",
    badge: "Layout",
    parent: "Coding Studio layout",
    description: "FastAPI scaffold, request runner, schema view.",
    stars: 2400,
    cover: "radial-gradient(120% 120% at 35% 25%,#3a4150,transparent 60%),linear-gradient(140deg,#1c1f28,#13151b)",
  },
  {
    id: "retro-fps-kit",
    name: "Retro FPS Kit",
    badge: "Fork",
    parent: "Game Studio fork",
    description: "Doom-style raycaster templates and assets.",
    stars: 970,
    cover: "radial-gradient(120% 120% at 65% 20%,#4a3340,transparent 60%),linear-gradient(140deg,#271620,#180f14)",
  },
];

/* ------------------------------------------------------------------
   Layout chips (static mock)
   ------------------------------------------------------------------ */

export interface LayoutChip {
  id: string;
  name: string;
  parent: string;
  author: string;
  iconGradient: string;
}

export const LAYOUT_CHIPS: LayoutChip[] = [
  {
    id: "photo-retoucher",
    name: "Photo Retoucher",
    parent: "Images Studio",
    author: "@mara",
    iconGradient: "linear-gradient(135deg,#6f7687,#474d5e)",
  },
  {
    id: "chiptune",
    name: "Chiptune",
    parent: "Music Studio",
    author: "@ben",
    iconGradient: "linear-gradient(135deg,#5f8a6f,#456f54)",
  },
  {
    id: "static-site-kit",
    name: "Static Site Kit",
    parent: "Coding Studio",
    author: "@ivo",
    iconGradient: "linear-gradient(135deg,#5d7a8a,#46606c)",
  },
];

export function formatStars(n: number): string {
  if (n >= 1000) return `${(n / 1000).toFixed(1)}k`;
  return String(n);
}
