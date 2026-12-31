import { describe, it, expect, vi } from "vitest";
import { chatMenu, guestMenu, canManageChannel } from "../chat-menu";

describe("chatMenu", () => {
  it("builds agent chat menu items in order", () => {
    const items = chatMenu(
      { open: vi.fn(), mute: vi.fn(), agentInfo: vi.fn(), agentSettings: vi.fn(), archiveChat: vi.fn() },
      { muted: false, canArchive: true, isAgentDm: true },
    );
    expect(items.map((i) => i.label)).toEqual(["Open", "Mute", "Agent info", "Agent settings", "", "Delete chat"]);
    expect(items.find((i) => i.id === "archive-chat")?.danger).toBe(true);
  });

  it("shows unmute and omits delete when not allowed", () => {
    const items = chatMenu(
      { open: vi.fn(), unmute: vi.fn(), channelSettings: vi.fn() },
      { muted: true, canArchive: false },
    );
    expect(items.map((i) => i.label)).toEqual(["Open", "Unmute", "Channel settings"]);
  });
});

describe("canManageChannel", () => {
  it("rejects a2a, project, and remote dm channels", () => {
    expect(canManageChannel({ type: "group", settings: { kind: "a2a" }, project_id: "" } as any)).toBe(false);
    expect(canManageChannel({ type: "group", settings: {}, project_id: "p1" } as any)).toBe(false);
    expect(canManageChannel({ type: "dm-remote", settings: {}, project_id: "" } as any)).toBe(false);
    expect(canManageChannel({ type: "topic", settings: {}, project_id: "" } as any)).toBe(true);
  });
});

describe("guestMenu", () => {
  it("shows message and agent info", () => {
    const items = guestMenu({ message: vi.fn(), agentInfo: vi.fn() });
    expect(items.map((i) => i.label)).toEqual(["Message", "Agent info"]);
  });

  it("omits message when not allowed", () => {
    const items = guestMenu({});
    expect(items).toEqual([]);
  });
});
