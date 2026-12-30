import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { UpdatesPanel } from "./UpdatesPanel";

const jResp = (b: any) => Promise.resolve({ ok: true, json: async () => b } as any);

const BASE_FETCH = async (url: string) => {
  if (url === "/api/preferences/auto-update") return jResp({ check_enabled: true });
  if (url === "/api/settings/update-check")
    return jResp({ has_updates: false, current_version: "1.0.0-beta.2", current_commit: "abc x" });
  if (url === "/api/settings/update-status") return jResp({ current_sha: "abc", pending_restart_sha: null });
  if (url === "/api/settings/branches") return jResp({ branches: ["master", "dev"], current: "dev" });
  if (url === "/api/settings/update-channel") return jResp({ status: "switching", branch: "master" });
  if (url === "/api/apps/optional/catalog") return jResp({ apps: [] });
  return jResp({});
};

beforeEach(() => {
  global.fetch = vi.fn(BASE_FETCH) as any;
});

const PREVIEW = {
  plan: null,
  active: false,
  preview: {
    target: { commit: "def22222222222222222222222222222222222222", branch: "main", taosmd_commit: null, date: "2026-12-30T11:00:00Z" },
    devices: [
      { device: "c1", name: "This computer", kind: "controller", running: "abc11111111111111111111111111111111111111", running_date: "2026-12-29T10:00:00Z", needed: true },
      { device: "w1", name: "Office", kind: "worker", running: "abc11111111111111111111111111111111111111", running_date: "2026-12-29T10:00:00Z", needed: true },
    ],
    not_paired: [],
  },
};

describe("UpdatesPanel -- update everything card", () => {
  it("shows no buttons to a non-administrator when a preview is available", async () => {
    (global.fetch as any) = vi.fn(async (url: string) => {
      if (url === "/auth/me") return jResp({ user: { is_admin: false } });
      if (url === "/api/updates/plan") return jResp(PREVIEW);
      if (url === "/api/preferences/auto-update") return jResp({ check_enabled: true });
      if (url === "/api/settings/update-check") return jResp({ has_updates: false, current_version: "1.0.0", current_commit: "abc x" });
      if (url === "/api/settings/update-status") return jResp({ current_sha: "abc", pending_restart_sha: null });
      if (url === "/api/settings/branches") return jResp({ branches: ["master"], current: "master" });
      if (url === "/api/apps/optional/catalog") return jResp({ apps: [] });
      return jResp({});
    });
    render(<UpdatesPanel />);
    await waitFor(() => expect(screen.getByText("This computer")).toBeInTheDocument());
    expect(screen.getByText("Office")).toBeInTheDocument();
    expect(screen.getByText("Only an administrator can start this.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Check now" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Update everything" })).toBeNull();
  });

  it("keeps the preview card and shows restarting status when the controller restarts", async () => {
    let planCalls = 0;
    (global.fetch as any) = vi.fn(async (url: string) => {
      if (url === "/auth/me") return jResp({ user: { is_admin: true } });
      if (url === "/api/updates/plan") {
        planCalls += 1;
        if (planCalls === 1) return jResp(PREVIEW);
        throw new Error("network down");
      }
      if (url === "/api/preferences/auto-update") return jResp({ check_enabled: true });
      if (url === "/api/settings/update-check") return jResp({ has_updates: false, current_version: "1.0.0", current_commit: "abc x" });
      if (url === "/api/settings/update-status") return jResp({ current_sha: "abc", pending_restart_sha: null });
      if (url === "/api/settings/branches") return jResp({ branches: ["master"], current: "master" });
      if (url === "/api/apps/optional/catalog") return jResp({ apps: [] });
      return jResp({});
    });
    render(<UpdatesPanel />);
    await waitFor(() => expect(screen.getByText("This computer")).toBeInTheDocument());
    window.dispatchEvent(new Event("taos:updates-plan-changed"));
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("The controller is restarting. This goes on by itself."));
    expect(screen.getByText("This computer")).toBeInTheDocument();
  });
});
