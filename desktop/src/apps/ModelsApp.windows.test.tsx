import { describe, it, expect, beforeEach, afterEach, vi } from "vitest";
import { render, screen, fireEvent, cleanup, act } from "@testing-library/react";
import { ModelsApp } from "./ModelsApp";
import { ProvidersApp } from "./ProvidersApp";
import { SettingsApp } from "./SettingsApp";
import { fakeServer } from "./models/__tests__/testServer";
import { useProcessStore } from "@/stores/process-store";

const realFetch = global.fetch;
let activated: string[] = [];
const note = (e: Event) => activated.push((e as CustomEvent<{ windowId: string }>).detail.windowId);
const size = { w: 900, h: 600 };
const open = (appId: string) => useProcessStore.getState().openWindow(appId, size);
const idOf = (appId: string) => useProcessStore.getState().windows.find((w) => w.appId === appId)?.id;

beforeEach(() => {
  activated = [];
  useProcessStore.setState({ windows: [], nextZIndex: 1 });
  global.fetch = fakeServer({ providers: [] }) as unknown as typeof fetch;
  window.addEventListener("taos:activate-window", note);
});
afterEach(() => {
  cleanup();
  window.removeEventListener("taos:activate-window", note);
  global.fetch = realFetch;
  vi.restoreAllMocks();
});

// The phone layout shows only the active window, so a window opened from inside an app says which.
describe("opening another app from a button", () => {
  it("brings Cluster to the front from Add a computer", async () => {
    render(<ModelsApp windowId="w" />);
    fireEvent.click(await screen.findByRole("button", { name: /add a computer/i }));
    expect(idOf("cluster")).toBeDefined();
    expect(activated).toEqual([idOf("cluster")]);
  });

  it("brings an already open Models to the front from Settings", async () => {
    const models = open("models");
    const usual = global.fetch;
    global.fetch = (async (url: string, init?: RequestInit) =>
      url === "/auth/status"
        ? { ok: true, json: async () => ({ user: { is_admin: true } }) }
        : usual(url, init)) as typeof fetch;
    render(<SettingsApp windowId="s" section="offline_model" />);
    fireEvent.click(await screen.findByRole("button", { name: /open in models/i }));
    expect(activated).toEqual([models]);
  });
});

describe("opening Providers again", () => {
  it("shows Cloud services in the window already open", async () => {
    const id = open("providers");
    render(<ProvidersApp windowId={id} />);
    const tab = (name: RegExp) => screen.getByRole("tab", { name });
    fireEvent.click(tab(/on your computers/i));
    expect(tab(/cloud services/i).getAttribute("aria-selected")).toBe("false");
    act(() => {
      open("providers");
    });
    expect(tab(/cloud services/i).getAttribute("aria-selected")).toBe("true");
  });
});
