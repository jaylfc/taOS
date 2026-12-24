// @vitest-environment jsdom
import { describe, it, expect, vi, afterEach } from "vitest";
import { render, screen, fireEvent, cleanup, act } from "@testing-library/react";
import { TaosAgentDetailPanel } from "./TaosAgentDetailPanel";

// #760 review follow-up (jaylfc / CodeRabbit threads 5032589130 +
// 5032589139):
//  1. The mount prefetch must not overwrite a newer picker load — a stale
//     completion is ignored (request counter).
//  2. A load where only the worker request failed must NOT count as
//     complete: loadAgentModels reports the failed source, and opening
//     the picker retries so worker models appear without reopening the
//     panel.

interface LoadResult { models: unknown[]; failedSources: string[] }

const state = vi.hoisted(() => ({
  impl: null as null | (() => Promise<LoadResult>),
}));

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

vi.mock("@/lib/models", () => ({
  loadAgentModels: async () => (await state.impl!()).models,
  loadAgentModelsWithStatus: async () => state.impl!(),
}));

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

const newerModel = { key: "worker:gpu-box:newer-model", id: "newer-model", name: "Newer Model", host: "gpu-box", hostKind: "worker" };
const staleModel = { key: "worker:old-box:stale-model", id: "stale-model", name: "Stale Model", host: "old-box", hostKind: "worker" };
const workerModel = { key: "worker:gpu-box:worker-model", id: "worker-model", name: "Worker Model", host: "gpu-box", hostKind: "worker" };

describe("TaosAgentDetailPanel model-load race + partial failure (#760)", () => {
  it("ignores the stale mount prefetch when a newer picker load finished first", async () => {
    let resolveStale!: (r: LoadResult) => void;
    const stalePromise = new Promise<LoadResult>((res) => { resolveStale = res; });
    let calls = 0;
    state.impl = () => {
      calls += 1;
      return calls === 1 ? stalePromise : Promise.resolve({ models: [newerModel], failedSources: [] });
    };
    render(<TaosAgentDetailPanel onClose={() => {}} />);
    const changeBtn = await screen.findByRole("button", { name: /change taos agent model/i });
    fireEvent.click(changeBtn);
    expect(await screen.findByText("Newer Model")).toBeTruthy();
    await act(async () => { resolveStale({ models: [staleModel], failedSources: [] }); });
    expect(screen.queryByText("Stale Model")).toBeNull();
    expect(screen.getByText("Newer Model")).toBeTruthy();
  });

  it("retries on picker open when the first load reported a failed worker source", async () => {
    let calls = 0;
    state.impl = () => {
      calls += 1;
      return Promise.resolve(
        calls === 1
          ? { models: [{ key: "controller:ctrl-model", id: "ctrl-model", name: "Controller Model", host: "controller", hostKind: "controller" }], failedSources: ["workers"] }
          : { models: [workerModel], failedSources: [] },
      );
    };
    render(<TaosAgentDetailPanel onClose={() => {}} />);
    const changeBtn = await screen.findByRole("button", { name: /change taos agent model/i });
    fireEvent.click(changeBtn);
    expect(await screen.findByText("Worker Model")).toBeTruthy();
    expect(calls).toBeGreaterThan(1);
  });
});
