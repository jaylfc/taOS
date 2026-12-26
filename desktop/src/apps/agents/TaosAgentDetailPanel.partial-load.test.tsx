// @vitest-environment jsdom
import { describe, it, expect, vi, afterEach } from "vitest";
import { render, screen, fireEvent, cleanup, act } from "@testing-library/react";
import { TaosAgentDetailPanel } from "./TaosAgentDetailPanel";

// #760: a load where one source failed is settled (nothing is running any
// more) but not complete. The picker text follows "settled"; the retry and
// the saved-model badges follow "complete", because an id that exists on two
// machines looks unique while one of them is missing from the list.

interface LoadResult { models: unknown[]; failedSources: string[] }

const state = vi.hoisted(() => ({ impl: null as null | (() => Promise<LoadResult>) }));

vi.mock("@/lib/taos-agent-api", () => ({
  fetchTaosAgentConfig: async () => ({
    model: "shared-model",
    permitted_models: ["shared-model"],
    persona: "",
    key_masked: null,
    framework: "opencode",
    system: true,
  }),
  setTaosAgentModel: async () => {},
  setTaosAgentPermitted: async () => ({ permitted_models: [] }),
  setTaosAgentPersona: async () => ({ persona: "" }),
}));

vi.mock("@/lib/models", () => ({ loadAgentModelsWithStatus: async () => state.impl!() }));

vi.mock("@/components/ModelPickerModal", () => ({
  ModelPickerModal: ({ open, models, modelsLoaded }: {
    open: boolean; modelsLoaded: boolean; models: { id: string; name: string }[];
  }) => open ? (
    <div data-testid="picker-probe">
      <span>{modelsLoaded ? "settled" : "loading"}</span>
      {models.map((m) => <span key={m.id}>{m.name}</span>)}
    </div>
  ) : null,
}));
vi.mock("./TaosAgentShellTab", () => ({ TaosAgentShellTab: () => null }));
vi.mock("./TaosAgentActivity", () => ({ TaosAgentActivity: () => null }));

afterEach(() => cleanup());

const onWorker = { id: "shared-model", name: "Shared Model", host: "gpu-box", hostKind: "worker" };

async function openPicker() {
  const btn = await screen.findByRole("button", { name: /change taos agent model/i });
  await act(async () => { fireEvent.click(btn); });
}

describe("TaosAgentDetailPanel after a partial load (#760)", () => {
  it("shows no saved-model badge while a source is missing, but lists the partial models", async () => {
    state.impl = async () => ({ models: [onWorker], failedSources: ["controller"] });
    render(<TaosAgentDetailPanel onClose={() => {}} />);
    await openPicker();
    expect(await screen.findByText("Shared Model")).toBeTruthy();
    expect(screen.queryByRole("img", { name: /hosted on/i })).toBeNull();
  });

  it("shows the badge in both places once a retry completes the list", async () => {
    let calls = 0;
    state.impl = async () => ({ models: [onWorker], failedSources: ++calls === 1 ? ["controller"] : [] });
    render(<TaosAgentDetailPanel onClose={() => {}} />);
    await openPicker();
    expect((await screen.findAllByRole("img", { name: "Hosted on gpu-box" })).length).toBe(2);
  });

  it("stops saying it is loading when the load settles with a failed source", async () => {
    let calls = 0;
    let finish!: (r: LoadResult) => void;
    state.impl = () => {
      calls += 1;
      if (calls === 1) return Promise.resolve({ models: [], failedSources: ["workers"] });
      return new Promise<LoadResult>((res) => { finish = res; });
    };
    render(<TaosAgentDetailPanel onClose={() => {}} />);
    await openPicker();
    expect(screen.getByText("loading")).toBeTruthy();
    await act(async () => { finish({ models: [], failedSources: ["workers"] }); });
    expect(screen.getByText("settled")).toBeTruthy();
  });

  it("stops saying it is loading when the load throws", async () => {
    state.impl = () => Promise.reject(new Error("offline"));
    render(<TaosAgentDetailPanel onClose={() => {}} />);
    await openPicker();
    expect(await screen.findByText("settled")).toBeTruthy();
  });
});
