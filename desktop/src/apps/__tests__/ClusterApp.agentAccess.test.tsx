import { render, screen } from "@testing-library/react";
import { describe, it, expect, vi, afterEach } from "vitest";
import { ClusterApp } from "../ClusterApp";
import { AgentAccessLine } from "../ClusterApp.agentAccess";

function respond(body: unknown, ok = true) {
  vi.stubGlobal("fetch", vi.fn(async () => ({ ok, status: ok ? 200 : 500, json: async () => body })));
}

function setWidth(width: number) {
  Object.defineProperty(window, "innerWidth", { configurable: true, value: width });
  window.dispatchEvent(new Event("resize"));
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
    (await screen.findAllByText("box"))[0]!.click();
    expect(await screen.findByText("taOS can run agents here")).toBeTruthy();
  });
});
