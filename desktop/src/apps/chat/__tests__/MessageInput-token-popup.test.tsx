import { describe, it, expect, vi } from "vitest";
import { render, screen, fireEvent } from "@testing-library/react";
import { MessageInput } from "../MessageInput";
import type { Channel } from "../types";

vi.mock("emoji-picker-react", () => ({
  default: ({ onEmojiClick }: { onEmojiClick: (d: { emoji: string }) => void }) => (
    <button type="button" data-testid="mock-picker" onClick={() => onEmojiClick({ emoji: "\u{1F600}" })}>
      pick
    </button>
  ),
  Theme: { DARK: "dark", LIGHT: "light", AUTO: "auto" },
}));

const baseChannel: Channel = { id: "ch-1", name: "general", type: "topic", members: ["user", "tom"] };

function baseProps(overrides: Record<string, unknown> = {}) {
  return {
    value: "",
    onChange: vi.fn(),
    onSend: vi.fn(),
    channel: baseChannel,
    isArchived: false,
    isMobile: false,
    keyboardInset: 0,
    slashCommands: {},
    showSlash: false,
    slashQuery: "",
    slashAgent: undefined,
    mention: null,
    mentionCandidates: [],
    mentionSel: 0,
    onMentionSelChange: vi.fn(),
    onInsertMention: vi.fn(),
    onDismissMention: vi.fn(),
    pendingAttachments: [],
    onRemoveAttachment: vi.fn(),
    onRetryAttachment: vi.fn(),
    onFileUpload: vi.fn(),
    onSlashPick: vi.fn(),
    onSlashClose: vi.fn(),
    ...overrides,
  };
}

describe("MessageInput: #channel / :emoji: autocomplete (P1b)", () => {
  it("shows a channel listbox when a #token is active with candidates", () => {
    render(<MessageInput {...(baseProps({
      token: { kind: "channel", partial: "ge", atIndex: 0 },
      tokenCandidates: ["general", "design"],
      tokenSel: 0,
      onTokenSelChange: vi.fn(),
      onTokenPick: vi.fn(),
      onTokenDismiss: vi.fn(),
    } as never))} />);
    expect(screen.getByRole("listbox", { name: /insert a channel/i })).toBeInTheDocument();
    expect(screen.getByRole("option", { name: /general/i })).toBeInTheDocument();
  });

  it("shows an emoji listbox when an :emoji token is active with candidates", () => {
    render(<MessageInput {...(baseProps({
      token: { kind: "emoji", partial: "smi", atIndex: 0 },
      tokenCandidates: ["smile", "smirk"],
      tokenSel: 0,
      onTokenSelChange: vi.fn(),
      onTokenPick: vi.fn(),
      onTokenDismiss: vi.fn(),
    } as never))} />);
    expect(screen.getByRole("listbox", { name: /insert an emoji/i })).toBeInTheDocument();
    expect(screen.getByRole("option", { name: /smile/i })).toBeInTheDocument();
  });

  it("does not show the token listbox when token is null", () => {
    render(<MessageInput {...(baseProps({ token: null } as never))} />);
    expect(screen.queryByRole("listbox", { name: /insert a channel/i })).toBeNull();
    expect(screen.queryByRole("listbox", { name: /insert an emoji/i })).toBeNull();
  });

  it("does not show the token listbox when candidates are empty", () => {
    render(<MessageInput {...(baseProps({
      token: { kind: "channel", partial: "", atIndex: 0 },
      tokenCandidates: [],
      tokenSel: 0,
      onTokenSelChange: vi.fn(),
      onTokenPick: vi.fn(),
      onTokenDismiss: vi.fn(),
    } as never))} />);
    expect(screen.queryByRole("listbox", { name: /insert a channel/i })).toBeNull();
  });

  it("calls onTokenPick when an option is clicked", () => {
    const onTokenPick = vi.fn();
    render(<MessageInput {...(baseProps({
      token: { kind: "channel", partial: "ge", atIndex: 0 },
      tokenCandidates: ["general"],
      tokenSel: 0,
      onTokenSelChange: vi.fn(),
      onTokenPick,
      onTokenDismiss: vi.fn(),
    } as never))} />);
    fireEvent.mouseDown(screen.getByRole("option", { name: /general/i }));
    expect(onTokenPick).toHaveBeenCalledWith("general");
  });

  it("keeps the pinned @mention listbox independent of the token listbox", () => {
    render(<MessageInput {...(baseProps({
      mention: { partial: "to", atIndex: 0 },
      mentionCandidates: ["tom"],
      mentionSel: 0,
      onMentionSelChange: vi.fn(),
      onInsertMention: vi.fn(),
      onDismissMention: vi.fn(),
      token: null,
    } as never))} />);
    expect(screen.getByRole("listbox", { name: /mention a member/i })).toBeInTheDocument();
    expect(screen.queryByRole("listbox", { name: /insert a channel/i })).toBeNull();
  });
});