import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { render, screen, waitFor, cleanup, act } from "@testing-library/react";

// #760: the install targets carry the machine names for the badges. If the
// request made when the Store opens fails, the next install or uninstall
// fetches them again together with the installed apps.

const captured = vi.hoisted(() => ({ props: null as null | Record<string, any> }));
vi.mock("./MobileStore", () => ({
  MobileStore: (props: Record<string, any>) => { captured.props = props; return <div>mobile store</div>; },
}));
vi.mock("@/hooks/use-is-mobile", () => ({ useIsMobile: () => true }));

import { StoreApp } from "./index";

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });

let targetCalls = 0;

beforeEach(() => {
  targetCalls = 0;
  captured.props = null;
  vi.stubGlobal("fetch", vi.fn(async (url: string) => {
    if (url === "/api/store/catalog") return json([{ id: "searxng", name: "SearXNG", type: "service", version: "1", installed: true }]);
    if (url === "/api/store/installed-v2") return json({ installed: [{ app_id: "searxng", runtime_host: "192.168.1.20" }] });
    if (url === "/api/agents") return json([]);
    if (url === "/api/cluster/install-targets") {
      targetCalls += 1;
      return targetCalls === 1
        ? json({ error: "starting" }, 503)
        : json([{ name: "gpu-box", label: "gpu-box", type: "remote", addr: "https://192.168.1.20:8443" }]);
    }
    return new Response(null, { status: 404 });
  }));
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

describe("StoreApp install targets (#760)", () => {
  it("fetches the targets again after an install", async () => {
    render(<StoreApp windowId="w" />);
    await screen.findByText("mobile store");
    await waitFor(() => expect(targetCalls).toBe(1));
    expect(captured.props!.installTargets.some((t: { name: string }) => t.name === "gpu-box")).toBe(false);
    await act(async () => { captured.props!.onInstall("searxng"); });
    await waitFor(() =>
      expect(captured.props!.installTargets.some((t: { name: string }) => t.name === "gpu-box")).toBe(true));
  });
});
