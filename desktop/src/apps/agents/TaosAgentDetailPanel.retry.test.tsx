// @vitest-environment jsdom
import { describe, it, expect, vi, afterEach } from "vitest";
import { render, screen, fireEvent, cleanup } from "@testing-library/react";
import { TaosAgentDetailPanel } from "./TaosAgentDetailPanel";

// #760 follow-up: the panel prefetches the model catalog on mount so the
// saved-state badges can resolve. If that prefetch comes back empty (a
// transient endpoint failure), opening the picker must retry the load
// instead of latching the empty catalog for the panel's lifetime.

const loader = vi.hoisted(() => ({ calls: 0 }));

vi.mock("@/lib/taos-agent-api", () => ({
  fetchTaosAgentConfig: async () => ({
    model: "worker-model",
    permitted_models: [],
    persona: "",
    key_masked: null,
    framework: "opencode",
    system: true,
  }),
  setTaosAgentModel: async () => {},
  setTaosAgentPermitted: async () => ({ permitted_models: [] }),
  setTaosAgentPersona: async () => ({ persona: "" }),
}));

vi.mock("@/lib/models", () => {
  const loadMock = async () => {
    loader.calls += 1;
    if (loader.calls === 1) return []; // mount prefetch fails empty
    return [
      { key: "worker:gpu-box:ollama:worker-model", id: "worker-model", name: "Worker Model", host: "gpu-box", hostKind: "worker" },
    ];
  };
  return {
    loadAgentModels: loadMock,
    loadAgentModelsWithStatus: async () => ({ models: await loadMock(), failedSources: [] as string[] }),
  };
});

// Probe modal: renders the names of the models it is given while open.
vi.mock("@/components/ModelPickerModal", () => ({
  ModelPickerModal: ({ open, models }: { open: boolean; models: { id: string; name: string }[] }) =>
    open ? (
      <div data-testid="picker-probe">
        {models.map((m) => (
          <span key={m.id}>{m.name}</span>
        ))}
      </div>
    ) : null,
}));
vi.mock("./TaosAgentShellTab", () => ({ TaosAgentShellTab: () => null }));
vi.mock("./TaosAgentActivity", () => ({ TaosAgentActivity: () => null }));

afterEach(() => cleanup());

describe("TaosAgentDetailPanel catalog retry (#760)", () => {
  it("retries the catalog load when the picker opens after an empty prefetch", async () => {
    render(<TaosAgentDetailPanel onClose={() => {}} />);
    const changeBtn = await screen.findByRole("button", { name: /change taos agent model/i });
    fireEvent.click(changeBtn);
    expect(await screen.findByText("Worker Model")).toBeTruthy();
    expect(loader.calls).toBeGreaterThan(1);
  });
});
