// @vitest-environment jsdom
import { describe, it, expect, vi, afterEach } from "vitest";
import { render, screen, cleanup } from "@testing-library/react";
import { TaosAgentDetailPanel } from "./TaosAgentDetailPanel";

// #760: agent settings' saved-state display — the current model and the
// permitted-model chips — must badge a worker-hosted model with the shared
// HostBadge, not just the picker dropdown.

vi.mock("@/lib/taos-agent-api", () => ({
  fetchTaosAgentConfig: async () => ({
    model: "worker-model",
    permitted_models: ["worker-model"],
    persona: "",
    key_masked: null,
    framework: "opencode",
    system: true,
  }),
  setTaosAgentModel: async () => {},
  setTaosAgentPermitted: async () => ({ permitted_models: ["worker-model"] }),
  setTaosAgentPersona: async () => ({ persona: "" }),
}));

vi.mock("@/lib/models", () => {
  const catalogMock = async () => [
    { key: "worker:gpu-box:ollama:worker-model", id: "worker-model", name: "Worker Model", host: "gpu-box", hostKind: "worker" },
  ];
  return {
    loadAgentModels: catalogMock,
    loadAgentModelsWithStatus: async () => ({ models: await catalogMock(), failedSources: [] as string[] }),
  };
});

vi.mock("@/components/ModelPickerModal", () => ({ ModelPickerModal: () => null }));
vi.mock("./TaosAgentShellTab", () => ({ TaosAgentShellTab: () => null }));
vi.mock("./TaosAgentActivity", () => ({ TaosAgentActivity: () => null }));

afterEach(() => cleanup());

describe("TaosAgentDetailPanel host badge (#760)", () => {
  it("badges the saved current model and the permitted chip", async () => {
    render(<TaosAgentDetailPanel onClose={() => {}} />);
    const badges = await screen.findAllByRole("img", { name: "Hosted on gpu-box" });
    // One for the current-model row, one for the permitted-model chip.
    expect(badges.length).toBe(2);
  });
});
