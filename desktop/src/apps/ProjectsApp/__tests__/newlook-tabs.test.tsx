import { afterEach, describe, expect, it, vi } from "vitest";
import { fireEvent, screen, within } from "@testing-library/react";
import { flush, fail, open } from "./projects-test-app";

vi.mock("@/apps/FilesApp", () => ({ FilesApp: () => <div /> }));
vi.mock("@/apps/MessagesApp", () => ({ MessagesApp: () => <div /> }));

afterEach(() => { vi.unstubAllGlobals(); vi.restoreAllMocks(); });

const click = async (el: Element) => { fireEvent.click(el); await flush(); };
const tab = (name: string) => screen.getByRole("tab", { name });

describe("members", () => {
  const members = async (over = {}) => { const s = await open(over); await click(screen.getByRole("button", { name: "More" })); await click(screen.getByRole("menuitem", { name: "Members" })); return s; };

  it("says a lead change failed", async () => {
    await members({ "PATCH /api/projects/bakery/lead": fail(403) });
    fireEvent.change(screen.getByLabelText("Project lead"), { target: { value: "baker" } });
    await flush();
    expect(screen.getByRole("alert")).toHaveTextContent("Could not change the lead");
    expect(screen.getByLabelText("Project lead")).toHaveValue("");
  });

  it("opens the invite once, not again each time the tab is shown", async () => {
    await open();
    await click(screen.getByRole("button", { name: "Invite" }));
    expect(screen.getByRole("dialog", { name: "Invite external agent" })).toBeInTheDocument();
    await click(within(screen.getByRole("dialog")).getByRole("button", { name: "Cancel" }));
    await click(tab("Overview"));
    await click(screen.getByRole("button", { name: "More" }));
    await click(screen.getByRole("menuitem", { name: "Members" }));
    expect(screen.queryByRole("dialog")).toBeNull();
    await click(screen.getByRole("button", { name: "Invite" }));   // control: asked for again, it opens again
    expect(screen.getByRole("dialog", { name: "Invite external agent" })).toBeInTheDocument();
  });

  it("asks before removing and says when that failed", async () => {
    const s = await members({ "DELETE /api/projects/bakery/members/baker": fail(403) });
    await click(screen.getByRole("button", { name: "Remove Baker" }));
    expect(s.calls.some((c) => c.method === "DELETE")).toBe(false);
    await click(within(screen.getByRole("dialog")).getByRole("button", { name: "Remove" }));
    expect(screen.getByRole("alert")).toHaveTextContent("Could not remove Baker");
  });
});

describe("routines", () => {
  it("offers running and deleting a routine from its menu", async () => {
    await open({ "/api/projects/bakery/routines": { items: [{ id: "r1", project_id: "bakery", title: "Weekly report", trigger_kind: "api", enabled: 1 }] } });
    await click(tab("Routines"));
    fireEvent.contextMenu(screen.getByText("Weekly report"));
    expect(screen.getByRole("menuitem", { name: "Run now" })).toBeInTheDocument();
    expect(screen.getByRole("menuitem", { name: "Delete" })).toBeInTheDocument();
  });
});

