import { describe, it, expect, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import { ChannelSidebar, type ChannelSidebarProps } from "../ChannelSidebar";
import type { Channel } from "../types";

function makeChannel(overrides: Partial<Channel> = {}): Channel {
  return { id: "ch-1", name: "general", type: "topic", ...overrides };
}

function buildProps(overrides: Partial<ChannelSidebarProps> = {}): ChannelSidebarProps {
  return {
    isMobile: false,
    wsStatus: "connected",
    allEmpty: false,
    sections: [{ label: "Channels", icon: <span />, items: [makeChannel()] }],
    collapsedSections: {},
    onToggleSection: vi.fn(),
    visibleInSection: (items) => items,
    selectedChannel: null,
    onSelectChannel: vi.fn(),
    unread: {},
    nowMs: Date.now(),
    liveAgents: [],
    archivedAgents: [],
    archivedChannels: [],
    archivedExpanded: false,
    onToggleArchived: vi.fn(),
    projectGroups: [],
    projectsExpanded: false,
    onToggleProjects: vi.fn(),
    projectChannelExpanded: {},
    onToggleProjectChannel: vi.fn(),
    onOpenAgentsApp: vi.fn(),
    onRestoreArchivedChannel: vi.fn(),
    onDeleteArchivedChannel: vi.fn(),
    bus: { channels: [], available: false, loaded: false },
    busSelected: null,
    onSelectBusChannel: vi.fn(),
    formatRelativeTime: (ts) => String(ts),
    agentPresence: {},
    ...overrides,
  };
}

describe("ChannelSidebar row menu", () => {
  it("opens the same menu from right click, keyboard, and More button", () => {
    const menuItems = vi.fn(() => [{ id: "open", label: "Open", action: vi.fn() }]);
    render(<ChannelSidebar {...buildProps({ menuItems })} />);

    const row = screen.getByRole("button", { name: "Channel general" }).closest("div") as HTMLElement;
    fireEvent.contextMenu(row, { clientX: 10, clientY: 20 });
    expect(screen.getByRole("menu")).toBeInTheDocument();

    fireEvent.keyDown(screen.getByRole("menu"), { key: "Escape" });
    fireEvent.keyDown(row, { key: "F10", shiftKey: true });
    expect(screen.getByRole("menu")).toBeInTheDocument();

    fireEvent.keyDown(screen.getByRole("menu"), { key: "Escape" });
    fireEvent.click(screen.getByRole("button", { name: "More actions for general" }));
    expect(screen.getByRole("menu")).toBeInTheDocument();
    expect(menuItems).toHaveBeenCalled();
  });

  it("does not open a menu when no handler is provided", () => {
    render(<ChannelSidebar {...buildProps()} />);
    const row = screen.getByRole("button", { name: "Channel general" }).closest("div") as HTMLElement;
    fireEvent.contextMenu(row);
    expect(screen.queryByRole("button", { name: "More actions for general" })).not.toBeInTheDocument();
  });
});
