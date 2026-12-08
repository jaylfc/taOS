import { describe, it, expect } from "vitest";
import { applyUnreadTick, channelNavTarget } from "../tick-nav";

describe("applyUnreadTick (live unread + mention badges)", () => {
  it("bumps the unread count for the ticked channel", () => {
    const next = applyUnreadTick({ "ch-1": 2 }, {
      type: "unread_tick",
      channel_id: "ch-1",
      mention: false,
    });
    expect(next.unread).toEqual({ "ch-1": 3 });
  });

  it("starts the count at 1 for a channel with no prior badge", () => {
    const next = applyUnreadTick({}, {
      type: "unread_tick",
      channel_id: "ch-2",
      mention: false,
    });
    expect(next.unread).toEqual({ "ch-2": 1 });
  });

  it("records a mention badge when the tick says mention", () => {
    const next = applyUnreadTick({}, {
      type: "unread_tick",
      channel_id: "ch-1",
      mention: true,
    });
    expect(next.mentions).toEqual({ "ch-1": 1 });
    expect(next.unread).toEqual({ "ch-1": 1 });
  });

  it("counts up repeat mentions in the same channel", () => {
    const tick = { type: "unread_tick", channel_id: "ch-1", mention: true } as const;
    const first = applyUnreadTick({}, tick);
    const second = applyUnreadTick(first.unread, tick, first.mentions);
    expect(second.mentions).toEqual({ "ch-1": 2 });
    expect(second.unread).toEqual({ "ch-1": 2 });
  });

  it("does not touch other channels or existing mentions", () => {
    const next = applyUnreadTick(
      { "ch-1": 5, "ch-2": 1 },
      { type: "unread_tick", channel_id: "ch-3", mention: false },
      { "ch-1": 2 },
    );
    expect(next.unread).toEqual({ "ch-1": 5, "ch-2": 1, "ch-3": 1 });
    expect(next.mentions).toEqual({ "ch-1": 2 });
  });

  it("ignores a tick with no channel id", () => {
    const next = applyUnreadTick({ "ch-1": 1 }, {
      type: "unread_tick",
      channel_id: "",
      mention: true,
    });
    expect(next.unread).toEqual({ "ch-1": 1 });
    expect(next.mentions).toEqual({});
  });

  it("never mutates the input maps", () => {
    const unread = { "ch-1": 1 };
    const mentions = { "ch-1": 1 };
    applyUnreadTick(unread, { type: "unread_tick", channel_id: "ch-1", mention: true }, mentions);
    expect(unread).toEqual({ "ch-1": 1 });
    expect(mentions).toEqual({ "ch-1": 1 });
  });
});

describe("channelNavTarget (Alt+Up/Down channel navigation)", () => {
  const ordered = ["ch-1", "ch-2", "ch-3", "ch-4"];

  it("Alt+ArrowDown moves to the next channel in sidebar order", () => {
    expect(channelNavTarget(ordered, "ch-1", "down")).toBe("ch-2");
    expect(channelNavTarget(ordered, "ch-3", "down")).toBe("ch-4");
  });

  it("Alt+ArrowUp moves to the previous channel in sidebar order", () => {
    expect(channelNavTarget(ordered, "ch-2", "up")).toBe("ch-1");
    expect(channelNavTarget(ordered, "ch-3", "up")).toBe("ch-2");
  });

  it("Alt+ArrowDown from the last channel wraps to the first", () => {
    expect(channelNavTarget(ordered, "ch-4", "down")).toBe("ch-1");
  });

  it("Alt+ArrowUp from the first channel wraps to the last", () => {
    expect(channelNavTarget(ordered, "ch-1", "up")).toBe("ch-4");
  });

  it("returns null when the selected channel is not in the order", () => {
    expect(channelNavTarget(ordered, "ch-x", "down")).toBeNull();
  });

  it("returns null for a single-channel order", () => {
    expect(channelNavTarget(["ch-1"], "ch-1", "down")).toBeNull();
    expect(channelNavTarget(["ch-1"], "ch-1", "up")).toBeNull();
  });

  it("returns null for an empty order", () => {
    expect(channelNavTarget([], "ch-1", "down")).toBeNull();
  });
});