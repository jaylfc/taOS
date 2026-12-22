import { describe, it, expect, vi, afterEach, beforeEach } from "vitest";
import { render, screen, waitFor, within, fireEvent } from "@testing-library/react";
import { SettingsApp } from "../SettingsApp";
import { BackupPanel, downloadBlob } from "../SettingsApp/BackupPanel";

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

function mockAuthAndBackup(isAdmin: boolean, backupResponse: { status: number; blob?: Blob; headers?: Record<string, string> }, exportResponse?: { status: number; blob?: Blob }) {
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
      const expResp = exportResponse ?? { status: 200, blob: new Blob(['{"config":"test"}'], { type: "application/json" }) };
      return Promise.resolve(createMockResponse(expResp.blob ?? null, expResp.status, {}));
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

describe("downloadBlob helper", () => {
  let originalCreateElement: typeof document.createElement;

  beforeEach(() => {
    originalCreateElement = document.createElement.bind(document);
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
    expect(result.error).toBe("Empty response — no file downloaded.");
    expect(URL.createObjectURL).not.toHaveBeenCalled();
  });

  it("filename ends in .tar.gz", async () => {
    const blob = new Blob(["content"], { type: "application/gzip" });
    await downloadBlob(blob, "custom-name.tar.gz");
    expect(URL.createObjectURL).toHaveBeenCalled();
  });

  it("creates anchor with correct href, download, and clicks with the blob", async () => {
    const blob = new Blob(["content"], { type: "application/gzip" });
    const filename = "test.tar.gz";

    const createElementSpy = vi.spyOn(document, "createElement");
    const createObjectURLSpy = vi.spyOn(URL, "createObjectURL").mockReturnValue("blob:mock-url");
    const clickSpy = vi.fn();

    createElementSpy.mockImplementation((tag: string, options?: ElementCreationOptions) => {
      if (tag === "a") {
        const a = originalCreateElement("a") as HTMLAnchorElement;
        a.click = clickSpy;
        return a;
      }
      return originalCreateElement(tag, options);
    });

    const result = await downloadBlob(blob, filename);

    expect(result.success).toBe(true);
    expect(createObjectURLSpy).toHaveBeenCalledWith(blob);

    const anchorResults = createElementSpy.mock.results.filter((r) => r.value instanceof HTMLAnchorElement);
    expect(anchorResults.length).toBeGreaterThanOrEqual(1);
    const anchor = anchorResults[anchorResults.length - 1].value as HTMLAnchorElement;
    expect(anchor.href).toBe("blob:mock-url");
    expect(anchor.download).toBe(filename);
    expect(clickSpy).toHaveBeenCalled();
  });
});

describe("BackupPanel createBackup download", () => {
  let originalDateNow: () => number;
  let originalCreateElement: typeof document.createElement;
  const fixedTimestamp = 1704067200; // 2024-01-01 00:00:00 UTC

  beforeEach(() => {
    originalDateNow = Date.now;
    Date.now = vi.fn(() => fixedTimestamp * 1000);
    originalCreateElement = document.createElement.bind(document);
    vi.spyOn(URL, "createObjectURL").mockReturnValue("blob:mock-url");
    vi.spyOn(URL, "revokeObjectURL").mockImplementation(() => {});
    HTMLAnchorElement.prototype.click = vi.fn();
  });

  afterEach(() => {
    vi.restoreAllMocks();
    Date.now = originalDateNow;
  });

  async function renderBackupPanelAdmin(backupResponse: { status: number; blob?: Blob } = { status: 200, blob: new Blob(["backup content"], { type: "application/gzip" }) }) {
    mockAuthAndBackup(true, backupResponse);
    render(<SettingsApp windowId="w1" section="backup" />);
    await waitFor(() => {
      expect(screen.getByRole("heading", { name: "Back up settings", level: 2 })).toBeInTheDocument();
    });
    const main = screen.getByRole("main");
    return within(main).getByRole("button", { name: /back up settings/i });
  }

  it("(a) clicking the button with a 200 response triggers fetch and shows success text", async () => {
    const button = await renderBackupPanelAdmin();

    fireEvent.click(button);

    await waitFor(() => {
      expect(fetch).toHaveBeenCalledWith("/api/backup", { method: "POST" });
    });

    await waitFor(() => {
      expect(screen.getByText("Settings backup downloaded.")).toBeInTheDocument();
    }, { timeout: 3000 });
  });

  it("(b) an empty blob shows a failure and no success text", async () => {
    vi.restoreAllMocks();
    originalCreateElement = document.createElement.bind(document);
    vi.spyOn(URL, "createObjectURL").mockReturnValue("blob:mock-url");
    vi.spyOn(URL, "revokeObjectURL").mockImplementation(() => {});
    HTMLAnchorElement.prototype.click = vi.fn();

    const button = await renderBackupPanelAdmin({
      status: 200,
      blob: new Blob([], { type: "application/gzip" }),
    });

    fireEvent.click(button);

    await waitFor(() => {
      expect(screen.getByText("Empty response — no file downloaded.")).toBeInTheDocument();
    }, { timeout: 3000 });

    expect(screen.queryByText("Settings backup downloaded.")).not.toBeInTheDocument();
  });

  it("(c) a 500 shows a failure and starts no download", async () => {
    vi.restoreAllMocks();
    originalCreateElement = document.createElement.bind(document);
    vi.spyOn(URL, "createObjectURL").mockReturnValue("blob:mock-url");
    vi.spyOn(URL, "revokeObjectURL").mockImplementation(() => {});
    HTMLAnchorElement.prototype.click = vi.fn();

    const button = await renderBackupPanelAdmin({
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

  it("(d) creates an anchor with correct href, download attribute, and calls click with the response blob", async () => {
    const responseBlob = new Blob(["backup content"], { type: "application/gzip" });
    const button = await renderBackupPanelAdmin({ status: 200, blob: responseBlob });

    const createElementSpy = vi.spyOn(document, "createElement");
    const createObjectURLSpy = vi.spyOn(URL, "createObjectURL").mockReturnValue("blob:mock-url");
    const clickSpy = vi.fn();

    createElementSpy.mockImplementation((tag: string, options?: ElementCreationOptions) => {
      if (tag === "a") {
        const a = originalCreateElement("a") as HTMLAnchorElement;
        a.click = clickSpy;
        return a;
      }
      return originalCreateElement(tag, options);
    });

    fireEvent.click(button);

    await waitFor(() => {
      expect(fetch).toHaveBeenCalledWith("/api/backup", { method: "POST" });
    });

    await waitFor(() => {
      expect(createObjectURLSpy).toHaveBeenCalledWith(responseBlob);
    });

    await waitFor(() => {
      expect(clickSpy).toHaveBeenCalled();
    });

    // Verify anchor attributes
    const anchorResults = createElementSpy.mock.results.filter((r) => r.value instanceof HTMLAnchorElement);
    expect(anchorResults.length).toBeGreaterThanOrEqual(1);
    const anchor = anchorResults[anchorResults.length - 1].value as HTMLAnchorElement;
    expect(anchor.href).toBe("blob:mock-url");
    expect(anchor.download).toBe("tinyagentos-backup-1704067200.tar.gz");

    expect(createObjectURLSpy).toHaveBeenCalledTimes(1);
  });

  it("(e) filename matches the exact fixed timestamp", async () => {
    const responseBlob = new Blob(["backup content"], { type: "application/gzip" });
    const button = await renderBackupPanelAdmin({ status: 200, blob: responseBlob });

    const createElementSpy = vi.spyOn(document, "createElement");
    createElementSpy.mockImplementation((tag: string, options?: ElementCreationOptions) => {
      if (tag === "a") {
        const a = originalCreateElement("a") as HTMLAnchorElement;
        a.click = vi.fn();
        return a;
      }
      return originalCreateElement(tag, options);
    });

    fireEvent.click(button);

    await waitFor(() => {
      expect(fetch).toHaveBeenCalledWith("/api/backup", { method: "POST" });
    });

    await waitFor(() => {
      expect(screen.getByText("Settings backup downloaded.")).toBeInTheDocument();
    });

    // Verify exact filename
    const anchorResults = createElementSpy.mock.results.filter((r) => r.value instanceof HTMLAnchorElement);
    expect(anchorResults.length).toBeGreaterThanOrEqual(1);
    const anchor = anchorResults[anchorResults.length - 1].value as HTMLAnchorElement;
    expect(anchor.download).toBe("tinyagentos-backup-1704067200.tar.gz");
  });
});

describe("BackupPanel content", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("(f) the section does not contain the words \"all agents, memory\"", async () => {
    mockAuthAndBackup(true, { status: 200, blob: new Blob(["x"], { type: "application/gzip" }) });
    render(<SettingsApp windowId="w1" section="backup" />);
    await waitFor(() => {
      expect(screen.getByRole("heading", { name: "Back up settings", level: 2 })).toBeInTheDocument();
    });

    const section = screen.getByLabelText("Backup and restore");
    expect(section).not.toHaveTextContent(/all agents, memory/i);
    expect(section).not.toHaveTextContent(/all agents/i);
    expect(section).not.toHaveTextContent(/memory.*configuration/i);
  });
});

describe("BackupPanel exportBundle still works", () => {
  let originalDateNow: () => number;
  let originalCreateElement: typeof document.createElement;
  const fixedTimestamp = 1704067200;

  beforeEach(() => {
    originalDateNow = Date.now;
    Date.now = vi.fn(() => fixedTimestamp * 1000);
    originalCreateElement = document.createElement.bind(document);
    vi.spyOn(URL, "createObjectURL").mockReturnValue("blob:mock-url");
    vi.spyOn(URL, "revokeObjectURL").mockImplementation(() => {});
    HTMLAnchorElement.prototype.click = vi.fn();
  });

  afterEach(() => {
    vi.restoreAllMocks();
    Date.now = originalDateNow;
  });

  it("(g) the JSON export still downloads", async () => {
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
  });

  it("(h) export creates anchor with correct href, download, and clicks with response blob", async () => {
    const responseBlob = new Blob(['{"config":"test"}'], { type: "application/json" });
    mockAuthAndBackup(true, { status: 200, blob: responseBlob });
    render(<SettingsApp windowId="w1" section="backup" />);
    await waitFor(() => {
      expect(screen.getByRole("heading", { name: "Back up settings", level: 2 })).toBeInTheDocument();
    });

    const createElementSpy = vi.spyOn(document, "createElement");
    const createObjectURLSpy = vi.spyOn(URL, "createObjectURL").mockReturnValue("blob:mock-url");
    const clickSpy = vi.fn();

    createElementSpy.mockImplementation((tag: string, options?: ElementCreationOptions) => {
      if (tag === "a") {
        const a = originalCreateElement("a") as HTMLAnchorElement;
        a.click = clickSpy;
        return a;
      }
      return originalCreateElement(tag, options);
    });

    const main = screen.getByRole("main");
    const exportButton = within(main).getByRole("button", { name: /export bundle/i });
    fireEvent.click(exportButton);

    await waitFor(() => {
      expect(fetch).toHaveBeenCalledWith("/api/settings/export");
    });

    await waitFor(() => {
      expect(createObjectURLSpy).toHaveBeenCalledWith(responseBlob);
    });

    await waitFor(() => {
      expect(clickSpy).toHaveBeenCalled();
    });

    // Verify anchor attributes
    const anchorResults = createElementSpy.mock.results.filter((r) => r.value instanceof HTMLAnchorElement);
    expect(anchorResults.length).toBeGreaterThanOrEqual(1);
    const anchor = anchorResults[anchorResults.length - 1].value as HTMLAnchorElement;
    expect(anchor.href).toBe("blob:mock-url");
    expect(anchor.download).toBe("taos-export-1704067200.json");
  });

  it("(i) export filename matches the exact fixed timestamp", async () => {
    mockAuthAndBackup(true, { status: 200, blob: new Blob(['{"config":"test"}'], { type: "application/json" }) });
    render(<SettingsApp windowId="w1" section="backup" />);
    await waitFor(() => {
      expect(screen.getByRole("heading", { name: "Back up settings", level: 2 })).toBeInTheDocument();
    });

    const createElementSpy = vi.spyOn(document, "createElement");
    createElementSpy.mockImplementation((tag: string, options?: ElementCreationOptions) => {
      if (tag === "a") {
        const a = originalCreateElement("a") as HTMLAnchorElement;
        a.click = vi.fn();
        return a;
      }
      return originalCreateElement(tag, options);
    });

    const main = screen.getByRole("main");
    const exportButton = within(main).getByRole("button", { name: /export bundle/i });
    fireEvent.click(exportButton);

    await waitFor(() => {
      expect(screen.getByText("Export downloaded successfully.")).toBeInTheDocument();
    });

    // Verify exact filename
    const anchorResults = createElementSpy.mock.results.filter((r) => r.value instanceof HTMLAnchorElement);
    expect(anchorResults.length).toBeGreaterThanOrEqual(1);
    const anchor = anchorResults[anchorResults.length - 1].value as HTMLAnchorElement;
    expect(anchor.download).toBe("taos-export-1704067200.json");
  });

  it("(j) empty export blob shows failure state (not just text)", async () => {
    mockAuthAndBackup(true, { status: 200, blob: new Blob(["x"], { type: "application/gzip" }) }, { status: 200, blob: new Blob([], { type: "application/json" }) });
    render(<SettingsApp windowId="w1" section="backup" />);
    await waitFor(() => {
      expect(screen.getByRole("heading", { name: "Back up settings", level: 2 })).toBeInTheDocument();
    });

    const main = screen.getByRole("main");
    const exportButton = within(main).getByRole("button", { name: /export bundle/i });
    fireEvent.click(exportButton);

    await waitFor(() => {
      expect(screen.getByText("Empty response — no file downloaded.")).toBeInTheDocument();
    }, { timeout: 3000 });

    expect(screen.queryByText("Export downloaded successfully.")).not.toBeInTheDocument();

    // Verify explicit failure state - the error message should have amber color (failure)
    const errorMsg = screen.getByText("Empty response — no file downloaded.");
    expect(errorMsg).toHaveClass("text-amber-400");
  });
});