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
}

export const COMMUNITY_STUDIOS: CommunityStudio[] = [
  {
    id: "pixel-art-studio",
    name: "Pixel Art Studio",
    badge: "Fork",
    parent: "Images Studio fork",
    description: "Palette-locked, grid-snapped sprite workflow.",
  },
  {
    id: "lofi-beats-kit",
    name: "Lo-fi Beats Kit",
    badge: "Layout",
    parent: "Music Studio layout",
    description: "Boom-bap drum rack, vinyl FX, swing presets.",
  },
  {
    id: "api-forge",
    name: "API Forge",
    badge: "Layout",
    parent: "Coding Studio layout",
    description: "FastAPI scaffold, request runner, schema view.",
  },
  {
    id: "retro-fps-kit",
    name: "Retro FPS Kit",
    badge: "Fork",
    parent: "Game Studio fork",
    description: "Doom-style raycaster templates and assets.",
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
}

export const LAYOUT_CHIPS: LayoutChip[] = [
  {
    id: "photo-retoucher",
    name: "Photo Retoucher",
    parent: "Images Studio",
    author: "@mara",
  },
  {
    id: "chiptune",
    name: "Chiptune",
    parent: "Music Studio",
    author: "@ben",
  },
  {
    id: "static-site-kit",
    name: "Static Site Kit",
    parent: "Coding Studio",
    author: "@ivo",
  },
];
