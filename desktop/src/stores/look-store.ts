import { create } from "zustand";

export const LOOK_STORAGE_KEY = "taos-look";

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

interface LookStore {
  look: LookMode;
  setLook: (look: LookMode) => void;
}

export const useLookStore = create<LookStore>((set) => ({
  look: readSavedLook(),

  setLook(look) {
    const next = parseLook(look);
    set({ look: next });
    try {
      localStorage.setItem(LOOK_STORAGE_KEY, next);
    } catch {
      // Storage may throw in private browsing or restricted contexts.
    }
  },
}));

if (typeof window !== "undefined") {
  window.addEventListener("storage", (e: StorageEvent) => {
    if (e.key === LOOK_STORAGE_KEY || e.key === null) {
      useLookStore.setState({ look: readSavedLook() });
    }
  });
}
