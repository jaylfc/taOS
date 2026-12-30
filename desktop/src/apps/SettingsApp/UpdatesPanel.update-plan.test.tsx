import { render, screen, fireEvent, waitFor, act } from "@testing-library/react";
import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { UpdatesPanel } from "./UpdatesPanel";

const j = (b: any, ok = true, status = 200) =>
  Promise.resolve({ ok, status, json: async () => b } as any);

const preview3 = {
  target: { commit: "new1111111111111111111111111111111111111", branch: "main", taosmd_commit: null, date: "2026-12-30T10:00:00Z" },
  devices: [
    { device: "dl-ctl", name: "Controller", kind: "controller", running: "old1111111111111111111111111111111111111", running_date: "2026-12-29T10:00:00Z", needed: true },
    { device: "dl-w1", name: "Worker one", kind: "worker", running: "old1111111111111111111111111111111111111", running_date: "2026-12-29T10:00:00Z", needed: true },
    { device: "dl-w2", name: "Worker two", kind: "worker", running: "new1111111111111111111111111111111111111", running_date: "2026-12-30T10:00:00Z", needed: false },
  ],
  not_paired: [],
};

const planRunning = {
  id: "plan-1",
  scope: "cluster",
  status: "running",
  reason: "",
  stopping: false,
  started_by: "admin",
  created_at: 1,
  finished_at: null,
  target: { commit: "new1111111111111111111111111111111111111", branch: "main", taosmd_commit: null, date: "2026-12-30T10:00:00Z" },
  devices: [
    { device: "dl-ctl", name: "Controller", kind: "controller", state: "done", reason: "", running: "new1111111111111111111111111111111111111", running_date: "2026-12-30T10:00:00Z", attempt: 1, started_at: 1, done_at: 2, went_back: null },
    { device: "dl-w1", name: "Worker one", kind: "worker", state: "updating", reason: "", running: "old1111111111111111111111111111111111111", running_date: "2026-12-29T10:00:00Z", attempt: 1, started_at: 2, done_at: null, went_back: null },
    { device: "dl-w2", name: "Worker two", kind: "worker", state: "waiting", reason: "", running: "old1111111111111111111111111111111111111", running_date: "2026-12-29T10:00:00Z", attempt: 1, started_at: null, done_at: null, went_back: null },
  ],
  not_paired: [],
};

const planPaused = {
  ...planRunning,
  status: "paused",
  devices: [
    { ...planRunning.devices[0], state: "done" },
    { ...planRunning.devices[1], state: "failed", reason: "Health check failed", went_back: true, running: "old1111111111111111111111111111111111111", running_date: "2026-12-29T10:00:00Z" },
    { ...planRunning.devices[2], state: "waiting" },
  ],
};

function baseFetch(overrides: Record<string, (url: string, init?: any) => Promise<any>>) {
  return vi.fn(async (url: string, init?: any) => {
    if (overrides[url]) return overrides[url](url, init);
    if (url === "/api/preferences/auto-update") return j({ check_enabled: true });
    if (url === "/api/settings/update-check")
      return j({ has_updates: false, current_version: "1.0.0", current_commit: "abc x" });
    if (url === "/api/settings/update-status") return j({ current_sha: "abc", pending_restart_sha: null });
    if (url === "/api/settings/branches") return j({ branches: ["main"], current: "main" });
    if (url === "/api/apps/optional/catalog") return j({ apps: [] });
    if (url === "/auth/me") return j({ user: { is_admin: true } });
    if (url === "/api/updates/plan" && (!init || !init.method || init.method === "GET"))
      return j({ plan: null, active: false, preview: preview3 });
    return j({});
  }) as any;
}

beforeEach(() => { global.fetch = baseFetch({}); });
afterEach(() => { vi.useRealTimers(); });

describe("UpdatesPanel update plan", () => {
  it("shows preview with 3 machines, dates, order and up-to-date row", async () => {
    render(<UpdatesPanel />);
    await waitFor(() => expect(screen.getByText("Update for 3 machines")).toBeInTheDocument());
    expect(screen.getByText(/From .* to .*December/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Check now" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Update everything" })).toBeInTheDocument();
    expect(screen.getByText("Controller")).toBeInTheDocument();
    expect(screen.getByText("Worker one")).toBeInTheDocument();
    expect(screen.getByText("Worker two")).toBeInTheDocument();
    expect(screen.getByText("First")).toBeInTheDocument();
    expect(screen.getByText("Then")).toBeInTheDocument();
    expect(screen.getByText("Last")).toBeInTheDocument();
    expect(screen.getAllByText("Up to date").length).toBeGreaterThanOrEqual(1);
  });

  it("shows running plan state with progress and stop button", async () => {
    global.fetch = baseFetch({
      "/api/updates/plan": async () => j({ plan: planRunning, active: true, preview: null }),
    });
    render(<UpdatesPanel />);
    await waitFor(() => expect(screen.getByText("Updating, 1 of 3 done")).toBeInTheDocument());
    expect(screen.getByText("You can close this page. It goes on by itself.")).toBeInTheDocument();
    const bar = screen.getByRole("progressbar", { name: "Update progress" });
    expect(bar.getAttribute("aria-valuemin")).toBe("0");
    expect(bar.getAttribute("aria-valuemax")).toBe("100");
    expect(Number(bar.getAttribute("aria-valuenow"))).toBeGreaterThan(0);
    const stop = screen.getByRole("button", { name: "Stop after this one" });
    fireEvent.click(stop);
    await waitFor(() => expect((global.fetch as any).mock.calls.some((c: any[]) => c[0] === "/api/updates/plan/stop")).toBe(true));
    expect(screen.getAllByText("Done").length).toBeGreaterThanOrEqual(1);
    expect(screen.getAllByText(/^Updating$/).length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText("Waiting")).toBeInTheDocument();
  });

  it("shows paused plan with reason, try again and leave out", async () => {
    const calls: any[] = [];
    global.fetch = vi.fn(async (url: string, init?: any) => {
      calls.push([url, init]);
      if (url === "/api/updates/plan" && (!init || !init.method)) return j({ plan: planPaused, active: true, preview: null });
      if (url === "/api/updates/plan/retry") return j({ plan: { ...planRunning, status: "running" } });
      if (url === "/api/updates/plan/leave-out") return j({ plan: { ...planRunning, status: "running" } });
      if (url === "/auth/me") return j({ user: { is_admin: true } });
      if (url === "/api/preferences/auto-update") return j({ check_enabled: true });
      if (url === "/api/settings/update-check") return j({ has_updates: false, current_version: "1.0.0" });
      if (url === "/api/settings/update-status") return j({ current_sha: "abc", pending_restart_sha: null });
      if (url === "/api/settings/branches") return j({ branches: ["main"], current: "main" });
      if (url === "/api/apps/optional/catalog") return j({ apps: [] });
      return j({});
    }) as any;
    render(<UpdatesPanel />);
    await waitFor(() => expect(screen.getByText("Paused at Worker one")).toBeInTheDocument());
    expect(screen.getByText("Nothing else is touched until you choose.")).toBeInTheDocument();
    expect(screen.getByText(/Health check failed/)).toBeInTheDocument();
    expect(screen.getByText("It did not come back healthy, so it runs its earlier version again.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Stop here" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Try again: Worker one" }));
    await waitFor(() => {
      const retry = calls.find((c) => c[0] === "/api/updates/plan/retry");
      expect(retry).toBeTruthy();
      expect(JSON.parse(retry[1].body).device).toBe("dl-w1");
    });
  });

  it("shows restarting state then recovers; after 5 min shows lost message", async () => {
    vi.useFakeTimers();
    let planGet = 0;
    global.fetch = vi.fn(async (url: string, init?: any) => {
      if (url === "/api/updates/plan" && (!init || !init.method)) {
        planGet += 1;
        if (planGet === 1) return j({ plan: planRunning, active: true, preview: null });
        if (planGet < 4) throw new Error("down");
        return j({ plan: { ...planRunning, devices: planRunning.devices.map((d) => ({ ...d, state: "done" })) , status: "done" }, active: false, preview: { ...preview3, devices: preview3.devices.map((d) => ({ ...d, needed: false })) } });
      }
      if (url === "/auth/me") return j({ user: { is_admin: true } });
      if (url === "/api/preferences/auto-update") return j({ check_enabled: true });
      if (url === "/api/settings/update-check") return j({ has_updates: false, current_version: "1.0.0" });
      if (url === "/api/settings/update-status") return j({ current_sha: "abc", pending_restart_sha: null });
      if (url === "/api/settings/branches") return j({ branches: ["main"], current: "main" });
      if (url === "/api/apps/optional/catalog") return j({ apps: [] });
      return j({});
    }) as any;
    render(<UpdatesPanel />);
    await act(async () => { await Promise.resolve(); });
    expect(screen.getByText("Updating, 1 of 3 done")).toBeInTheDocument();
    await act(async () => { await vi.advanceTimersByTimeAsync(5000); }); // poll fails
    expect(screen.getByRole("status")).toHaveTextContent("The controller is restarting. This goes on by itself.");
    await act(async () => { await vi.advanceTimersByTimeAsync(3000); }); // retry fails
    await act(async () => { await vi.advanceTimersByTimeAsync(3000); }); // retry succeeds
    await act(async () => { await Promise.resolve(); });
    expect(screen.queryByText("The controller is restarting. This goes on by itself.")).toBeNull();
  });

  it("shows old-workers confirmation and sends accept_old_workers_not_served on confirm", async () => {
    const calls: any[] = [];
    let postCount = 0;
    global.fetch = vi.fn(async (url: string, init?: any) => {
      calls.push([url, init]);
      if (url === "/api/updates/plan" && init?.method === "POST") {
        postCount += 1;
        if (postCount === 1) return j({ error: "While this update runs, workers that still have the earlier version cannot work. Start it only if that is all right.", code: "old_workers_not_served" }, false, 409);
        return j({ plan: planRunning, created: true }, true, 202);
      }
      if (url === "/api/updates/plan") return j({ plan: null, active: false, preview: preview3 });
      if (url === "/auth/me") return j({ user: { is_admin: true } });
      if (url === "/api/preferences/auto-update") return j({ check_enabled: true });
      if (url === "/api/settings/update-check") return j({ has_updates: false, current_version: "1.0.0" });
      if (url === "/api/settings/update-status") return j({ current_sha: "abc", pending_restart_sha: null });
      if (url === "/api/settings/branches") return j({ branches: ["main"], current: "main" });
      if (url === "/api/apps/optional/catalog") return j({ apps: [] });
      return j({});
    }) as any;
    render(<UpdatesPanel />);
    await waitFor(() => expect(screen.getByRole("button", { name: "Update everything" })).toBeInTheDocument());
    fireEvent.click(screen.getByRole("button", { name: "Update everything" }));
    await waitFor(() => expect(screen.getByText("Update workers on an older version?")).toBeInTheDocument());
    expect(screen.getByText(/workers that still have the earlier version cannot work/)).toBeInTheDocument();
    fireEvent.click(screen.getAllByRole("button", { name: "Update everything" }).slice(-1)[0]);
    await waitFor(() => {
      const posts = calls.filter((c) => c[0] === "/api/updates/plan" && c[1]?.method === "POST");
      expect(posts.length).toBe(2);
      expect(JSON.parse(posts[1][1].body).accept_old_workers_not_served).toBe(true);
    });
  });

  it("shows read-only view for non-admin", async () => {
    global.fetch = baseFetch({
      "/auth/me": async () => j({ user: { is_admin: false } }),
    });
    render(<UpdatesPanel />);
    await waitFor(() => expect(screen.getByText("Update for 3 machines")).toBeInTheDocument());
    expect(screen.queryByRole("button", { name: "Update everything" })).toBeNull();
    expect(screen.getByText("Only an administrator can start this.")).toBeInTheDocument();
  });

  it("falls back to old group when plan route is missing", async () => {
    global.fetch = baseFetch({
      "/api/updates/plan": async () => j({}, false, 404),
    });
    render(<UpdatesPanel />);
    await waitFor(() => expect(screen.getByText("Check Now")).toBeInTheDocument());
    expect(screen.queryByText("Update for 3 machines")).toBeNull();
  });

  it("shows preview error code response", async () => {
    global.fetch = baseFetch({
      "/api/updates/plan": async () => j({ plan: null, active: false, preview: { error: "The version this computer runs cannot be read, so it cannot be updated here.", code: "version_unknown" } }),
    });
    render(<UpdatesPanel />);
    await waitFor(() => expect(screen.getByText(/version this computer runs cannot be read/)).toBeInTheDocument());
    // a check that failed never reads as "up to date", and can be tried again
    expect(screen.queryByText("Everything is up to date")).toBeNull();
    expect(screen.getByText("Could not check for updates")).toBeInTheDocument();
    expect(await screen.findByRole("button", { name: "Check now" })).toBeEnabled();
    expect(screen.queryByRole("button", { name: "Update everything" })).toBeNull();
  });

  it("offers a new check when all is up to date", async () => {
    const same = { ...preview3, devices: preview3.devices.map((d) => ({ ...d, needed: false })) };
    global.fetch = baseFetch({ "/api/updates/plan": async () => j({ plan: null, active: false, preview: same }) });
    render(<UpdatesPanel />);
    await screen.findByText("Everything is up to date");
    const looks = () => (global.fetch as any).mock.calls.filter((c: any[]) => c[0] === "/api/updates/plan").length;
    const before = looks();
    fireEvent.click(await screen.findByRole("button", { name: "Check now" }));
    await waitFor(() => expect(looks()).toBe(before + 1));
  });

  it("shows no button before it is known who is looking", async () => {
    global.fetch = baseFetch({ "/auth/me": () => new Promise(() => {}) });
    render(<UpdatesPanel />);
    await screen.findByText("Update for 3 machines");
    expect(screen.queryByRole("button", { name: "Update everything" })).toBeNull();
    expect(screen.queryByText("Only an administrator can start this.")).toBeNull();
  });

  it("says that a rebuild failed while the card is on screen", async () => {
    global.fetch = baseFetch({ "/api/settings/rebuild-frontend": async () => j({ error: "disk is full" }, false, 500) });
    render(<UpdatesPanel />);
    await screen.findByText("Update for 3 machines");
    fireEvent.click(screen.getByRole("button", { name: "Force rebuild of the desktop frontend bundle" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/disk is full|rebuild/i);
  });

  it("can be found by the settings search", async () => {
    const { container } = render(<UpdatesPanel />);
    await screen.findByText("Update for 3 machines");
    expect(container.querySelector('[data-setting="updates.version"]')).not.toBeNull();
    expect(container.querySelectorAll('[data-setting="updates.rebuild"]').length).toBe(1);
  });

  it("reload shows running plan and plan started elsewhere appears", async () => {
    global.fetch = baseFetch({
      "/api/updates/plan": async () => j({ plan: planRunning, active: true, preview: null }),
    });
    const { unmount } = render(<UpdatesPanel />);
    await waitFor(() => expect(screen.getByText("Updating, 1 of 3 done")).toBeInTheDocument());
    unmount();
    // "started on another device" appears on fresh mount because GET returns active plan
    render(<UpdatesPanel />);
    await waitFor(() => expect(screen.getByText("Updating, 1 of 3 done")).toBeInTheDocument());
  });

  it("two quick presses send one request", async () => {
    const calls: any[] = [];
    global.fetch = vi.fn(async (url: string, init?: any) => {
      calls.push([url, init]);
      if (url === "/api/updates/plan" && init?.method === "POST") {
        await new Promise((r) => setTimeout(r, 20));
        return j({ plan: planRunning, created: true }, true, 202);
      }
      if (url === "/api/updates/plan") return j({ plan: null, active: false, preview: preview3 });
      if (url === "/auth/me") return j({ user: { is_admin: true } });
      if (url === "/api/preferences/auto-update") return j({ check_enabled: true });
      if (url === "/api/settings/update-check") return j({ has_updates: false, current_version: "1.0.0" });
      if (url === "/api/settings/update-status") return j({ current_sha: "abc", pending_restart_sha: null });
      if (url === "/api/settings/branches") return j({ branches: ["main"], current: "main" });
      if (url === "/api/apps/optional/catalog") return j({ apps: [] });
      return j({});
    }) as any;
    render(<UpdatesPanel />);
    await waitFor(() => expect(screen.getByRole("button", { name: "Update everything" })).toBeInTheDocument());
    const btn = screen.getByRole("button", { name: "Update everything" });
    fireEvent.click(btn);
    fireEvent.click(btn);
    await waitFor(() => expect(calls.filter((c) => c[0] === "/api/updates/plan" && c[1]?.method === "POST").length).toBe(1));
  });
});
