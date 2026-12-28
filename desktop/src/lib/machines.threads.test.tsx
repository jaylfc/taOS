import { render, screen, within, fireEvent, cleanup } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { ClusterResourcesPanel } from "@/apps/ClusterApp.resources";
import { ModelPickerFlow } from "@/components/ModelPickerFlow";
import { WorkerBadge } from "@/components/WorkerBadge";
import { forgetComputers } from "./machines";

const controller = { device_id: "dl-aaaa", device_name: "hearth", is_controller: true };
const namesake = { device_id: "worker:controller:4444", device_name: "controller", is_controller: false };

function serve() {
  vi.stubGlobal("fetch", vi.fn(async () => ({ ok: true, json: async () => ({ ...namesake, controller }) })));
}

afterEach(() => {
  cleanup();
  forgetComputers();
  vi.unstubAllGlobals();
});

describe("screens and a worker under a reserved name", () => {
  it("the resources search finds the controller by the name shown", async () => {
    serve();
    render(<ClusterResourcesPanel loading={false} data={{ generated_at: 1, errors: [], resources: [{
      id: "controller:local", type: "controller", name: "local", worker: "local", project: null,
      state: "running", cpu_cores: null, memory_mb: null, warnings: [], ...controller }] }} />);
    const table = screen.getByRole("table");
    await within(table).findAllByText(/hearth/);
    fireEvent.change(screen.getByRole("searchbox"), { target: { value: "hear" } });
    expect(within(table).getAllByText(/hearth/).length).toBeGreaterThan(0);
  });

  it("a backend chip keeps the worker's own identity", async () => {
    serve();
    render(<WorkerBadge name="controller" platform="linux" row={namesake} />);
    expect(await screen.findByText("controller, this computer")).toBeInTheDocument();
    expect(screen.getByTitle(/Backend on worker controller, this computer/)).toBeInTheDocument();
  });

  it("the model picker's worker list shows a namesake as itself", async () => {
    serve();
    render(<ModelPickerFlow onSelect={() => {}} models={[
      { id: "a", name: "a", host: "controller", hostKind: "worker", hostRow: namesake },
      { id: "b", name: "b", host: "deskbox", hostKind: "worker" }]} />);
    fireEvent.click(screen.getByRole("button", { name: /worker/i }));
    expect(await screen.findByText("controller, this computer")).toBeInTheDocument();
  });
});
