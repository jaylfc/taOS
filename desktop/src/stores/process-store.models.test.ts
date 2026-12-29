import { describe, it, expect, beforeEach } from "vitest";
import { useProcessStore } from "./process-store";

const size = { w: 900, h: 600 };
const open = (appId: string, props?: Record<string, unknown>) =>
  useProcessStore.getState().openWindow(appId, size, props);
const windows = () => useProcessStore.getState().windows;

describe("opening Models pages while Models is open", () => {
  beforeEach(() => useProcessStore.setState({ windows: [], nextZIndex: 1 }));

  it("switches the window to Offline model", () => {
    const id = open("models");
    expect(open("models", { initialPage: "offline" })).toBe(id);
    expect(windows()[0]!.props).toEqual({ initialPage: "offline" });
    expect(windows()[0]!.launchNonce).toBe(1);
  });

  it("switches the window to Cloud services for app id providers", () => {
    const id = open("models");
    expect(open("providers")).toBe(id);
    expect(windows()).toHaveLength(1);
    expect(windows()[0]!.props).toEqual({ initialPage: "cloud" });
    expect(windows()[0]!.launchNonce).toBe(1);
  });

  it("opens providers in its own window when Models is not open", () => {
    open("providers");
    expect(windows().map((w) => w.appId)).toEqual(["providers"]);
  });
});
