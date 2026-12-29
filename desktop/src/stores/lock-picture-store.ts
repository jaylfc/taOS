/** The lock screen's picture: the desktop's (the standard) or an own one. Kept
 *  with the desktop settings on the controller, so it follows the person. */
import { create } from "zustand";

interface Choice {
  own: boolean;
  wallpaper: string;
}

interface LockPictureStore extends Choice {
  loaded: boolean;
  problem: string | null;
  /** The problem is that the choice could not be read, not that a change was lost. */
  unread: boolean;
  load: () => Promise<void>;
  save: (patch: Partial<Choice>) => Promise<void>;
}

const URL = "/api/desktop/settings";
const NOT_SAVED = "The lock screen picture was not saved. Try again.";
// The last change wins: an older save that fails late must not undo a newer one.
let changes = 0;

export const useLockPictureStore = create<LockPictureStore>((set, get) => ({
  own: false,
  wallpaper: "",
  loaded: false,
  problem: null,
  unread: false,

  async load() {
    const before = changes;
    try {
      const res = await fetch(URL);
      if (!res.ok) throw new Error(String(res.status));
      const data = await res.json();
      if (before !== changes) return;
      set({
        own: data?.lockOwn === true,
        wallpaper: typeof data?.lockWallpaper === "string" ? data.lockWallpaper : "",
        loaded: true,
        problem: null,
        unread: false,
      });
    } catch {
      set({ problem: "Could not load the lock screen picture.", unread: true });
    }
  },

  async save(patch) {
    const mine = ++changes;
    const before = { own: get().own, wallpaper: get().wallpaper };
    const next = { ...before, ...patch };
    set({ ...next, problem: null, unread: false });
    let saved = false;
    try {
      const res = await fetch(URL, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ lockOwn: next.own, lockWallpaper: next.wallpaper }),
      });
      saved = res.ok;
    } catch {
      /* told below */
    }
    if (!saved && mine === changes) set({ ...before, problem: NOT_SAVED });
  },
}));
