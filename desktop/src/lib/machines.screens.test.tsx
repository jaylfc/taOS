/** The screens themselves: what they call each machine (tsk-cpy76b). */
import { render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ModelHostBadge } from "@/apps/ActivityApp.hostBadge";
import { AgentRow } from "@/apps/agents/AgentRow";
import { ClusterApp } from "@/apps/ClusterApp";
import { ClusterResourcesPanel } from "@/apps/ClusterApp.resources";
import { TargetOptions } from "@/apps/StoreApp/DevicePillBar";
import { forgetComputers } from "@/lib/machines";

const controller = { device_id: "dl-1111111111111111", device_name: "hearth", is_controller: true };
const desk = { device_id: "worker:deskbox:aaaa", device_name: "deskbox", is_controller: false };
/** Signed in on the worker: the case where the controller read as "this device". */
let who: Record<string, unknown> = { ...desk, controller };

const workers = [
  { name: "local", platform: "local", status: "online", capabilities: [], backends: [], models: [], ...controller },
  { name: "deskbox", platform: "linux", status: "online", capabilities: [], backends: [], models: [], ...desk },
];

beforeEach(() => {
  forgetComputers();
  who = { ...desk, controller };
  vi.stubGlobal("fetch", vi.fn((input: unknown) => {
    const url = String(input);
    const body = url.startsWith("/api/cluster/this-computer") ? who : url.startsWith("/api/cluster/workers") ? workers : {};
    return Promise.resolve(new Response(JSON.stringify(body), { headers: { "Content-Type": "application/json" } }));
  }));
});
afterEach(() => {
  vi.unstubAllGlobals();
  forgetComputers();
});

describe("screens name machines", () => {
  it("Cluster lists the controller by name and marks only this computer", async () => {
    render(<ClusterApp windowId="w1" />);
    await waitFor(() => expect(screen.getAllByText(/^deskbox, this computer/).length).toBeGreaterThan(0));
    expect(screen.getAllByText("hearth, Controller").length).toBeGreaterThan(0);
    expect(screen.queryByText("local")).toBeNull();
    expect(screen.queryByText("This device")).toBeNull();
  });

  it("the Cluster resources table and its filter never say local", async () => {
    const row = (name: string, worker: string, ids: object) => ({
      id: name, type: "agent" as const, name, worker, project: null, state: "running",
      cpu_cores: null, memory_mb: null, warnings: [], ...ids,
    });
    render(<ClusterResourcesPanel loading={false} data={{ generated_at: 1, errors: [], resources: [
      row("alice", "local", controller), row("bob", "deskbox", desk)] }} />);
    const table = screen.getByRole("table");
    await waitFor(() => expect(within(table).getByText("deskbox, this computer")).toBeInTheDocument());
    expect(within(table).getByText("hearth, Controller")).toBeInTheDocument();
    expect(within(screen.getByLabelText("Worker")).queryByText("local")).toBeNull();
  });

  it("the Store target picker shows names and still sends local", async () => {
    render(<select aria-label="target"><TargetOptions targets={[
      { name: "local", label: "hearth", ...controller },
      { name: "deskbox", label: "deskbox", ...desk },
    ]} /></select>);
    const option = await screen.findByRole("option", { name: "hearth, Controller" });
    expect(option).toHaveValue("local");
    await screen.findByRole("option", { name: "deskbox, this computer" });
  });

  it("an agent row names the machine the agent runs on", async () => {
    render(<AgentRow
      agent={{ name: "scout", display_name: "Scout", host: "container.local", color: "#000", status: "running",
        vectors: 1, paused: false, ...controller }}
      diskState={null} latestByFramework={{}} onViewLogs={vi.fn()} onViewSkills={vi.fn()}
      onViewMessages={vi.fn()} onDelete={vi.fn()} onResume={vi.fn()} />);
    await waitFor(() => expect(screen.getAllByTitle("Host: hearth, Controller").length).toBeGreaterThan(0));
  });

  it("Activity badges the controller's model only from another computer", async () => {
    const badge = <ModelHostBadge host="controller" row={controller} />;
    const there = render(badge);
    await screen.findByLabelText("Hosted on hearth, Controller");
    there.unmount();
    forgetComputers();
    who = { ...controller, controller };
    const here = render(badge);
    await waitFor(() => expect(fetch).toHaveBeenCalledTimes(2));
    expect(here.container.textContent).toBe("");
  });

  it("Activity gives no badge for a model whose machine is not known", () => {
    const { container } = render(
      <ModelHostBadge host="away" row={{ device_id: null, device_name: null, is_controller: null }} />);
    expect(container.textContent).toBe("");
  });
});
