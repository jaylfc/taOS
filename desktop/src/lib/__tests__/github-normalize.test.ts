import { afterEach, describe, expect, it, vi } from "vitest";
import { fetchIssue, fetchNotifications, fetchReleases, fetchRepo, fetchStarred } from "../github";

describe("github normalization (exact server shapes)", () => {
  afterEach(() => { vi.unstubAllGlobals(); });

  it("normalizes starred repo from the real server shape", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(JSON.stringify({
      repos: [{ name: "hello-world", owner: "octocat", full_name: "octocat/hello-world", description: null, stars: 12, forks: 3, language: null, updated_at: "2026-12-29T10:00:00Z", url: "https://github.com/octocat/hello-world" }],
      page: 1, has_more: false,
    }), { status: 200, headers: { "content-type": "application/json" } })));
    const result = await fetchStarred(1);
    expect(result.repos[0]).toMatchObject({ owner: "octocat", name: "hello-world", description: "", stars: 12, forks: 3, language: "", updated_at: "2026-12-29T10:00:00Z", topics: [], license: "" });
    expect(Array.isArray(result.repos[0].topics)).toBe(true);
  });

  it("normalizes notifications from the real server shape", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(JSON.stringify({
      notifications: [{ number: 0, title: "Fix thing", state: "open", author: "", body: "", labels: [], comments: [], created_at: "2026-12-27T10:00:00Z", repo: "octocat/hello-world", is_pull_request: false }],
      unread_count: 2,
    }), { status: 200, headers: { "content-type": "application/json" } })));
    const result = await fetchNotifications();
    expect(result.notifications[0]).toMatchObject({ number: 0, title: "Fix thing", state: "open", author: "", body: "", labels: [], comments: [], created_at: "2026-12-27T10:00:00Z", repo: "octocat/hello-world", is_pull_request: false });
    expect(result.unread_count).toBe(2);
  });

  it("normalizes repo detail from the real server shape", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(JSON.stringify({
      name: "hello-world", owner: "octocat", description: null, stars: 1234, forks: 56, language: null, license: null, topics: ["demo"], readme_content: "# Hello", updated_at: "2026-12-29T10:00:00Z",
    }), { status: 200, headers: { "content-type": "application/json" } })));
    const repo = await fetchRepo("octocat", "hello-world");
    expect(repo).toMatchObject({ owner: "octocat", name: "hello-world", description: "", stars: 1234, forks: 56, language: "", license: "", topics: ["demo"], readme_content: "# Hello", updated_at: "2026-12-29T10:00:00Z" });
  });

  it("normalizes issue detail from the real server shape (no repo, comments without reactions)", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(JSON.stringify({
      number: 42, title: "Fix the thing", state: "open", author: "alice", body: null, labels: ["bug"],
      comments: [{ id: 1, author: "bob", body: "hi", created_at: "2026-12-28T10:00:00Z", updated_at: "2026-12-28T10:00:00Z" }],
      created_at: "2026-12-27T10:00:00Z", is_pull_request: false,
    }), { status: 200, headers: { "content-type": "application/json" } })));
    const issue = await fetchIssue("octocat", "hello-world", 42);
    expect(issue).toMatchObject({ number: 42, title: "Fix the thing", state: "open", author: "alice", body: "", labels: ["bug"], repo: "octocat/hello-world", is_pull_request: false });
    expect(issue?.comments[0]).toMatchObject({ author: "bob", body: "hi", created_at: "2026-12-28T10:00:00Z", reactions: {} });
  });

  it("normalizes releases from the real server shape", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(JSON.stringify({
      releases: [{ tag: "v1.2.3", name: null, body: null, author: "octocat", published_at: "2026-12-20T10:00:00Z", assets: [{ name: "app.tar.gz", size: 2048, download_count: 99 }], prerelease: false }],
    }), { status: 200, headers: { "content-type": "application/json" } })));
    const releases = await fetchReleases("octocat", "hello-world");
    expect(releases[0]).toMatchObject({ tag: "v1.2.3", name: "", body: "", author: "octocat", published_at: "2026-12-20T10:00:00Z", prerelease: false });
    expect(releases[0].assets[0]).toMatchObject({ name: "app.tar.gz", size: 2048, download_count: 99 });
  });

  it("turns missing or wrong fields into safe defaults", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(JSON.stringify({
      repos: [{ name: null, owner: null, description: 1, stars: "x", forks: null, language: 2, updated_at: null, url: null, topics: "nope" }],
      page: "1", has_more: "yes",
    }), { status: 200, headers: { "content-type": "application/json" } })));
    const result = await fetchStarred();
    expect(result.repos[0]).toMatchObject({ name: "", owner: "", description: "", stars: 0, forks: 0, language: "", updated_at: "", topics: [], license: "" });
  });
});
