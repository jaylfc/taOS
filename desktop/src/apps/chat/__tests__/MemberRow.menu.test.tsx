import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { ChannelSettingsPanel } from "../ChannelSettingsPanel";

afterEach(cleanup);

describe("a member of a channel", () => {
  const show = () => {
    const channel = { id: "c1", name: "team", type: "group", members: ["user", "tom"], settings: { muted: [] } };
    render(<ChannelSettingsPanel channel={channel as never} knownAgents={[]} onClose={vi.fn()} onChanged={vi.fn()} />);
  };

  it("opens its menu with a plain press", () => {
    show();
    fireEvent.click(screen.getByRole("button", { name: "Member tom" }));
    expect(screen.getByRole("menuitem", { name: "Remove from channel" })).toBeInTheDocument();
  });

  it("is no button when there is nothing to do with it", () => {
    show();
    expect(screen.queryByRole("button", { name: "Member user" })).not.toBeInTheDocument();
    expect(screen.getByText("@user")).toBeInTheDocument();
  });
});
