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

describe("MessageInput: Up-to-edit shortcut (P1b)", () => {
  it("calls onEditLast when ArrowUp is pressed with an empty draft", () => {
    const onEditLast = vi.fn();
    render(<MessageInput {...(baseProps({ onEditLast } as never))} />);
    fireEvent.keyDown(screen.getByRole("textbox", { name: /message input/i }), { key: "ArrowUp" });
    expect(onEditLast).toHaveBeenCalledOnce();
  });

  it("does not call onEditLast when the draft has text", () => {
    const onEditLast = vi.fn();
    render(<MessageInput {...(baseProps({ value: "draft text", onEditLast } as never))} />);
    fireEvent.keyDown(screen.getByRole("textbox", { name: /message input/i }), { key: "ArrowUp" });
    expect(onEditLast).not.toHaveBeenCalled();
  });

  it("does not call onEditLast on ArrowUp when the channel is archived", () => {
    const onEditLast = vi.fn();
    render(<MessageInput {...(baseProps({ isArchived: true, onEditLast } as never))} />);
    fireEvent.keyDown(screen.getByRole("textbox", { name: /message input/i }), { key: "ArrowUp" });
    expect(onEditLast).not.toHaveBeenCalled();
  });

  it("still sends on Enter even with the shortcut wired", () => {
    const onSend = vi.fn();
    render(<MessageInput {...(baseProps({ value: "hi", onSend } as never))} />);
    fireEvent.keyDown(screen.getByRole("textbox", { name: /message input/i }), { key: "Enter" });
    expect(onSend).toHaveBeenCalledOnce();
  });
});