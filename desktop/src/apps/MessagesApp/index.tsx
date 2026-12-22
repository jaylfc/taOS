import React, { useState, useEffect, useRef, useCallback, useId } from "react";
import { answerProvenance } from "@/lib/decision-answer-provenance";
import {
  MessageCircle,
  Hash,
  X,
  AtSign,
  ChevronDown,
  ChevronRight,
  PanelRight,
  Archive,
  Bot,
  CircleDot,
  AlertTriangle,
  Loader2,
  Check,
  Clock,
  Play,
  Sparkles,
  Globe,
  ChevronLeft,
} from "lucide-react";
import {
  Button,
  Card,
  CardHeader,
  CardTitle,
  CardContent,
  Input,
  Label,
} from "@/components/ui";
import { MobileSplitView } from "@/components/mobile/MobileSplitView";
import { useIsMobile } from "@/hooks/use-is-mobile";
import { useVisualViewport } from "@/hooks/use-visual-viewport";
import { copyText } from "@/lib/clipboard";
import { useDropTarget } from "@/shell/dnd/use-drop-target";
import { ChannelSettingsPanel } from "../chat/ChannelSettingsPanel";
import { AgentContextMenu } from "../chat/AgentContextMenu";
import { type SlashCommandsBySlug } from "../chat/SlashMenu";
import { type AgentTyping } from "../chat/TypingFooter";
import { useTypingEmitter } from "@/lib/use-typing-emitter";
import { ThreadPanel } from "../chat/ThreadPanel";
import { type PendingAttachment } from "../chat/AttachmentsBar";
import { uploadDiskFile, attachmentFromPath, type AttachmentRecord } from "@/lib/chat-attachments-api";
import { useThreadPanel } from "@/lib/use-thread-panel";
import { openFilePicker } from "@/shell/file-picker-api";
import { MessageOverflowMenu } from "../chat/MessageOverflowMenu";
import { BottomSheet } from "@/shell/BottomSheet";
import { type PinnedMessage } from "../chat/PinnedMessagesPopover";
import { AllThreadsList } from "../chat/AllThreadsList";
import { ChannelSwitcher } from "../chat/ChannelSwitcher";
import { useChatNotifications } from "../chat/useChatNotifications";
import { AgentSessionControls } from "../chat/AgentSessionControls";
import { AgentActions } from "../chat/AgentActions";
import { useAgentSession } from "./useAgentSession";
import { MessageInput } from "../chat/MessageInput";
import { applyUnreadTick, channelNavTarget } from "../chat/tick-nav";
import { detectComposerToken, spliceComposerToken } from "../chat/composer-tokens";
import { popupKeyAction } from "../chat/popup-keys";
import { matchEmojiShortcodes, resolveEmojiShortcode } from "../chat/emoji-shortcodes";
import { describeChannelParty } from "../chat/channel-party";
import { MessageList, type MessageListHandle } from "../chat/MessageList";
import { AttachmentGallery } from "../chat/AttachmentGallery";
import {
  pinMessage, unpinMessage, listPins,
  editMessage as apiEditMessage, deleteMessage as apiDeleteMessage,
  editAgentReply as apiEditAgentReply, markUnread as apiMarkUnread,
  forkConversation as apiForkConversation,
} from "@/lib/chat-messages-api";
import { getReceipts, markSeen, type Receipt } from "@/lib/a2a-receipts-api";
import { projectsApi, type Project } from "@/lib/projects";
import {
  findA2aChannelId,
  readLastChannel,
  writeLastChannel,
} from "../MessagesApp.a2aSelection";
import { bucketAgentChannels, buildAgentPresence, collectBoundChannels } from "../MessagesApp.agentSections";
import {
  pickWatchAgent,
  computeStallInfo,
  type StallWatch,
} from "../MessagesApp.stallWatch";
import { useProcessStore } from "@/stores/process-store";
import { getApp } from "@/registry/app-registry";
import { SuggestedPrompts, useFirstChat } from "./first-chat";
import { CodeBlock } from "@/components/CodeBlock";
import { ToolCallBlock } from "@/components/ToolCallBlock";
import { StatusBlock } from "@/components/StatusBlock";
import { GateGrantDetails } from "@/components/GateGrantDetails";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { SearchPanel } from "../chat/SearchPanel";
import { ChannelSidebar } from "../chat/ChannelSidebar";
import { ConnectWizard } from "../chat/ConnectWizard";
import { A2aBusMessageView, useBusChannels } from "../chat/A2aBusPanel";
import { useRefreshOnFocus } from "@/hooks/use-refresh-on-focus";
import { useOsEvents } from "@/hooks/use-os-events";
import { useDecisionEventsStore } from "@/stores/decision-events-store";
import { MobileMessagesToolbar } from "./MobileMessages";
import { CompareView } from "../chat/CompareView";
import { useCompareMode } from "../chat/use-compare-mode";

/* ------------------------------------------------------------------ */
/*  Types                                                              */
/* ------------------------------------------------------------------ */

interface AdminPrompt {
  name: string;
  body: string;
  description?: string;
}

interface OpenMessagesDetail {
  channelId: string;
  prefillPromptName?: string;
  prefillAgent?: string;
}

interface Channel {
  id: string;
  name: string;
  type: "dm" | "dm-remote" | "topic" | "group";
  description?: string;
  topic?: string;
  members?: string[];
  created_at?: string;
  last_message_at?: string | number | null;
  lastPreview?: string;
  last_preview?: string;
  last_preview_author?: string;
  project_id?: string;
  settings?: {
    archived?: boolean;
    archived_at?: string;
    archived_agent_id?: string;
    archived_agent_slug?: string;
    muted?: string[];
    kind?: string;
    taostalk_agent?: string;
  };
}

interface LiveAgent {
  name: string;
  display_name?: string;
  emoji?: string;
  framework?: string;
  model?: string;
  status?: string;
}

interface ArchivedAgentEntry {
  id: string;
  archived_slug: string;
  original?: {
    name?: string;
    display_name?: string;
  };
}

/** Resolved display state for a message author. */
export type AuthorDisplayState = "active" | "archived" | "removed";

/**
* Resolve the display state of a message author.
* Pure function — exported for unit testing.
*/
export function resolveAuthorDisplayState(
  authorId: string,
  authorType: "user" | "agent",
  liveAgents: LiveAgent[],
  archivedAgents: ArchivedAgentEntry[],
): AuthorDisplayState {
  if (authorType === "user") return "active";
  // Check live agents by name
  if (liveAgents.some((a) => a.name === authorId)) return "active";
  // Check archived agents by slug or original name
  if (
    archivedAgents.some(
      (a) =>
        a.archived_slug === authorId ||
        a.original?.name === authorId,
    )
  )
    return "archived";
  return "removed";
}

interface TextContentBlock {
  kind: "text";
  text: string;
}

interface ThinkingContentBlock {
  kind: "thinking";
  text: string;
  collapsed?: boolean;
}

export interface ToolCallContentBlock {
  kind: "tool_call";
  call_id: string;
  name: string;
  input_preview?: string;
  status: "running" | "done" | "error";
  result_preview?: string;
}

export interface StatusContentBlock {
  kind: "status";
  text: string;
}

export interface QuestionContentBlock {
  kind: "question";
  text: string;
  options?: string[];
}

export interface DecisionContentBlock {
  kind: "decision";
  decision_id: string;
}

export interface CodeContentBlock {
  kind: "code";
  code: string;
  language?: string;
}

export interface DiffContentBlock {
  kind: "diff";
  /** Unified-diff text (---/+++ and @@ headers included when available). */
  diff: string;
  filename?: string;
}

export interface TableContentBlock {
  kind: "table";
  caption?: string;
  headers?: string[];
  rows: string[][];
}

export interface ImageContentBlock {
  kind: "image";
  url: string;
  filename?: string;
  mime_type?: string;
  size?: number;
}

export interface FileContentBlock {
  kind: "file";
  url: string;
  filename?: string;
  mime_type?: string;
  size?: number;
}

/**
* Structured message content for taOStalk session turns.
* Each known kind is rendered by the renderer registered for it in the
* content-block renderer registry below (taOStalk slice 2); any
* unrecognized kind falls through to the unknown-block fallback in
* renderContentBlock.
*/
export type ContentBlock =
  | TextContentBlock
  | ThinkingContentBlock
  | ToolCallContentBlock
  | StatusContentBlock
  | QuestionContentBlock
  | DecisionContentBlock
  | CodeContentBlock
  | DiffContentBlock
  | TableContentBlock
  | ImageContentBlock
  | FileContentBlock
  | { kind: string; [key: string]: unknown };

interface Message {
  id: string;
  channel_id: string;
  author_id: string;
  author_type: "user" | "agent";
  content: string;
  /** Parent message id when this message is a thread reply. */
  thread_id?: string;
  content_type?: "text" | "canvas" | string;
  content_blocks?: ContentBlock[];
  metadata?: {
    canvas_id?: string;
    canvas_url?: string;
    canvas_title?: string;
    pin_requested?: boolean;
    [key: string]: unknown;
  };
  state?: "pending" | "streaming" | "complete" | "error";
  // Server uses Python time.time() — Unix epoch in seconds. The runtime
  // value is a number; the type was historically annotated string and
  // fed straight into Date() (which expects ms), so every chat message
  // rendered as 21/01/1970. Pass through toMs() before instantiating.
  created_at: number | string;
  reactions?: Record<string, string[]>;
  edited_at?: number | string;
  deleted_at?: number | null;
  attachments?: AttachmentRecord[];
  reply_count?: number;
  last_reply_at?: number | null;
}

type WsStatus = "connecting" | "connected" | "disconnected";

/* ------------------------------------------------------------------ */
/*  Helpers                                                            */
/* ------------------------------------------------------------------ */

import { toMs } from "../chat/time";
export { toMs } from "../chat/time";

export function relativeTime(ts: number | string, nowMs: number = Date.now()): string {
  const ms = toMs(ts);
  const mins = Math.floor((nowMs - ms) / 60000);
  if (mins < 1) return "now";
  if (mins < 60) return `${mins}m`;
  // Older than an hour: show the clock time. The day context comes from the
  // date separators rendered between message groups.
  return new Date(ms).toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" });
}

/* ------------------------------------------------------------------ */
/*  Content-block renderer registry (taOStalk slice 2)                 */
/* ------------------------------------------------------------------ */

/**
* A content-block renderer: given a block and its position within the
* message, return the node to render. Renderers are registered per block
* `kind` in the registry below -- the pluggable set of renderers the
* taOStalk design spec calls for ("one per block type ... Adding a new
* presentable type = adding a renderer + a mapper entry"). The built-in
* registrations live beside the block components further down this file.
*/
export type ContentBlockRenderer = (
  block: ContentBlock,
  index: number,
) => React.ReactNode;

const contentBlockRenderers = new Map<string, ContentBlockRenderer>();

/** Register (or replace) the renderer for a content-block kind. */
export function registerContentBlockRenderer(
  kind: string,
  renderer: ContentBlockRenderer,
): void {
  contentBlockRenderers.set(kind, renderer);
}

/** The renderer registered for a kind, or undefined if none is. */
export function getContentBlockRenderer(
  kind: string,
): ContentBlockRenderer | undefined {
  return contentBlockRenderers.get(kind);
}

/**
* Dispatch a single content block through the renderer registry. Any kind
* without a registered renderer falls through to the unknown-block
* fallback, so an unrecognised block degrades to a muted label instead of
* breaking the message render.
*/
function renderContentBlock(block: ContentBlock, index: number): React.ReactElement {
  const renderer = contentBlockRenderers.get(block.kind);
  if (renderer) {
    return (
      <React.Fragment key={`block-${index}`}>
        {renderer(block, index)}
      </React.Fragment>
    );
  }
  return (
    <div key={`block-${index}`} className="text-shell-text-tertiary text-[12px]">
      unsupported block: {block.kind}
    </div>
  );
}

export function renderContent(text: string, content_blocks?: ContentBlock[]) {
  if (content_blocks && content_blocks.length > 0) {
    return content_blocks.map((block, i) => renderContentBlock(block, i));
  }
  // Split on fenced code blocks first, then apply inline markdown to non-code segments.
  const result: (string | React.ReactElement)[] = [];
  const fenceRegex = /```(?:[^\n]*)?\n([\s\S]*?)```/g;
  let lastFence = 0;
  let fenceMatch: RegExpExecArray | null;
  let seg = 0;

  // Each segment gets a distinct key prefix so keys can never collide no
  // matter how many inline elements one segment produces.
  while ((fenceMatch = fenceRegex.exec(text)) !== null) {
    if (fenceMatch.index > lastFence) {
      result.push(...renderInline(text.slice(lastFence, fenceMatch.index), `s${seg++}`));
    }
    result.push(<CodeBlock key={`cb-${seg++}`} code={fenceMatch[1] ?? ""} />);
    lastFence = fenceMatch.index + fenceMatch[0].length;
  }
  if (lastFence < text.length) {
    result.push(...renderInline(text.slice(lastFence), `s${seg}`));
  }
  return result;
}

export function renderInline(text: string, keyPrefix: string) {
  return [
    <div key={keyPrefix}>
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        disallowedElements={["img"]}
        components={{
          p: ({ node, ...props }) => <p className="mb-1 last:mb-0" {...props} />,
          a: ({ node, ...props }) => (
            <a className="text-blue-400 underline" target="_blank" rel="noopener noreferrer" {...props} />
          ),
          code: ({ node, className, children, ...props }) => {
            const isBlock = typeof className === "string" && /language-/.test(className);
            if (isBlock) {
              return <code className={className} {...props}>{children}</code>;
            }
            return (
              <code className="bg-shell-surface-active px-1.5 py-0.5 rounded text-[13px] font-mono" {...props}>
                {children}
              </code>
            );
          },
          ul: ({ node, ...props }) => <ul className="list-disc pl-5 mb-1" {...props} />,
          ol: ({ node, ...props }) => <ol className="list-decimal pl-5 mb-1" {...props} />,
          blockquote: ({ node, ...props }) => (
            <blockquote className="border-l-2 border-shell-border pl-3 text-shell-text-secondary" {...props} />
          ),
          pre: ({ node, ...props }) => (
            <pre className="my-2 overflow-x-auto max-w-full bg-shell-bg-deep border border-shell-border rounded p-2 text-[13px]" {...props} />
          ),
          table: ({ node, ...props }) => (
            <div className="my-2 overflow-x-auto">
              <table className="min-w-full text-left text-[13px]" {...props} />
            </div>
          ),
          th: ({ node, ...props }) => (
            <th className="border-b border-shell-border px-2 py-1 font-semibold" {...props} />
          ),
          td: ({ node, ...props }) => (
            <td className="border-b border-shell-border px-2 py-1 align-top" {...props} />
          ),
          h1: ({ node, ...props }) => <p className="font-semibold mb-1" {...props} />,
          h2: ({ node, ...props }) => <p className="font-semibold mb-1" {...props} />,
          h3: ({ node, ...props }) => <p className="font-semibold mb-1" {...props} />,
          h4: ({ node, ...props }) => <p className="font-semibold mb-1" {...props} />,
          h5: ({ node, ...props }) => <p className="font-semibold mb-1" {...props} />,
          h6: ({ node, ...props }) => <p className="font-semibold mb-1" {...props} />,
        }}
      >
        {text}
      </ReactMarkdown>
    </div>,
  ];
}

/* ------------------------------------------------------------------ */
/*  Content block renderers (taOStalk session turns)                 */
/* ------------------------------------------------------------------ */

/**
* TextBlock -- renders a {kind:"text"} content block by reusing the existing
* inline markdown renderer (renderInline), so a text block renders
* identically to a plain message's markdown body.
*/
export function TextBlock({ block, index }: { block: TextContentBlock; index: number }): React.ReactElement {
  return <>{renderInline(block.text, `text-block-${index}`)}</>;
}

/**
* ThinkingBlock -- renders a {kind:"thinking"} content block as a
* collapsed-by-default disclosure. The toggle button carries the ARIA
* disclosure contract (aria-expanded / aria-controls) and a chevron; the
* panel is dim-styled to de-emphasize the agent's internal reasoning. The
* container matches the Store/Images card bar (rounded border, shell
* surface background, dim tertiary text).
*/
export function ThinkingBlock({ block, index }: { block: ThinkingContentBlock; index: number }): React.ReactElement {
  const [open, setOpen] = useState(block.collapsed === false);
  const summaryRef = useId();
  const contentId = useId();
  const summaryAria = `taostalk-thinking-summary-${summaryRef}`;
  const contentAria = `taostalk-thinking-content-${contentId}`;
  return (
    <div className="rounded-2xl border border-shell-border bg-shell-surface/60 shadow-card overflow-hidden">
      <button
        type="button"
        id={summaryAria}
        aria-expanded={open}
        aria-controls={contentAria}
        aria-label={open ? "Collapse thinking" : "Expand thinking"}
        onClick={() => setOpen((o) => !o)}
        className="flex w-full items-center gap-2 px-3 py-2 text-[12px] font-semibold text-shell-text-tertiary hover:text-shell-text-secondary hover:bg-shell-surface-hover focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent/40"
      >
        <ChevronDown
          size={14}
          aria-hidden={true}
          className="transition-transform duration-150"
          style={{ transform: open ? "rotate(0deg)" : "rotate(-90deg)" }}
        />
        <span>Thinking</span>
      </button>
      <div
        id={contentAria}
        aria-labelledby={summaryAria}
        hidden={!open}
        className="px-3 py-2 text-[13px] text-shell-text-tertiary"
      >
        {renderInline(block.text, `thinking-${index}`)}
      </div>
    </div>
  );
}


type DecisionBlockStatus = "pending" | "answered" | "superseded" | string;

interface DecisionData {
  id: string;
  from_agent: string;
  question: string;
  type: string;
  options?: Array<{ label: string; value: string; rationale?: string; recommended?: boolean }>;
  context?: string | null;
  priority?: string;
  status: DecisionBlockStatus;
  answer?: { value: unknown; answered_by?: string; answered_at?: number; source?: string; reported_by?: string } | null;
  created_at: number | string;
  // Grant-bearing metadata for a server-raised gate decision (tsk-mul5pa).
  metadata?: Record<string, unknown> | null;
}

function decisionTypeLabel(t: string): string {
  switch (t) {
    case "single_select": return "Pick one";
    case "multi_select": return "Pick any";
    case "approve_deny": return "Approve / Deny";
    case "free_text": return "Free text";
    default: return t;
  }
}

function RecommendedTag() {
  return (
    <span className="inline-flex items-center gap-1 rounded-full bg-accent/15 px-2 py-0.5 text-[11px] font-semibold text-accent">
      <Sparkles size={10} className="shrink-0" />
      Recommended
    </span>
  );
}

function resolveAnswerLabel(d: DecisionData): string | null {
  const ans = d.answer;
  if (!ans || ans.value == null) return null;
  const opts = d.options || [];
  const optMap = new Map(opts.map((o) => [o.value, o.label]));
  const vals = Array.isArray(ans.value) ? ans.value : [ans.value];
  const labels = vals.map((v) => optMap.get(String(v)) ?? String(v));
  return labels.join(", ");
}

/**
* DecisionBlock -- inline renderer for a `{kind:"decision", decision_id}`
* content block. Fetches the decision from the Decisions API and renders the
* question, options (as click-to-answer buttons when pending), type, and
* current state (open / answered).
*
* Answering posts to the SAME path the Decisions app uses
* (POST /api/decisions/{id}/answer), so first-answer-wins is enforced server-side
* and the answer is attributed to the real user identity (session cookie).
*
* Live propagation: subscribes to the decision-events store, which the global
* SSE handler (useEventStream) updates on every `decision.answered` broadcast.
* When another surface (e.g. the Decisions app) answers this decision, the
* block re-fetches and resolves in place without a refresh.
*/
export function DecisionBlock({ block }: { block: DecisionContentBlock }): React.ReactElement {
  const [decision, setDecision] = useState<DecisionData | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [answer, setAnswer] = useState("");
  const [answerError, setAnswerError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const lastAnsweredId = useDecisionEventsStore((s) => s.lastAnsweredId);

  function fetchDecision() {
    let cancelled = false;
    fetch(`/api/decisions/${block.decision_id}`)
      .then((r) => (r.ok ? r.json() : null))
      .then((data) => {
        if (!cancelled) {
          if (data && typeof data === "object" && "question" in data) {
            setDecision(data as DecisionData);
            setError(null);
          } else {
            setError("decision not found");
          }
        }
      })
      .catch(() => {
        if (!cancelled) setError("could not load decision");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => { cancelled = true; };
  }

  useEffect(fetchDecision, [block.decision_id]);

  // Live propagation: when another surface (Decisions app) answers this
  // decision while it is still pending, the SSE handler bumps
  // lastAnsweredId. Re-fetch only for our own decision to avoid noise.
  useEffect(() => {
    if (lastAnsweredId === block.decision_id && decision?.status === "pending") {
      // Propagate fetchDecision's cancel-cleanup so a re-fetch still in
      // flight at unmount cannot set state afterwards.
      return fetchDecision();
    }
  }, [lastAnsweredId, block.decision_id, decision?.status]);

  useEffect(() => {
    setAnswer("");
    setAnswerError(null);
  }, [block.decision_id]);

  async function answerDecision(
    value: string | string[],
    otherValue?: string,
    note?: string
  ) {
    setAnswerError(null);
    if (!decision || decision.status !== "pending") return;
    setSubmitting(true);
    const body: Record<string, unknown> = { value };
    if (otherValue !== undefined) body.other_value = otherValue;
    if (note !== undefined) body.note = note;
    
    try {
      const res = await fetch(`/api/decisions/${decision.id}/answer`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      if (!res.ok) {
        const data = await res.json().catch(() => ({}));
        const detail = data?.error ?? data?.detail;
        // 409 = someone else answered first; refetch so the block flips to answered
        if (res.status === 409) {
          // The refetch itself can fail (network reject, invalid JSON) --
          // fall through to the conflict fallback rather than surfacing a
          // generic "Failed to answer" for an answer that someone else won.
          try {
            const updatedRes = await fetch(`/api/decisions/${decision.id}`);
            if (updatedRes.ok) {
              const updated = await updatedRes.json();
              setDecision(updated as DecisionData);
              return;
            }
          } catch {
            // fall through
          }
          setAnswerError(
            "This decision was already answered -- refresh to see the outcome",
          );
          return;
        }
        throw new Error(
          typeof detail === "string" ? detail : "Could not record answer.",
        );
      }
      // Refresh the decision to get the updated state (including answer)
      const updatedRes = await fetch(`/api/decisions/${decision.id}`);
      if (updatedRes.ok) {
        const updated = await updatedRes.json();
        setDecision(updated as DecisionData);
      } else {
        // Refresh failed: answer was recorded, don't show "Failed to answer"
        // (the SSE broker path will also correct it)
        setSubmitting(false);
        setAnswerError(null);
      }
    } catch (e) {
      console.error("Failed to answer decision:", e);
      throw e;
    } finally {
      setSubmitting(false);
    }
  }

  if (loading) {
    return (
      <div className="flex items-center gap-2 text-[12px] text-shell-text-tertiary py-2">
        <Loader2 size={12} className="animate-spin" />
        loading decision...
      </div>
    );
  }

  if (error) {
    return (
      <div className="text-[12px] text-red-400 py-1" role="alert">
        {error}
      </div>
    );
  }

  if (!decision) return <></>

  const isOpen = decision.status === "pending";
  const isAnswered = decision.status === "answered";
  const showOptions = decision.type !== "free_text" && decision.options && decision.options.length > 0;

  return (
    <div
      data-decision-block="true"
      className="rounded-xl border border-shell-border bg-shell-surface/60 py-2.5 text-[13px]"
    >
      {/* header: question + type badge + state */}
      <div className="flex flex-col gap-1 px-3">
        <p className="text-sm font-semibold text-shell-text">{decision.question}</p>
        <GateGrantDetails metadata={decision.metadata} />
        {decision.context && (
          <p className="text-xs leading-relaxed text-shell-text-secondary">
            {decision.context}
          </p>
        )}
        <span className="text-[11px] uppercase tracking-wide text-shell-text-tertiary">
          {decisionTypeLabel(decision.type)}
        </span>
      </div>

      {/* options (clickable for answering) */}
      {showOptions && (
        <div className="mt-2 flex flex-col gap-1.5 px-3">
          {decision.options!.map((opt) => {
            const isRecommended = Boolean(opt.recommended);
            return (
              <button
                key={opt.value}
                type="button"
                onClick={() => {
                  if (!isOpen || submitting) return;
                  answerDecision(opt.value).catch((e) =>
                    setAnswerError(`Failed to answer: ${e.message}`)
                  );
                }}
                disabled={!isOpen || submitting}
                className={[
                  "flex w-full flex-col gap-0.5 rounded-lg border px-3 py-1.5 text-left transition-colors",
                  "disabled:cursor-not-allowed disabled:opacity-60",
                  isOpen
                    ? isRecommended
                      ? "border-accent/40 bg-shell-surface hover:border-accent"
                      : "border-shell-border bg-shell-surface hover:border-shell-border-strong"
                    : "border-shell-border bg-shell-bg-deep text-shell-text-secondary",
                  "cursor-pointer",
                ].join(" ")}
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="text-sm">{opt.label}</span>
                  {isRecommended && <RecommendedTag />}
                </div>
                {opt.rationale && (
                  <span className="text-[10px] text-shell-text-tertiary">{opt.rationale}</span>
                )}
              </button>
            );
          })}
        </div>
      )}

      {/* answer line for select-type answered decisions */}
      {isAnswered && showOptions && (
        <div className="mt-2 px-3 text-[12px] text-shell-text-secondary">
          answered: {resolveAnswerLabel(decision) ?? "no answer recorded"}
        </div>
      )}

      {/* free_text answered: show the answer text */}
      {isAnswered && decision.type === "free_text" && decision.answer && (
        <div className="mt-2 px-3 text-[12px] text-shell-text-secondary">
          answered: {String(decision.answer.value)}
        </div>
      )}

      {/* free_text pending: show a textarea for answering */}
      {isOpen && decision.type === "free_text" && (
        <div className="mt-2 px-3">
          <div className="flex flex-col gap-2">
            <textarea
              placeholder="Type your answer..."
              className="w-full resize-none rounded border border-shell-border bg-shell-surface px-2 py-1.5 text-[12px] text-shell-text placeholder:text-shell-text-tertiary"
              rows={3}
              value={answer}
              onChange={(e) => setAnswer(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter" && !e.shiftKey) {
                  e.preventDefault();
                  if (!isOpen || submitting) return;
                  const trimmed = e.currentTarget.value.trim();
                  if (trimmed) {
                    answerDecision(trimmed).catch((e) =>
                      setAnswerError(`Failed to answer: ${e.message}`)
                    );
                  }
                }
              }}
            />
            <button
              onClick={() => {
                if (!isOpen || submitting) return;
                const trimmed = answer.trim();
                if (trimmed) {
                  answerDecision(trimmed).catch((e) =>
                    setAnswerError(`Failed to answer: ${e.message}`)
                  );
                }
              }}
              disabled={!answer || answer.trim() === "" || submitting}
              className="flex items-center gap-1.5 rounded-lg border px-3 py-1.5 text-[12px] text-shell-text hover:text-shell-text-hover hover:bg-shell-surface-focus focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent/40"
              aria-label="Submit answer"
            >
              <ChevronRight size={12} aria-hidden="true" /> Submit
            </button>
          </div>
        </div>
      )}

      {/* submission errors: one shared alert region for option and
          free-text answers alike (option errors were invisible when this
          lived inside the free_text branch) */}
      {answerError && (
        <div className="mt-2 px-3 text-[12px] text-red-400" role="alert">
          {answerError}
        </div>
      )}

      {/* footer: state + answerer/timestamp */}
      <div className="mt-2 flex items-center gap-3 px-3 text-[11px] text-shell-text-tertiary">
        <span className="inline-flex items-center gap-1">
          {isOpen ? (
            <CircleDot size={10} className="text-amber-400" />
          ) : isAnswered ? (
            <Check size={10} className="text-green-400" />
          ) : (
            <AlertTriangle size={10} className="text-shell-text-tertiary" />
          )}
          <span>
            {decision.status === "pending" ? "open" : decision.status}
          </span>
        </span>
        {isAnswered && decision.answer && (
          <span className="inline-flex items-center gap-1">
            <Clock size={10} />
            <span>
              {answerProvenance(decision.answer)}
            </span>
          </span>
        )}
      </div>
    </div>
  );
}

/**
* DiffBlock -- renders a {kind:"diff"} content block (a unified diff, e.g.
* a file edit streamed from a coding session) as a small viewer: a header
* with the filename and the added/removed line counts, then the diff lines
* classified and tinted per line (additions green, deletions red, hunk
* headers dimmed). Classification is positional: the ---/+++ file headers
* count as headers only outside a hunk, so they never pollute the counts,
* while hunk-body lines that merely start with ---/+++ stay additions /
* deletions.
*/
type DiffLineKind = "add" | "del" | "hunk" | "header" | "meta" | "context";

function classifyDiffLine(line: string, inHunk: boolean): DiffLineKind {
  if (line.startsWith("@@")) return "hunk";
  // The ---/+++ file headers appear only before the first hunk (or after a
  // new file's "diff --git" boundary resets inHunk). Inside a hunk the
  // first character is the indicator, so a hunk-body line like "---old"
  // (a deleted line whose content was "--old") is a deletion, not a header.
  if (!inHunk && (line.startsWith("+++") || line.startsWith("---"))) return "header";
  if (line.startsWith("+")) return "add";
  if (line.startsWith("-")) return "del";
  if (line.startsWith("\\")) return "meta";
  return "context";
}

const diffLineClasses: Record<DiffLineKind, string> = {
  add: "bg-emerald-400/10 text-emerald-200",
  del: "bg-red-400/10 text-red-200",
  hunk: "bg-shell-surface text-shell-text-tertiary",
  header: "text-shell-text-secondary font-semibold",
  meta: "text-shell-text-tertiary italic",
  context: "text-shell-text-secondary",
};

export function DiffBlock({ block }: { block: DiffContentBlock }): React.ReactElement {
  // #4502: a malformed block (missing or non-string diff) must not crash the
  // chat; renderContentBlock degrades it to an "unsupported block" chip.
  if (typeof block.diff !== "string") {
    return (
      <div className="text-shell-text-tertiary text-[12px]">
        unsupported block: {block.kind}
      </div>
    );
  }
  const rawLines = block.diff.split("\n");
  // A trailing newline leaves a phantom empty final line; drop it.
  if (rawLines.length > 0 && rawLines[rawLines.length - 1] === "") rawLines.pop();
  let inHunk = false;
  let oldLeft = 0;
  let newLeft = 0;
  const lines = rawLines.map((line) => {
    // A "diff ..." line opens a new file section (git and GNU diff -ru
    // forms alike): whatever hunk state the previous file ended in, the
    // next ---/+++ pair is a file header again.
    if (line.startsWith("diff ")) {
      inHunk = false;
      return { line, kind: "meta" as DiffLineKind };
    }
    const kind = classifyDiffLine(line, inHunk);
    if (kind === "hunk") {
      inHunk = true;
      // A hunk's body length is declared in its header (@@ -a,b +c,d @@);
      // tracking the remaining counts ends the hunk exactly, so the next
      // file's headers classify as headers even without a "diff" line.
      // An unparseable header leaves the counts infinite: stay in-hunk
      // until a file boundary, the pre-fix behaviour.
      const m = /^@@ -\d+(?:,(\d+))? \+\d+(?:,(\d+))? @@/.exec(line);
      oldLeft = m ? Number(m[1] ?? 1) : Number.POSITIVE_INFINITY;
      newLeft = m ? Number(m[2] ?? 1) : Number.POSITIVE_INFINITY;
    } else if (inHunk) {
      if (kind === "context") {
        oldLeft -= 1;
        newLeft -= 1;
      } else if (kind === "del") {
        oldLeft -= 1;
      } else if (kind === "add") {
        newLeft -= 1;
      }
      if (oldLeft <= 0 && newLeft <= 0) inHunk = false;
    }
    return { line, kind };
  });
  const adds = lines.filter((l) => l.kind === "add").length;
  const dels = lines.filter((l) => l.kind === "del").length;
  return (
    <div
      data-diff-block="true"
      className="rounded-xl border border-shell-border bg-shell-bg-deep overflow-hidden"
    >
      <div className="flex items-center gap-2 px-3 py-1.5 border-b border-shell-border text-[12px]">
        <span className="font-mono font-semibold text-shell-text-secondary truncate">
          {block.filename ?? "diff"}
        </span>
        <span className="ml-auto shrink-0 font-mono text-[11px]">
          <span className="text-emerald-300">+{adds}</span>{" "}
          <span className="text-red-300">-{dels}</span>
        </span>
      </div>
      <div className="overflow-x-auto py-1 font-mono text-[12px] leading-relaxed">
        {lines.length === 0 ? (
          <div className="px-3 py-1 text-shell-text-tertiary">(no changes)</div>
        ) : (
          lines.map(({ line, kind }, i) => (
            <div
              key={i}
              data-diff-line={kind}
              className={`px-3 whitespace-pre ${diffLineClasses[kind]}`}
            >
              {line === "" ? " " : line}
            </div>
          ))
        )}
      </div>
    </div>
  );
}

/**
* TableBlock -- renders a {kind:"table"} content block (structured
* headers + rows, e.g. a results table streamed from a session) with the
* same table styling the markdown renderer applies to GFM tables, so a
* table block and a markdown table read identically.
*/
export function TableBlock({ block }: { block: TableContentBlock }): React.ReactElement {
  // #4502: a malformed block (missing or non-array rows) must not crash the
  // chat; degrade to the same "unsupported block" chip as renderContentBlock.
  if (!Array.isArray(block.rows)) {
    return (
      <div className="text-shell-text-tertiary text-[12px]">
        unsupported block: {block.kind}
      </div>
    );
  }
  return (
    <div data-table-block="true" className="my-2">
      {block.caption && (
        <p className="mb-1 text-[12px] font-semibold text-shell-text-secondary">
          {block.caption}
        </p>
      )}
      <div className="overflow-x-auto">
        <table className="min-w-full text-left text-[13px]">
          {block.headers && block.headers.length > 0 && (
            <thead>
              <tr>
                {block.headers.map((h, i) => (
                  <th key={i} className="border-b border-shell-border px-2 py-1 font-semibold">
                    {h}
                  </th>
                ))}
              </tr>
            </thead>
          )}
          <tbody>
            {block.rows.map((row, ri) => (
              <tr key={ri}>
                {row.map((cell, ci) => (
                  <td key={ci} className="border-b border-shell-border px-2 py-1 align-top">
                    {cell}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

/**
* MediaBlock -- renders a {kind:"image"} or {kind:"file"} content block by
* adapting it to an AttachmentRecord and reusing the message attachment
* gallery (the same component that renders message-level attachments), so
* block-shaped media gets the inline-image / file-chip treatment --
* including the lightbox -- instead of a second media implementation.
* Message-level attachments (Message.attachments) are unaffected.
*/
function mediaBlockToAttachment(block: ImageContentBlock | FileContentBlock): AttachmentRecord {
  // A trailing-slash URL derives an empty basename; treat it as absent so
  // the gallery never receives an empty filename (nameless image button /
  // textless file chip).
  const basename = block.url.split("/").pop() || undefined;
  const filename =
    block.filename ?? basename ?? (block.kind === "image" ? "image" : "file");
  return {
    filename,
    mime_type:
      block.mime_type ??
      (block.kind === "image" ? "image/png" : "application/octet-stream"),
    size: block.size ?? 0,
    url: block.url,
    source: "agent-workspace",
  };
}

export function MediaBlock({
  block,
}: {
  block: ImageContentBlock | FileContentBlock;
}): React.ReactElement {
  // #4502 round 2: an agent block without a usable string url must not crash
  // the chat; mediaBlockToAttachment derives the filename from it, so degrade
  // to the same "unsupported block" chip as renderContentBlock.
  if (typeof block.url !== "string" || block.url.length === 0) {
    return (
      <div className="text-shell-text-tertiary text-[12px]">
        unsupported block: {block.kind}
      </div>
    );
  }
  return <AttachmentGallery attachments={[mediaBlockToAttachment(block)]} />;
}

/* Built-in renderer registrations: one per known block kind. The six
* slice-1 kinds keep exactly the components the old dispatch switch used;
* code/diff/table/image/file are the slice-2 additions. */
registerContentBlockRenderer("text", (block, index) => (
  <TextBlock block={block as TextContentBlock} index={index} />
));
registerContentBlockRenderer("thinking", (block, index) => (
  <ThinkingBlock block={block as ThinkingContentBlock} index={index} />
));
registerContentBlockRenderer("tool_call", (block) => (
  <ToolCallBlock block={block as ToolCallContentBlock} />
));
registerContentBlockRenderer("status", (block) => (
  <StatusBlock block={block as StatusContentBlock} />
));
registerContentBlockRenderer("question", (block) => (
  <StatusBlock block={block as QuestionContentBlock} />
));
registerContentBlockRenderer("decision", (block) => (
  <DecisionBlock block={block as DecisionContentBlock} />
));
registerContentBlockRenderer("code", (block) => {
  const codeBlock = block as CodeContentBlock;
  return <CodeBlock code={codeBlock.code} language={codeBlock.language} />;
});
registerContentBlockRenderer("diff", (block) => (
  <DiffBlock block={block as DiffContentBlock} />
));
registerContentBlockRenderer("table", (block) => (
  <TableBlock block={block as TableContentBlock} />
));
registerContentBlockRenderer("image", (block) => (
  <MediaBlock block={block as ImageContentBlock} />
));
registerContentBlockRenderer("file", (block) => (
  <MediaBlock block={block as FileContentBlock} />
));

// Best-effort per-channel draft storage. Drafts are user input that may
// contain sensitive material; they are kept in localStorage (the same
// mechanism Slack's web client uses) and not synced to the server. Stored
// unencrypted at rest in the browser profile. Users on shared machines
// should clear site data to remove drafts.
const draftKey = (channelId: string) => `taos-chat-draft:${channelId}`;
function loadDraft(channelId: string): string {
  try { return localStorage.getItem(draftKey(channelId)) || ""; } catch { return ""; }
}
function saveDraft(channelId: string, text: string) {
  try {
    if (text) localStorage.setItem(draftKey(channelId), text);
    else localStorage.removeItem(draftKey(channelId));
  } catch { /* storage full or unavailable: drafts are best-effort */ }
}

export function dayLabel(ts: string | number): string {
  const d = new Date(toMs(ts));
  const now = new Date();
  // Compare local calendar days, not UTC. Build local-midnight Dates for
  // both, then divide by 86400000ms. A local day is 23-25 hours across
  // DST, so the division can still produce fractional values; use
  // Math.round so a one-calendar-day difference is reported as exactly
  // 1 day. (A diff of 0.96 days is still a single calendar-day gap
  // before noon, and a diff of 1.04 days is one calendar day after.)
  const localMidnight = (x: Date) => new Date(x.getFullYear(), x.getMonth(), x.getDate());
  const diffDays = Math.round((localMidnight(now).getTime() - localMidnight(d).getTime()) / 86400000);
  if (diffDays === 0) return "Today";
  if (diffDays === 1) return "Yesterday";
  return d.toLocaleDateString(undefined, { weekday: "short", day: "numeric", month: "short" });
}

/* ------------------------------------------------------------------ */
/*  MessagesApp                                                        */
/* ------------------------------------------------------------------ */

export function MessagesApp({
  windowId: _windowId,
  title,
  scope,
  firstChatAgent,
  suggestedPrompts,
}: {
  windowId: string;
  title?: string;
  scope?: { projectId?: string };
  /** First-run setup: the assistant it deployed, opened once its DM exists. */
  firstChatAgent?: string;
  /** First-run setup: prompts offered while that DM is empty. */
  suggestedPrompts?: string[];
}) {
  const isMobile = useIsMobile();
  const { keyboardInset } = useVisualViewport();
  const openWindow = useProcessStore((s) => s.openWindow);
  const openAgentsApp = () => {
    const app = getApp("agents");
    if (app) openWindow("agents", app.defaultSize);
  };

  const [channels, setChannels] = useState<Channel[]>([]);
  const [channelsLoaded, setChannelsLoaded] = useState(false);
  const shellFileDropTarget = useDropTarget({
    accept: ["file"],
    onDrop: async (payload) => {
      if (payload.kind !== "file" || !selectedChannel) return;
      const ch = allChannels.find((c) => c.id === selectedChannel);
      if (ch?.settings?.archived) return;
      const id = Math.random().toString(36).slice(2);
      setPendingAttachments((p) => [...p, {
        id, filename: payload.name, size: payload.size, uploading: true,
      }]);
      try {
        const isAgentWs = payload.path.startsWith("/workspaces/agent/");
        const source: "workspace" | "agent-workspace" = isAgentWs ? "agent-workspace" : "workspace";
        const slug = isAgentWs ? payload.path.split("/")[3] : undefined;
        const rec = await attachmentFromPath({ path: payload.path, source, slug });
        setPendingAttachments((p) =>
          p.map((x) => x.id === id ? { ...x, record: rec, uploading: false } : x)
        );
      } catch (e) {
        setPendingAttachments((p) =>
          p.map((x) => x.id === id ? { ...x, uploading: false, error: (e as Error).message } : x)
        );
      }
    },
  });
  const [archivedChannels, setArchivedChannels] = useState<Channel[]>([]);
  const [archivedExpanded, setArchivedExpanded] = useState(false);
  // Collapsible sidebar sections, keyed by section label / project id, persisted.
  const [collapsedSections, setCollapsedSections] = useState<Record<string, boolean>>(() => {
    try { return JSON.parse(localStorage.getItem("taos-chat-collapsed") || "{}"); } catch { return {}; }
  });
  const [projectsExpanded, setProjectsExpanded] = useState(true);
  const [projectChannelExpanded, setProjectChannelExpanded] = useState<Record<string, boolean>>({});
  const [liveAgents, setLiveAgents] = useState<LiveAgent[]>([]);
  const [archivedAgents, setArchivedAgents] = useState<ArchivedAgentEntry[]>([]);
  const [agentRosterReady, setAgentRosterReady] = useState(false);
  const [selectedChannel, setSelectedChannel] = useState<string | null>(null);
  const selectedChannelRef = useRef<string | null>(null);
  // External taOSmd coordination bus (read-only). Selecting a bus channel is a
  // separate mode from the internal project channels: when busSelected is set,
  // the detail pane shows the read-only bus viewer instead of the chat panel.
  const [busSelected, setBusSelected] = useState<string | null>(null);
  const bus = useBusChannels();
  const [messages, setMessages] = useState<Message[]>([]);
  const [receipts, setReceipts] = useState<Record<string, Receipt[]>>({});
  const [unread, setUnread] = useState<Record<string, number>>({});
  const unreadRef = useRef<Record<string, number>>({});
  // P1b: live @mention counts per channel, fed by unread_tick frames.
  const [mentions, setMentions] = useState<Record<string, number>>({});
  // Ref mirror so the long-lived WS closure reads the current mention counts
  // (same idiom as unreadRef / channelsRef below).
  const mentionsRef = useRef<Record<string, number>>({});
  useEffect(() => { mentionsRef.current = mentions; }, [mentions]);
  // P1b: per-channel notification levels from the /unread payload (menu shows
  // the caller's current choice; the settings panel edits them per channel).
  const [notificationLevels, setNotificationLevels] = useState<Record<string, string>>({});
  const pendingNewCountRef = useRef(0);
  const [newDividerAtId, setNewDividerAtId] = useState<string | null>(null);
  const [input, setInput] = useState("");
  const [wsStatus, setWsStatus] = useState<WsStatus>("disconnected");
  const [showCreate, setShowCreate] = useState(false);
  const compare = useCompareMode(); // #137 split-view comparison
  const [showEmoji, setShowEmoji] = useState<{ messageId: string; rect: DOMRect } | null>(null); // message id + anchor
  const [viewingCanvas, setViewingCanvas] = useState<{ url: string; title?: string } | null>(null);
  const [newChannel, setNewChannel] = useState({ name: "", type: "topic" as "topic" | "group", topic: "" });
  const [prefillBanner, setPrefillBanner] = useState<{ promptName: string; agentName?: string } | null>(null);
  const [showSettings, setShowSettings] = useState(false);
  const [showConnectWizard, setShowConnectWizard] = useState(false);
  const [contextMenu, setContextMenu] = useState<{ slug: string; x: number; y: number } | null>(null);
  const [agentInfoPopover, setAgentInfoPopover] = useState<
    { slug: string; framework: string; model: string; status: string; x: number; y: number } | null
  >(null);
  const [slashCommands, setSlashCommands] = useState<SlashCommandsBySlug>({});
  const [typingHumans, setTypingHumans] = useState<string[]>([]);
  const [typingAgents, setTypingAgents] = useState<AgentTyping[]>([]);
  const [sendError, setSendError] = useState<string | null>(null);
  // #1741 stall watchdog. The backend streams a reply via WS deltas, but if a
  // generation stalls (endless model loop, broken stream, or a missing
  // completion event) no further frames arrive and the window looks frozen with
  // no hint. We arm a watch when the user sends to an agent and clear it on
  // completion; `lastActivityAt` is bumped on every inbound frame so the render
  // can surface an escalating "taking longer / may be stalled" banner once
  // activity stops. Fast, healthy responses never trip it.
  const [responseWatch, setResponseWatch] = useState<StallWatch | null>(null);
  const [, bumpStallClock] = useState(0);
  const [hoveredMessageId, setHoveredMessageId] = useState<string | null>(null);
  const [pendingAttachments, setPendingAttachments] = useState<PendingAttachment[]>([]);
  const [overflowMenu, setOverflowMenu] = useState<{ messageId: string; x: number; y: number } | null>(null);
  const [editingMessageId, setEditingMessageId] = useState<string | null>(null);
  const [editError, setEditError] = useState<string | null>(null);
  const [pinnedPopoverOpen, setPinnedPopoverOpen] = useState(false);
  const [pinnedMessages, setPinnedMessages] = useState<PinnedMessage[]>([]);
  const [showAllThreads, setShowAllThreads] = useState(false);
  const [showSearch, setShowSearch] = useState(false);
  const [showSwitcher, setShowSwitcher] = useState(false);
  // Which channel's message fetch has completed, so the "empty channel"
  // placeholder only shows after a real fetch (never mid-load or mid-switch).
  const [fetchedChannel, setFetchedChannel] = useState<string | null>(null);
  // Scroll-to-bottom affordance: whether the list is near the bottom, and how
  // many messages have arrived while scrolled away (shown as a badge).
  const [atBottom, setAtBottom] = useState(true);
  const [newCount, setNewCount] = useState(0);
  const prevMsgCountRef = useRef(0);
  // One 60s tick for the whole list so relative timestamps ("3m") stay fresh
  // without a reload. Only sub-hour labels depend on it; cheap re-render.
  const [nowMs, setNowMs] = useState(() => Date.now());
  // @mention autocomplete: the partial after "@" at the cursor + the @ index,
  // or null when not in mention mode. mentionSel is the highlighted candidate.
  const [mention, setMention] = useState<{ partial: string; atIndex: number } | null>(null);
  const [mentionSel, setMentionSel] = useState(0);
  // P1b: #channel / :emoji: token popup state (sibling of the @mention popup;
  // the two are mutually exclusive, see the detection effect).
  const [token, setToken] = useState<{ kind: "channel" | "emoji"; partial: string; atIndex: number } | null>(null);
  const [tokenSel, setTokenSel] = useState(0);
  const [currentUserId, setCurrentUserId] = useState<string | null>(null);
  const [currentUserDisplayName, setCurrentUserDisplayName] = useState<string | null>(null);
  const [projects, setProjects] = useState<Project[]>([]);
  const { openThread, openThreadFor, closeThread } = useThreadPanel();
  // Live thread replies: messages whose thread_id matches the open thread,
  // captured from the main WS so the panel updates without a reopen. The ref
  // lets the (long-lived) WS closure read the current open thread id.
  const [threadLiveReplies, setThreadLiveReplies] = useState<Message[]>([]);
  const openThreadIdRef = useRef<string | null>(null);
  useEffect(() => {
    openThreadIdRef.current = openThread?.parentId ?? null;
    setThreadLiveReplies([]); // reset when the open thread changes or closes
  }, [openThread?.parentId]);

  // Browser notifications for messages in background channels. Refs so the
  // long-lived WS closure reads the current user id + channel list.
  const { notify } = useChatNotifications();
  const currentUserIdRef = useRef<string | null>(null);
  const channelsRef = useRef<Channel[]>([]);
  useEffect(() => { currentUserIdRef.current = currentUserId; }, [currentUserId]);
  useEffect(() => { channelsRef.current = channels; }, [channels]);

  const wsRef = useRef<WebSocket | null>(null);
  const messageListHandleRef = useRef<MessageListHandle>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const typingTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const lastTypingSentRef = useRef(0);
  const autoScrollRef = useRef(true);
  const reconnectDelayRef = useRef(1000);
  const reconnectAttemptsRef = useRef(0);
  const timerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const agentListTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const prevChannelRef = useRef<string | null>(null);
  const lastFetchRef = useRef<number>(0);
  const backedOutRef = useRef(false);

  useEffect(() => {
    selectedChannelRef.current = selectedChannel;
  }, [selectedChannel]);

  /* ---- fetch channels + unread ---- */
  const fetchChannels = useCallback(async () => {
    try {
      const qs = scope?.projectId ? `?project_id=${encodeURIComponent(scope.projectId)}` : "";
      const [chRes, unRes] = await Promise.all([
        fetch(`/api/chat/channels${qs}`),
        fetch("/api/chat/unread"),
      ]);
      if (chRes.ok) {
        const data = await chRes.json();
        setChannels(
          (data.channels ?? []).map((c: Channel) => ({
            ...c,
            lastPreview: c.last_preview ?? c.lastPreview,
          }))
        );
      }
      if (unRes.ok) {
        const data = await unRes.json();
        setUnread(data.unread ?? {});
        // P1b: the route also reports per-channel mention counts and the
        // caller's notification levels; seed both for a cold-start-correct
        // sidebar (unread_tick frames keep mentions live afterwards).
        setMentions(data.mentions ?? {});
        setNotificationLevels(data.notification_levels ?? {});
      }
    } catch {
      /* offline */
    } finally {
      setChannelsLoaded(true);
    }
  }, [scope?.projectId]);

  const openFirstChat = useCallback((channelId: string) => {
    backedOutRef.current = false;
    setSelectedChannel(channelId);
  }, []);

  const firstChat = useFirstChat(firstChatAgent, channels, fetchChannels, openFirstChat);

  /* ---- fetch archived channels ---- */
  const fetchArchivedChannels = useCallback(async () => {
    try {
      const url = scope?.projectId
        ? `/api/chat/channels?archived=true&project_id=${encodeURIComponent(scope.projectId)}`
        : "/api/chat/channels?archived=true";
      const res = await fetch(url);
      if (res.ok) {
        const data = await res.json();
        setArchivedChannels(
          (data.channels ?? []).map((c: Channel) => ({
            ...c,
            lastPreview: c.last_preview ?? c.lastPreview,
          }))
        );
      }
    } catch {
      /* offline */
    }
  }, [scope?.projectId]);

  /* ---- fetch agent lists for author resolution ---- */
  const fetchAgentLists = useCallback(async () => {
    const loadLive = async (): Promise<LiveAgent[] | null> => {
      try {
        const res = await fetch("/api/agents?include_guests=1");
        if (!res.ok) return null;
        const data = await res.json();
        if (Array.isArray(data)) {
          setLiveAgents(data);
          return data;
        }
        return null;
      } catch {
        return null;
      }
    };

    const loadArchived = async (): Promise<ArchivedAgentEntry[] | null> => {
      try {
        const res = await fetch("/api/agents/archived");
        if (!res.ok) return null;
        const data = await res.json();
        if (Array.isArray(data)) {
          setArchivedAgents(data);
          return data;
        }
        return null;
      } catch {
        return null;
      }
    };

    const [live, arch] = await Promise.all([loadLive(), loadArchived()]);
    if (live !== null && arch !== null) setAgentRosterReady(true);
  }, []);

  /* ---- fetch messages for a channel ---- */
  const fetchMessages = useCallback(async (channelId: string) => {
    try {
      const res = await fetch(`/api/chat/channels/${channelId}/messages?limit=50`);
      if (res.ok) {
        const data = await res.json();
        const list: Message[] = data.messages ?? [];
        setMessages((prev) => {
          // Merge new messages with existing, deduplicating by ID
          const prevMap = new Map(prev.map((m) => [m.id, m]));
          for (const msg of list) {
            prevMap.set(msg.id, msg);
          }
          // Sort by created_at ascending (oldest first)
          return Array.from(prevMap.values()).sort(
            (a, b) => toMs(a.created_at) - toMs(b.created_at)
          );
        });
        setFetchedChannel(channelId);
        autoScrollRef.current = true;
        const pending = pendingNewCountRef.current;
        pendingNewCountRef.current = 0;
        if (pending > 0 && list.length > 0) {
          const idx = list.length - pending;
          const atIdx = idx < 0 ? 0 : idx;
          setNewDividerAtId(list[atIdx]?.id ?? null);
        } else {
          setNewDividerAtId(null);
        }
      }
    } catch {
      /* offline */
    }
  }, []);

  /* ---- fetch receipts for own messages ---- */
  const fetchReceipts = useCallback(async (messageIds: string[]) => {
    const results = await Promise.allSettled(
      messageIds.map((id) => getReceipts(id)),
    );
    const next: Record<string, Receipt[]> = {};
    let idx = 0;
    for (const result of results) {
      if (result.status === "fulfilled") {
        next[messageIds[idx] ?? ""] = result.value;
      }
      idx++;
    }
    if (Object.keys(next).length > 0) {
      setReceipts((prev) => ({ ...prev, ...next }));
    }
  }, []);

  /* ---- mark a single message as seen (idempotent) ---- */
  const handleMarkSeen = useCallback(async (messageId: string) => {
    if (!currentUserId) return;
    try {
      const existing = receipts[messageId] ?? [];
      const mine = existing.find((r) => r.agent_id === currentUserId);
      if (mine?.seen_at != null) return;
      await markSeen(messageId);
      const updated = await getReceipts(messageId);
      setReceipts((prev) => ({ ...prev, [messageId]: updated }));
    } catch {
      /* ignore */
    }
  }, [currentUserId, receipts]);

  /* ---- mark channel read ---- */
  const markRead = useCallback(async (channelId: string) => {
    try {
      await fetch(`/api/chat/channels/${channelId}/mark-read`, { method: "POST" });
      setUnread((u) => { const next = { ...u }; delete next[channelId]; return next; });
      // P1b: opening the channel also clears its live mention badge.
      setMentions((m) => { const next = { ...m }; delete next[channelId]; return next; });
    } catch {
      /* ignore */
    }
  }, []);

  /* ---- WebSocket ---- */
  const handleSelectChannel = useCallback((channelId: string) => {
    backedOutRef.current = false;
    setSelectedChannel(channelId);
  }, []);

  const connectWs = useCallback(() => {
    if (wsRef.current && wsRef.current.readyState <= 1) return;
    setWsStatus("connecting");
    const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
    const ws = new WebSocket(`${proto}//${window.location.host}/ws/chat`);

    ws.onopen = () => {
      const wasReconnecting = wsConnectedRef.current === false && wsReconnectingRef.current;
      wsReconnectingRef.current = false;
      wsConnectedRef.current = true;

      setWsStatus("connected");
      reconnectDelayRef.current = 1000;
      // rejoin current channel
      if (prevChannelRef.current) {
        ws.send(JSON.stringify({ type: "join", channel_id: prevChannelRef.current }));
      }
      // On reconnect (not initial connect), refetch messages for the open channel
      // to fill any gap without duplicates (message IDs are deduped in the handler)
      if (wasReconnecting && prevChannelRef.current) {
        void fetchMessages(prevChannelRef.current);
      }
    };

    ws.onmessage = (event) => {
      try {
        const data = JSON.parse(event.data);
        // Phase-2a: typing/thinking events for TypingFooter
        if (data.type === "typing" && data.kind === "human") {
          setTypingHumans((prev) => prev.includes(data.slug) ? prev : [...prev, data.slug]);
          setTimeout(() => setTypingHumans((prev) => prev.filter((s) => s !== data.slug)), 3500);
          return;
        }
        if (data.type === "thinking") {
          // #1741: a thinking frame from the waited-on agent is live activity.
          // Scope to that agent so a concurrent generation by another agent
          // cannot keep a stalled watch fresh.
          setResponseWatch((w) =>
            w && data.slug === w.agent ? { ...w, lastActivityAt: Date.now() } : w,
          );
          if (data.state === "start") {
            setTypingAgents((prev) => {
              const without = prev.filter((a) => a.slug !== data.slug);
              return [...without, { slug: data.slug, phase: data.phase ?? null, detail: data.detail ?? null }];
            });
          } else {
            setTypingAgents((prev) => prev.filter((a) => a.slug !== data.slug));
          }
          return;
        }

        switch (data.type) {
          case "message":
            setMessages((prev) => {
              if (prev.some((m) => m.id === data.id)) return prev;
              return [...prev, data as Message];
            });
            // Live thread updates: if this is a reply in the open thread, feed
            // it to the panel (de-duped by id).
            if (data.thread_id && data.thread_id === openThreadIdRef.current) {
              setThreadLiveReplies((prev) =>
                prev.some((m) => m.id === data.id) ? prev : [...prev, data as Message],
              );
            }
            // bump unread + browser-notify if not the selected channel and not
            // the user's own message.
            if (data.channel_id !== prevChannelRef.current) {
              setUnread((u) => ({ ...u, [data.channel_id]: (u[data.channel_id] ?? 0) + 1 }));
              if (data.author_id && data.author_id !== currentUserIdRef.current) {
                const chName = channelsRef.current.find((c) => c.id === data.channel_id)?.name ?? "a channel";
                notify(`${data.author_id} in #${chName}`, data.content ?? "", () => handleSelectChannel(data.channel_id));
              }
            }
            // #1741: the waited-on agent's reply frame in the watched channel
            // is activity. Scope to that agent (not any non-user author) so a
            // message from another speaker in a group channel cannot mask a
            // real stall, and record the reply id so subsequent deltas (which
            // carry no channel_id) can be matched to this stream.
            setResponseWatch((w) =>
              w && w.channelId === data.channel_id && data.author_id === w.agent
                ? { ...w, lastActivityAt: Date.now(), streamId: data.id }
                : w,
            );
            break;

          case "message_delta":
            setMessages((prev) =>
              prev.map((m) =>
                m.id === data.message_id
                  ? { ...m, content: m.content + (data.delta ?? ""), state: "streaming" }
                  : m,
              ),
            );
            // #1741: bump only for the reply we are waiting on (matched by the
            // stream id captured above), so a concurrent generation in another
            // open channel cannot keep this watch alive.
            setResponseWatch((w) =>
              w && w.streamId && data.message_id === w.streamId
                ? { ...w, lastActivityAt: Date.now() }
                : w,
            );
            break;

          case "message_state":
            setMessages((prev) =>
              prev.map((m) =>
                m.id === data.message_id ? { ...m, state: data.state } : m,
              ),
            );
            // #1741: a terminal state on the watched reply means it resolved.
            // Clear only for our stream (or before any stream id was captured,
            // as a defensive fallback), not for an unrelated channel's finish.
            if (data.state === "complete" || data.state === "error") {
              setResponseWatch((w) =>
                w && (!w.streamId || data.message_id === w.streamId) ? null : w,
              );
            }
            break;

          case "typing":
            // Legacy WS typing (agent only) — route into typingAgents for TypingFooter
            // (human typing is handled by the phase-2a branch above)
            if ((data.user_type ?? "user") !== "agent") break;
            setTypingAgents((prev) => {
              const without = prev.filter((a) => a.slug !== data.user_id);
              return [...without, { slug: data.user_id, phase: null, detail: null }];
            });
            setTimeout(() => {
              setTypingAgents((prev) => prev.filter((a) => a.slug !== data.user_id));
            }, 5000);
            break;

          case "reaction_update":
            setMessages((prev) =>
              prev.map((m) =>
                m.id === data.message_id ? { ...m, reactions: data.reactions } : m,
              ),
            );
            break;

          case "message_edit":
            setMessages((prev) =>
              prev.map((m) =>
                m.id === data.message_id
              ? {
                      ...m,
                      ...(data.content !== undefined && { content: data.content }),
                      ...(data.edited_at !== undefined && { edited_at: data.edited_at }),
                      ...(data.metadata !== undefined && { metadata: data.metadata }),
                      ...(data.content_blocks !== undefined && {
                        content_blocks: data.content_blocks as ContentBlock[],
                      }),
                    }
                  : m,
              ),
            );
            break;

          case "message_delete":
            // Soft delete — keep the row so the UI can render the tombstone.
            setMessages((prev) =>
              prev.map((m) =>
                m.id === data.message_id
                  ? { ...m, deleted_at: data.deleted_at ?? Date.now() / 1000 }
                  : m,
              ),
            );
            break;

          case "receipt":
            if (data.message_id) {
              setReceipts((prev) => {
                const existing = prev[data.message_id] ?? [];
                const idx = existing.findIndex((r) => r.agent_id === data.agent_id);
                const updated: Receipt = {
                  message_id: data.message_id,
                  agent_id: data.agent_id,
                  reader_type: data.reader_type,
                  delivered_at: data.delivered_at ?? existing[idx]?.delivered_at ?? null,
                  seen_at: data.seen_at ?? existing[idx]?.seen_at ?? null,
                };
                const next = [...existing];
                if (idx >= 0) next[idx] = updated;
                else next.push(updated);
                return { ...prev, [data.message_id]: next };
              });
            }
            break;

          // P1b: unread_tick frames (taOStalk P1a backend) carry "something
          // newer than what you have read" for background sidebar channels.
          // Joined sockets get the message frame via hub broadcast and are
          // never sent a tick, so a tick here is always unread news.
          case "unread_tick": {
            // #4745 review blocker C: fold the tick through the shared
            // applyUnreadTick helper so the tick-nav test pins this live path
            // instead of a duplicated inline copy of the same logic. Reads the
            // ref mirrors (not the closure state) because this WS handler lives
            // in a useCallback with empty deps (connectWs), so closure state
            // would be stale; the refs stay in sync via their own effects.
            const folded = applyUnreadTick(unreadRef.current, {
              type: "unread_tick",
              channel_id: data.channel_id ?? "",
              mention: Boolean(data.mention),
            }, mentionsRef.current);
            setUnread(folded.unread);
            setMentions(folded.mentions);
            break;
          }
        }
      } catch {
        /* bad json */
      }
    };

    ws.onclose = () => {
      wsConnectedRef.current = false;
      wsReconnectingRef.current = true;
      setWsStatus("disconnected");
      wsRef.current = null;
      if (reconnectAttemptsRef.current >= 20) return;
      reconnectAttemptsRef.current += 1;
      const base = reconnectDelayRef.current;
      const jitter = Math.floor(Math.random() * base);
      const delay = base + jitter;
      reconnectDelayRef.current = Math.min(base * 2, 30000);
      if (timerRef.current) clearTimeout(timerRef.current);
      timerRef.current = setTimeout(() => {
        timerRef.current = null;
        connectWs();
      }, delay);
    };

    ws.onerror = () => {
      ws.close();
    };

    wsRef.current = ws;
  }, []);

  // Track WS connection state for reconnect message refetch
  const wsConnectedRef = useRef(false);
  const wsReconnectingRef = useRef(false);

  // Listen for OS events to keep channel list and agent list live
  useOsEvents(["chat.channels.changed", "agents.status.changed", "events.lagged"], (ev) => {
    if (ev.kind === "chat.channels.changed") {
      // Refetch channels, archived channels, and agent list
      void fetchChannels();
      void fetchArchivedChannels();
      void fetchAgentLists();

      // Note: The SSE frame carries only kind, id, and ts -- never the payload.
      // We cannot know the specific action or channel_id from the event alone.
      // The refetch will bring the updated state. If the open chat was deleted
      // or archived, the channel will no longer appear in the list, and the
      // default-selection effect will clear the selection.
    } else if (ev.kind === "agents.status.changed") {
      // Refetch agent list on agent status changes
      void fetchAgentLists();
    } else if (ev.kind === "events.lagged") {
      // Server reports we missed events; full refetch
      void fetchChannels();
      void fetchArchivedChannels();
      void fetchAgentLists();
    }
  });

  /* ---- emoji popover: escape and outside click ---- */
  useEffect(() => {
    if (!showEmoji) return;
    function onKey(e: KeyboardEvent) {
      if (e.key === "Escape") setShowEmoji(null);
    }
    function onPointer(e: MouseEvent) {
      const t = e.target as HTMLElement | null;
      if (!t) return;
      if (t.closest("[data-emoji-popover='1']")) return;
      if (t.closest(`[data-message-id="${showEmoji!.messageId}"]`)) return;
      setShowEmoji(null);
    }
    document.addEventListener("keydown", onKey);
    document.addEventListener("mousedown", onPointer);
    return () => {
      document.removeEventListener("keydown", onKey);
      document.removeEventListener("mousedown", onPointer);
    };
  }, [showEmoji]);

  /* ---- init ---- */
  useEffect(() => {
    fetchChannels();
    fetchArchivedChannels();
    fetchAgentLists();
    connectWs();
    return () => {
      if (timerRef.current) clearTimeout(timerRef.current);
      timerRef.current = null;
      if (wsRef.current) {
        wsRef.current.onclose = null;
        wsRef.current.close();
      }
      wsRef.current = null;
      reconnectAttemptsRef.current = 0;
    };
  }, [fetchChannels, fetchArchivedChannels, fetchAgentLists, connectWs]);

  useRefreshOnFocus(fetchChannels);

  /* ---- refresh agent lists on focus/visibility (guest agents granted while open) ---- */
  useEffect(() => {
    if (typeof window === "undefined") return;
    const THROTTLE_MS = 10000;

    const clearTimer = () => {
      if (agentListTimerRef.current) {
        clearTimeout(agentListTimerRef.current);
        agentListTimerRef.current = null;
      }
    };

    const scheduleFetch = () => {
      const now = Date.now();
      if (now - lastFetchRef.current < THROTTLE_MS) return;
      lastFetchRef.current = now;
      clearTimer();
      agentListTimerRef.current = setTimeout(() => {
        agentListTimerRef.current = null;
        fetchAgentLists();
      }, 0);
    };

    const onFocus = () => scheduleFetch();
    const onVisibilityChange = () => {
      if (!document.hidden) scheduleFetch();
    };

    window.addEventListener("focus", onFocus);
    document.addEventListener("visibilitychange", onVisibilityChange);

    return () => {
      window.removeEventListener("focus", onFocus);
      document.removeEventListener("visibilitychange", onVisibilityChange);
      clearTimer();
    };
  }, [fetchAgentLists]);

  /* ---- keep unreadRef in sync with the unread state without re-running
  * the channel-selection effect (which would re-capture the pending count). ---- */
  useEffect(() => {
    unreadRef.current = unread;
  }, [unread]);

  /* ---- default-select A2A channel on first project visit ----
  * Also runs when the project switches: if the previously selected channel
  * is not in the new project's channel list, it's stale — fall back to
  * the remembered/A2A channel for the new project, or clear the selection.
  * Also checks archivedChannels so that selecting an archived channel from
  * the sidebar does not get overridden by the default-selection logic.
  */
  useEffect(() => {
    if (backedOutRef.current) return;
    if (!scope?.projectId) return;
    if (channels.length === 0 && archivedChannels.length === 0) return;
    const allChannels = [...channels, ...archivedChannels];
    const selectedStillVisible =
      !!selectedChannel && allChannels.some((c) => c.id === selectedChannel);
    if (selectedStillVisible) return;
    const remembered = readLastChannel(scope.projectId);
    if (remembered && allChannels.some((c) => c.id === remembered)) {
      setSelectedChannel(remembered);
      return;
    }
    const a2aId = findA2aChannelId(channels);
    setSelectedChannel(a2aId ?? null);
  }, [scope?.projectId, channels, archivedChannels, selectedChannel]);

  /* ---- clear the Back-out guard when the project scope changes ----
  * The guard stops the default-select effect from re-picking a channel
  * right after the user backed out; it only applies within one project. */
  useEffect(() => {
    backedOutRef.current = false;
  }, [scope?.projectId]);

  /* ---- persist last-selected channel per project ----
  * Split from the channel-join effect so we only write when we know the
  * current selection actually belongs to the current project — prevents
  * cross-project leakage when the user switches projects mid-flight.
  */
  useEffect(() => {
    if (!scope?.projectId) return;
    if (!selectedChannel) return;
    if (!channels.some((c) => c.id === selectedChannel)) return;
    writeLastChannel(scope.projectId, selectedChannel);
  }, [scope?.projectId, selectedChannel, channels]);

  /* ---- bus / project-channel selection are mutually exclusive ----
  * Modeled as render precedence: while busSelected is set the bus viewer
  * wins, otherwise the project channel shows. Picking a project channel
  * clears busSelected (project view takes over); picking a bus channel keeps
  * selectedChannel intact so returning from the bus restores it.
  */
  useEffect(() => {
    if (selectedChannel) setBusSelected(null);
  }, [selectedChannel]);

  const selectBusChannel = useCallback((channel: string) => {
    setBusSelected(channel);
  }, []);

  /* ---- fetch project list for sidebar grouping (standalone mode only) ---- */
  useEffect(() => {
    if (scope?.projectId) return;
    let cancelled = false;
    projectsApi.list("active").then((p) => { if (!cancelled) setProjects(p); }).catch(() => {});
    return () => { cancelled = true; };
  }, [scope?.projectId]);

  /* ---- fetch current user ---- */
  useEffect(() => {
    fetch("/auth/me")
      .then((r) => r.ok ? r.json() : null)
      .then((u) => {
        if (u?.user?.id) {
          setCurrentUserId(u.user.id);
          setCurrentUserDisplayName(u.user.full_name || u.user.username || u.user.id);
        }
      })
      .catch(() => {});
  }, []);

  /* ---- cross-app open-messages event ---- */
  useEffect(() => {
    // Guard against the component unmounting while an admin-prompt
    // fetch is in flight — without this, setState fires on an
    // unmounted component (React warns and React 18+ may bail out).
    let cancelled = false;
    const handler = async (e: Event) => {
      const detail = (e as CustomEvent<OpenMessagesDetail>).detail;
      if (!detail?.channelId) return;

      // Select the channel — try to match by id or by name (DM channels often use agent name)
      if (cancelled) return;
      handleSelectChannel(detail.channelId);

      // Fetch the admin prompt body if requested
      if (detail.prefillPromptName) {
        try {
          const res = await fetch(
            `/api/admin-prompts/${encodeURIComponent(detail.prefillPromptName)}`,
            { headers: { Accept: "application/json" } }
          );
          if (cancelled) return;
          if (res.ok) {
            const ct = res.headers.get("content-type") ?? "";
            if (ct.includes("application/json")) {
              const data: AdminPrompt = await res.json();
              if (cancelled) return;
              setInput(data.body ?? "");
              setPrefillBanner({
                promptName: detail.prefillPromptName,
                agentName: detail.prefillAgent,
              });
              // Focus composer after a short delay (channel selection renders first)
              setTimeout(() => {
                if (!cancelled) inputRef.current?.focus();
              }, 150);
            }
          }
        } catch {
          /* ignore — user can type manually */
        }
      }
    };

    window.addEventListener("taos:open-messages", handler);
    return () => {
      cancelled = true;
      window.removeEventListener("taos:open-messages", handler);
    };
  }, [handleSelectChannel]);

  /* ---- channel selection ---- */
  useEffect(() => {
    // Persist the draft for the channel we are leaving, regardless of socket
    // state, so a switch while offline still saves the composer's contents.
    if (prevChannelRef.current && prevChannelRef.current !== selectedChannel) {
      saveDraft(prevChannelRef.current, input);
    }
    if (!selectedChannel) {
      // No new channel: send leave frame for previous channel, then clear refs and stop.
      if (prevChannelRef.current && wsRef.current?.readyState === 1) {
        wsRef.current.send(JSON.stringify({ type: "leave", channel_id: prevChannelRef.current }));
      }
      prevChannelRef.current = null;
      return;
    }
    // leave previous channel (websocket signaling only)
    if (prevChannelRef.current && wsRef.current?.readyState === 1) {
      wsRef.current.send(JSON.stringify({ type: "leave", channel_id: prevChannelRef.current }));
    }
    // load draft for the new channel
    if (prevChannelRef.current !== selectedChannel) {
      setInput(loadDraft(selectedChannel));
      if (inputRef.current) inputRef.current.style.height = "auto";
    }
    prevChannelRef.current = selectedChannel;
    setNewDividerAtId(null);
    // join new
    if (wsRef.current?.readyState === 1) {
      wsRef.current.send(JSON.stringify({ type: "join", channel_id: selectedChannel }));
    }
    // capture unread count before markRead clears it (read via ref so this
    // effect does not re-run when markRead mutates the unread map).
    pendingNewCountRef.current = unreadRef.current[selectedChannel] ?? 0;
    fetchMessages(selectedChannel);
    markRead(selectedChannel);
    setTypingHumans([]);
    setTypingAgents([]);
  }, [selectedChannel, fetchMessages, markRead]); // eslint-disable-line react-hooks/exhaustive-deps

  /* ---- fetch receipts for own messages when messages change ---- */
  useEffect(() => {
    if (!currentUserId || messages.length === 0) return;
    const ownIds = messages
      .filter((m) => m.author_id === currentUserId && m.state !== "pending" && m.state !== "streaming")
      .map((m) => m.id);
    if (ownIds.length > 0) {
      void fetchReceipts(ownIds);
    }
  }, [messages, currentUserId, fetchReceipts]);

  /* ---- deep-link scroll on ?msg=<id> — latch so it fires once per URL ---- */
  const deepLinkSeenRef = useRef<string | null>(null);
  useEffect(() => {
    if (!selectedChannel || messages.length === 0) return;
    const params = new URLSearchParams(window.location.search);
    const msgId = params.get("msg");
    // Validate format: message ids are uuid4().hex[:12] — lowercase hex only.
    // Guards against selector-injection via a crafted URL.
    if (!msgId || !/^[a-zA-Z0-9_-]{1,64}$/.test(msgId)) return;
    const key = `${selectedChannel}:${msgId}`;
    if (deepLinkSeenRef.current === key) return;
    const el = document.querySelector(`[data-message-id="${msgId}"]`) as HTMLElement | null;
    if (el) {
      deepLinkSeenRef.current = key;
      el.scrollIntoView({ behavior: "smooth", block: "center" });
      el.classList.add("data-highlight");
      setTimeout(() => el.classList.remove("data-highlight"), 2000);
    }
  }, [selectedChannel, messages.length]);

  /* ---- fetch pins when channel changes ---- */
  useEffect(() => {
    if (!selectedChannel) { setPinnedMessages([]); return; }
    listPins(selectedChannel)
      .then((pins) => setPinnedMessages(pins as PinnedMessage[]))
      .catch(() => setPinnedMessages([]));
  }, [selectedChannel]);

  /* ---- fetch slash commands on channel switch ---- */
  useEffect(() => {
    let alive = true;
    fetch("/api/frameworks/slash-commands")
      .then((r) => r.json())
      .then((d) => { if (alive) setSlashCommands(d || {}); })
      .catch(() => {});
    return () => { alive = false; };
  }, [selectedChannel]);

  /* ---- auto-scroll + new-message counter while scrolled away ---- */
  useEffect(() => {
    const delta = messages.length - prevMsgCountRef.current;
    prevMsgCountRef.current = messages.length;
    if (autoScrollRef.current) {
      messageListHandleRef.current?.scrollToBottom();
    } else if (delta > 0) {
      setNewCount((c) => c + delta);
    }
  }, [messages]);

  /* ---- reset scroll affordance on channel switch ---- */
  useEffect(() => {
    setAtBottom(true);
    setNewCount(0);
    prevMsgCountRef.current = 0;
  }, [selectedChannel]);

  /* ---- 60s tick to keep relative timestamps fresh ---- */
  useEffect(() => {
    const id = setInterval(() => setNowMs(Date.now()), 60000);
    return () => clearInterval(id);
  }, []);

  const handleScroll = (e: React.UIEvent<HTMLDivElement>) => {
    const el = e.currentTarget;
    if (!el) return;
    const nowAtBottom = el.scrollHeight - el.scrollTop - el.clientHeight < 60;
    autoScrollRef.current = nowAtBottom;
    // Only flip state (avoids re-render storms on every scroll tick).
    setAtBottom((prev) => (prev === nowAtBottom ? prev : nowAtBottom));
    if (nowAtBottom) setNewCount(0);
  };

  const scrollToLatest = () => {
    messageListHandleRef.current?.scrollToBottom();
    autoScrollRef.current = true;
    setAtBottom(true);
    setNewCount(0);
  };

  const toggleSection = (key: string) => {
    setCollapsedSections((s) => {
      const next = { ...s, [key]: !s[key] };
      try { localStorage.setItem("taos-chat-collapsed", JSON.stringify(next)); } catch { /* best-effort */ }
      return next;
    });
  };
  // When a section is collapsed, still surface channels that are unread or
  // currently selected (Slack behavior), so nothing important is hidden.
  const visibleInSection = (items: Channel[], key: string) =>
    collapsedSections[key]
      ? items.filter((ch) => (unread[ch.id] ?? 0) > 0 || ch.id === selectedChannel)
      : items;

  /* ---- typing emitter ---- */
  const emitTyping = useTypingEmitter(selectedChannel, "user");

  /* ---- mutex: settings vs thread panel ---- */
  const handleOpenSettings = () => {
    closeThread();
    setShowAllThreads(false);
    setShowSearch(false);
    setShowSettings(true);
  };
  const handleOpenThreadFor = (channelId: string, parentId: string) => {
    setShowSettings(false);
    setShowAllThreads(false);
    setShowSearch(false);
    openThreadFor(channelId, parentId);
  };

  // Cmd/Ctrl+K opens the quick channel switcher (suppressing the browser
  // default). Idempotent: re-pressing while open does not reset it.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && (e.key === "k" || e.key === "K")) {
        e.preventDefault();
        setShowSwitcher(true);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  // #1741: drop any active watch when the user switches channels — a stall
  // banner from a previous conversation must not bleed into another.
  useEffect(() => {
    setResponseWatch(null);
  }, [selectedChannel]);

  // #1741: while a watch is armed, tick once a second so the render recomputes
  // elapsed-since-activity and the banner escalates. Only the presence of a
  // watch (not each bump) gates the interval, so healthy streaming does not
  // thrash it.
  useEffect(() => {
    if (!responseWatch) return;
    const id = setInterval(() => bumpStallClock((t) => t + 1), 1000);
    return () => clearInterval(id);
  }, [responseWatch !== null]); // eslint-disable-line react-hooks/exhaustive-deps

  // #1741: arm the stall watch after a send if this channel has an agent that
  // is expected to reply — always in a DM with an agent, or when an agent
  // member is @mentioned elsewhere. Human-only channels never arm it.
  const armResponseWatch = (text: string) => {
    if (!currentChannel) return;
    const agent = pickWatchAgent(
      currentChannel,
      text,
      liveAgents.map((a) => a.name),
    );
    if (agent) {
      setResponseWatch({ channelId: currentChannel.id, agent, lastActivityAt: Date.now() });
    }
  };

  /* ---- send message ---- */
  const sendMessage = async () => {
    const text = input.trim();
    if (!text && pendingAttachments.length === 0) return;
    if (!selectedChannel) return;

    // Block send while uploads are in-flight
    if (pendingAttachments.some((a) => a.uploading)) {
      setSendError("waiting for uploads to finish…");
      return;
    }

    // Block send if any attachment failed — user must remove or retry first
    if (pendingAttachments.some((a) => a.error)) {
      setSendError("remove or retry the failed attachment first");
      return;
    }

    const readyAttachments = pendingAttachments
      .filter((a) => a.record && !a.error)
      .map((a) => a.record!);

    if (readyAttachments.length > 0) {
      // HTTP POST for messages with attachments (WS schema doesn't carry them)
      try {
        const r = await fetch("/api/chat/messages", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            channel_id: selectedChannel,
            author_id: "user",
            author_type: "user",
            content: text,
            content_type: "text",
            attachments: readyAttachments,
          }),
        });
        if (!r.ok) {
          const body = await r.json().catch(() => ({}));
          setSendError((body as { error?: string }).error || "couldn't send message");
          return;
        }
        setInput("");
        if (selectedChannel) saveDraft(selectedChannel, "");
        setNewDividerAtId(null);
        setPendingAttachments([]);
        setSendError(null);
        if (inputRef.current) inputRef.current.style.height = "auto";
        autoScrollRef.current = true;
        armResponseWatch(text);
        return;
      } catch (e) {
        setSendError((e as Error).message || "send failed");
        return;
      }
    }

    if (!text) return;
    // If slash input, POST via REST. The server handles `/help` in-app and
    // guards bare slash in non-DMs. A 200 with `handled` means the message
    // was fully processed server-side — skip the WS send to avoid double-post.
    if (text.startsWith("/")) {
      try {
        const r = await fetch("/api/chat/messages", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ channel_id: selectedChannel, content: text }),
        });
        if (r.status === 400) {
          const body = await r.json().catch(() => ({}));
          setSendError((body as { error?: string }).error || "couldn't send message");
          return;
        }
        if (r.ok) {
          const body = await r.json().catch(() => ({}));
          if ((body as { handled?: string }).handled) {
            setSendError(null);
            setInput("");
            if (selectedChannel) saveDraft(selectedChannel, "");
            setNewDividerAtId(null);
            autoScrollRef.current = true;
            if (inputRef.current) inputRef.current.style.height = "auto";
            return;
          }
        }
      } catch {
        /* network error — fall through to WS send */
      }
    }
    setSendError(null);
    // WS fallback for plain text messages. If WS is down, POST to /api/chat/messages
    // so the send still lands.
    if (wsRef.current && wsRef.current.readyState === 1) {
      wsRef.current.send(JSON.stringify({ type: "message", channel_id: selectedChannel, content: text }));
    } else {
      try {
        const r = await fetch("/api/chat/messages", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            channel_id: selectedChannel,
            author_id: "user", author_type: "user",
            content: text, content_type: "text",
          }),
        });
        if (!r.ok) {
          const body = await r.json().catch(() => ({}));
          setSendError((body as { error?: string }).error || "couldn't send message");
          return;
        }
      } catch (e) {
        setSendError((e as Error).message || "send failed");
        return;
      }
    }
    setInput("");
    if (selectedChannel) saveDraft(selectedChannel, "");
    setNewDividerAtId(null);
    autoScrollRef.current = true;
    if (inputRef.current) inputRef.current.style.height = "auto";
    armResponseWatch(text);
  };

  /* ---- typing indicator ---- */
  const handleInputChange = (val: string) => {
    setInput(val);
    if (selectedChannel) saveDraft(selectedChannel, val);
    // Composer token detection (shared detector): @mention keeps its pinned
    // contract; #channel and :emoji: tokens (taOStalk P1b) are siblings and
    // mutually exclusive with the mention popup.
    const pos = inputRef.current?.selectionStart ?? val.length;
    const tok = detectComposerToken(val, pos);
    if (tok) {
      if (tok.kind === "mention") {
        setMention({ partial: tok.partial, atIndex: tok.atIndex });
        setToken(null);
      } else {
        setToken({ kind: tok.kind, partial: tok.partial, atIndex: tok.atIndex });
        setMention(null);
      }
    } else {
      setMention(null);
      setToken(null);
    }
    // auto-resize textarea
    if (inputRef.current) {
      inputRef.current.style.height = "auto";
      inputRef.current.style.height = Math.min(inputRef.current.scrollHeight, 120) + "px";
    }
    // send typing indicator throttled (every 3s)
    const now = Date.now();
    if (selectedChannel && wsRef.current?.readyState === 1 && now - lastTypingSentRef.current > 3000) {
      wsRef.current.send(JSON.stringify({ type: "typing", channel_id: selectedChannel }));
      lastTypingSentRef.current = now;
    }
    if (typingTimerRef.current) clearTimeout(typingTimerRef.current);
    typingTimerRef.current = setTimeout(() => { lastTypingSentRef.current = 0; }, 4000);
    // emit via hook for phase-2a backend
    emitTyping();
  };

  /* ---- file upload ---- */
  // Re-upload a File-based attachment (used by the retry affordance). Keeps the
  // success/failure state updates identical to a first attempt.
  const uploadFileAttachment = (id: string, file: File) => {
    setPendingAttachments((p) => p.map((x) => (x.id === id ? { ...x, uploading: true, error: undefined } : x)));
    uploadDiskFile(file, selectedChannel ?? undefined)
      .then((rec) => setPendingAttachments((p) => p.map((x) => (x.id === id ? { ...x, record: rec, uploading: false, error: undefined } : x))))
      .catch((err) => setPendingAttachments((p) => p.map((x) => (x.id === id ? { ...x, uploading: false, error: (err as Error).message } : x))));
  };

  const handleFileUpload = async () => {
    const selections = await openFilePicker({
      sources: ["disk", "workspace", "agent-workspace"],
      multi: true,
    });
    for (const sel of selections) {
      const id = Math.random().toString(36).slice(2);
      const filename = sel.source === "disk" ? sel.file.name : sel.path.split("/").pop() || "";
      const size = sel.source === "disk" ? sel.file.size : 0;
      setPendingAttachments((p) => [...p, { id, filename, size, uploading: true, file: sel.source === "disk" ? sel.file : undefined }]);
      try {
        const rec = sel.source === "disk"
          ? await uploadDiskFile(sel.file, selectedChannel ?? undefined)
          : await attachmentFromPath({
              path: sel.path,
              source: sel.source,
              slug: sel.source === "agent-workspace" ? sel.slug : undefined,
            });
        setPendingAttachments((p) =>
          p.map((x) => (x.id === id ? { ...x, record: rec, uploading: false } : x))
        );
      } catch (e) {
        setPendingAttachments((p) =>
          p.map((x) => (x.id === id ? { ...x, uploading: false, error: (e as Error).message } : x))
        );
      }
    }
  };

  /* ---- reaction toggle ---- */
  const toggleReaction = (messageId: string, emoji: string) => {
    if (wsRef.current?.readyState === 1) {
      wsRef.current.send(JSON.stringify({ type: "reaction", message_id: messageId, emoji }));
    }
    setShowEmoji(null);
  };

  /* ---- create channel ---- */
  const createChannel = async () => {
    if (!newChannel.name.trim()) return;
    try {
      const res = await fetch("/api/chat/channels", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          name: newChannel.name.trim(),
          type: newChannel.type,
          topic: newChannel.topic.trim() || undefined,
          ...(scope?.projectId ? { project_id: scope.projectId } : {}),
        }),
      });
      if (res.ok) {
        const ch = await res.json();
        await fetchChannels();
        handleSelectChannel(ch.id);
        setShowCreate(false);
        setNewChannel({ name: "", type: "topic", topic: "" });
      }
    } catch {
      /* ignore */
    }
  };

  /* ---- archived channel actions ---- */
  const handleRestoreArchivedChannel = useCallback(async (channelId: string, channelName: string) => {
    const archivedAgent = archivedChannels.find((c) => c.id === channelId)?.settings?.archived_agent_id;
    if (archivedAgent) {
      // find the archived agent entry
      const agentEntry = archivedAgents.find((a) => a.id === archivedAgent);
      if (agentEntry) {
        if (!window.confirm(`Restore agent "${agentEntry.original?.display_name || agentEntry.original?.name || agentEntry.archived_slug}"?`)) return;
        try {
          const res = await fetch(`/api/agents/archived/${archivedAgent}/restore`, { method: "POST" });
          if (!res.ok) {
            const err = await res.json().catch(() => ({}));
            window.alert(`Restore failed: ${(err as { error?: string }).error ?? res.status}`);
            return;
          }
          await fetchChannels();
          await fetchArchivedChannels();
          await fetchAgentLists();
        } catch (e) {
          window.alert(`Network error: ${String(e)}`);
        }
      } else {
        window.alert("Agent entry missing — delete only.");
      }
    } else {
      window.alert(`Cannot restore channel "${channelName}": no associated agent found.`);
    }
  }, [archivedChannels, archivedAgents, fetchChannels, fetchArchivedChannels, fetchAgentLists]);

  const handleDeleteArchivedChannel = useCallback(async (channelId: string) => {
    if (!window.confirm("Permanently delete this chat? All messages are erased. This cannot be undone.")) return;
    try {
      const res = await fetch(`/api/chat/channels/${channelId}`, { method: "DELETE" });
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        window.alert(`Delete failed: ${(err as { error?: string }).error ?? res.status}`);
        return;
      }
      // Remove from local state + refetch
      setArchivedChannels((prev) => prev.filter((c) => c.id !== channelId));
      if (selectedChannel === channelId) setSelectedChannel(null);
    } catch (e) {
      window.alert(`Network error: ${String(e)}`);
    }
  }, [selectedChannel, fetchArchivedChannels]);

  /* ---- overflow menu handlers ---- */
  const handleEdit = (msgId: string) => {
    setEditingMessageId(msgId);
    setEditError(null);
    setOverflowMenu(null);
  };

  // P1b Up-to-edit: ArrowUp on an empty composer opens the editor for the
  // caller's most recent message in the selected channel (newest first,
  // skipping threads, deleted, and non-text rows). No-op when the caller has
  // nothing to edit.
  const handleEditLast = useCallback(() => {
    if (!selectedChannel || !currentUserId) return;
    const mine = messages
      .filter(
        (m) =>
          m.channel_id === selectedChannel &&
          m.author_id === currentUserId &&
          !m.thread_id &&
          !m.deleted_at,
      )
      .sort((a, b) => Number(b.created_at) - Number(a.created_at));
    const target = mine[0];
    if (!target) return;
    handleEdit(target.id);
  }, [messages, selectedChannel, currentUserId]);

  const handleSaveEdit = async (msgId: string, content: string) => {
    setEditError(null);
    try {
      const target = messages.find((m) => m.id === msgId);
      if (target?.author_type === "agent") await apiEditAgentReply(msgId, content);
      else await apiEditMessage(msgId, content);
      setEditingMessageId(null);
    } catch (e) {
      setEditError((e as Error).message);
    }
  };

  const handleDelete = async (msgId: string) => {
    setOverflowMenu(null);
    if (!window.confirm("Delete this message?")) return;
    try {
      await apiDeleteMessage(msgId);
    } catch (e) {
      setSendError((e as Error).message);
    }
  };

  const handleCopyLink = async (msgId: string) => {
    setOverflowMenu(null);
    if (!selectedChannel) return;
    const url = `${window.location.origin}/chat/${selectedChannel}?msg=${msgId}`;
    await copyText(url);
  };

  const handleCopyText = async (msgId: string) => {
    setOverflowMenu(null);
    const msg = messages.find((m) => m.id === msgId);
    if (!msg) return;
    await copyText(msg.content);
  };

  const handlePin = async (msg: Message) => {
    setOverflowMenu(null);
    const isPinned = pinnedMessages.some((p) => p.id === msg.id);
    try {
      if (isPinned) await unpinMessage(msg.id);
      else await pinMessage(msg.id);
      if (selectedChannel) {
        const pins = await listPins(selectedChannel);
        setPinnedMessages(pins as PinnedMessage[]);
      }
    } catch (e) {
      setSendError((e as Error).message);
    }
  };

  const handleMarkUnread = async (msgId: string) => {
    setOverflowMenu(null);
    if (!selectedChannel) return;
    try {
      await apiMarkUnread(selectedChannel, msgId);
    } catch (e) {
      setSendError((e as Error).message);
    }
  };

  const handleFork = async (msgId: string) => {
    setOverflowMenu(null);
    const ch = selectedChannel;
    if (!ch) return;
    try {
      const newChannelId = await apiForkConversation(ch, msgId);
      if (newChannelId) { await fetchChannels(); setSelectedChannel(newChannelId); }
    } catch (e) { setSendError((e as Error).message); }
  };

  const handlePinRequest = async (msgId: string) => {
    try {
      await pinMessage(msgId);
      if (selectedChannel) {
        const pins = await listPins(selectedChannel);
        setPinnedMessages(pins as PinnedMessage[]);
      }
    } catch (e) {
      setSendError((e as Error).message);
    }
  };

  /* ---- group channels by type ---- */
  // Standalone Messages: root channels (no project_id) go in the DM/Topics/Groups
  // sections; project channels nest under Projects. Project-scoped Messages shows
  // only that project's channels in the type sections (Projects nest is hidden).
  const inSidebarSection = (c: Channel) =>
    scope?.projectId ? c.project_id === scope.projectId : !c.project_id;
  const grouped = {
    dm: channels.filter((c) => c.type === "dm" && inSidebarSection(c)),
    "dm-remote": channels.filter((c) => c.type === "dm-remote" && inSidebarSection(c)),
    topic: channels.filter((c) => c.type === "topic" && inSidebarSection(c)),
    group: channels.filter((c) => c.type === "group" && inSidebarSection(c)),
  };

  // DM channels are bucketed by agent lifecycle (live/suspended/archived)
  // so we can compute per-channel presence. In the sidebar they are
  // consolidated into one "Agents-DMs" group with a presence dot, rather
  // than split across separate lifecycle sections. Plain user DMs and a2a
  // channels stay under nonAgent ("Direct Messages").
  const dmSections = bucketAgentChannels(grouped.dm, liveAgents, archivedAgents);

  /* ---- P1b: Alt+Up/Down cycles the sidebar's channel order ---- */
  // Plain arrows belong to the composer (mention list, caret movement), so
  // channel nav needs the Alt modifier. Order mirrors the sidebar sections:
  // topic+group channels, then agent DMs, then plain DMs, then remote DMs.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (!e.altKey || (e.key !== "ArrowUp" && e.key !== "ArrowDown")) return;
      const target = e.target as HTMLElement | null;
      // Never steal Alt+arrows while editing text inside a message editor.
      if (target && (target.tagName === "TEXTAREA" || target.tagName === "INPUT")) return;
      const order = [
        ...grouped.topic, ...grouped.group,
        ...dmSections.live, ...dmSections.suspended, ...dmSections.archived,
        ...dmSections.nonAgent, ...grouped["dm-remote"],
      ].map((ch) => ch.id);
      const nextId = channelNavTarget(order, selectedChannel, e.key === "ArrowDown" ? "down" : "up");
      if (nextId) {
        e.preventDefault();
        handleSelectChannel(nextId);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [grouped, dmSections, selectedChannel, handleSelectChannel]);

  const allChannels = [...channels, ...archivedChannels];
  const currentChannel = allChannels.find((c) => c.id === selectedChannel);
  const isCurrentArchived = currentChannel?.settings?.archived === true;

  /* ---- agent conversation sessions + actions (#2123) ----
   * Moved to useAgentSession.ts (size ratchet); same behaviour, one call site. */
  const {
    dmAgentSlug,
    agentShortcuts,
    desktopStatus,
    agentConversations,
    creatingConversation,
    handleNewConversation,
  } = useAgentSession({
    currentChannel,
    selectedChannel,
    lastMessageId: messages.length ? (messages[messages.length - 1]?.id ?? null) : null,
    projectId: scope?.projectId,
    fetchChannels,
    handleSelectChannel,
    selectedChannelRef,
  });
  // #1741: derive the stall banner. Silent for the first 20s of no activity
  // (healthy responses resolve well before then), a soft "taking longer" hint
  // after, and an amber "may be stalled" warning with a recovery pointer at 75s.
  const stallInfo = computeStallInfo(responseWatch, selectedChannel, Date.now());

  /* ---- slash menu derived state ---- */
  // In a DM (2 members: user + 1 agent), a leading "/" opens the agent's
  // slash menu.  In a group channel (3+ members), the user must prefix
  // with "@agentname /" so we know which agent's commands to show.
  const isDm = (currentChannel?.members?.length ?? 0) === 2 || currentChannel?.type === "dm-remote";
  const showSlash = isDm ? input.startsWith("/") : /^@\S+\s+\//.test(input);
  // The agent scoped by "@agentname /" (group only; undefined in DM).
  const slashAgent = !isDm && showSlash ? input.match(/^@(\S+)\s+\//)?.[1] || undefined : undefined;
  const slashQuery = showSlash
    ? (isDm ? input.slice(1).split(/\s/, 1)[0] : input.slice(input.indexOf("/") + 1).split(/\s/, 1)[0]) || ""
    : "";

  /* ---- @mention autocomplete: candidates = channel members + "all" ---- */
  const mentionCandidates: string[] = (() => {
    if (!mention) return [];
    const q = mention.partial.toLowerCase();
    const pool = [...(currentChannel?.members ?? []).filter((m) => m !== "user"), "all"];
    const pref = pool.filter((m) => m.toLowerCase().startsWith(q));
    const sub = pool.filter((m) => !m.toLowerCase().startsWith(q) && m.toLowerCase().includes(q));
    return [...pref, ...sub].slice(0, 6);
  })();

  const insertMention = (slug: string | undefined) => {
    if (!mention || !slug) return;
    const el = inputRef.current;
    // #4745 review blocker A: replace the whole token span, never splice from
    // the caret (a mid-token caret used to leave the typed tail behind).
    const next = spliceComposerToken(input, mention, "@" + slug + " ");
    setInput(next);
    setMention(null);
    requestAnimationFrame(() => {
      if (el) {
        const caret = mention.atIndex + slug.length + 2; // past "@slug "
        el.focus();
        el.setSelectionRange(caret, caret);
      }
    });
  };

  useEffect(() => { setMentionSel(0); }, [mention?.partial]);

  /* ---- P1b: #channel / :emoji: autocomplete ---- */
  // Channel candidates: every sidebar-visible channel whose name matches.
  // Emoji candidates: curated shortcode map (see emoji-shortcodes.ts).
  const tokenCandidates: string[] = (() => {
    if (!token) return [];
    if (token.kind === "channel") {
      const q = token.partial.toLowerCase();
      const pool = channels.filter((c) => c.type === "topic" || c.type === "group").map((c) => c.name);
      const pref = pool.filter((n) => n.toLowerCase().startsWith(q));
      const sub = pool.filter((n) => !n.toLowerCase().startsWith(q) && n.toLowerCase().includes(q));
      return [...pref, ...sub].slice(0, 6);
    }
    return matchEmojiShortcodes(token.partial, 6);
  })();

  const insertToken = (name: string | undefined) => {
    if (!token || !name) return;
    const el = inputRef.current;
    let replacement: string;
    if (token.kind === "channel") {
      replacement = "#" + name + " ";
    } else {
      const emoji = resolveEmojiShortcode(name);
      replacement = emoji ? emoji + " " : ":" + name + ": ";
    }
    // #4745 review blocker A: replace the whole detected token span. The old
    // splice ran from selectionStart, so "#general" typed with the caret after
    // "#gen" produced "#general eral " (the typed tail survived).
    const next = spliceComposerToken(input, token, replacement);
    setInput(next);
    setToken(null);
    requestAnimationFrame(() => {
      if (el) {
        const caret = token.atIndex + replacement.length;
        el.focus();
        el.setSelectionRange(caret, caret);
      }
    });
  };

  useEffect(() => { setTokenSel(0); }, [token?.partial]);

  // Same capture-phase contract as the mention popover: Arrow/Enter/Tab/Escape
  // belong to the popup while it is open, never to the composer. Routing lives
  // in popupKeyAction so a modified arrow (Alt+Arrow = channel nav) falls
  // through instead of being swallowed (#4745 Caveling re-review).
  useEffect(() => {
    if (!token || tokenCandidates.length === 0) return;
    const onKey = (e: KeyboardEvent) => {
      const action = popupKeyAction(e, tokenCandidates.length, tokenSel);
      if (!action) return;
      if (action.type === "dismiss") { setToken(null); return; }
      if (action.type === "move") {
        setTokenSel((s) => action.delta === 1
          ? Math.min(tokenCandidates.length - 1, s + 1)
          : Math.max(0, s - 1));
        return;
      }
      insertToken(tokenCandidates[action.index]);
    };
    document.addEventListener("keydown", onKey, true);
    return () => document.removeEventListener("keydown", onKey, true);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [token, tokenCandidates.join(","), tokenSel]);

  // Capture Arrow/Enter/Tab/Escape while the mention popover is open. Capture
  // phase + stopPropagation so the composer's send handler never sees them.
  // Routing lives in popupKeyAction so a modified arrow (Alt+Arrow = channel
  // nav) falls through instead of being swallowed (#4745 Caveling re-review).
  useEffect(() => {
    if (!mention || mentionCandidates.length === 0) return;
    const onKey = (e: KeyboardEvent) => {
      const action = popupKeyAction(e, mentionCandidates.length, mentionSel);
      if (!action) return;
      if (action.type === "dismiss") { setMention(null); return; }
      if (action.type === "move") {
        setMentionSel((s) => action.delta === 1
          ? Math.min(mentionCandidates.length - 1, s + 1)
          : Math.max(0, s - 1));
        return;
      }
      insertMention(mentionCandidates[action.index]);
    };
    document.addEventListener("keydown", onKey, true);
    return () => document.removeEventListener("keydown", onKey, true);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [mention, mentionCandidates.join(","), mentionSel]);

  /* ---- project-grouped channels for sidebar (standalone mode) ---- */
  const projectGroups = (() => {
    const projectChannels = channels.filter((c) => c.project_id);
    if (!projectChannels.length) return [];
    const byId = new Map<string, { id: string; name: string; channels: Channel[] }>();
    for (const ch of projectChannels) {
      const pid = ch.project_id!;
      if (!byId.has(pid)) {
        const proj = projects.find((p) => p.id === pid);
        byId.set(pid, { id: pid, name: proj ? proj.name : pid, channels: [] });
      }
      byId.get(pid)!.channels.push(ch);
    }
    return Array.from(byId.values());
  })();

  /* ---------------------------------------------------------------- */
  /*  Sections definition (shared between mobile + desktop lists)     */
  /* ---------------------------------------------------------------- */

  // Agent DMs are consolidated into a single "Agents-DMs" group; their
  // live/working/idle state is conveyed by a per-channel presence dot
  // (computed above from registry status + thinking events) rather than
  // by splitting them across separate lifecycle sections. Plain user DMs
  // and a2a channels stay under nonAgent ("Direct Messages"). Topic and
  // group channels are merged into one "Channels" group.
  const SECTIONS = [
    { label: "Channels", icon: <Hash size={13} />, items: [...grouped.topic, ...grouped.group] },
    { label: "Agents-DMs", icon: <Bot size={13} />, items: [...dmSections.live, ...dmSections.suspended, ...dmSections.archived] },
    { label: "Direct Messages", icon: <AtSign size={13} />, items: dmSections.nonAgent },
    ...(grouped["dm-remote"].length > 0
      ? [{ label: "Remote", icon: <Globe size={13} />, items: grouped["dm-remote"] }]
      : []),
  ].filter((s) => s.items.length > 0 || s.label === "Channels");

  const allEmpty =
    channelsLoaded &&
    SECTIONS.every((s) => s.items.length === 0) &&
    archivedChannels.length === 0 &&
    projectGroups.length === 0;

  /* ------------------------------------------------------------------ */
  /*  Agent presence map for sidebar dots (live/working/idle)           */
  /* ------------------------------------------------------------------ */
  // Working slugs come from live WS thinking events on bound channels.
  const workingSlugs = new Set(typingAgents.map((a) => a.slug));
  const agentPresence = buildAgentPresence(
    dmSections,
    // Bound channels from all three buckets: standalone-mode project
    // channels are excluded from `grouped`, so include them explicitly or
    // a working bound project channel renders no dot.
    collectBoundChannels(grouped, projectGroups),
    workingSlugs,
  );

  /* ---------------------------------------------------------------- */
  /*  Channel list — iOS 26 grouped on mobile, flat sidebar on desktop */
  /* ---------------------------------------------------------------- */

  const channelListUI = (
    <ChannelSidebar
      isMobile={isMobile}
      wsStatus={wsStatus}
      allEmpty={allEmpty}
      emptyNote={
        firstChat.waiting
          ? { title: "Setting up your assistant", detail: "Your first chat opens here when it's ready.", tone: "busy" }
          : firstChat.failure
            ? { title: "Your assistant isn't ready", detail: `${firstChat.failure} You can check on it, or try again, in the Agents app.`, tone: "error" }
            : undefined
      }
      sections={SECTIONS}
      collapsedSections={collapsedSections}
      onToggleSection={toggleSection}
      visibleInSection={visibleInSection}
      selectedChannel={selectedChannel}
      onSelectChannel={handleSelectChannel}
      unread={unread}
      mentions={mentions}
      nowMs={nowMs}
      liveAgents={liveAgents}
      archivedAgents={archivedAgents}
      agentRosterReady={agentRosterReady}
      archivedChannels={archivedChannels}
      archivedExpanded={archivedExpanded}
      onToggleArchived={() => setArchivedExpanded((v) => !v)}
      scope={scope}
      projectGroups={projectGroups}
      projectsExpanded={projectsExpanded}
      onToggleProjects={() => setProjectsExpanded((v) => !v)}
      projectChannelExpanded={projectChannelExpanded}
      onToggleProjectChannel={(projectId) =>
        setProjectChannelExpanded((prev) => ({ ...prev, [projectId]: !(prev[projectId] !== false) }))
      }
      onOpenAgentsApp={openAgentsApp}
      onRestoreArchivedChannel={handleRestoreArchivedChannel}
      onDeleteArchivedChannel={handleDeleteArchivedChannel}
      bus={bus}
      busSelected={busSelected}
      onSelectBusChannel={selectBusChannel}
      formatRelativeTime={relativeTime}
      agentPresence={agentPresence}
    />
  );

  /* ---------------------------------------------------------------- */
  /*  Message area                                                     */
  /* ---------------------------------------------------------------- */

  const mobileParty = describeChannelParty(currentChannel, liveAgents, "kind", archivedAgents);

  const messageAreaUI = busSelected ? (
    <A2aBusMessageView channel={busSelected} />
  ) : (
    <div
      className="relative flex-1 flex flex-col min-w-0 h-full"
      style={
        isMobile
          ? {
              // Subtle deep-slate wash with a hint of teal at the top. Built on
              // the theme base token so text contrast is unchanged.
              backgroundColor: "var(--color-shell-bg)",
              backgroundImage:
                "radial-gradient(120% 55% at 50% 0%, rgba(45, 212, 191, 0.09), transparent 70%)",
            }
          : undefined
      }
    >
      {isMobile && selectedChannel && (
        <header
          className="shrink-0 flex items-center gap-3 px-[10px] pb-2"
          style={{ paddingTop: "max(env(safe-area-inset-top), 8px)" }}
        >
          <button
            type="button"
            onClick={() => { backedOutRef.current = true; setSelectedChannel(null); setBusSelected(null); }}
            aria-label="Back to chats"
            className="h-10 w-10 shrink-0 rounded-xl flex items-center justify-center border border-shell-border bg-shell-surface backdrop-blur-xl text-shell-text active:opacity-60"
          >
            <ChevronLeft size={22} strokeWidth={2.25} aria-hidden="true" />
          </button>
          <div className="min-w-0 flex-1">
            <h1 className="text-[16px] font-semibold leading-tight truncate text-shell-text">
              {mobileParty.title || currentChannel?.name || ""}
            </h1>
            {(mobileParty.kind === "group" || mobileParty.kind === "agent") && mobileParty.subtitle && (
              <div className="text-[12px] leading-tight truncate text-shell-text-tertiary">
                {mobileParty.subtitle}
              </div>
            )}
          </div>
          {dmAgentSlug && (
            <AgentActions
              agentSlug={dmAgentSlug}
              shortcuts={agentShortcuts}
              desktopStatus={desktopStatus}
              isMobile
            />
          )}
        </header>
      )}
      {selectedChannel && dmAgentSlug && (
        <AgentSessionControls
          slug={dmAgentSlug}
          conversations={agentConversations}
          currentChannelId={selectedChannel}
          onSelect={handleSelectChannel}
          onNewChat={handleNewConversation}
          creating={creatingConversation}
        />
      )}
      {selectedChannel && !atBottom && (
        <button
          type="button"
          onClick={scrollToLatest}
          aria-label="Jump to latest"
          className="absolute right-4 bottom-24 z-20 flex items-center gap-1.5 px-3 h-9 rounded-full bg-shell-surface-active border border-shell-border-strong text-shell-text/80 hover:text-shell-text shadow-lg hover:bg-shell-surface-hover backdrop-blur-xl transition-colors"
        >
          <ChevronDown size={16} aria-hidden="true" />
          {newCount > 0 && <span className="text-[11px] font-semibold">{newCount} new</span>}
        </button>
      )}
      {!selectedChannel ? (
        /* empty state: nothing selected yet */
        <div className="flex-1 flex items-center justify-center text-shell-text-tertiary">
          <div className="text-center px-6">
            <MessageCircle size={48} className="mx-auto mb-3 opacity-30" />
            <p className="text-sm mb-3" role={firstChat.waiting ? "status" : firstChat.failure ? "alert" : undefined}>
              {firstChat.waiting
                ? "Setting up your assistant. Your first chat opens here when it's ready."
                : firstChat.failure
                  ? `${firstChat.failure} You can check on it, or try again, in the Agents app.`
                  : "Pick a channel or start a DM"}
            </p>
            <div className="flex items-center gap-2">
              <Button variant="outline" size="sm" onClick={() => setShowCreate(true)}>
                New channel
              </Button>
              <Button variant="ghost" size="sm" onClick={() => setShowConnectWizard(true)}>
                <Play size={14} className="mr-1" aria-hidden="true" />
                Connect session
              </Button>
            </div>
          </div>
        </div>
      ) : (
        <>
          <MessageList
            ref={messageListHandleRef}
            messages={messages}
            fetchedChannel={fetchedChannel}
            channel={currentChannel}
            selectedChannel={selectedChannel}
            isMobile={isMobile}
            keyboardInset={keyboardInset}
            nowMs={nowMs}
            liveAgents={liveAgents}
            archivedAgents={archivedAgents}
            currentUserId={currentUserId}
            currentUserDisplayName={currentUserDisplayName}
            pinnedMessages={pinnedMessages}
            pinnedPopoverOpen={pinnedPopoverOpen}
            onTogglePinnedPopover={() => setPinnedPopoverOpen((o) => !o)}
            editingMessageId={editingMessageId}
            onCancelEdit={() => { setEditingMessageId(null); setEditError(null); }}
            onSaveEdit={handleSaveEdit}
            editError={editError}
            onEditAgentReply={(id) => { setEditingMessageId(id); setEditError(null); setShowEmoji(null); }}
            onToggleReaction={toggleReaction}
            showEmoji={showEmoji}
            onShowEmoji={setShowEmoji}
            hoveredMessageId={hoveredMessageId}
            onHoverMessage={setHoveredMessageId}
            onReplyInThread={handleOpenThreadFor}
            onOverflow={(e, messageId) => { e.preventDefault(); setOverflowMenu({ messageId, x: e.clientX, y: e.clientY }); }}
            onOpenThread={handleOpenThreadFor}
            onApprovePinRequest={handlePinRequest}
            onViewCanvas={setViewingCanvas}
            newDividerAtId={newDividerAtId}
            atBottom={atBottom}
            newCount={newCount}
            onScrollToLatest={scrollToLatest}
            onScroll={handleScroll}
            dropTarget={{
              isOver: shellFileDropTarget.isOver,
              isValidTarget: shellFileDropTarget.isValidTarget,
              handlers: {
                onDragEnter: shellFileDropTarget.dropHandlers.onDragEnter,
                onDragOver: (e: React.DragEvent) => {
                  shellFileDropTarget.dropHandlers.onDragOver(e);
                  if (!e.defaultPrevented) e.preventDefault();
                },
                onDragLeave: shellFileDropTarget.dropHandlers.onDragLeave,
                onDrop: (e: React.DragEvent) => {
                  if (e.dataTransfer.files && e.dataTransfer.files.length > 0) {
                    e.preventDefault();
                    for (const f of Array.from(e.dataTransfer.files)) {
                      const id = Math.random().toString(36).slice(2);
                      setPendingAttachments((p) => [...p, { id, filename: f.name, size: f.size, uploading: true, file: f }]);
                      uploadDiskFile(f, selectedChannel ?? undefined)
                        .then((rec) => setPendingAttachments((p) => p.map((x) => x.id === id ? { ...x, record: rec, uploading: false } : x)))
                        .catch((err) => setPendingAttachments((p) => p.map((x) => x.id === id ? { ...x, uploading: false, error: (err as Error).message } : x)));
                    }
                    return;
                  }
                  shellFileDropTarget.dropHandlers.onDrop(e);
                },
              },
            }}
            showAllThreads={showAllThreads}
            onToggleAllThreads={() => {
              if (showAllThreads) { setShowAllThreads(false); }
              else { closeThread(); setShowSettings(false); setShowSearch(false); setShowAllThreads(true); }
            }}
            showSearch={showSearch}
            onToggleSearch={() => {
              if (showSearch) { setShowSearch(false); }
              else { closeThread(); setShowSettings(false); setShowAllThreads(false); setShowSearch(true); }
            }}
            onOpenSettings={handleOpenSettings}
            typingHumans={typingHumans}
            typingAgents={typingAgents}
            receipts={receipts}
            hideHeader={isMobile}
          />

          {/* #1741: stall banner — surfaces only when a response is abnormally
              slow or has gone quiet, so a stalled generation no longer looks
              like a frozen window. */}
{stallInfo && (
            <div
              role="status"
              className={`mx-4 mb-2 px-3 py-2 rounded-lg border text-[12px] flex items-center gap-2 shrink-0 ${
                stallInfo.stalled
                  ? "bg-amber-500/10 border-amber-500/25 text-amber-300/90"
                  : "bg-shell-surface border-shell-border text-shell-text-secondary"
              }`}
            >
              {stallInfo.stalled ? (
                <AlertTriangle size={13} aria-hidden="true" className="shrink-0" />
              ) : (
                <Loader2 size={13} aria-hidden="true" className="shrink-0 animate-spin" />
              )}
              {stallInfo.stalled ? (
                <span className="flex-1">
                  No response from {stallInfo.agent} for {stallInfo.seconds}s. The model may be
                  stalled.{" "}
                  <button
                    type="button"
                    onClick={() => {
                      const a = getApp("dashboard");
                      if (a) openWindow("dashboard", a.defaultSize);
                    }}
                    className="underline underline-offset-2 hover:text-amber-200"
                  >
                    Open Activity to restart the AI services
                  </button>
                  .
                </span>
              ) : (
                <span className="flex-1">
                  {stallInfo.agent} is taking longer than usual… ({stallInfo.seconds}s)
                </span>
              )}
            </div>
          )}

          {/* archived banner */}
          {isCurrentArchived && (
            <div className="mx-4 mb-2 px-3 py-2 rounded-lg bg-amber-500/10 border border-amber-500/20 text-[12px] text-amber-400/80 flex items-center gap-2 shrink-0" role="status">
              <Archive size={13} aria-hidden="true" />
              This chat is archived. The agent is no longer active.
            </div>
          )}

          {/* prefill banner */}
          {prefillBanner && (
            <div
              className="mx-4 mb-1 px-3 py-2 rounded-lg bg-accent-soft border border-accent-line text-[12px] text-accent-strong flex items-center gap-2 shrink-0"
              role="status"
              aria-label={`Composer prefilled from prompt: ${prefillBanner.promptName}`}
            >
              <span className="flex-1 truncate">
                Prefilled from: {prefillBanner.promptName}
                {prefillBanner.agentName ? ` for ${prefillBanner.agentName}` : ""} — edit and send
              </span>
              <button
                onClick={() => {
                  setPrefillBanner(null);
                  setInput("");
                }}
className="shrink-0 p-0.5 rounded hover:bg-shell-surface-active transition-colors"
                aria-label="Dismiss prefill"
              >
                <X size={12} aria-hidden="true" />
              </button>
            </div>
          )}

          {/* send error */}
          {sendError && (
            <div role="alert" className="text-xs text-red-300 bg-red-500/10 border border-red-500/30 rounded px-3 py-1 mx-4">
              {sendError}
            </div>
          )}

          {/* A2A channel note */}
          {currentChannel?.settings?.kind === "a2a" && messages.length === 0 && (
            <div
              role="note"
              style={{
                padding: "10px 14px",
                fontSize: 12,
                color: "var(--color-shell-text-secondary)",
                background: "var(--color-accent-soft)",
                border: "1px solid var(--color-accent-line)",
                borderRadius: 12,
                margin: "8px 12px",
              }}
            >
              Agents coordinate here. Mention <code>@&lt;slug&gt;</code> to hand off a task to another agent.
            </div>
          )}

          {firstChat.channelId !== undefined
            && selectedChannel === firstChat.channelId
            && fetchedChannel === selectedChannel
            && messages.length === 0
            && !input && (
            <SuggestedPrompts
              prompts={suggestedPrompts ?? []}
              onPick={(p) => {
                setInput(p);
                setTimeout(() => inputRef.current?.focus(), 0);
              }}
            />
          )}

          <MessageInput
            value={input}
            onChange={(v) => !isCurrentArchived && handleInputChange(v)}
            onSend={sendMessage}
            channel={currentChannel}
            isArchived={isCurrentArchived}
            isMobile={isMobile}
            keyboardInset={keyboardInset}
            slashCommands={slashCommands}
            showSlash={showSlash}
            slashQuery={slashQuery}
            slashAgent={slashAgent}
            mention={mention}
            mentionCandidates={mentionCandidates}
            mentionSel={mentionSel}
            onMentionSelChange={setMentionSel}
            onInsertMention={insertMention}
            onDismissMention={() => setMention(null)}
            token={token}
            tokenCandidates={tokenCandidates}
            tokenSel={tokenSel}
            onTokenSelChange={setTokenSel}
            onTokenPick={insertToken}
            onTokenDismiss={() => setToken(null)}
            pendingAttachments={pendingAttachments}
            onRemoveAttachment={(id) => setPendingAttachments((p) => p.filter((x) => x.id !== id))}
            onRetryAttachment={(id) => {
              const entry = pendingAttachments.find((x) => x.id === id);
              if (!entry) return;
              if (!entry.file) {
                setPendingAttachments((p) => p.map((x) => x.id === id ? { ...x, error: "Can't retry, remove and re-add" } : x));
                return;
              }
              if ((entry.retries ?? 0) >= 3) return;
              setPendingAttachments((p) => p.map((x) => x.id === id ? { ...x, retries: (x.retries ?? 0) + 1 } : x));
              uploadFileAttachment(id, entry.file);
            }}
            onFileUpload={handleFileUpload}
            onEditLast={handleEditLast}
            liveAgents={liveAgents}
            archivedAgents={archivedAgents}
            onOpenSettings={handleOpenSettings}
            onToggleAllThreads={() => {
              if (showAllThreads) { setShowAllThreads(false); }
              else { closeThread(); setShowSettings(false); setShowSearch(false); setShowAllThreads(true); }
            }}
            onToggleSearch={() => {
              if (showSearch) { setShowSearch(false); }
              else { closeThread(); setShowSettings(false); setShowAllThreads(false); setShowSearch(true); }
            }}
            pinnedCount={pinnedMessages.length}
            onTogglePinned={() => setPinnedPopoverOpen((o) => !o)}
            onSlashPick={(slug, cmd) => setInput(`@${slug} /${cmd} `)}
            onSlashClose={() => {}}
            onPaste={(e) => {
              if (!e.clipboardData) return;
              const files = Array.from(e.clipboardData.files).filter((f) => f.type.startsWith("image/"));
              if (files.length === 0) return;
              e.preventDefault();
              for (const f of files) {
                const id = Math.random().toString(36).slice(2);
                setPendingAttachments((p) => [...p, { id, filename: f.name || "pasted.png", size: f.size, uploading: true, file: f }]);
                uploadDiskFile(f, selectedChannel ?? undefined)
                  .then((rec) => setPendingAttachments((p) => p.map((x) => x.id === id ? { ...x, record: rec, uploading: false } : x)))
                  .catch((err) => setPendingAttachments((p) => p.map((x) => x.id === id ? { ...x, uploading: false, error: (err as Error).message } : x)));
              }
            }}
          />
        </>
      )}
    </div>
  );

  /* ---------------------------------------------------------------- */
  /*  Render                                                           */
  /* ---------------------------------------------------------------- */

  return (
    <div className="relative flex flex-col h-full bg-shell-base text-shell-text overflow-hidden">
      {/* Toolbar — hidden on mobile when a channel is selected */}
      <MobileMessagesToolbar
        isMobile={isMobile}
        hasSelectedChannel={selectedChannel !== null}
        title={title}
        onNewChannel={() => setShowCreate(true)}
        onToggleCompare={compare.toggle}
        compareActive={compare.active}
      />
      {compare.active ? (
        <div className="flex-1 min-h-0">
          <CompareView panes={compare.panes} send={compare.send} agents={compare.agents} phone={isMobile} onPanesChange={compare.setPanes} />
        </div>
      ) : (
      <div className="flex-1 min-h-0 overflow-hidden">
        <MobileSplitView
          selectedId={selectedChannel ?? busSelected}
          onBack={() => { backedOutRef.current = true; setSelectedChannel(null); setBusSelected(null); }}
          listTitle="Messages"
          // On mobile the in-pane channel header already shows the channel name
          // (and its toolbar), so suppressing the nav title removes the doubled
          // name and the dead space it took up. Desktop keeps it.
          detailTitle={isMobile ? undefined : (busSelected ?? currentChannel?.name)}
          detailActions={
            !isMobile && dmAgentSlug ? (
              <AgentActions
                agentSlug={dmAgentSlug}
                shortcuts={agentShortcuts}
                desktopStatus={desktopStatus}
              />
            ) : undefined
          }
          listWidth={240}
          hideDetailNav={isMobile && selectedChannel !== null && busSelected === null}
          list={channelListUI}
          detail={messageAreaUI}
        />
      </div>
      )}

      {/* ---- Message Overflow Menu ---- */}
      {overflowMenu && (() => {
        const msg = messages.find((m) => m.id === overflowMenu.messageId);
        if (!msg) return null;
        const menu = (
          <MessageOverflowMenu
            isOwn={msg.author_id === currentUserId}
            isHuman={true} /* desktop UI viewer is always human */
            isPinned={pinnedMessages.some((p) => p.id === msg.id)}
            onEdit={() => handleEdit(msg.id)}
            onDelete={() => handleDelete(msg.id)}
            onCopyLink={() => handleCopyLink(msg.id)}
            onCopyText={() => handleCopyText(msg.id)}
            onPin={() => handlePin(msg)}
            onMarkUnread={() => handleMarkUnread(msg.id)} onFork={() => handleFork(msg.id)}
            onClose={() => setOverflowMenu(null)}
          />
        );
        if (isMobile) {
          return (
            <BottomSheet open={true} onClose={() => setOverflowMenu(null)}>
              {menu}
            </BottomSheet>
          );
        }
        return (
          <>
            <div className="fixed inset-0 z-40" onClick={() => setOverflowMenu(null)} />
            <div className="fixed z-50" style={{ top: overflowMenu.y, left: overflowMenu.x }}>
              {menu}
            </div>
          </>
        );
      })()}

      {/* ---- Channel Settings Panel ---- */}
      {showSettings && currentChannel && (
        <ChannelSettingsPanel
          channel={{
            id: currentChannel.id,
            name: currentChannel.name,
            type: currentChannel.type,
            topic: currentChannel.topic ?? currentChannel.description ?? "",
            members: currentChannel.members ?? [],
            settings: currentChannel.settings ?? {},
            notification_level: (notificationLevels[currentChannel.id] as never) ?? undefined,
          }}
          knownAgents={liveAgents.map((a) => ({ name: a.name }))}
          onClose={() => setShowSettings(false)}
          onChanged={() => { void fetchChannels(); }}
        />
      )}

      {/* ---- Thread Panel ---- */}
      {openThread && (
        <ThreadPanel
          channelId={openThread.channelId}
          parentId={openThread.parentId}
          onClose={closeThread}
          isFullscreen={isMobile}
          liveReplies={threadLiveReplies}
          authorCtx={{ currentUserId, currentUserDisplayName }}
          onMarkSeen={handleMarkSeen}
          onSend={async (content, attachments) => {
            const r = await fetch("/api/chat/messages", {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({
                channel_id: openThread.channelId,
                author_id: "user",
                author_type: "user",
                content,
                content_type: "text",
                thread_id: openThread.parentId,
                attachments,
              }),
            });
            if (!r.ok) {
              const body = await r.json().catch(() => ({}));
              throw new Error((body as { error?: string }).error || `HTTP ${r.status}`);
            }
          }}
        />
      )}

      {/* ---- All Threads Panel ---- */}
      {showAllThreads && selectedChannel && !openThread && !showSettings && !showSearch && (
        <AllThreadsList
          channelId={selectedChannel}
          onClose={() => setShowAllThreads(false)}
          onJumpToThread={(parentId) => {
            setShowAllThreads(false);
            openThreadFor(selectedChannel, parentId);
          }}
          authorCtx={{ currentUserId, currentUserDisplayName }}
        />
      )}

      {/* ---- Search Panel ---- */}
      {showSearch && !openThread && !showSettings && !showAllThreads && (
        <SearchPanel
          onJump={(channelId, messageId) => {
            setShowSearch(false);
            if (channelId !== selectedChannel) {
              // Switching channel triggers fetchMessages; the scroll happens
              // once the new messages render (the rAF retry below waits for it).
              handleSelectChannel(channelId);
            }
            // Poll across a few frames so a slow channel switch/render still
            // lands instead of relying on a single fixed delay. If the target
            // is not in the first 50 loaded messages it never appears, so the
            // jump silently no-ops (search hits are not paginated here).
            let attempts = 0;
            const tryScroll = () => {
              const el = document.querySelector(`[data-message-id="${messageId}"]`) as HTMLElement | null;
              if (el) {
                el.scrollIntoView({ behavior: "smooth", block: "center" });
                el.classList.add("data-highlight");
                setTimeout(() => el.classList.remove("data-highlight"), 2000);
                return;
              }
              if (attempts++ < 40) requestAnimationFrame(tryScroll);
            };
            requestAnimationFrame(tryScroll);
          }}
          onClose={() => setShowSearch(false)}
          channels={allChannels.map((c) => ({ id: c.id, name: c.name }))}
          authorCtx={{ currentUserId, currentUserDisplayName }}
        />
      )}

      {/* ---- Quick channel switcher (Cmd/Ctrl+K) ---- */}
      {showSwitcher && (
        <ChannelSwitcher
          channels={channels.map((c) => ({ id: c.id, name: c.name }))}
          onSelect={handleSelectChannel}
          onClose={() => setShowSwitcher(false)}
        />
      )}

      {/* ---- Agent Context Menu ---- */}
      {contextMenu && (
        <AgentContextMenu
          slug={contextMenu.slug}
          channelId={selectedChannel ?? undefined}
          channelType={currentChannel?.type}
          isMuted={currentChannel?.settings?.muted?.includes(contextMenu.slug) ?? false}
          x={contextMenu.x}
          y={contextMenu.y}
          onClose={() => setContextMenu(null)}
          onDm={async (slug) => {
            const existing = channels.find((ch) =>
              ch.type === "dm"
              && (ch.members || []).length === 2
              && (ch.members || []).includes("user")
              && (ch.members || []).includes(slug)
            );
            if (existing) {
              handleSelectChannel(existing.id);
            } else {
              const r = await fetch("/api/chat/channels", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({
                  name: slug, type: "dm",
                  members: ["user", slug],
                  description: "",
                  topic: "",
                }),
              });
              if (r.ok) {
                const created = await r.json();
                await fetchChannels();
                handleSelectChannel(created.id);
              }
            }
            setContextMenu(null);
          }}
          onViewInfo={(slug) => {
            const agent = liveAgents.find((a) => a.name === slug);
            if (agent) {
              setAgentInfoPopover({
                slug,
                framework: agent.framework || "unknown",
                model: agent.model || "unknown",
                status: agent.status || "unknown",
                x: contextMenu.x,
                y: contextMenu.y,
              });
            }
            setContextMenu(null);
          }}
          onJumpToSettings={(slug) => {
            window.dispatchEvent(new CustomEvent("taos:open-agent", { detail: { slug } }));
            setContextMenu(null);
          }}
        />
      )}

      {/* ---- Agent Info Popover ---- */}
      {agentInfoPopover && (
        <div
          role="dialog"
          aria-label={`Agent info for @${agentInfoPopover.slug}`}
          className="fixed z-50 bg-shell-surface border border-shell-border rounded-lg shadow-xl p-3 text-xs min-w-[200px]"
          style={{ top: agentInfoPopover.y, left: agentInfoPopover.x }}
          onMouseLeave={() => setAgentInfoPopover(null)}
        >
          <div className="font-semibold text-sm mb-1">@{agentInfoPopover.slug}</div>
          <div className="opacity-70">Framework: {agentInfoPopover.framework}</div>
          <div className="opacity-70">Model: {agentInfoPopover.model}</div>
          <div className="opacity-70">Status: {agentInfoPopover.status}</div>
        </div>
      )}

      {/* ---- Canvas Viewer ---- */}
      {viewingCanvas && (
        <div
          className="fixed inset-0 z-[10002] flex items-center justify-center bg-shell-scrim backdrop-blur-sm"
          onClick={() => setViewingCanvas(null)}
          role="dialog"
          aria-modal="true"
          aria-label="Canvas viewer"
        >
          <div
            className="w-[90vw] h-[85vh] max-w-5xl rounded-xl border border-shell-border overflow-hidden bg-shell-bg flex flex-col"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-center justify-between px-4 py-2 border-b border-shell-border shrink-0">
              <div className="flex items-center gap-2 text-sm text-shell-text">
                <PanelRight size={14} />
                <span>{viewingCanvas.title ?? "Canvas"}</span>
              </div>
              <Button
                variant="ghost"
                size="icon"
                onClick={() => setViewingCanvas(null)}
                className="h-7 w-7"
                aria-label="Close canvas viewer"
              >
                <X size={14} />
              </Button>
            </div>
            <iframe
              src={viewingCanvas.url}
              className="flex-1 w-full border-none bg-white" // palette-ok: canvas iframe document background is legitimately white
              title="Canvas"
            />
          </div>
        </div>
      )}

      {/* ---- Create Channel — bottom sheet on mobile, centred modal on desktop ---- */}
      {showCreate && (
        isMobile ? (
          <div
            className="fixed inset-0 z-50"
            onClick={() => setShowCreate(false)}
            role="dialog"
            aria-modal="true"
            aria-label="New channel"
          >
            <div
              className="absolute bottom-0 left-0 right-0 bg-shell-bg border-t border-shell-border rounded-t-2xl p-4 space-y-3"
              onClick={(e) => e.stopPropagation()}
            >
              <div className="flex items-center justify-between mb-1">
                <span className="text-sm font-semibold">New Channel</span>
                <Button variant="ghost" size="icon" onClick={() => setShowCreate(false)} className="h-7 w-7" aria-label="Close">
                  <X size={15} />
                </Button>
              </div>
              <div className="space-y-1">
                <Label htmlFor="new-channel-name-mobile" className="block uppercase tracking-wider">Name</Label>
                <Input
                  id="new-channel-name-mobile"
                  value={newChannel.name}
                  onChange={(e) => setNewChannel((s) => ({ ...s, name: e.target.value }))}
                  placeholder="general"
                  aria-label="Channel name"
                />
              </div>
              <div className="space-y-1">
                <Label htmlFor="new-channel-type-mobile" className="block uppercase tracking-wider">Type</Label>
                <select
                  id="new-channel-type-mobile"
                  value={newChannel.type}
                  onChange={(e) => setNewChannel((s) => ({ ...s, type: e.target.value as "topic" | "group" }))}
                  className="w-full bg-shell-subtle border border-shell-border rounded-lg px-3 py-2 text-sm text-shell-text outline-none focus:border-accent-line"
                  aria-label="Channel type"
                >
                  <option value="topic">Topic</option>
                  <option value="group">Group</option>
                </select>
              </div>
              <div className="space-y-1">
                <Label htmlFor="new-channel-topic-mobile" className="block uppercase tracking-wider">Topic</Label>
                <Input
                  id="new-channel-topic-mobile"
                  value={newChannel.topic}
                  onChange={(e) => setNewChannel((s) => ({ ...s, topic: e.target.value }))}
                  placeholder="What's this channel about?"
                  aria-label="Channel topic"
                />
              </div>
              <Button onClick={createChannel} disabled={!newChannel.name.trim()} className="w-full">
                Create Channel
              </Button>
            </div>
          </div>
        ) : (
          <div className="absolute inset-0 bg-shell-scrim flex items-center justify-center z-50 p-4">
            <Card className="w-full max-w-[380px] max-h-full flex flex-col shadow-2xl bg-shell-bg">
              <CardHeader className="flex flex-row items-center justify-between gap-2 p-0 px-4 py-3 border-b border-shell-border">
                <CardTitle className="text-sm font-medium">New Channel</CardTitle>
                <Button
                  variant="ghost"
                  size="icon"
                  onClick={() => setShowCreate(false)}
                  className="h-7 w-7"
                  aria-label="Close"
                >
                  <X size={15} />
                </Button>
              </CardHeader>
              <CardContent className="p-4 pt-4 space-y-3">
                <div className="space-y-1">
                  <Label htmlFor="new-channel-name" className="block uppercase tracking-wider">Name</Label>
                  <Input
                    id="new-channel-name"
                    value={newChannel.name}
                    onChange={(e) => setNewChannel((s) => ({ ...s, name: e.target.value }))}
                    placeholder="general"
                    aria-label="Channel name"
                  />
                </div>
                <div className="space-y-1">
                  <Label htmlFor="new-channel-type" className="block uppercase tracking-wider">Type</Label>
                  <select
                    id="new-channel-type"
                    value={newChannel.type}
                    onChange={(e) => setNewChannel((s) => ({ ...s, type: e.target.value as "topic" | "group" }))}
                    className="w-full bg-shell-subtle border border-shell-border rounded-lg px-3 py-2 text-sm text-shell-text outline-none focus:border-accent-line"
                    aria-label="Channel type"
                  >
                    <option value="topic">Topic</option>
                    <option value="group">Group</option>
                  </select>
                </div>
                <div className="space-y-1">
                  <Label htmlFor="new-channel-topic" className="block uppercase tracking-wider">Topic</Label>
                  <Input
                    id="new-channel-topic"
                    value={newChannel.topic}
                    onChange={(e) => setNewChannel((s) => ({ ...s, topic: e.target.value }))}
                    placeholder="What's this channel about?"
                    aria-label="Channel topic"
                  />
                </div>
                <Button
                  onClick={createChannel}
                  disabled={!newChannel.name.trim()}
                  className="w-full"
                >
                  Create Channel
                </Button>
              </CardContent>
            </Card>
          </div>
        )
      )}

      {/* ---- Connect Session Wizard ---- */}
      <ConnectWizard open={showConnectWizard} onClose={() => setShowConnectWizard(false)} />
    </div>
  );
}
