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
// Saves go one after another, so the last choice is also the last written.
let queue: Promise<void> = Promise.resolve();
let changes = 0;
let pending = 0;
// What the controller is known to hold: where a failed save goes back to.
let confirmed: Choice = { own: false, wallpaper: "" };

export const useLockPictureStore = create<LockPictureStore>((set, get) => ({
  own: false,
  wallpaper: "",
  loaded: false,
  problem: null,
  unread: false,

  async load() {
    // a choice made from here on is newer than anything this reads
    const before = changes;
    // what is still on its way is read back, not the row before it
    if (pending) await queue;
    try {
      const res = await fetch(URL);
      if (!res.ok) throw new Error(String(res.status));
      const data = await res.json();
      if (before !== changes) return;
      confirmed = {
        own: data?.lockOwn === true,
        wallpaper: typeof data?.lockWallpaper === "string" ? data.lockWallpaper : "",
      };
      set({
        ...confirmed,
        loaded: true,
        problem: null,
        unread: false,
      });
    } catch {
      set({ problem: "Could not load the lock screen picture.", unread: true });
    }
  },

  save(patch) {
    // before the first read, the defaults on the page would replace what is saved
    if (!get().loaded) return Promise.resolve();
    const mine = ++changes;
    const next = { own: get().own, wallpaper: get().wallpaper, ...patch };
    set({ ...next, problem: null, unread: false });
    pending++;
    queue = queue.then(async () => {
      const saved = await fetch(URL, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ lockOwn: next.own, lockWallpaper: next.wallpaper }),
        // a request that never answers must not hold up the ones behind it
        signal: AbortSignal.timeout(20_000),
      }).then((r) => r.ok, () => false);
      if (saved) confirmed = next;
      else if (mine === changes) set({ ...confirmed, problem: NOT_SAVED });
      pending--;
    });
    return queue;
  },
}));
