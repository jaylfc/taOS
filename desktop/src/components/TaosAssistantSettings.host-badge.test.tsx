// @vitest-environment jsdom
import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { render, screen } from "@testing-library/react";
import { TaosAssistantSettings } from "./TaosAssistantSettings";
import { useTaosAgentStore } from "@/stores/taos-agent-store";

// #760: the taOS Agent settings header shows the saved (current) model —
// when that model is worker-hosted it must carry the shared HostBadge.
// ModelPickerFlow is mocked out so the only badge that can appear is the
// saved-state one in the header.

vi.mock("@/lib/models", () => ({
  loadAgentModels: vi.fn(async () => [
    { id: "worker-model", name: "Worker Model", host: "gpu-box", hostKind: "worker" },
  ]),
}));

vi.mock("./ModelPickerFlow", () => ({ ModelPickerFlow: () => null }));

const mockFetch = vi.fn();

beforeEach(() => {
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
});
