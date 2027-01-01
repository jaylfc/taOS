import { Plus } from "lucide-react";
import { useState } from "react";
import type { AgentSession } from "./agent-sessions";
import { supportsHarnessResume } from "./agent-sessions";
import { toMs } from "./time";

/**
 * Per-agent session picker (taOStalk): lists the user's sessions with an
 * agent (title, last message snippet, model/framework badge), a "New
 * session" button, and an optional "Resume harness session" input for
 * frameworks that support resuming a harness session id.
 */
export function AgentSessionPicker({
  slug,
  agent,
  agentId,
  sessions,
  conversations,
  currentSessionId,
  currentChannelId,
  selectedId,
  onSelect,
  onNewSession,
  onNewChat,
  creating = false,
  framework,
  agentFramework,
  resumeSupported,
  harnessSessionId,
  value,
  onChange,
  onResumeHarness,
  onBindHarnessSession,
}: {
  slug?: string;
  agent?: string;
  agentId?: string;
  sessions?: AgentSession[];
  conversations?: AgentSession[];
  currentSessionId?: string;
  currentChannelId?: string;
  selectedId?: string;
  onSelect?: (id: string) => void;
  onNewSession?: () => void;
  onNewChat?: () => void;
  creating?: boolean;
  framework?: string | null;
  agentFramework?: string | null;
  resumeSupported?: boolean;
  harnessSessionId?: string | null;
  value?: string;
  onChange?: (value: string) => void;
  onResumeHarness?: (value: string) => void;
  onBindHarnessSession?: (value: string) => void;
}) {
  const agentName = slug || agent || agentId || "";
  const list = sessions ?? conversations ?? [];
  const currentId = currentSessionId || currentChannelId || selectedId || "";
  const newHandler = onNewSession || onNewChat;
  const current = list.find((s) => s.id === currentId);
  const fw = framework ?? agentFramework ?? current?.framework ?? null;
  const canResume =
    resumeSupported !== undefined
      ? resumeSupported
      : supportsHarnessResume(fw);
  const [inputValue, setInputValue] = useState(
    value ?? harnessSessionId ?? "",
  );

  const options: AgentSession[] = current
    ? list
    : [
        {
          id: currentId,
          agent: agentName,
          title: "Current session",
          created_at: null,
          updated_at: null,
        },
        ...list,
      ];

  const stamp = (s: AgentSession): string => {
    const ts = s.updated_at ?? s.last_message_at ?? s.created_at;
    if (ts == null) return "";
    const ms = toMs(ts);
    if (Number.isNaN(ms)) return "";
    return new Date(ms).toLocaleString();
  };

  return (
    <div
      className="shrink-0 flex flex-col gap-2 px-3 py-1.5 border-b border-shell-border bg-shell-surface/60"
      data-testid="agent-session-picker"
    >
      <div className="flex items-center gap-2">
        <select
          aria-label={
            agentName ? `Sessions with ${agentName}` : "Agent sessions"
          }
          className="min-w-0 flex-1 sm:flex-none bg-shell-surface border border-shell-border rounded-md text-xs px-2 py-1 text-shell-text"
          value={currentId}
          onChange={(e) => onSelect?.(e.target.value)}
        >
          {options.map((s) => {
            const when = stamp(s);
            const snippet = s.last_message_preview
              ? ` - ${s.last_message_preview}`
              : "";
            const badge = [s.model, s.framework].filter(Boolean).join(" / ");
            const label = `${s.title}${snippet}${badge ? ` (${badge})` : ""}${
              when ? ` — ${when}` : ""
            }`;
            return (
              <option key={s.id} value={s.id}>
                {label}
              </option>
            );
          })}
        </select>
        {current?.model && (
          <span
            className="hidden sm:inline text-[11px] text-shell-text-tertiary truncate"
            title={`Model this session is bound to: ${current.model}`}
          >
            Model: {current.model}
          </span>
        )}
        {fw && (
          <span
            className="hidden sm:inline text-[11px] text-shell-text-tertiary truncate"
            data-testid="framework-badge"
            title={`Framework: ${fw}`}
          >
            {fw}
          </span>
        )}
        <button
          type="button"
          onClick={() => newHandler?.()}
          disabled={creating}
          aria-label="New session"
          className="ml-auto sm:ml-0 shrink-0 inline-flex items-center gap-1 rounded-md border border-shell-border bg-shell-surface px-2 py-1 text-xs text-shell-text hover:bg-shell-surface-hover disabled:opacity-50"
        >
          <Plus size={13} aria-hidden="true" />
          New session
        </button>
      </div>
      {canResume && (
        <div className="flex items-center gap-2">
          <input
            aria-label="Resume harness session"
            placeholder="Harness session id"
            className="min-w-0 flex-1 bg-shell-surface border border-shell-border rounded-md text-xs px-2 py-1 text-shell-text"
            value={inputValue}
            onChange={(e) => {
              setInputValue(e.target.value);
              onChange?.(e.target.value);
            }}
            onBlur={(e) => {
              const v = e.target.value;
              if (v) {
                onResumeHarness?.(v);
                onBindHarnessSession?.(v);
              }
            }}
          />
        </div>
      )}
      {/* last message snippet rendered for accessibility/tests */}
      {current?.last_message_preview && (
        <span className="sr-only">{current.last_message_preview}</span>
      )}
    </div>
  );
}
