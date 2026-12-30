import { afterEach, describe, expect, it, vi } from "vitest";
import { fetchIssue, fetchNotifications, fetchReleases, fetchStarred } from "../github";

describe("github api", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("throws when starred repos request fails", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(JSON.stringify({ error: "boom" }), { status: 500, headers: { "content-type": "application/json" } })));
    await expect(fetchStarred()).rejects.toThrow(/500/);
  });

  it("throws when notifications request fails", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(JSON.stringify({ error: "boom" }), { status: 500, headers: { "content-type": "application/json" } })));
    await expect(fetchNotifications()).rejects.toThrow(/500/);
  });

  it("throws when releases request fails", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(JSON.stringify({ error: "boom" }), { status: 500, headers: { "content-type": "application/json" } })));
    await expect(fetchReleases("octocat", "hello-world")).rejects.toThrow(/500/);
  });

  it("throws when issue detail request fails", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(JSON.stringify({ error: "boom" }), { status: 500, headers: { "content-type": "application/json" } })));
    await expect(fetchIssue("octocat", "hello-world", 42)).rejects.toThrow(/500/);
  });
});
