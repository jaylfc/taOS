import { render, screen, waitFor } from "@testing-library/react";
import { describe, it, expect, vi, afterEach } from "vitest";
import { ClusterApp } from "../ClusterApp";
import { AgentAccessLine } from "../ClusterApp.agentAccess";

function respond(body: unknown, ok = true) {
  vi.stubGlobal("fetch", vi.fn(async () => ({ ok, status: ok ? 200 : 500, json: async () => body })));
}

// jsdom lays nothing out: the split view picks its layout from innerWidth and
// matchMedia, so both have to agree on the width.
function setWidth(width: number) {
  Object.defineProperty(window, "innerWidth", { configurable: true, value: width });
  Object.defineProperty(window, "matchMedia", {
    configurable: true,
    value: (query: string) => ({
      matches: width <= Number(/max-width:\s*(\d+)px/.exec(query)?.[1] ?? -1),
      media: query,
      addEventListener() {},
      removeEventListener() {},
    }),
  });
}

afterEach(() => {
  vi.unstubAllGlobals();
  setWidth(1024);
});

describe("AgentAccessLine", () => {
  it("says taOS can run agents here", async () => {
    respond({ ready: true, reason: "" });
    render(<AgentAccessLine workerName="box one" />);
    expect(await screen.findByText("taOS can run agents here")).toBeTruthy();
    expect(fetch).toHaveBeenCalledWith("/api/cluster/workers/box%20one/agent-access", expect.anything());
  });

  it("gives the reason why not", async () => {
    respond({ ready: false, reason: "no incus access is set up for this worker" });
    render(<AgentAccessLine workerName="box" />);
    expect(
      await screen.findByText("taOS cannot run agents here: no incus access is set up for this worker"),
    ).toBeTruthy();
  });

  it("never claims yes when the check fails", async () => {
    respond({}, false);
    render(<AgentAccessLine workerName="box" />);
    expect(await screen.findByText(/could not check this worker/)).toBeTruthy();
  });

  it.each([1280, 390])("is on the worker detail at %ipx", async (width) => {
    setWidth(width);
    const worker = { name: "box", url: "http://10.0.0.5", status: "online", platform: "linux" };
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string) => ({
        ok: true,
        status: 200,
        headers: { get: () => "application/json" },
        json: async () =>
          url.endsWith("/agent-access")
            ? { ready: true, reason: "" }
            : url === "/api/cluster/workers"
              ? [worker]
              : [],
      })),
    );
    render(<ClusterApp windowId="w" />);
    // Only the phone layout has the sliding single-pane view.
    expect(screen.queryByTestId("mobile-split-view") !== null).toBe(width < 768);
    (await screen.findAllByText("box"))[0]!.click();
    expect(await screen.findByText("taOS can run agents here")).toBeTruthy();
    const checks = () => vi.mocked(fetch).mock.calls.filter(([u]) => String(u).endsWith("/agent-access")).length;
    const before = checks();
    screen.getByRole("button", { name: "Refresh cluster workers", hidden: true }).click();
    await waitFor(() => expect(checks()).toBeGreaterThan(before));
  });
});
