import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { SettingsApp } from "../../SettingsApp";
import { standalonePage } from "../standalone";
import { useProcessStore } from "@/stores/process-store";

const at = (search: string) => {
  const assign = vi.fn();
  vi.stubGlobal("location", { ...window.location, search, assign });
  return assign;
};

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("Settings and Models as pages of their own", () => {
  it("goes to the offline model page, since there is no desktop to open a window", async () => {
    vi.stubGlobal("fetch", vi.fn(async (url: string) => ({
      ok: url === "/auth/status", status: 200, headers: new Headers(), json: async () => ({ user: { is_admin: true } }),
    })));
    const assign = at("?app=settings");
    const windows = useProcessStore.getState().windows.length;
    render(<SettingsApp windowId="standalone-settings" section="offline_model" />);
    fireEvent.click(await screen.findByRole("button", { name: "Open in Models" }));
    expect(assign).toHaveBeenCalledWith("/app.html?app=models&page=offline");
    expect(useProcessStore.getState().windows).toHaveLength(windows);
  });

  it("reads the page from the address only there, and only a known one", () => {
    at("?app=models&page=offline");
    expect(standalonePage("standalone-models")).toBe("offline");
    expect(standalonePage("w1")).toBeUndefined();
    at("?app=models&page=nonsense");
    expect(standalonePage("standalone-models")).toBeUndefined();
  });
});
