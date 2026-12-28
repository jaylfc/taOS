// @vitest-environment jsdom
import { describe, it, expect, vi, afterEach, beforeEach } from "vitest";
import { render, screen, cleanup } from "@testing-library/react";
import { AgentBrowsersApp } from "./AgentBrowsersApp";
import type { BrowserProfile } from "@/lib/agent-browsers";

// #760: browser profiles running on a remote node must carry the shared
// HostBadge (machine name + screen-reader label); a profile on the local
// node (the controller) gets no badge.

const PROFILES: BrowserProfile[] = [
  {
    id: "p-remote",
    agent_name: "agent-a",
    profile_name: "Remote Profile",
    node: "gpu-box",
    status: "stopped",
    container_id: null,
    created_at: 1,
    updated_at: 1,
  },
  {
    id: "p-local",
    agent_name: "agent-b",
    profile_name: "Local Profile",
    node: "local",
    status: "stopped",
    container_id: null,
    created_at: 1,
    updated_at: 1,
  },
];

vi.mock("@/lib/agent-browsers", () => ({
  listProfiles: async () => PROFILES,
  createProfile: async () => PROFILES[0],
  deleteProfile: async () => {},
  deleteProfileData: async () => {},
  startBrowser: async () => PROFILES[0],
  stopBrowser: async () => PROFILES[0],
  getScreenshot: async () => null,
  getLoginStatus: async () => ({ x: false, github: false, youtube: false, reddit: false }),
  assignAgent: async () => PROFILES[0],
  moveToNode: async () => PROFILES[0],
}));

vi.mock("@/hooks/use-is-mobile", () => ({ useIsMobile: () => false }));

beforeEach(() => {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => ({
      ok: true,
      headers: { get: () => "application/json" },
      json: async () => [],
    })),
  );
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("AgentBrowsersApp host badge (#760)", () => {
  it("badges the remote profile's node and leaves the local profile unbadged", async () => {
    render(<AgentBrowsersApp />);
    expect(await screen.findByText("Remote Profile")).toBeTruthy();
    expect(await screen.findByText("Local Profile")).toBeTruthy();
    expect(screen.getByRole("img", { name: "Hosted on gpu-box" })).toBeTruthy();
    expect(screen.queryByRole("img", { name: /hosted on local/i })).toBeNull();
    expect(screen.getAllByRole("img", { name: /hosted on/i })).toHaveLength(1);
  });
});
