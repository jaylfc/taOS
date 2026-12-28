import { describe, it, expect, beforeEach, vi } from "vitest";
import {
  readSavedFrameStyle,
  readSavedHideInactive,
  useLookStore,
  FRAME_STYLE_STORAGE_KEY,
  HIDE_INACTIVE_STORAGE_KEY,
} from "./look-store";

describe("look-store frame style + hideInactiveIslands", () => {
  beforeEach(() => {
    localStorage.clear();
    useLookStore.setState({ look: "glass", frameStyle: "islands", hideInactiveIslands: false });
    vi.restoreAllMocks();
  });

  it("defaults frameStyle to islands when nothing is saved", () => {
    expect(readSavedFrameStyle()).toBe("islands");
    expect(useLookStore.getState().frameStyle).toBe("islands");
  });

  it("reads a saved glass frame style and falls back to islands on unknown", () => {
    localStorage.setItem(FRAME_STYLE_STORAGE_KEY, "glass");
    expect(readSavedFrameStyle()).toBe("glass");
    localStorage.setItem(FRAME_STYLE_STORAGE_KEY, "neon-2099");
    expect(readSavedFrameStyle()).toBe("islands");
  });

  it("persists the frame style choice and reflects it in the store", () => {
    useLookStore.getState().setFrameStyle("glass");
    expect(useLookStore.getState().frameStyle).toBe("glass");
    expect(localStorage.getItem(FRAME_STYLE_STORAGE_KEY)).toBe("glass");
  });

  it("defaults hideInactiveIslands to off and persists the toggle", () => {
    expect(readSavedHideInactive()).toBe(false);
    expect(useLookStore.getState().hideInactiveIslands).toBe(false);
    useLookStore.getState().setHideInactiveIslands(true);
    expect(useLookStore.getState().hideInactiveIslands).toBe(true);
    expect(localStorage.getItem(HIDE_INACTIVE_STORAGE_KEY)).toBe("on");
  });

  it("treats any saved hideInactive value other than on as off", () => {
    localStorage.setItem(HIDE_INACTIVE_STORAGE_KEY, "yes");
    expect(readSavedHideInactive()).toBe(false);
    localStorage.setItem(HIDE_INACTIVE_STORAGE_KEY, "on");
    expect(readSavedHideInactive()).toBe(true);
  });

  it("syncs frame style and hideInactive from another window via storage events", () => {
    localStorage.setItem(FRAME_STYLE_STORAGE_KEY, "glass");
    window.dispatchEvent(
      new StorageEvent("storage", { key: FRAME_STYLE_STORAGE_KEY, newValue: "glass" }),
    );
    expect(useLookStore.getState().frameStyle).toBe("glass");
    localStorage.setItem(HIDE_INACTIVE_STORAGE_KEY, "on");
    window.dispatchEvent(
      new StorageEvent("storage", { key: HIDE_INACTIVE_STORAGE_KEY, newValue: "on" }),
    );
    expect(useLookStore.getState().hideInactiveIslands).toBe(true);
  });

  it("goes back to the defaults when another window clears the storage", () => {
    useLookStore.getState().setFrameStyle("glass");
    useLookStore.getState().setHideInactiveIslands(true);
    localStorage.clear();
    window.dispatchEvent(new StorageEvent("storage", { key: null }));
    expect(useLookStore.getState().frameStyle).toBe("islands");
    expect(useLookStore.getState().hideInactiveIslands).toBe(false);
  });

  it("handles storage that throws without breaking", () => {
    vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
      throw new Error("denied");
    });
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new Error("quota");
    });
    expect(readSavedFrameStyle()).toBe("islands");
    expect(() => useLookStore.getState().setFrameStyle("glass")).not.toThrow();
    expect(useLookStore.getState().frameStyle).toBe("glass");
  });
});