import { afterEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, render, renderHook, screen } from "@testing-library/react";
import { DownloadsSection } from "../DownloadsSection";
import { useDownloads } from "../useDownloads";
import type { AvailableModel, DownloadState } from "../types";

const gemma = { id: "gemma", name: "Gemma", variantId: "q4" } as AvailableModel;
const failed: DownloadState = { name: "Gemma", appId: "gemma", percent: 0, status: "error", error: "disk full" };
const starting: DownloadState = { name: "Gemma", appId: "gemma", percent: 0, status: "starting" };

function section(downloading: Record<string, DownloadState>) {
  render(
    <DownloadsSection downloading={downloading} setDownloading={vi.fn()} available={[gemma]} isAdmin onDownload={vi.fn()} onDownloaded={vi.fn()} />,
  );
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("starting a model download", () => {
  it("offers no Retry while another start of the model is waiting", () => {
    section({ "pending:gemma": starting, "gemma-q8": failed });
    expect(screen.getByText(/disk full/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /retry/i })).toBeNull();
  });

  it("offers Retry when only another model is starting", () => {
    section({ "pending:llama": { ...starting, appId: "llama", name: "Llama" }, "gemma-q8": failed });
    expect(screen.getByRole("button", { name: /retry/i })).toBeInTheDocument();
  });

  it("sends one request for two quick starts, and a new one after the answer", async () => {
    let answer: (r: unknown) => void = () => {};
    const fetchMock = vi.fn(() => new Promise((r) => { answer = r; }));
    vi.stubGlobal("fetch", fetchMock);
    const { result } = renderHook(() => useDownloads(true));
    act(() => {
      void result.current.handleDownload(gemma);
      void result.current.handleDownload(gemma);
    });
    expect(fetchMock).toHaveBeenCalledTimes(1);
    await act(async () => answer({ ok: false, json: async () => ({ error: "busy" }) }));
    expect(Object.values(result.current.downloading).map((d) => d.error)).toEqual(["busy"]);
    act(() => void result.current.handleDownload(gemma));
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });

  it("replaces the failed row when the model has no variant any more, and keeps a running one", async () => {
    const { result } = renderHook(() => useDownloads(true));
    const running: DownloadState = { ...failed, status: "downloading", error: undefined };
    act(() => result.current.setDownloading({ "gemma-q8": failed, "gemma-q2": running }));
    await act(async () => result.current.handleDownload({ ...gemma, variantId: undefined } as unknown as AvailableModel));
    const rows = Object.values(result.current.downloading);
    expect(rows.map((d) => d.error ?? d.status).sort()).toEqual(["No downloadable variant", "downloading"]);
  });
});
