import { describe, it, expect, vi, afterEach } from "vitest";
import { render, screen, fireEvent, renderHook, act } from "@testing-library/react";
import { json } from "./agents-look.setup";

vi.mock("@/lib/framework-api", () => ({ fetchLatestFrameworks: async () => ({}) }));

import { useDeployWizard } from "../agents/deploy/use-deploy-wizard";
import { MemoryModeStep } from "../agents/deploy/MemoryModeStep";

type Reply = () => Promise<Response>;

function server(routes: Record<string, Reply> = {}) {
  const calls: { url: string; method: string; body: any }[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn((url: string, init?: RequestInit) => {
      const method = init?.method ?? "GET";
      calls.push({ url, method, body: init?.body ? JSON.parse(String(init.body)) : undefined });
      const hit = routes[`${method} ${url}`];
      if (hit) return hit();
      if (url === "/api/cluster/install-targets") return json([{ name: "local", friendly_name: "Controller", tier_id: "" }]);
      if (url === "/api/taosmd/default") return json({}, false, 404);
      return json({});
    }),
  );
  return calls;
}

let wizard: ReturnType<typeof useDeployWizard>;
function Step() {
  wizard = useDeployWizard(true, () => {});
  return <MemoryModeStep w={wizard} />;
}

const mode = (name: RegExp) => screen.getByRole("button", { name });
const BOTH = /^Both/;
const FRAMEWORK = /^Framework only/;
const TAOSMD = /^taOSmd only/;

async function deployed(calls: ReturnType<typeof server>) {
  await act(async () => {
    await wizard.handleDeploy();
  });
  return calls.filter((c) => c.url === "/api/agents/deploy").at(-1)!.body;
}

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe("the memory step can always be changed back", () => {
  it.each([["the Framework only button", () => fireEvent.click(mode(FRAMEWORK))], [
    "Skip memory for this agent",
    () => fireEvent.click(screen.getByRole("button", { name: "Skip memory for this agent" })),
  ]] as const)("after %s all three modes stay choosable", async (_n, leave) => {
    const calls = server();
    render(<Step />);
    await screen.findByRole("button", { name: "Skip memory for this agent" });
    leave();
    for (const m of [BOTH, FRAMEWORK, TAOSMD]) expect(mode(m)).toBeEnabled();
    expect(mode(FRAMEWORK)).toHaveAttribute("aria-pressed", "true");
    expect(await deployed(calls)).toMatchObject({ memory_plugin: null, memory_mode: "framework" });
    fireEvent.click(mode(TAOSMD));
    expect(screen.getByRole("button", { name: "Skip memory for this agent" })).toBeInTheDocument();
    expect(await deployed(calls)).toMatchObject({ memory_plugin: "taosmd", memory_mode: "taosmd" });
    fireEvent.click(mode(BOTH));
    expect(await deployed(calls)).toMatchObject({ memory_plugin: "taosmd", memory_mode: "both" });
  });

  it("writes no small heading that repeats the step's title", async () => {
    server();
    render(<Step />);
    await screen.findByRole("button", { name: "Skip memory for this agent" });
    expect(screen.queryByText("Memory Mode")).toBeNull();
    expect(screen.getAllByText("Memory Layer")).toHaveLength(1);
  });
});

async function pick() {
  fireEvent.click(await screen.findByRole("button", { name: /Controller/ }));
  fireEvent.click(screen.getByRole("button", { name: /Lite/i }));
}
const saved = (calls: ReturnType<typeof server>) => calls.filter((c) => c.method === "PUT" && c.url === "/api/taosmd/default");
const tick = async (ms: number) => act(async () => { await vi.advanceTimersByTimeAsync(ms); });

describe("memory set-up", () => {
  it("shows why a refused set-up was refused and tries again", async () => {
    const calls = server({ "POST /api/taosmd/setup": () => json({ error: "Licence not accepted" }, false, 403) });
    render(<Step />);
    await pick();
    fireEvent.click(screen.getByRole("button", { name: "Set up memory layer" }));
    expect(await screen.findByText(/Licence not accepted/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    await screen.findByText(/Licence not accepted/);
    expect(calls.filter((c) => c.url === "/api/taosmd/setup")).toHaveLength(2);
    expect(saved(calls)).toHaveLength(0);
  });

  it("starts one set-up when the button is pressed twice", async () => {
    let answer: (r: Response) => void = () => {};
    const waiting = new Promise<Response>((done) => { answer = done; });
    const calls = server({ "POST /api/taosmd/setup": () => waiting });
    render(<Step />);
    await pick();
    const button = screen.getByRole("button", { name: "Set up memory layer" });
    fireEvent.click(button);
    fireEvent.click(button);
    expect(calls.filter((c) => c.url === "/api/taosmd/setup")).toHaveLength(1);
    await act(async () => answer(await json({ error: "Busy" }, false, 503)));
    fireEvent.click(await screen.findByRole("button", { name: "Try again" }));
    expect(calls.filter((c) => c.url === "/api/taosmd/setup")).toHaveLength(2);
  });

  async function started(status: Reply) {
    const calls = server({
      "POST /api/taosmd/setup": () => json({ task_id: "t1" }),
      "GET /api/taosmd/setup/t1": status,
    });
    render(<Step />);
    await pick();
    vi.useFakeTimers();
    await act(async () => fireEvent.click(screen.getByRole("button", { name: "Set up memory layer" })));
    return calls;
  }

  it("offers another try after a set-up that failed", async () => {
    const calls = await started(() => json({ state: "failed", message: "Setup failed.", error: "No disk space" }));
    await tick(2100);
    expect(screen.getByText("No disk space")).toBeInTheDocument();
    await act(async () => fireEvent.click(screen.getByRole("button", { name: "Try again" })));
    expect(calls.filter((c) => c.method === "POST")).toHaveLength(2);
    expect(saved(calls)).toHaveLength(0);
  });

  it("saves the default once, and only when the set-up is done", async () => {
    let state = "downloading";
    const calls = await started(() => json({ state, message: "…" }));
    await tick(2100);
    expect(saved(calls)).toHaveLength(0);
    state = "done";
    await tick(6000);
    expect(saved(calls)).toEqual([expect.objectContaining({ body: { device_id: "local", tier_id: "lite" } })]);
  });

  it("leaves a deferred default as the controller wrote it", async () => {
    const calls = await started(() => json({ state: "deferred", message: "Model downloads deferred" }));
    await tick(2100);
    await tick(6000);
    expect(saved(calls)).toHaveLength(0);
    expect(calls.filter((c) => c.url === "/api/taosmd/setup/t1")).toHaveLength(1);
  });

  it("says so when the progress cannot be read", async () => {
    await started(() => json({}, false, 502));
    act(() => wizard.setStep(4));
    await tick(2100);
    expect(screen.queryByText(/progress cannot be read/i)).toBeNull();
    expect(wizard.canNext()).toBe(false);
    await tick(6000);
    expect(screen.getByText(/progress cannot be read/i)).toBeInTheDocument();
    expect(wizard.canNext()).toBe(true);
  });
});

describe("the memory limit that is sent", () => {
  it.each([["1536", "1536MB"], ["1100", "1100MB"], ["2048", "2GB"], ["512", "512MB"]])("%s MB is sent as %s", async (mb, sent) => {
    const calls = server();
    const { result } = renderHook(() => useDeployWizard(true, () => {}));
    act(() => result.current.setMemory(mb));
    await act(async () => { await result.current.handleDeploy(); });
    expect(calls.find((c) => c.url === "/api/agents/deploy")!.body.memory_limit).toBe(sent);
  });
});
