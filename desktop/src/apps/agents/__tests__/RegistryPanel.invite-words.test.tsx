import { describe, it, expect, vi, beforeEach } from "vitest";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { RegistryPanel } from "../RegistryPanel";
import { projectsApi } from "@/lib/projects";

function ok(data: unknown, status = 200) {
  return { ok: true, status, json: async () => data };
}

const ACTIVE_ENTRY = {
  canonical_id: "agent:free-builder@taos",
  framework: "builder",
  display_name: "@free-builder",
  user_id: "u_admin",
  origin: "taos",
  handle: "@free-builder",
  role: null,
  capabilities: ["build"],
  status: "active",
  registered_at: new Date().toISOString(),
  updated_at: null,
  revoked_at: null,
};

describe("RegistryPanel invite window wording", () => {
  let fetchMock: ReturnType<typeof vi.fn>;

  beforeEach(() => {
    fetchMock = vi.fn((url: string) => {
      if (url === "/auth/status") {
        return Promise.resolve(ok({ user: { is_admin: true, id: "u_admin" } }));
      }
      if (url === "/api/agents/registry") {
        return Promise.resolve(ok([ACTIVE_ENTRY]));
      }
      if (url === "/api/agents/invites") {
        return Promise.resolve(ok({ invite_id: "482913", pin: "7788" }));
      }
      if (url === "/api/projects/prj_a/invites") {
        return Promise.resolve(ok([]));
      }
      return Promise.resolve(ok({}));
    });
    vi.stubGlobal("fetch", fetchMock);
    vi.spyOn(projectsApi, "list").mockResolvedValue([
      { id: "prj_a", name: "Alpha", slug: "alpha", description: "", status: "active", created_by: "u", created_at: 0, updated_at: 0 },
    ]);
  });

  // The invite window must say "create", never "mint", in anything a person sees:
  // button labels, headings, help, errors, aria-labels and titles. This walks the
  // whole rendered dialog (open window and result view) and fails while any
  // visible word with mint/minted/minting is left, so a stray one cannot hide.
  it("shows no mint wording anywhere in the invite window", async () => {
    await act(async () => {
      render(<RegistryPanel />);
    });
    fireEvent.click(screen.getByRole("button", { name: /Agent Registry/ }));
    fireEvent.click(
      await screen.findByRole("button", { name: /Invite external agent/i }),
    );

    const dialog = await screen.findByRole("dialog", { name: /Invite external agent/i });

    // The open window: the submit button reads "Create invite".
    await waitFor(() =>
      expect(screen.getByRole("button", { name: /Create invite/i })).toBeInTheDocument(),
    );
    expect(mintWords(dialog)).toEqual([]);

    // Submit: the result view must also carry no mint wording.
    fireEvent.click(screen.getByRole("button", { name: /Create invite/i }));
    await waitFor(() =>
      expect(screen.getByLabelText(/Invite result/i)).toBeInTheDocument(),
    );
    expect(mintWords(dialog)).toEqual([]);
  });
});

// Every word a person can see inside the dialog: text content plus the visible
// attributes (aria-label, title, placeholder). Comments and code identifiers are
// not part of the rendered DOM, so they are never collected here.
function mintWords(root: HTMLElement): string[] {
  const words: string[] = [];
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
  let node = walker.nextNode();
  while (node) {
    if (/\bmint(ed|ing)?\b/i.test(node.textContent ?? "")) {
      words.push(node.textContent ?? "");
    }
    node = walker.nextNode();
  }
  for (const el of root.querySelectorAll("[aria-label],[title],[placeholder],input[type=button],input[type=submit],button")) {
    for (const attr of ["aria-label", "title", "placeholder", "value"]) {
      const v = el.getAttribute(attr);
      if (v && /\bmint(ed|ing)?\b/i.test(v)) words.push(`${attr}=${v}`);
    }
  }
  return words;
}
