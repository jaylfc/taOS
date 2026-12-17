import { describe, it, expect } from "vitest";
import { render, screen } from "@testing-library/react";
import { fireEvent } from "@testing-library/react";
import { ReactionBar } from "../ReactionBar";

describe("ReactionBar: who reacted on hover", () => {
  const baseProps = {
    messageId: "m1",
    currentUserId: "alice",
    onToggle: () => {},
  };

  it("exposes every reactor id in the button title", () => {
    render(
      <ReactionBar {...baseProps} reactions={{ thumbsup: ["alice", "bob", "carol"] }} />,
    );
    const btn = screen.getByRole("button", { pressed: true });
    expect(btn).toHaveAttribute("title", "alice, bob, carol reacted with thumbsup");
  });

  it("titles a reaction the current user did not add too", () => {
    render(<ReactionBar {...baseProps} reactions={{ fire: ["bob"] }} />);
    const btn = screen.getByRole("button");
    expect(btn).toHaveAttribute("title", "bob reacted with fire");
    expect(btn).toHaveAttribute("aria-pressed", "false");
  });

  it("singular grammar for one reactor", () => {
    render(<ReactionBar {...baseProps} reactions={{ eyes: ["tom"] }} />);
    const btn = screen.getByRole("button");
    expect(btn).toHaveAttribute("title", "tom reacted with eyes");
  });

  it("still toggles on click and keeps the mine highlight", () => {
    let toggled: [string, string] | null = null;
    render(
      <ReactionBar
        {...baseProps}
        onToggle={(id, emoji) => { toggled = [id, emoji]; }}
        reactions={{ "+1": ["alice", "bob"] }}
      />,
    );
    const btn = screen.getByRole("button", { pressed: true });
    fireEvent.click(btn);
    expect(toggled).toEqual(["m1", "+1"]);
  });
});