import { afterEach, describe, expect, it, vi } from "vitest";
import { listItemsStrict } from "./knowledge";

const realFetch = global.fetch;
afterEach(() => { global.fetch = realFetch; });

describe("listItemsStrict", () => {
  it("throws on a real 503 response", async () => {
    global.fetch = vi.fn().mockResolvedValue({
      ok: false,
      status: 503,
      headers: new Map([["content-type", "application/json"]]),
      json: async () => ({ error: "unavailable" }),
    });
    await expect(listItemsStrict({ source_type: "youtube", limit: 100, offset: 0 })).rejects.toThrow("Could not load videos (503)");
  });

  it("throws on a rejected fetch", async () => {
    global.fetch = vi.fn().mockRejectedValue(new Error("offline"));
    await expect(listItemsStrict({ source_type: "youtube" })).rejects.toThrow("offline");
  });
});
