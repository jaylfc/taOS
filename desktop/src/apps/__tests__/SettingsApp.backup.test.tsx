import { describe, it, expect, vi, afterEach, beforeEach } from "vitest";
import { render, screen, waitFor, within, fireEvent } from "@testing-library/react";
import { SettingsApp } from "../SettingsApp";
import { downloadBlob } from "../SettingsApp/BackupPanel";

function createMockResponse(blob: Blob | null, status: number, headers: Record<string, string> = {}) {
  return {
    ok: status >= 200 && status < 300,
    status,
    headers: {
      get: (name: string) => headers[name.toLowerCase()] ?? null,
    },
    blob: () => Promise.resolve(blob ?? new Blob()),
    json: () => Promise.resolve({}),
    text: () => Promise.resolve(""),
  } as unknown as Response;
}

function mockAuthAndBackup(isAdmin: boolean, backupResponse: { status: number; blob?: Blob; headers?: Record<string, string> }) {
  return vi.spyOn(globalThis, "fetch").mockImplementation((input) => {
    const url = String(input);
    if (url.includes("/auth/status")) {
      return Promise.resolve(
        new Response(
          JSON.stringify({
            configured: true,
            authenticated: true,
            user: { username: "jay", is_admin: isAdmin },
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        ),
      );
    }
    if (url.includes("/api/backup")) {
      return Promise.resolve(createMockResponse(backupResponse.blob ?? null, backupResponse.status, backupResponse.headers));
    }
    if (url.includes("/api/settings/export")) {
      return Promise.resolve(createMockResponse(new Blob(['{"config":"test"}'], { type: "application/json" }), 200, { "Content-Type": "application/json" }));
    }
    if (url.includes("/api/account/me")) {
      return Promise.resolve(
        new Response(
          JSON.stringify({ username: "jay", is_admin: isAdmin }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        ),
      );
    }
    return Promise.resolve(createMockResponse(null, 404));
  });
}

/** Records every <a> element the code creates, so a test can assert the
 *  download attribute and that click() actually ran on it. */
function captureAnchors(): HTMLAnchorElement[] {
  const anchors: HTMLAnchorElement[] = [];
  const realCreate = document.createElement.bind(document);
  vi.spyOn(document, "createElement").mockImplementation((tag: string) => {
    const el = realCreate(tag);
    if (tag === "a") anchors.push(el as HTMLAnchorElement);
    return el;
  });
  return anchors;
}

describe("downloadBlob helper", () => {
  beforeEach(() => {
    vi.spyOn(URL, "createObjectURL").mockReturnValue("blob:mock-url");
    vi.spyOn(URL, "revokeObjectURL").mockImplementation(() => {});
    HTMLAnchorElement.prototype.click = vi.fn();
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("returns success for non-empty blob", async () => {
    const blob = new Blob(["content"], { type: "application/gzip" });
    const result = await downloadBlob(blob, "test.tar.gz");
    expect(result.success).toBe(true);
    expect(URL.createObjectURL).toHaveBeenCalledWith(blob);
    expect(URL.revokeObjectURL).toHaveBeenCalledWith("blob:mock-url");
  });

  it("returns failure for empty blob", async () => {
    const blob = new Blob([], { type: "application/gzip" });
    const result = await downloadBlob(blob, "test.tar.gz");
    expect(result.success).toBe(false);
    expect(result.error).toBe("Empty response. No file downloaded.");
    expect(URL.createObjectURL).not.toHaveBeenCalled();
  });

  it("sets the download attribute to the given filename and clicks the anchor", async () => {
    const anchors = captureAnchors();
    const blob = new Blob(["content"], { type: "application/gzip" });
    await downloadBlob(blob, "custom-name.tar.gz");
    const anchor = anchors.find((a) => a.download);
    expect(anchor).toBeDefined();
    expect(anchor!.download).toBe("custom-name.tar.gz");
    expect(anchor!.getAttribute("href")).toBe("blob:mock-url");
    expect(HTMLAnchorElement.prototype.click).toHaveBeenCalled();
  });
});

describe("BackupSection createBackup download", () => {
  beforeEach(() => {
    vi.spyOn(URL, "createObjectURL").mockReturnValue("blob:mock-url");
    vi.spyOn(URL, "revokeObjectURL").mockImplementation(() => {});
    HTMLAnchorElement.prototype.click = vi.fn();
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  async function renderBackupSectionAdmin(backupResponse: { status: number; blob?: Blob } = { status: 200, blob: new Blob(["backup content"], { type: "application/gzip" }) }) {
    mockAuthAndBackup(true, backupResponse);
    render(<SettingsApp windowId="w1" section="backup" />);
    await waitFor(() => {
      expect(screen.getByRole("heading", { name: "Back up settings", level: 2 })).toBeInTheDocument();
    });
    const main = screen.getByRole("main");
    return within(main).getByRole("button", { name: /back up settings/i });
  }

  it("(a) clicking the button with a 200 response fetches, downloads a .tar.gz, and shows success text", async () => {
    const anchors = captureAnchors();
    const button = await renderBackupSectionAdmin();

    fireEvent.click(button);

    await waitFor(() => {
      expect(fetch).toHaveBeenCalledWith("/api/backup", { method: "POST" });
    });

    await waitFor(() => {
      expect(screen.getByText("Settings backup downloaded.")).toBeInTheDocument();
    }, { timeout: 3000 });

    const downloaded = anchors.filter((a) => a.download);
    expect(downloaded.length).toBeGreaterThan(0);
    expect(downloaded[0].download).toMatch(/^tinyagentos-backup-\d+\.tar\.gz$/);
    expect(HTMLAnchorElement.prototype.click).toHaveBeenCalled();
  });

  it("(b) an empty blob shows a failure, no success text, and not the success colour", async () => {
    vi.restoreAllMocks();
    vi.spyOn(URL, "createObjectURL").mockReturnValue("blob:mock-url");
    vi.spyOn(URL, "revokeObjectURL").mockImplementation(() => {});
    HTMLAnchorElement.prototype.click = vi.fn();

    const button = await renderBackupSectionAdmin({
      status: 200,
      blob: new Blob([], { type: "application/gzip" }),
    });

    fireEvent.click(button);

    await waitFor(() => {
      expect(screen.getByText("Empty response. No file downloaded.")).toBeInTheDocument();
    }, { timeout: 3000 });

    expect(screen.queryByText("Settings backup downloaded.")).not.toBeInTheDocument();
    const statusEl = screen.getByText("Empty response. No file downloaded.");
    expect(statusEl.className).toContain("text-amber-400");
    expect(statusEl.className).not.toContain("text-emerald-400");
  });

  it("(c) a 500 shows a failure and starts no download", async () => {
    vi.restoreAllMocks();
    vi.spyOn(URL, "createObjectURL").mockReturnValue("blob:mock-url");
    vi.spyOn(URL, "revokeObjectURL").mockImplementation(() => {});
    HTMLAnchorElement.prototype.click = vi.fn();

    const button = await renderBackupSectionAdmin({
      status: 500,
      blob: new Blob(["error"], { type: "application/gzip" }),
    });

    fireEvent.click(button);

    await waitFor(() => {
      expect(screen.getByText("Backup failed (500).")).toBeInTheDocument();
    }, { timeout: 3000 });

    expect(fetch).toHaveBeenCalledWith("/api/backup", { method: "POST" });
    expect(URL.createObjectURL).not.toHaveBeenCalled();
    expect(screen.queryByText("Settings backup downloaded.")).not.toBeInTheDocument();
  });
});

describe("BackupSection content", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("(d) the section states what is and is not included, without claiming agent memory is backed up", async () => {
    mockAuthAndBackup(true, { status: 200, blob: new Blob(["x"], { type: "application/gzip" }) });
    render(<SettingsApp windowId="w1" section="backup" />);
    await waitFor(() => {
      expect(screen.getByRole("heading", { name: "Back up settings", level: 2 })).toBeInTheDocument();
    });

    const section = screen.getByLabelText("Backup and restore");
    expect(section).not.toHaveTextContent(/all agents, memory/i);
    expect(section).not.toHaveTextContent(/all agents/i);
    expect(section).toHaveTextContent(/not in the archive/i);
    expect(section).toHaveTextContent(/saved Secrets store/i);
  });
});

describe("BackupSection exportBundle still works", () => {
  beforeEach(() => {
    vi.spyOn(URL, "createObjectURL").mockReturnValue("blob:mock-url");
    vi.spyOn(URL, "revokeObjectURL").mockImplementation(() => {});
    HTMLAnchorElement.prototype.click = vi.fn();
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("(e) the JSON export downloads with the right filename and a click", async () => {
    const anchors = captureAnchors();
    mockAuthAndBackup(true, { status: 200, blob: new Blob(["x"], { type: "application/gzip" }) });
    render(<SettingsApp windowId="w1" section="backup" />);
    await waitFor(() => {
      expect(screen.getByRole("heading", { name: "Back up settings", level: 2 })).toBeInTheDocument();
    });

    const main = screen.getByRole("main");
    const exportButton = within(main).getByRole("button", { name: /export bundle/i });
    fireEvent.click(exportButton);

    await waitFor(() => {
      expect(fetch).toHaveBeenCalledWith("/api/settings/export");
    });

    await waitFor(() => {
      expect(screen.getByText("Export downloaded successfully.")).toBeInTheDocument();
    }, { timeout: 3000 });

    const downloaded = anchors.filter((a) => a.download);
    expect(downloaded.length).toBeGreaterThan(0);
    expect(downloaded[0].download).toMatch(/^taos-export-\d+\.json$/);
    expect(HTMLAnchorElement.prototype.click).toHaveBeenCalled();
  });
});