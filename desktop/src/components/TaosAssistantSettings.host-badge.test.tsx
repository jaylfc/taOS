// @vitest-environment jsdom
import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { render, screen } from "@testing-library/react";
import { TaosAssistantSettings } from "./TaosAssistantSettings";
import { useTaosAgentStore } from "@/stores/taos-agent-store";

// #760: the taOS Agent settings header shows the saved (current) model —
// when that model is worker-hosted it must carry the shared HostBadge.
// ModelPickerFlow is mocked out so the only badge that can appear is the
// saved-state one in the header.

const catalog = vi.hoisted(() => ({
  models: [
    { id: "worker-model", name: "Worker Model", host: "gpu-box", hostKind: "worker" as const },
  ] as { id: string; name: string; host: string; hostKind: "controller" | "worker" | "cloud" }[],
  failedSources: [] as string[],
}));

vi.mock("@/lib/models", () => ({
  loadAgentModels: vi.fn(async () => catalog.models),
  loadAgentModelsWithStatus: vi.fn(async () => ({ models: catalog.models, failedSources: catalog.failedSources })),
}));

vi.mock("./ModelPickerFlow", () => ({ ModelPickerFlow: () => null }));

const mockFetch = vi.fn();

beforeEach(() => {
  catalog.failedSources = [];
  catalog.models = [
    { id: "worker-model", name: "Worker Model", host: "gpu-box", hostKind: "worker" },
  ];
  useTaosAgentStore.setState({
    isOpen: false,
    messages: [],
    model: "worker-model",
    streaming: false,
    settingsOpen: true,
  });
  mockFetch.mockImplementation(() =>
    Promise.resolve({ ok: true, json: async () => ({}) }),
  );
  vi.stubGlobal("fetch", mockFetch);
});

afterEach(() => {
  vi.unstubAllGlobals();
  vi.clearAllMocks();
});

describe("TaosAssistantSettings saved-state host badge (#760)", () => {
  it("badges the current model in the header when it is worker-hosted", async () => {
    render(<TaosAssistantSettings open={true} onClose={vi.fn()} />);
    expect(await screen.findByRole("img", { name: "Hosted on gpu-box" })).toBeTruthy();
  });

  it("shows no badge when the saved id exists on more than one host", async () => {
    // The saved settings hold only the bare model id; when the catalog has
    // that id on two workers, no single host can be named truthfully.
    catalog.models = [
      { id: "worker-model", name: "Worker Model", host: "gpu-box", hostKind: "worker" },
      { id: "worker-model", name: "Worker Model", host: "gpu-box-2", hostKind: "worker" },
    ];
    render(<TaosAssistantSettings open={true} onClose={vi.fn()} />);
    // Wait for the model name itself to render (catalog applied), then
    // assert neither host was badged.
    expect(await screen.findAllByText("worker-model")).toBeTruthy();
    expect(screen.queryByRole("img", { name: /hosted on/i })).toBeNull();
  });

  it("shows no badge while a source is missing from the catalog", async () => {
    // The controller did not answer, so an id it also has looks unique.
    catalog.failedSources = ["controller"];
    render(<TaosAssistantSettings open={true} onClose={vi.fn()} />);
    expect(await screen.findAllByText("worker-model")).toBeTruthy();
    await new Promise((r) => setTimeout(r, 0));
    expect(screen.queryByRole("img", { name: /hosted on/i })).toBeNull();
  });
});
