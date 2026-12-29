import { afterEach, describe, expect, it, vi } from "vitest";
import { act, fireEvent, render, screen, within } from "@testing-library/react";
import { resetOsEventsState } from "@/hooks/use-os-events";
import { ListRow } from "../lists/ListRow";
import { TaskRow } from "../tasks/TaskRow";
import { ProjectTabs } from "../workspace/ProjectTabs";
import { fail, flush, open, streams } from "./projects-test-app";

const click = async (el: HTMLElement) => { fireEvent.click(el); await flush(); };
const PENDING = "/api/decisions?status=pending&limit=500";
const question = (id: string, project_id: string) => ({ id, project_id, from_agent: "baker", question: `Question ${id}` });

afterEach(() => { vi.unstubAllGlobals(); resetOsEventsState(); });

describe("a list row", () => {
  it("is not chosen by a click in its own menu", () => {
    const onSelect = vi.fn();
    const onDelete = vi.fn();
    render(<ul><ListRow list={{ id: "l1", title: "Shopping" } as never} selected={false} onSelect={onSelect} onDelete={onDelete} /></ul>);
    fireEvent.contextMenu(screen.getByRole("option"));
    fireEvent.click(screen.getByRole("menuitem", { name: "Delete list" }));
    expect(onDelete).toHaveBeenCalledTimes(1);
    expect(onSelect).not.toHaveBeenCalled();
  });
});

describe("a member", () => {
  it("stays on the roster when the action and the reload both fail", async () => {
    let down = false;
    await open({
      "/api/projects/bakery/members": () => down ? fail(503) : { items: [{ project_id: "bakery", member_id: "baker", member_kind: "native", role: "member" }] },
      "DELETE /api/projects/bakery/members/baker": () => { down = true; return fail(503); },
    }, { tab: "members" });
    await click(screen.getByRole("button", { name: "Remove Baker" }));
    await click(within(screen.getByRole("dialog")).getByRole("button", { name: "Remove" }));
    expect(screen.getByRole("button", { name: "Remove Baker" })).toBeInTheDocument();
    expect(screen.getByText(/Could not remove Baker/)).toBeInTheDocument();
    expect(screen.getByText("Could not reload the members.")).toBeInTheDocument();
  });
});

describe("a linked element", () => {
  it("opens its own view in a window that was already open", async () => {
    await open({
      "/api/projects/portugal/elements": { items: [{ id: "e9", project_id: "portugal", name: "Flights", type: "generic" }] },
    });
    window.history.replaceState(null, "", "/?element=e9");
    await click(screen.getByRole("button", { name: /^Portugal/ }));
    const crumb = screen.getByRole("navigation", { name: "Breadcrumb" });
    expect(crumb).toHaveTextContent("Flights");
  });
});

describe("waiting questions", () => {
  it("are complete for a project whose question is older than the newest 500", async () => {
    const others = Array.from({ length: 500 }, (_, i) => question(`p${i}`, "portugal"));
    await open({
      "/api/decisions?status=pending": { items: others.slice(0, 200) },
      [PENDING]: { items: others },
      [`${PENDING}&project_id=bakery`]: { items: [question("old", "bakery")] },
      [`${PENDING}&project_id=portugal`]: { items: others },
    });
    expect(screen.getByRole("button", { name: "Harbour Bakery, 1 waiting for you" })).toBeInTheDocument();
    expect(screen.getByText("Question old")).toBeInTheDocument();
  });

  it("go away when they are answered inside the page", async () => {
    let answered = false;
    const rows = () => ({ items: answered ? [] : [question("d1", "bakery")] });
    await open({ "/api/decisions?status=pending": rows, [PENDING]: rows });
    expect(screen.getByRole("button", { name: "Harbour Bakery, 1 waiting for you" })).toBeInTheDocument();
    answered = true;
    const data = JSON.stringify({ kind: "decision.answered", id: "a1", ts: 1 });
    act(() => { for (const s of streams) s.onmessage?.({ data }); });
    await flush();
    expect(screen.getByRole("button", { name: "Harbour Bakery" })).toBeInTheDocument();
  });
});

describe("a task row without buttons", () => {
  it("has a labelled button that opens its menu from the keyboard", () => {
    vi.stubGlobal("navigator", { ...navigator, clipboard: { writeText: vi.fn() } });
    render(<ul><TaskRow task={{ id: "tsk-1", title: "Old job", closed_at: 5 } as never} canClaim={false} /></ul>);
    const more = screen.getByRole("button", { name: "Actions for Old job" });
    more.focus();
    fireEvent.click(more);
    expect(screen.getByRole("menuitem", { name: "Copy card number" })).toHaveFocus();
    fireEvent.keyDown(screen.getByRole("menu"), { key: "Escape" });
    expect(more).toHaveFocus();
  });
});

describe("the tab strip", () => {
  it("may shrink so that More stays inside the row", () => {
    render(<ProjectTabs active="workspace" onSelect={() => {}} />);
    const strip = screen.getByRole("tablist").parentElement!;
    expect(strip.className.split(" ")).toContain("shrink");
    expect(strip.className.split(" ")).not.toContain("shrink-0");
  });
});
