import { describe, it, expect, vi, afterEach } from "vitest";
import { render, screen, fireEvent, within, waitFor } from "@testing-library/react";
import { json } from "./agents-look.setup";
import { RegistryEntryRow } from "../agents/registry/RegistryEntryRow";
import { AssignAgentToProjectDialog } from "../agents/AssignAgentToProjectDialog";
import { InviteExternalAgentPicker } from "../agents/registry/InviteExternalAgentPicker";

const entry = (extra: Record<string, unknown> = {}) =>
  ({ canonical_id: "c1", handle: "@scout", display_name: "scout", framework: "hermes", status: "active", user_id: "u1", registered_at: "2026-01-01T00:00:00Z", ...extra }) as any;

function row(extra: Record<string, unknown>, isAdmin: boolean, onAction = vi.fn(async () => {})) {
  vi.stubGlobal("fetch", vi.fn(() => json([])));
  render(
    <RegistryEntryRow entry={entry(extra)} isAdmin={isAdmin} currentUserId="u1" onAction={onAction}
      onAssign={() => {}} onGrants={() => {}} onPatchHandle={async () => {}} onRevoke={() => {}} />,
  );
  return onAction;
}

afterEach(() => vi.unstubAllGlobals());

describe.each([
  ["Revoke", {}, /cannot be undone/i, "revoke"],
  ["Reject", { status: "pending" }, /gets no access/i, "reject"],
] as const)("%s in the registry", (word, extra, words, action) => {
  it("asks first, in plain words, and keeps a refusal on screen", async () => {
    const onAction = row(extra, true, vi.fn(async () => { throw new Error("not allowed now"); }));
    fireEvent.click(screen.getByRole("button", { name: `${word} scout` }));
    expect(onAction).not.toHaveBeenCalled();
    const dialog = screen.getByRole("dialog", { name: `${word} "scout"?` });
    expect(dialog).toHaveTextContent(words);
    fireEvent.click(within(dialog).getByRole("button", { name: word }));
    await waitFor(() => expect(within(dialog).getByRole("alert")).toHaveTextContent("not allowed now"));
    expect(onAction).toHaveBeenCalledWith("c1", action);
  });
});

describe("assigning is for administrators, as the server has it", () => {
  it("does not offer it to an owner who is not one", () => {
    row({}, false);
    expect(screen.queryByRole("button", { name: /assign scout to project/i })).toBeNull();
    expect(screen.getByRole("button", { name: "Revoke scout" })).toBeInTheDocument();
  });

  it("says in plain words when the held scopes may not be read", async () => {
    vi.stubGlobal("fetch", vi.fn((url: string) =>
      url.includes("/grants") ? json({ detail: "forbidden" }, false, 403) : json({ items: [{ id: "p1", name: "Garden" }] }),
    ));
    render(<AssignAgentToProjectDialog entry={entry()} onClose={() => {}} />);
    expect(await screen.findByText(/only an administrator/i)).toBeInTheDocument();
    expect(screen.queryByText(/HTTP 403/)).toBeNull();
    expect(screen.getByRole("button", { name: "Assign to project" })).toBeDisabled();
  });
});

describe("the invite", () => {
  const open = async (mint: () => Promise<Response>) => {
    vi.stubGlobal("fetch", vi.fn((url: string) => (url === "/api/agents/invites" ? mint() : json([]))));
    render(<InviteExternalAgentPicker onCancel={() => {}} onPick={() => {}} />);
    fireEvent.click(await screen.findByRole("button", { name: "Create invite" }));
  };

  it("gives a plain sentence when it cannot be made", async () => {
    await open(() => json({ detail: "Not Found" }, false, 404));
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("The invite could not be created: Not Found.");
    expect(alert.textContent).not.toContain("{");
  });

  it("says Copied where it can be seen and heard", async () => {
    Object.assign(navigator, { clipboard: { writeText: vi.fn(async () => {}) } });
    await open(() => json({ invite_id: "i1", pin: "1234" }));
    fireEvent.click(await screen.findByRole("button", { name: "Copy PIN" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Copy PIN" })).toHaveTextContent("Copied"));
    expect(screen.getByRole("status")).toHaveTextContent("PIN copied");
  });
});
