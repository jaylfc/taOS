/**
 * StoreApp — an install change invalidates the app's recorded runtime
 * host (#760, review round 5). If the installed-v2 refresh after an
 * uninstall/reinstall fails, the old host entry must not survive: the
 * app may now run on a different machine, so naming the old one would
 * name the wrong machine. Hosts of unaffected apps are preserved.
 */
import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { render, screen, fireEvent, waitFor, cleanup } from "@testing-library/react";
import { StoreApp } from "./index";

const ALPHA = {
  id: "alpha-service",
  name: "Alpha Service",
  type: "service",
  version: "1.0.0",
  description: "Alpha",
  installed: true,
  compat: "green",
};
const BETA = {
  id: "beta-service",
  name: "Beta Service",
  type: "service",
  version: "1.0.0",
  description: "Beta",
  installed: true,
  compat: "green",
};
const GAMMA = {
  id: "gamma-service",
  name: "Gamma Service",
  type: "service",
  version: "1.0.0",
  description: "Gamma",
  installed: false,
  compat: "green",
};

const TARGETS = [
  { name: "local", label: "This controller", type: "local" },
  { name: "gpu-box", label: "gpu-box", type: "remote", addr: "https://192.168.1.20:8443" },
  { name: "gpu-box-2", label: "gpu-box-2", type: "remote", addr: "https://192.168.1.30:8443" },
  { name: "gpu-box-3", label: "gpu-box-3", type: "remote", addr: "https://192.168.1.40:8443" },
];

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });

// Once true, every installed-v2 refresh fails (HTTP 503), so the store
// keeps whatever runtime-host map it already holds unless the install
// handlers invalidate the changed app's entry themselves.
let refreshFails = false;

function makeFetch() {
  return vi.fn(async (url: string, init?: RequestInit) => {
    const u = String(url);
    if (u === "/api/store/catalog") return json([ALPHA, BETA, GAMMA]);
    if (u === "/api/cluster/install-targets") return json(TARGETS);
    if (u === "/api/store/installed-v2") {
      if (refreshFails) return json({ error: "unavailable" }, 503);
      return json({
        installed: [
          { app_id: "alpha-service", runtime_host: "192.168.1.20" },
          { app_id: "beta-service", runtime_host: "192.168.1.30" },
          // Stale entry for an app that is not installed: it records the
          // machine gamma ran on before it was removed elsewhere.
          { app_id: "gamma-service", runtime_host: "192.168.1.40" },
        ],
      });
    }
    if (u === "/api/store/uninstall" && init?.method === "POST") return json({ status: "uninstalled" });
    if (u === "/api/store/install-v2" && init?.method === "POST") return json({ status: "installed" });
    if (u === "/api/agents") return json([]);
    return new Response(null, { status: 404 });
  });
}

beforeEach(() => {
  refreshFails = false;
  if (!Element.prototype.scrollTo) {
    Element.prototype.scrollTo = (() => {}) as typeof Element.prototype.scrollTo;
  }
  if (!window.matchMedia) {
    Object.defineProperty(window, "matchMedia", {
      writable: true,
      value: vi.fn().mockImplementation((q: string) => ({
        matches: false, media: q, onchange: null,
        addListener: vi.fn(), removeListener: vi.fn(),
        addEventListener: vi.fn(), removeEventListener: vi.fn(), dispatchEvent: vi.fn(),
      })),
    });
  }
});

afterEach(() => { cleanup(); vi.restoreAllMocks(); });

async function goToServicesTab() {
  const servicesBtn = await screen.findByRole("button", { name: /^services$/i });
  fireEvent.click(servicesBtn);
}

describe("StoreApp runtime-host invalidation (#760)", () => {
  it("drops the old host after uninstall + reinstall when the refresh fails, keeping other apps' hosts", async () => {
    global.fetch = makeFetch() as any;
    render(<StoreApp windowId="test" />);
    await goToServicesTab();

    // Both installed apps badge their machines after the initial load.
    expect(await screen.findByRole("img", { name: "Hosted on gpu-box" })).toBeTruthy();
    expect(screen.getByRole("img", { name: "Hosted on gpu-box-2" })).toBeTruthy();

    refreshFails = true;

    fireEvent.click(screen.getByRole("button", { name: /uninstall alpha service/i }));
    await screen.findByRole("button", { name: /install alpha service/i });

    fireEvent.click(screen.getByRole("button", { name: /install alpha service/i }));
    await screen.findByRole("button", { name: /uninstall alpha service/i });

    // Alpha is installed again, but its recorded host was invalidated and
    // the refresh never succeeded — no badge may name the old machine.
    await waitFor(() =>
      expect(screen.queryByRole("img", { name: "Hosted on gpu-box" })).toBeNull());
    // Beta was never touched: its host badge stays.
    expect(screen.getByRole("img", { name: "Hosted on gpu-box-2" })).toBeTruthy();
  });

  it("drops a stale host entry when installing an app whose refresh then fails", async () => {
    global.fetch = makeFetch() as any;
    render(<StoreApp windowId="test" />);
    await goToServicesTab();
    await screen.findByRole("button", { name: /install gamma service/i });

    refreshFails = true;
    fireEvent.click(screen.getByRole("button", { name: /install gamma service/i }));
    await screen.findByRole("button", { name: /uninstall gamma service/i });

    // Gamma's only host record is the stale pre-install entry; with the
    // refresh failed it must not be shown as gamma's machine.
    await waitFor(() =>
      expect(screen.queryByRole("img", { name: "Hosted on gpu-box-3" })).toBeNull());
    // The untouched apps keep their badges.
    expect(screen.getByRole("img", { name: "Hosted on gpu-box" })).toBeTruthy();
    expect(screen.getByRole("img", { name: "Hosted on gpu-box-2" })).toBeTruthy();
  });
});
