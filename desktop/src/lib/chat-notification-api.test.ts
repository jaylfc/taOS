import { afterEach, describe, expect, it, vi } from "vitest";
import {
  getNotificationLevel,
  setNotificationLevel,
  NOTIFICATION_LEVELS,
} from "./chat-notification-api";

const originalFetch = global.fetch;

afterEach(() => {
  global.fetch = originalFetch;
  vi.restoreAllMocks();
});

describe("notification level constants", () => {
  it("exposes the three backend levels in order", () => {
    expect(NOTIFICATION_LEVELS).toEqual(["all", "mentions", "muted"]);
  });
});

describe("getNotificationLevel", () => {
  it("calls GET /api/chat/channels/:id/notification-level and returns the level", async () => {
    const fetchMock = vi.fn().mockResolvedValue({
      ok: true,
      status: 200,
      json: async () => ({ level: "mentions" }),
    });
    global.fetch = fetchMock;

    const level = await getNotificationLevel("ch-1");

    expect(fetchMock).toHaveBeenCalledTimes(1);
    const [url] = fetchMock.mock.calls[0];
    expect(url).toBe("/api/chat/channels/ch-1/notification-level");
    expect(level).toBe("mentions");
  });

  it("throws on a non-ok response with the error body", async () => {
    global.fetch = vi.fn().mockResolvedValue({
      ok: false,
      status: 404,
      json: async () => ({ error: "channel not found" }),
    });

    await expect(getNotificationLevel("ch-1")).rejects.toThrow("channel not found");
  });
});

describe("setNotificationLevel", () => {
  it("calls PUT /api/chat/channels/:id/notification-level with the level body", async () => {
    const fetchMock = vi.fn().mockResolvedValue({
      ok: true,
      status: 200,
      json: async () => ({ level: "muted" }),
    });
    global.fetch = fetchMock;

    const level = await setNotificationLevel("ch-1", "muted");

    expect(fetchMock).toHaveBeenCalledTimes(1);
    const [url, opts] = fetchMock.mock.calls[0];
    expect(url).toBe("/api/chat/channels/ch-1/notification-level");
    expect(opts.method).toBe("PUT");
    expect(opts.headers["Content-Type"]).toBe("application/json");
    expect(JSON.parse(opts.body)).toEqual({ level: "muted" });
    expect(level).toBe("muted");
  });

  it("throws on a non-ok response", async () => {
    global.fetch = vi.fn().mockResolvedValue({
      ok: false,
      status: 400,
      json: async () => ({ error: "level must be one of: all, mentions, muted" }),
    });

    await expect(setNotificationLevel("ch-1", "nope")).rejects.toThrow(
      "level must be one of: all, mentions, muted",
    );
  });
});