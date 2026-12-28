import { create } from "zustand";

export const LOOK_STORAGE_KEY = "taos-look";
export const FRAME_STYLE_STORAGE_KEY = "taos-frame-style";
export const HIDE_INACTIVE_STORAGE_KEY = "taos-hide-inactive-islands";

export type LookMode = "glass" | "classic";

export function parseLook(raw: string | null | undefined): LookMode {
  return raw === "classic" ? "classic" : "glass";
}

export function readSavedLook(): LookMode {
  try {
    return parseLook(localStorage.getItem(LOOK_STORAGE_KEY));
  } catch {
    return "glass";
  }
}

// Frame style is the window-frame choice: "islands" floats the window's
// buttons, tabs and tools as separate pills above the window (the default),
// "glass" renders the window as a pane of glass with the content laid into a
// card. Mirrors the auroraerc keys style (islands, glass) and hideInactive.
export type FrameStyle = "islands" | "glass";

export function parseFrameStyle(raw: string | null | undefined): FrameStyle {
  return raw === "glass" ? "glass" : "islands";
}

export function readSavedFrameStyle(): FrameStyle {
  try {
    return parseFrameStyle(localStorage.getItem(FRAME_STYLE_STORAGE_KEY));
  } catch {
    return "islands";
  }
}

export function readSavedHideInactive(): boolean {
  try {
    return localStorage.getItem(HIDE_INACTIVE_STORAGE_KEY) === "on";
  } catch {
    return false;
  }
}

interface LookStore {
  look: LookMode;
  setLook: (look: LookMode) => void;
  frameStyle: FrameStyle;
  setFrameStyle: (frameStyle: FrameStyle) => void;
  hideInactiveIslands: boolean;
  setHideInactiveIslands: (hide: boolean) => void;
}

function persist(key: string, value: string) {
  try {
    localStorage.setItem(key, value);
  } catch {
    // Storage may throw in private browsing or restricted contexts.
  }
}

export const useLookStore = create<LookStore>((set) => ({
  look: readSavedLook(),
  frameStyle: readSavedFrameStyle(),
  hideInactiveIslands: readSavedHideInactive(),

  setLook(look) {
    const next = parseLook(look);
    set({ look: next });
    persist(LOOK_STORAGE_KEY, next);
  },

  setFrameStyle(frameStyle) {
    const next = parseFrameStyle(frameStyle);
    set({ frameStyle: next });
    persist(FRAME_STYLE_STORAGE_KEY, next);
  },

  setHideInactiveIslands(hide) {
    set({ hideInactiveIslands: hide });
    persist(HIDE_INACTIVE_STORAGE_KEY, hide ? "on" : "off");
  },
}));

if (typeof window !== "undefined") {
  window.addEventListener("storage", (e: StorageEvent) => {
    // A null key means the whole storage was cleared: every choice is read again.
    if (e.key === LOOK_STORAGE_KEY || e.key === null) {
      useLookStore.setState({ look: readSavedLook() });
    }
    if (e.key === FRAME_STYLE_STORAGE_KEY || e.key === null) {
      useLookStore.setState({ frameStyle: readSavedFrameStyle() });
    }
    if (e.key === HIDE_INACTIVE_STORAGE_KEY || e.key === null) {
      useLookStore.setState({ hideInactiveIslands: readSavedHideInactive() });
    }
  });
}