import { screen, act, fireEvent, cleanup, render } from "@testing-library/react";
import { describe, it, expect, vi, afterEach } from "vitest";
import { WindowOwner } from "@/components/window/owner";
import { useProcessStore } from "@/stores/process-store";
import { ActivityApp } from "./ActivityApp";
import { flush, stub } from "./activity/test-app";

const RESTART = "/api/system/ai-stack/restart";
const DONE = { status: "ok", restarted: ["qmd.service"], failed: [], results: [{ unit: "qmd.service", ok: true }] };

afterEach(() => {
  cleanup();
  act(() => useProcessStore.setState({ windows: [] }));
  vi.unstubAllGlobals();
});

/** Activity in a real window of the store, with a restart that waits. */
async function openWindow() {
  let answer: () => void = () => {};
  const { mock } = stub({ [RESTART]: DONE });
  const plain = mock.getMockImplementation()!;
  mock.mockImplementation(async (url: string, init?: RequestInit) => {
    if (url === RESTART) await new Promise<void>((r) => { answer = r; });
    return plain(url, init);
  });
  const id = useProcessStore.getState().openWindow("activity", { w: 900, h: 600 }, undefined, { inPage: true });
  render(<WindowOwner.Provider value={id}><ActivityApp windowId={id} /></WindowOwner.Provider>);
  await flush();
  return {
    minimise: () => act(() => useProcessStore.getState().minimizeWindow(id)),
    restore: () => act(() => useProcessStore.getState().restoreWindow(id)),
    answer: () => act(async () => { answer(); await new Promise((r) => setTimeout(r, 0)); }),
    mock,
  };
}

const ask = () => {
  const button = screen.getByRole("button", { name: "Restart AI services" });
  button.focus();
  fireEvent.click(button);
  return button;
};
const confirm = () => fireEvent.click(screen.getByRole("button", { name: "Restart" }));

describe("the restart dialog", () => {
  it("keeps Tab inside while there is nothing to press", async () => {
    await openWindow();
    ask();
    confirm();
    const panel = screen.getByRole("dialog");
    expect(panel).toHaveTextContent("Restarting AI services");
    for (const shiftKey of [false, true]) {
      expect(fireEvent.keyDown(document.activeElement!, { key: "Tab", shiftKey })).toBe(false);
      expect(document.activeElement).toBe(panel);
    }
  });

  it("goes with its window when that is minimised and comes back with it", async () => {
    const w = await openWindow();
    const button = ask();
    w.minimise();
    expect(screen.queryByRole("dialog")).toBeNull();
    w.restore();
    const panel = screen.getByRole("dialog");
    expect(panel).toHaveTextContent("Restart AI services?");
    expect(panel.contains(document.activeElement)).toBe(true);
    fireEvent.keyDown(document.activeElement!, { key: "Escape" });
    expect(document.activeElement).toBe(button);
  });

  it("closes an open menu with its window and does not bring it back", async () => {
    const w = await openWindow();
    fireEvent.contextMenu(screen.getByRole("heading", { level: 1 }));
    expect(screen.getByRole("menu")).toBeInTheDocument();
    w.minimise();
    expect(screen.queryByRole("menu")).toBeNull();
    w.restore();
    expect(screen.queryByRole("menu")).toBeNull();
  });

  it("does not lose a restart that is under way, nor take the focus while hidden", async () => {
    const w = await openWindow();
    ask();
    confirm();
    w.minimise();
    const elsewhere = document.body.appendChild(document.createElement("button"));
    elsewhere.focus();
    await w.answer();
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(document.activeElement).toBe(elsewhere);
    w.restore();
    expect(screen.getByRole("dialog")).toHaveTextContent("AI services restarted");
    expect(w.mock.mock.calls.filter((c) => c[0] === RESTART)).toHaveLength(1);
    elsewhere.remove();
  });

  it("gives the focus to the button that is there now after the layout changed", async () => {
    let narrow = false;
    const told = new Set<() => void>();
    vi.stubGlobal("matchMedia", () => ({
      get matches() { return narrow; },
      addEventListener: (_: string, tell: () => void) => told.add(tell),
      removeEventListener: (_: string, tell: () => void) => told.delete(tell),
    }));
    await openWindow();
    const wide = ask();
    act(() => { narrow = true; told.forEach((tell) => tell()); });
    expect(wide.isConnected).toBe(false);
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(document.activeElement).toBe(screen.getByRole("button", { name: "More" }));
  });
});
