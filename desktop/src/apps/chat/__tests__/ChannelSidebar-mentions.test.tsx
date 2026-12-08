import { describe, it, expect, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import { ChannelSidebar, type ChannelSidebarProps } from "../ChannelSidebar";
import type { Channel, SectionDef } from "../ChannelSidebar";

function makeChannel(overrides: Partial<Channel> = {}): Channel {
  return {
    id: overrides.id ?? "ch-1",
    name: overrides.name ?? "general",
    type: overrides.type ?? "topic",
    ...overrides,
  };
}

function makeSection(label: string, channels: Channel[]): SectionDef {
  return { label, icon: <span data-testid={`icon-${label}`} />, items: channels };
}

function buildProps(overrides: Partial<ChannelSidebarProps> = {}): ChannelSidebarProps {
  return {
    isMobile: false,
    wsStatus: "connected",
    allEmpty: false,
    sections: [],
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
    scope: undefined,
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

describe("ChannelSidebar: live mention badges (P1b)", () => {
  it("shows a mention badge when the channel has mentions", () => {
    const ch = makeChannel({ id: "ch-1", name: "general" });
    const sections = [makeSection("Topics", [ch])];
    render(
      <ChannelSidebar {...buildProps({ sections, mentions: { "ch-1": 2 } })} />,
    );
    expect(screen.getByLabelText("2 mentions")).toBeInTheDocument();
  });

  it("singular grammar for one mention", () => {
    const ch = makeChannel({ id: "ch-1", name: "general" });
    const sections = [makeSection("Topics", [ch])];
    render(
      <ChannelSidebar {...buildProps({ sections, mentions: { "ch-1": 1 } })} />,
    );
    expect(screen.getByLabelText("1 mention")).toBeInTheDocument();
  });

  it("shows no mention badge when the mentions map is empty", () => {
    const ch = makeChannel({ id: "ch-1", name: "general" });
    const sections = [makeSection("Topics", [ch])];
    render(
      <ChannelSidebar {...buildProps({ sections, mentions: {} })} />,
    );
    expect(screen.queryByLabelText(/mentions?/)).not.toBeInTheDocument();
  });

  it("shows no mention badge when the mentions prop is absent (back-compat)", () => {
    const ch = makeChannel({ id: "ch-1", name: "general" });
    const sections = [makeSection("Topics", [ch])];
    render(<ChannelSidebar {...buildProps({ sections })} />);
    expect(screen.queryByLabelText(/mentions?/)).not.toBeInTheDocument();
  });

  it("renders the mention badge alongside the unread count badge", () => {
    const ch = makeChannel({ id: "ch-1", name: "general" });
    const sections = [makeSection("Topics", [ch])];
    render(
      <ChannelSidebar
        {...buildProps({ sections, unread: { "ch-1": 5 }, mentions: { "ch-1": 1 } })}
      />,
    );
    expect(screen.getByText("5")).toBeInTheDocument();
    expect(screen.getByLabelText("1 mention")).toBeInTheDocument();
  });
});