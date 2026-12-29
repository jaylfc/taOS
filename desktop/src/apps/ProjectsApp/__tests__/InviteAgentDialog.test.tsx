import { describe, it, expect, vi, beforeEach } from "vitest";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { InviteAgentDialog } from "../InviteAgentDialog";

function ok(data: unknown, status = 200) {
  return { ok: true, status, json: async () => data };
}

const PID = "prj_test";

describe("InviteAgentDialog", () => {
  let fetchMock: ReturnType<typeof vi.fn>;
  let mintBody: Record<string, unknown> | null = null;

  beforeEach(() => {
    mintBody = null;
    fetchMock = vi.fn((url: string, init?: RequestInit) => {
      if (url === `/api/projects/${PID}/invites` && init?.method === "POST") {
        const parsed = JSON.parse(String(init.body));
        mintBody = parsed;
        return Promise.resolve(
          ok({
            invite_id: "482910",
            pin: "4821",
            expires_ts: Date.now() / 1000 + 900,
            scopes: parsed.scopes,
            approval_mode: parsed.approval_mode,
            check_interval_secs: parsed.check_interval_secs,
          }),
        );
      }
      if (url === `/api/projects/${PID}/invites`) {
        return Promise.resolve(ok([]));
      }
      return Promise.resolve(ok({}));
    });
    vi.stubGlobal("fetch", fetchMock);
  });

  it("always includes project_tasks in the mint body even though the checkbox is disabled", async () => {
    await act(async () => {
      render(<InviteAgentDialog projectId={PID} onClose={() => {}} onMinted={() => {}} />);
    });
    fireEvent.click(screen.getByRole("button", { name: /create invite/i }));

    await waitFor(() => expect(mintBody).not.toBeNull());
    expect(mintBody!.scopes).toContain("project_tasks");
    // project_tasks must be present even if the operator toggled nothing else.
    const calls = fetchMock.mock.calls.filter(
      (c) => c[0] === `/api/projects/${PID}/invites` && (c[1] as RequestInit)?.method === "POST",
    );
    expect(calls.length).toBe(1);
    expect(JSON.parse(String((calls[0]![1] as RequestInit).body))).toMatchObject({
      scopes: expect.arrayContaining(["project_tasks"]),
    });
  });

  it("never includes 'lead' in scopes — lead is assigned post-registration", async () => {
    await act(async () => {
      render(<InviteAgentDialog projectId={PID} onClose={() => {}} onMinted={() => {}} />);
    });
    // The old "Make this agent the project lead" checkbox is gone; in its place
    // a note tells the operator lead is set post-registration.
    expect(screen.getByText(/lead is assigned after the agent registers/i)).toBeTruthy();
    expect(screen.queryByLabelText(/make this agent the project lead/i)).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: /create invite/i }));

    await waitFor(() => expect(mintBody).not.toBeNull());
    // "lead" is NOT a valid scope — it is set via PATCH /api/projects/{id}/lead after the agent registers.
    expect(mintBody!.scopes).not.toContain("lead");
    expect(mintBody!.scopes).toContain("project_tasks");
  });

  it("submits the manual-approval toggle and interval control values", async () => {
    await act(async () => {
      render(<InviteAgentDialog projectId={PID} onClose={() => {}} onMinted={() => {}} />);
    });
    fireEvent.click(screen.getByLabelText(/require manual approval/i));
    // pick the 5m preset to change the interval
    fireEvent.click(screen.getByRole("button", { name: /Set interval 5m/ }));
    fireEvent.click(screen.getByRole("button", { name: /create invite/i }));

    await waitFor(() => expect(mintBody).not.toBeNull());
    expect(mintBody!.approval_mode).toBe("manual");
    expect(mintBody!.check_interval_secs).toBe(300);
  });

  it("shows the URL and PIN LARGE plus the copy instruction after mint", async () => {
    await act(async () => {
      render(<InviteAgentDialog projectId={PID} onClose={() => {}} onMinted={() => {}} />);
    });
    fireEvent.click(screen.getByRole("button", { name: /create invite/i }));

    await waitFor(() => expect(screen.getByText("4821")).toBeInTheDocument());
    const expectedUrl = `${window.location.origin}/i/482910`;
    expect(screen.getByText(expectedUrl)).toBeInTheDocument();
    expect(
      screen.getByText(
        new RegExp(
          `Fetch ${expectedUrl.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")} and redeem with PIN 4821; follow the returned JSON instructions to join the taOS project\\.`,
        ),
      ),
    ).toBeInTheDocument();
  });

  it("calls DELETE /api/projects/{pid}/invites/{invite_id} on revoke", async () => {
    let deleteCalled = false;
    fetchMock.mockImplementation((url: string, init?: RequestInit) => {
      if (url === `/api/projects/${PID}/invites` && init?.method === "POST") {
        return Promise.resolve(
          ok({ invite_id: "482910", pin: "4821", expires_ts: Date.now() / 1000 + 900, scopes: ["project_tasks"], approval_mode: "auto", check_interval_secs: 1800 }),
        );
      }
      if (url === `/api/projects/${PID}/invites` && !init?.method) {
        return Promise.resolve(
          ok([
            {
              invite_id: "482910",
              scopes: ["project_tasks"],
              status: "pending",
              expires_ts: Date.now() / 1000 + 900,
              redeemed_by: null,
            },
          ]),
        );
      }
      if (url === `/api/projects/${PID}/invites/482910` && init?.method === "DELETE") {
        deleteCalled = true;
        return Promise.resolve(ok(null, 204));
      }
      return Promise.resolve(ok({}));
    });

    await act(async () => {
      render(<InviteAgentDialog projectId={PID} onClose={() => {}} onMinted={() => {}} />);
    });
    await waitFor(() => expect(screen.getByText("482910")).toBeInTheDocument());
    fireEvent.click(screen.getByRole("button", { name: /revoke/i }));

    await waitFor(() => expect(deleteCalled).toBe(true));
  });

  describe("cloud agent choice", () => {
    const CLOUD_NOTE = "This agent runs on another company's computers. Everything it may read here leaves your home.";

    async function open() {
      await act(async () => {
        render(<InviteAgentDialog projectId={PID} onClose={() => {}} onMinted={() => {}} />);
      });
    }

    it("offers a choice between an agent on my own network (default) and a cloud agent", async () => {
      await open();
      const own = screen.getByRole("radio", { name: "Agent on my own network" }) as HTMLInputElement;
      const cloud = screen.getByRole("radio", { name: "Cloud agent" }) as HTMLInputElement;
      expect(own.checked).toBe(true);
      expect(cloud.checked).toBe(false);
      expect(screen.queryByText(CLOUD_NOTE)).toBeNull();
    });

    it("sends kind agent by default", async () => {
      await open();
      fireEvent.click(screen.getByRole("button", { name: /create invite/i }));
      await waitFor(() => expect(mintBody).not.toBeNull());
      expect(mintBody!.kind).toBe("agent");
      expect(mintBody!.scopes).not.toContain("a2a_send");
      expect(mintBody!.scopes).not.toContain("a2a_receive");
    });

    it("cloud agent: sends kind cloud_agent, manual approval, 15 minute check interval, and the warning", async () => {
      await open();
      fireEvent.click(screen.getByRole("radio", { name: "Cloud agent" }));
      expect(screen.getByText(CLOUD_NOTE)).toBeInTheDocument();
      const manual = screen.getByLabelText(/require manual approval/i) as HTMLInputElement;
      expect(manual.checked).toBe(true);
      expect(manual.disabled).toBe(true);
      const secs = screen.getByLabelText("How often it checks in, in seconds") as HTMLInputElement;
      expect(secs.value).toBe("900");
      fireEvent.click(screen.getByRole("button", { name: /create invite/i }));
      await waitFor(() => expect(mintBody).not.toBeNull());
      expect(mintBody!.kind).toBe("cloud_agent");
      expect(mintBody!.approval_mode).toBe("manual");
      expect(mintBody!.check_interval_secs).toBe(900);
      expect(mintBody!.scopes).not.toContain("a2a_send");
      expect(mintBody!.scopes).not.toContain("a2a_receive");
    });

    it("switching back to own network restores the usual defaults", async () => {
      await open();
      fireEvent.click(screen.getByRole("radio", { name: "Cloud agent" }));
      fireEvent.click(screen.getByRole("radio", { name: "Agent on my own network" }));
      expect(screen.queryByText(CLOUD_NOTE)).toBeNull();
      const manual = screen.getByLabelText(/require manual approval/i) as HTMLInputElement;
      expect(manual.checked).toBe(false);
      expect(manual.disabled).toBe(false);
      expect((screen.getByLabelText("How often it checks in, in seconds") as HTMLInputElement).value).toBe("1800");
    });

    function mintAnswer(extra: Record<string, unknown>) {
      fetchMock.mockImplementation((url: string, init?: RequestInit) => {
        if (url === `/api/projects/${PID}/invites` && init?.method === "POST") {
          const parsed = JSON.parse(String(init.body));
          mintBody = parsed;
          return Promise.resolve(
            ok({
              invite_id: "482910",
              pin: "4821",
              expires_ts: Date.now() / 1000 + 900,
              scopes: parsed.scopes,
              approval_mode: parsed.approval_mode,
              check_interval_secs: parsed.check_interval_secs,
              ...extra,
            }),
          );
        }
        return Promise.resolve(ok([]));
      });
    }

    it("shows the relay link the server returns for a cloud agent", async () => {
      mintAnswer({ invite_url: "https://relay.example.test/i/482910" });
      await open();
      fireEvent.click(screen.getByRole("radio", { name: "Cloud agent" }));
      fireEvent.click(screen.getByRole("button", { name: /create invite/i }));
      await waitFor(() => expect(screen.getByText("4821")).toBeInTheDocument());
      expect(screen.getByText("https://relay.example.test/i/482910")).toBeInTheDocument();
      expect(screen.getByText(/Fetch https:\/\/relay\.example\.test\/i\/482910 and redeem with PIN 4821/)).toBeInTheDocument();
      expect(screen.queryByText(`${window.location.origin}/i/482910`)).toBeNull();
    });

    it("keeps the present link when invite_url is null", async () => {
      mintAnswer({ invite_url: null });
      await open();
      fireEvent.click(screen.getByRole("button", { name: /create invite/i }));
      await waitFor(() => expect(screen.getByText("4821")).toBeInTheDocument());
      expect(screen.getByText(`${window.location.origin}/i/482910`)).toBeInTheDocument();
    });

    it("shows the refusal sentence alone when the server says it is not reachable from the internet", async () => {
      fetchMock.mockImplementation((url: string, init?: RequestInit) => {
        if (url === `/api/projects/${PID}/invites` && init?.method === "POST") {
          return Promise.resolve({
            ok: false,
            status: 400,
            statusText: "Bad Request",
            text: async () => '{"error":"this taOS is not reachable from the internet: set up taOSgo first"}',
            json: async () => ({}),
          });
        }
        return Promise.resolve(ok([]));
      });
      await open();
      fireEvent.click(screen.getByRole("radio", { name: "Cloud agent" }));
      fireEvent.click(screen.getByRole("button", { name: /create invite/i }));
      const alert = await screen.findByRole("alert");
      expect(alert.textContent).toBe("this taOS is not reachable from the internet: set up taOSgo first");
    });

    it("every control in the choice has a label a screen reader can say", async () => {
      await open();
      expect(screen.getByRole("group", { name: /where does the agent run/i })).toBeInTheDocument();
      expect(screen.getByRole("radio", { name: "Agent on my own network" })).toBeInTheDocument();
      expect(screen.getByRole("radio", { name: "Cloud agent" })).toBeInTheDocument();
    });
  });

  it("gives the panel a light text colour so its text is readable on the dark background", async () => {
    await act(async () => {
      render(<InviteAgentDialog projectId={PID} onClose={() => {}} onMinted={() => {}} />);
    });
    const form = screen.getByRole("dialog", { name: "Invite external agent" }).querySelector("form")!;
    expect(form.className.split(/\s+/)).toContain("text-shell-text");
    const submit = screen.getByRole("button", { name: /create invite/i });
    expect(submit.className).not.toContain("disabled:opacity-50");
  });
});

describe("InviteAgentDialog plain words", () => {
  let fetchMock: ReturnType<typeof vi.fn>;
  let mintBody: Record<string, unknown> | null = null;

  beforeEach(() => {
    mintBody = null;
    fetchMock = vi.fn((url: string, init?: RequestInit) => {
      if (url === `/api/projects/${PID}/invites` && init?.method === "POST") {
        mintBody = JSON.parse(String(init.body));
        return Promise.resolve(
          ok({
            invite_id: "482910",
            pin: "4821",
            expires_ts: Date.now() / 1000 + 900,
            scopes: mintBody!.scopes,
            approval_mode: mintBody!.approval_mode,
            check_interval_secs: mintBody!.check_interval_secs,
          }),
        );
      }
      return Promise.resolve(ok([]));
    });
    vi.stubGlobal("fetch", fetchMock);
  });

  it("names the rights, the interval and the button in plain words", async () => {
    await act(async () => {
      render(<InviteAgentDialog projectId={PID} onClose={() => {}} onMinted={() => {}} />);
    });
    for (const words of [
      "See and work on tasks",
      "Add new tasks",
      "See the canvas",
      "Draw on the canvas",
      "Read files",
      "Add and change files",
    ]) {
      expect(screen.getByText(words)).toBeInTheDocument();
    }
    for (const old of ["project_tasks_create", "canvas_read", "canvas_write", "files_read", "files_write"]) {
      expect(screen.queryByText(old)).toBeNull();
    }
    expect(screen.getByText("How often it checks in")).toBeInTheDocument();
    expect(screen.queryByText("Check-in interval")).toBeNull();
    expect(screen.getByLabelText(/how often it checks in, in seconds/i)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Create invite" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /mint invite/i })).toBeNull();
  });

  it("names the rights of a waiting invite in the same words, and keeps a right it does not know", async () => {
    fetchMock.mockImplementation(() =>
      Promise.resolve(
        ok([
          {
            invite_id: "482910",
            scopes: ["project_tasks", "canvas_read", "a2a_send"],
            expires_ts: Date.now() / 1000 + 900,
            status: "pending",
            approval_mode: "auto",
            check_interval_secs: 1800,
          },
        ]),
      ),
    );
    await act(async () => {
      render(<InviteAgentDialog projectId={PID} onClose={() => {}} onMinted={() => {}} />);
    });
    expect(await screen.findByText("See and work on tasks, See the canvas, a2a_send")).toBeInTheDocument();
    expect(screen.getByRole("group", { name: "What it may do" })).toBeInTheDocument();
  });

  it("sends exactly the same request body as before the wording change", async () => {
    await act(async () => {
      render(<InviteAgentDialog projectId={PID} onClose={() => {}} onMinted={() => {}} />);
    });
    fireEvent.click(screen.getByLabelText("Scope Add new tasks"));
    fireEvent.click(screen.getByLabelText("Scope Add and change files"));
    fireEvent.click(screen.getByLabelText(/require manual approval/i));
    fireEvent.click(screen.getByRole("button", { name: /Set interval 5m/ }));
    fireEvent.click(screen.getByRole("button", { name: /^(mint|create) invite$/i }));
    await waitFor(() => expect(mintBody).not.toBeNull());
    expect(mintBody).toEqual({
      scopes: ["project_tasks", "project_tasks_create", "canvas_read", "canvas_write", "files_read", "files_write"],
      approval_mode: "manual",
      check_interval_secs: 300,
      kind: "agent",
    });
  });

  it("sends exactly the same cloud agent request body as before the wording change", async () => {
    await act(async () => {
      render(<InviteAgentDialog projectId={PID} onClose={() => {}} onMinted={() => {}} />);
    });
    fireEvent.click(screen.getByRole("radio", { name: "Cloud agent" }));
    fireEvent.click(screen.getByRole("button", { name: /^(mint|create) invite$/i }));
    await waitFor(() => expect(mintBody).not.toBeNull());
    expect(mintBody).toEqual({
      scopes: ["project_tasks", "canvas_read", "canvas_write", "files_read"],
      approval_mode: "manual",
      check_interval_secs: 900,
      kind: "cloud_agent",
    });
  });
});
