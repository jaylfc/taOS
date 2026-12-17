import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";

const setNotificationLevel = vi.fn();
vi.mock("@/lib/chat-notification-api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/chat-notification-api")>();
  return { ...actual, setNotificationLevel: (...args: unknown[]) => setNotificationLevel(...args) };
});

import { ChannelSettingsPanel } from "../ChannelSettingsPanel";

describe("ChannelSettingsPanel: notification level (P1b)", () => {
  beforeEach(() => {
    setNotificationLevel.mockReset();
    setNotificationLevel.mockResolvedValue("muted");
  });
  afterEach(() => {
    vi.restoreAllMocks();
  });

  const baseChannel = {
    id: "c1",
    name: "roundtable",
    type: "group" as const,
    topic: "The arena",
    members: ["user", "tom", "don"],
    settings: {
      response_mode: "quiet" as const,
      max_hops: 3,
      cooldown_seconds: 5,
      muted: [] as string[],
    },
    notification_level: "all" as const,
  };
  const knownAgents = [{ name: "tom" }, { name: "don" }];

  it("renders a Notifications section with the three levels", () => {
    render(<ChannelSettingsPanel channel={baseChannel} knownAgents={knownAgents}
             onClose={vi.fn()} onChanged={vi.fn()} />);
    expect(screen.getByRole("heading", { name: /notifications/i })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "All messages" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Mentions only" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Mute channel" })).toBeInTheDocument();
  });

  it("marks the current level as selected", () => {
    render(<ChannelSettingsPanel channel={baseChannel} knownAgents={knownAgents}
             onClose={vi.fn()} onChanged={vi.fn()} />);
    expect(screen.getByRole("button", { name: "All messages" })).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByRole("button", { name: "Mentions only" })).toHaveAttribute("aria-pressed", "false");
  });

  it("saves a new level via the notification API and calls onChanged", async () => {
    const onChanged = vi.fn();
    render(<ChannelSettingsPanel channel={baseChannel} knownAgents={knownAgents}
             onClose={vi.fn()} onChanged={onChanged} />);
    fireEvent.click(screen.getByRole("button", { name: "Mentions only" }));
    expect(setNotificationLevel).toHaveBeenCalledWith("c1", "mentions");
    await waitFor(() => expect(onChanged).toHaveBeenCalled());
  });

  it("defaults to 'all' when the channel carries no level", () => {
    const noLevel = { ...baseChannel, notification_level: undefined };
    render(<ChannelSettingsPanel channel={noLevel} knownAgents={knownAgents}
             onClose={vi.fn()} onChanged={vi.fn()} />);
    expect(screen.getByRole("button", { name: "All messages" })).toHaveAttribute("aria-pressed", "true");
  });
});