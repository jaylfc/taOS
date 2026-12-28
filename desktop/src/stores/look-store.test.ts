import { describe, it, expect, beforeEach, vi } from "vitest";
import { readSavedLook, useLookStore, LOOK_STORAGE_KEY } from "./look-store";

describe("look-store", () => {
  beforeEach(() => {
    localStorage.clear();
    useLookStore.setState({ look: "glass" });
    vi.restoreAllMocks();
  });

  it("defaults to glass when nothing is saved", () => {
    expect(readSavedLook()).toBe("glass");
    expect(useLookStore.getState().look).toBe("glass");
  });

  it("reads saved classic and glass values", () => {
    localStorage.setItem(LOOK_STORAGE_KEY, "classic");
    expect(readSavedLook()).toBe("classic");
    localStorage.setItem(LOOK_STORAGE_KEY, "glass");
    expect(readSavedLook()).toBe("glass");
  });

  it("falls back to glass on unknown saved values", () => {
    localStorage.setItem(LOOK_STORAGE_KEY, "neon-2099");
    expect(readSavedLook()).toBe("glass");
  });

  it("handles storage that throws without breaking", () => {
    vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
      throw new Error("denied");
    });
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new Error("quota");
    });
    expect(readSavedLook()).toBe("glass");
    expect(() => useLookStore.getState().setLook("classic")).not.toThrow();
    expect(useLookStore.getState().look).toBe("classic");
  });

  it("syncs changes from another window via the storage event including clear()", () => {
    expect(useLookStore.getState().look).toBe("glass");
    localStorage.setItem(LOOK_STORAGE_KEY, "classic");
    window.dispatchEvent(
      new StorageEvent("storage", {
        key: LOOK_STORAGE_KEY,
        newValue: "classic",
      }),
    );
    expect(useLookStore.getState().look).toBe("classic");

    // Older queued event with stale newValue still reads live localStorage.
    window.dispatchEvent(
      new StorageEvent("storage", {
        key: LOOK_STORAGE_KEY,
        newValue: "glass",
      }),
    );
    expect(useLookStore.getState().look).toBe("classic");

    // Storage clear (key === null) resets to default glass.
    localStorage.clear();
    window.dispatchEvent(new StorageEvent("storage", { key: null }));
    expect(useLookStore.getState().look).toBe("glass");
  });
});
