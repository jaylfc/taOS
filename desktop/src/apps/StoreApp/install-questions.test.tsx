/** One question at a time, and each dialog busy only with its own app (5FA1). */
import { describe, it, expect, vi, afterEach } from "vitest";
import { render, screen, fireEvent, cleanup, within } from "@testing-library/react";
import { InstallProvider, useInstallEngine } from "./install-engine";
import type { CatalogApp } from "./types";

const app = (id: string) => ({ id, name: id, type: "service", version: "1", description: "", installed: false, compat: "green" }) as CatalogApp;

function Buttons() {
  const engine = useInstallEngine();
  return <>{["alpha", "bravo"].map((id) => <button key={id} onClick={() => engine.install(app(id), "local")}>{id}</button>)}</>;
}

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

describe("queued questions", () => {
  it("the next dialog is not busy while the last one saves", async () => {
    vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
      if (String(url) !== "/api/store/install-v2") return new Response(null, { status: 404 });
      if (JSON.parse(String(init?.body)).country) return new Promise<Response>(() => {});
      return new Response(JSON.stringify({ needs_country: true }), { status: 412, headers: { "content-type": "application/json" } });
    }));
    render(<InstallProvider onInstall={() => {}} onUninstall={() => {}}><Buttons /></InstallProvider>);
    fireEvent.click(screen.getByRole("button", { name: "alpha" }));
    await screen.findByRole("dialog");
    fireEvent.click(screen.getByRole("button", { name: "bravo" }));
    await new Promise((r) => setTimeout(r, 20));
    const first = screen.getByRole("dialog");
    fireEvent.change(within(first).getByRole("combobox"), { target: { value: "GB" } });
    fireEvent.click(within(first).getByRole("button", { name: "Save and continue" }));
    const next = await screen.findByRole("dialog");
    expect(next).toHaveAccessibleName("bravo country");
    expect(within(next).queryByRole("button", { name: /saving/i })).toBeNull();
    expect(within(next).getByRole("button", { name: "Cancel" })).toBeEnabled();
  });
});
