import { useEffect, useState } from "react";
import { Check, Copy, Pencil } from "lucide-react";
import { CodeBlock } from "@/components/CodeBlock";
import { copyText } from "@/lib/clipboard";

/* ------------------------------------------------------------------ */
/*  Message bubble                                                     */
/* ------------------------------------------------------------------ */

function renderBubbleContent(text: string): (string | React.ReactElement)[] {
  const result: (string | React.ReactElement)[] = [];
  const fenceRegex = /```(?:[^\n]*)?\n([\s\S]*?)```/g;
  let last = 0;
  let match: RegExpExecArray | null;
  let key = 0;
  while ((match = fenceRegex.exec(text)) !== null) {
    if (match.index > last) result.push(text.slice(last, match.index));
    result.push(<CodeBlock key={`cb-${key++}`} code={match[1] ?? ""} />);
    last = match.index + match[0].length;
  }
  if (last < text.length) result.push(text.slice(last));
  return result;
}

export function MessageBubble({
  role,
  content,
  streaming,
  onSave,
  editable,
}: {
  role: "user" | "assistant" | "system";
  content: string;
  streaming?: boolean;
  onSave?: (content: string) => void;
  editable?: boolean;
}) {
  const [copied, setCopied] = useState(false);
  const [editing, setEditing] = useState(false);
  const [draftValue, setDraftValue] = useState("");

  // Reset editing state when the bubble stops being editable (e.g. new message
  // appended mid-edit, or streaming restarts).  Without this the editor stays
  // open on a now-stale message.
  useEffect(() => {
    if (!editable || streaming) {
      setEditing(false);
    }
  }, [editable, streaming]);

  if (role === "system") return null;

  const isUser = role === "user";
  const canEdit = editable && !streaming && content && onSave;

  const handleCopy = async () => {
    const ok = await copyText(content);
    if (ok) {
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    }
  };

  const startEdit = () => {
    if (!canEdit) return;
    setDraftValue(content);
    setEditing(true);
  };

  const saveEdit = () => {
    const trimmed = draftValue.trim();
    if (trimmed && onSave) onSave(trimmed);
    setEditing(false);
  };

  const cancelEdit = () => {
    setEditing(false);
  };

  if (editing) {
    return (
      <div className={`flex ${isUser ? "justify-end" : "justify-start"}`}>
        <div className={`max-w-[85%] rounded-xl px-3 py-2 text-sm ${
          isUser ? "bg-accent text-white" : "bg-shell-surface-hover text-shell-text"
        }`}>
          <textarea
            autoFocus
            value={draftValue}
            onChange={(e) => setDraftValue(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Escape") { e.preventDefault(); cancelEdit(); }
              else if (e.key === "Enter" && !e.shiftKey) {
                e.preventDefault();
                saveEdit();
              }
            }}
            aria-label="Edit agent message"
            rows={3}
            className="w-full bg-white/5 border border-white/10 rounded px-2 py-1 text-sm resize-none focus:outline-none focus:border-accent/50"
          />
          <div className="flex gap-1 mt-1 justify-end">
            <button
              onClick={cancelEdit}
              className="px-2 py-0.5 text-xs rounded text-shell-text-tertiary hover:text-shell-text"
              aria-label="Cancel edit"
            >
              Cancel
            </button>
            <button
              onClick={saveEdit}
              disabled={!draftValue.trim()}
              className="px-2 py-0.5 text-xs rounded bg-accent text-white disabled:opacity-30"
              aria-label="Save edit"
            >
              Save
            </button>
          </div>
        </div>
      </div>
    );
  }

  // Edit affordance: show an explicit Edit button on hover instead of making
  // the whole bubble click-to-edit (avoids accidental entry while copying).
  return (
    <div className={`flex ${isUser ? "justify-end" : "justify-start"} group`}>
      <div
        className={`relative max-w-[85%] rounded-xl px-3 py-2 text-sm break-words select-text ${
          isUser ? "bg-accent text-white" : "bg-shell-surface-hover text-shell-text"
        }`}
      >
        <div className="whitespace-pre-wrap">
          {renderBubbleContent(content)}
        </div>
        {streaming && !content && (
          <span className="inline-block w-2 h-3 bg-current opacity-60 animate-pulse ml-0.5 rounded-sm" />
        )}
        {streaming && content && (
          <span className="inline-block w-1.5 h-3 bg-current opacity-60 animate-pulse ml-0.5 rounded-sm" />
        )}
        {!streaming && content && (
          <div className="absolute -top-2 -right-2 flex gap-0.5 opacity-0 group-hover:opacity-100 focus-within:opacity-100 transition-opacity select-none">
            {canEdit && (
              <button
                onClick={startEdit}
                aria-label="Edit message"
                className="p-1 rounded bg-shell-surface border border-white/10 text-shell-text-secondary hover:text-shell-text"
              >
                <Pencil size={10} />
              </button>
            )}
            <button
              onClick={handleCopy}
              aria-label={copied ? "Copied" : "Copy message"}
              className="p-1 rounded bg-shell-surface border border-white/10 text-shell-text-secondary hover:text-shell-text"
            >
              {copied ? <Check size={10} /> : <Copy size={10} />}
            </button>
          </div>
        )}
      </div>
    </div>
  );
}
