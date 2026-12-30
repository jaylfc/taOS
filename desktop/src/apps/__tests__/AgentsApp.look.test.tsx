import { describe, it, expect, vi, afterEach } from "vitest";
import { render, screen, fireEvent, waitFor, within, act } from "@testing-library/react";
import { agent, serve, json } from "./agents-look.setup";

vi.mock("@/hooks/use-is-mobile", () => ({ useIsMobile: vi.fn(() => false) }));
vi.mock("@/lib/framework-api", () => ({ fetchLatestFrameworks: async () => ({}) }));
vi.mock("@/components/persona-picker/PersonaPicker", () => ({ PersonaPicker: () => null }));

import { useIsMobile } from "@/hooks/use-is-mobile";
import { AgentsApp } from "../AgentsApp";

const row = (name: string) => screen.findByRole("button", { name });

afterEach(() => {
  vi.unstubAllGlobals();
  vi.mocked(useIsMobile).mockReturnValue(false);
});

describe("Agents, the new look", () => {
  it("lists agents as rows that say state and place in words", async () => {
    serve([agent("ada"), agent("bo", { status: "stopped" }), agent("cy", { paused: true }), agent("di", { status: "error" })]);
    render(<AgentsApp windowId="t" />);
    expect(await row("ada")).toHaveAccessibleDescription(/Running.*garden-pc/);
    expect(await row("bo")).toHaveAccessibleDescription(/Stopped/);
    expect(await row("cy")).toHaveAccessibleDescription(/Paused/);
    expect(await row("di")).toHaveAccessibleDescription(/Error/);
    expect(screen.getByRole("heading", { name: "Agents" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Your agents, 4" })).toBeInTheDocument();
  });

  it("searches the list by name", async () => {
    serve([agent("ada"), agent("bo")]);
    render(<AgentsApp windowId="t" />);
    await row("ada");
    fireEvent.change(screen.getByRole("searchbox", { name: "Search Agents" }), { target: { value: "bo" } });
    expect(screen.queryByRole("button", { name: "ada" })).toBeNull();
    expect(screen.getByRole("button", { name: "bo" })).toBeInTheDocument();
    fireEvent.change(screen.getByRole("searchbox", { name: "Search Agents" }), { target: { value: "zzz" } });
    expect(screen.getByText("No agent has that name.")).toBeInTheDocument();
  });

  it("opens an agent beside the list, with its facts", async () => {
    serve([agent("ada")]);
    render(<AgentsApp windowId="t" />);
    fireEvent.click(await row("ada"));
    const facts = screen.getByRole("list", { name: "About ada" });
    expect(within(facts).getByText("small-model")).toBeInTheDocument();
    expect(within(facts).getByText("garden-pc")).toBeInTheDocument();
    expect(within(facts).getByText("7")).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "Overview" })).toHaveAttribute("aria-selected", "true");
    expect(screen.getByRole("button", { name: "ada" })).toHaveAttribute("aria-current", "true");
  });

  it("shows the list, then the page, on a phone", async () => {
    vi.mocked(useIsMobile).mockReturnValue(true);
    serve([agent("ada")]);
    render(<AgentsApp windowId="t" />);
    fireEvent.click(await row("ada"));
    expect(screen.queryByRole("heading", { name: "Agents" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Back to agents" }));
    expect(screen.getByRole("heading", { name: "Agents" })).toBeInTheDocument();
  });

  it("gives every action of an agent on a right click", async () => {
    serve([agent("ada")]);
    render(<AgentsApp windowId="t" />);
    fireEvent.contextMenu(await row("ada"));
    for (const name of ["Open", "Pause", "Restart", "Stop", "View logs", "Manage skills", "Messages", "Archive"]) {
      expect(screen.getByRole("menuitem", { name })).toBeInTheDocument();
    }
  });

  it("keeps the delete question open until the answer, and shows a refusal", async () => {
    let answer: (r: unknown) => void = () => {};
    const fetchMock = serve([agent("ada")], {
      write: () => new Promise((r) => { answer = r; }) as Promise<Response>,
    });
    render(<AgentsApp windowId="t" />);
    fireEvent.contextMenu(await row("ada"));
    fireEvent.click(screen.getByRole("menuitem", { name: "Archive" }));
    const dialog = screen.getByRole("dialog", { name: 'Archive "ada"?' });
    fireEvent.click(within(dialog).getByRole("button", { name: "Archive" }));
    fireEvent.keyDown(document, { key: "Escape" });
    expect(screen.getByRole("dialog", { name: 'Archive "ada"?' })).toBeInTheDocument();
    await act(async () => { answer(await json({ error: "It is in use" }, false, 409)); });
    expect(await within(dialog).findByRole("alert")).toHaveTextContent("It is in use");
    expect(fetchMock.mock.calls.some(([u, i]) => u === "/api/agents/ada" && i?.method === "DELETE")).toBe(true);
    fireEvent.keyDown(document, { key: "Escape", isComposing: true });
    expect(screen.getByRole("dialog")).toBeInTheDocument();
    fireEvent.keyDown(document, { key: "Escape" });
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("has a page each for the registry, the archive and the base images", async () => {
    serve([agent("ada")], { archived: [{ id: "a1", archived_slug: "old", archived_at: "20260101T000000", original: { name: "old" } }] });
    render(<AgentsApp windowId="t" />);
    fireEvent.click(await screen.findByRole("button", { name: "Archived" }));
    expect(screen.getByRole("button", { name: "Restore old" })).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "Base images" }));
    expect(screen.getByRole("heading", { name: "Base images" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Registry" }));
    expect(screen.getByRole("heading", { name: "Registry" })).toBeInTheDocument();
  });

  it("says so when the list cannot be read, and tries again", async () => {
    let fail = true;
    vi.stubGlobal("fetch", vi.fn().mockImplementation((url: string) => {
      if (url === "/api/agents?include_guests=1") return fail ? Promise.reject(new Error("offline")) : json([agent("ada")]);
      return json([]);
    }));
    render(<AgentsApp windowId="t" />);
    expect(await screen.findByRole("alert")).toHaveTextContent("The agent list could not be read.");
    expect(screen.queryByText("No agents of your own yet")).toBeNull();
    fail = false;
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(await row("ada")).toBeInTheDocument();
  });

  it("asks the server nothing while it sits idle", async () => {
    const fetchMock = serve([agent("ada")]);
    render(<AgentsApp windowId="t" />);
    await row("ada");
    await act(() => new Promise((r) => setTimeout(r, 200)));
    const settled = fetchMock.mock.calls.length;
    await act(() => new Promise((r) => setTimeout(r, 600)));
    await waitFor(() => expect(fetchMock.mock.calls.length).toBe(settled));
  });

  it("holds the deploy dialog open while text is being composed, then closes it on Escape", async () => {
    serve([agent("ada")]);
    render(<AgentsApp windowId="t" />);
    fireEvent.click(screen.getByRole("button", { name: "Deploy new agent" }));
    const box = await screen.findByRole("dialog", { name: "Deploy Agent" });
    expect(box.contains(document.activeElement)).toBe(true);
    fireEvent.keyDown(box, { key: "Escape", isComposing: true });
    expect(screen.getByRole("dialog", { name: "Deploy Agent" })).toBeInTheDocument();
    fireEvent.keyDown(box, { key: "Escape" });
    expect(screen.queryByRole("dialog")).toBeNull();
  });
});
