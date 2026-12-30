import { describe, it, expect, afterEach, vi } from "vitest";
import { render, screen, fireEvent, waitFor, cleanup, act, within } from "@testing-library/react";
import { ModelsApp } from "./ModelsApp";
import { engine, fakeServer, provider, type ServerState } from "./models/__tests__/testServer";
import { forgetComputers } from "@/lib/machines";

const realFetch = global.fetch;
afterEach(() => {
  cleanup();
  forgetComputers();
  global.fetch = realFetch;
  vi.restoreAllMocks();
});

const answer = (status: number, body: unknown = {}) => ({
  ok: status < 400,
  status,
  headers: new Headers({ "content-type": "application/json" }),
  json: async () => body,
});

type Rule = (url: string, init?: RequestInit) => unknown;

function open(state: ServerState, page: "computers" | "cloud" = "cloud", rule: Rule = () => undefined) {
  const server = fakeServer(state);
  const usual = server.getMockImplementation()!;
  server.mockImplementation(async (url, init) => {
    const own = await rule(url, init);
    return (own === undefined ? usual(url, init) : own) as Awaited<ReturnType<typeof usual>>;
  });
  global.fetch = server as unknown as typeof fetch;
  render(<ModelsApp windowId="w" initialPage={page} />);
  return server;
}

async function addDialog(rule?: Rule) {
  open({ providers: [] }, "cloud", rule);
  fireEvent.click(await screen.findByRole("button", { name: /add cloud service/i }));
  return screen.findByRole("dialog");
}

describe("the check result in the add dialog", () => {
  const changes: Array<[string, (d: HTMLElement) => void]> = [
    ["the address changes", (d) => fireEvent.change(within(d).getByLabelText(/address/i), { target: { value: "http://b.invalid" } })],
    ["local engine is chosen", (d) => fireEvent.click(within(d).getByRole("button", { name: /^local engine$/i }))],
  ];

  it.each(changes)("goes away when %s", async (_what, change) => {
    const dialog = await addDialog();
    fireEvent.click(within(dialog).getByRole("button", { name: /check now/i }));
    await within(dialog).findByText(/answered in 7 ms/i);
    change(dialog);
    expect(within(dialog).queryByText(/answered in/i)).toBeNull();
  });

  it("does not land beside an address typed while the check was running", async () => {
    let reply: (v: unknown) => void = () => {};
    const dialog = await addDialog((url) =>
      url === "/api/providers/test" ? new Promise((resolve) => (reply = resolve)) : undefined,
    );
    fireEvent.click(within(dialog).getByRole("button", { name: /check now/i }));
    fireEvent.change(within(dialog).getByLabelText(/address/i), { target: { value: "http://b.invalid" } });
    await act(async () => reply(answer(200, { reachable: true, response_ms: 7 })));
    expect(within(dialog).queryByText(/answered in/i)).toBeNull();
  });
});

describe("Escape and a dialog that does not have the focus", () => {
  async function typed() {
    const dialog = await addDialog();
    fireEvent.change(within(dialog).getByLabelText(/^name$/i), { target: { value: "Gamma" } });
    return dialog;
  }
  const elsewhere = () => {
    const other = document.body.appendChild(document.createElement("button"));
    return { other, drop: () => other.remove() };
  };

  it("keeps the dialog when Escape is pressed in another app", async () => {
    await typed();
    const { other, drop } = elsewhere();
    other.focus();
    fireEvent.keyDown(other, { key: "Escape" });
    expect(screen.getByRole("dialog")).toBeDefined();
    drop();
  });

  it("keeps the dialog after a click on something outside that takes no focus", async () => {
    await typed();
    (document.activeElement as HTMLElement).blur();
    const panel = document.body.appendChild(document.createElement("div"));
    fireEvent.pointerDown(panel);
    fireEvent.keyDown(document.body, { key: "Escape" });
    expect(screen.getByRole("dialog")).toBeDefined();
    panel.remove();
  });

  it("keeps the dialog of a minimised window", async () => {
    const dialog = await typed();
    dialog.parentElement!.setAttribute("inert", "");
    (document.activeElement as HTMLElement).blur();
    fireEvent.keyDown(document.body, { key: "Escape" });
    expect(screen.getByRole("dialog")).toBeDefined();
  });

  it("still closes when the focused button was disabled and focus fell away", async () => {
    await typed();
    (document.activeElement as HTMLElement).blur();
    fireEvent.keyDown(document.body, { key: "Escape" });
    expect(screen.queryByRole("dialog")).toBeNull();
  });
});

describe("engines on one computer", () => {
  it("are told apart by name", async () => {
    const two = ["production", "staging"].map((n) =>
      engine({ name: `gpu/${n}`, source: "worker:gpu", worker_name: "gpu" }),
    );
    open({ providers: two }, "computers");
    expect(await screen.findByRole("button", { name: /gpu.*production/i })).toBeDefined();
    fireEvent.click(screen.getByRole("button", { name: /gpu.*staging/i }));
    expect(await screen.findByRole("heading", { name: /gpu.*staging/i })).toBeDefined();
  });
});

describe("the model filter of a service", { timeout: 20_000 }, () => {
  it("stays while it holds text, however few models are left", async () => {
    const models = (n: number) => Array.from({ length: n }, (_, i) => ({ id: `model-${i}` }));
    const state = { providers: [provider({ name: "Alpha", models: models(5) })] };
    open(state);
    fireEvent.change(await screen.findByLabelText("Filter provider models"), { target: { value: "model-4" } });
    state.providers = [provider({ name: "Alpha", models: models(3) })];
    fireEvent.focus(window);
    await screen.findByText("Models (3)", undefined, { timeout: 5000 });
    expect(screen.getByLabelText("Filter provider models")).toBeDefined();
  });
});

describe("a model on the computer you sit at", () => {
  it("says so on its badge", async () => {
    open({ providers: [] }, "computers", (url) => {
      if (url === "/api/cluster/this-computer") {
        return answer(200, { device_id: "d1", controller: { device_id: "c1", device_name: "hearth", is_controller: true } });
      }
      if (url === "/api/cluster/workers") {
        return answer(200, [
          {
            name: "gpu-box",
            device_id: "d1",
            device_name: "GPU Workstation",
            backends: [{ name: "ollama", models: ["m1"] }],
          },
        ]);
      }
      return undefined;
    });
    await waitFor(() => expect(screen.getByText("on GPU Workstation, this computer")).toBeDefined());
  });
});
