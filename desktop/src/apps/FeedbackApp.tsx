import { useState, useEffect, useRef, useCallback } from "react";
import { ChevronLeft } from "lucide-react";
import { Plus } from "lucide-react";
import { AlertCircle, CheckCircle2, RefreshCw } from "lucide-react";
import { PillButton, SideList, GroupCard, useCompact, RoundButton } from "@/components/look";
import { Input, Label, Textarea } from "@/components/ui";
import {
  TypeToggle,
  ScreenshotPicker,
  SubmissionRow,
  TypeBadge,
  type FeedbackType,
  type FeedbackItem,
} from "./feedback/parts";

function isNetworkError(e: unknown) {
  return e instanceof TypeError;
}

const OFFLINE_MSG = "You appear to be offline. Check your connection and try again.";

export function FeedbackApp({ windowId: _windowId }: { windowId: string }) {
  const [fbType, setFbType] = useState<FeedbackType>("bug");
  const [title, setTitle] = useState("");
  const [body, setBody] = useState("");
  const [screenshot, setScreenshot] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [success, setSuccess] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [history, setHistory] = useState<FeedbackItem[]>([]);
  const [loadingHistory, setLoadingHistory] = useState(true);
  const [historyError, setHistoryError] = useState<string | null>(null);
  const [query, setQuery] = useState("");

  const [showDetail, setShowDetail] = useState(false);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const root = useRef<HTMLDivElement>(null);
  const compact = useCompact(root);

  const loadHistory = useCallback(async () => {
    setHistoryError(null);
    try {
      const res = await fetch("/api/feedback");
      if (res.ok) {
        setHistory(await res.json());
      } else {
        setHistoryError("Could not load your submissions.");
      }
    } catch (e) {
      setHistoryError(isNetworkError(e) ? OFFLINE_MSG : "Could not load your submissions.");
    } finally {
      setLoadingHistory(false);
    }
  }, []);

  useEffect(() => {
    void loadHistory();
  }, [loadHistory]);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setSuccess(false);

    const trimmedTitle = title.trim();
    if (!trimmedTitle) {
      setError("Title is required.");
      return;
    }

    setSubmitting(true);
    try {
      const res = await fetch("/api/feedback", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          type: fbType,
          title: trimmedTitle,
          body,
          screenshot,
        }),
      });

      if (!res.ok) {
        const data = await res.json().catch(() => ({}));
        const detail = data?.detail;
        const msg =
          typeof detail === "string"
            ? detail
            : Array.isArray(detail)
              ? detail.map((d: { msg?: string }) => d.msg).join(", ")
              : "Submission failed. Please try again.";
        setError(msg);
        return;
      }

      setSuccess(true);
      setTitle("");
      setBody("");
      setScreenshot("");
      await loadHistory();
    } catch (e) {
      setError(isNetworkError(e) ? OFFLINE_MSG : "Could not reach the server.");
    } finally {
      setSubmitting(false);
    }
  }

  const q = query.trim().toLowerCase();
  const shownHistory = q
    ? history.filter((h) => `${h.title} ${h.type}`.toLowerCase().includes(q))
    : history;

  const side = (
    <SideList
      title="Feedback"
      actionIcon={Plus}
      actionLabel="New feedback"
      onAction={() => {
        setSelectedId(null);
        if (compact) setShowDetail(true);
      }}
      filterIcon={RefreshCw}
      filterLabel="Refresh submissions"
      onFilter={() => void loadHistory()}
      query={query}
      onQueryChange={setQuery}
      searchLabel="Search feedback"
      searchPlaceholder="Search"
    >
      {loadingHistory ? (
        <p className="m-0 px-2.5 py-3 text-sm text-shell-text/70">Loading...</p>
      ) : historyError ? (
        <div role="alert" className="flex flex-wrap items-center gap-3 px-2.5 py-3 text-sm text-shell-danger">
          {historyError}
          <PillButton onClick={() => void loadHistory()}>Try again</PillButton>
        </div>
      ) : shownHistory.length === 0 ? (
        <p className="m-0 px-2.5 py-3 text-sm text-shell-text/70">
          {q ? "No feedback matches." : "No submissions yet."}
        </p>
      ) : (
        shownHistory.map((item) => (
          <button
            type="button"
            key={item.id}
            onClick={() => {
              setSelectedId(item.id);
              if (compact) setShowDetail(true);
            }}
            aria-current={item.id === selectedId ? "true" : undefined}
            className={`w-full rounded-xl px-2.5 py-2 text-left hover:bg-shell-surface-hover ${item.id === selectedId ? "bg-shell-surface-active" : ""}`}
          >
            <SubmissionRow item={item} />
          </button>
        ))
      )}
    </SideList>
  );

  const selectedItem = selectedId ? history.find((h) => h.id === selectedId) ?? null : null;

  const main = (
    <main className="min-h-0 min-w-0 flex-1 overflow-y-auto">
      <div className="mx-auto flex max-w-[900px] flex-col gap-4 px-5 py-5">
        {selectedItem ? (
          <GroupCard label="Submission">
            <div className="flex flex-col gap-1.5 flex-1 min-w-0">
              <Label className="text-xs font-medium text-shell-text-secondary">Type</Label>
              <TypeBadge type={selectedItem.type} />
            </div>
            <div className="flex flex-col gap-1.5 flex-1 min-w-0">
              <Label className="text-xs font-medium text-shell-text-secondary">Title</Label>
              <p className="m-0 text-sm text-shell-text">{selectedItem.title}</p>
            </div>
            <div className="flex flex-col gap-1.5 flex-1 min-w-0">
              <Label className="text-xs font-medium text-shell-text-secondary">Description</Label>
              <p className="m-0 whitespace-pre-wrap text-sm text-shell-text">
                {selectedItem.body || "—"}
              </p>
            </div>
            <div className="flex flex-col gap-1.5 flex-1 min-w-0">
              <Label className="text-xs font-medium text-shell-text-secondary">App</Label>
              <p className="m-0 text-sm text-shell-text">{selectedItem.app || "—"}</p>
            </div>
            <div className="flex flex-col gap-1.5 flex-1 min-w-0">
              <Label className="text-xs font-medium text-shell-text-secondary">Date</Label>
              <p className="m-0 text-sm text-shell-text">
                {new Date(selectedItem.created_at).toLocaleString()}
              </p>
            </div>
            <div className="flex flex-col gap-1.5 flex-1 min-w-0">
              <Label className="text-xs font-medium text-shell-text-secondary">Screenshot</Label>
              <p className="m-0 text-sm text-shell-text">
                {selectedItem.has_screenshot ? "Has screenshot" : "No screenshot"}
              </p>
            </div>
          </GroupCard>
        ) : (
          <>
            {/* Form section */}
            <form onSubmit={handleSubmit} className="flex flex-col gap-4">
              <GroupCard label="New feedback">
                <div className="flex flex-col gap-1.5 flex-1 min-w-0">
                  <Label className="text-xs font-medium text-shell-text-secondary">Type</Label>
                  <TypeToggle value={fbType} onChange={setFbType} />
                </div>

                <div className="flex flex-col gap-1.5 flex-1 min-w-0">
                  <Label htmlFor="fb-title" className="text-xs font-medium text-shell-text-secondary">
                    Title <span className="text-shell-danger">*</span>
                  </Label>
                  <Input
                    id="fb-title"
                    value={title}
                    onChange={(e) => setTitle(e.target.value)}
                    placeholder={
                      fbType === "bug"
                        ? "Short description of the issue"
                        : "What feature would you like?"
                    }
                    maxLength={300}
                    className="bg-shell-surface border-shell-border text-shell-text placeholder:text-shell-text-tertiary"
                    aria-required="true"
                  />
                </div>

                <div className="flex flex-col gap-1.5 flex-1 min-w-0">
                  <Label htmlFor="fb-body" className="text-xs font-medium text-shell-text-secondary">
                    Description
                  </Label>
                  <Textarea
                    id="fb-body"
                    value={body}
                    onChange={(e) => setBody(e.target.value)}
                    placeholder={
                      fbType === "bug"
                        ? "Steps to reproduce, what you expected, what actually happened..."
                        : "Describe the feature and why it would be useful..."
                    }
                    rows={6}
                    maxLength={20000}
                    className="resize-none bg-shell-surface border-shell-border text-shell-text placeholder:text-shell-text-tertiary"
                  />
                </div>

                <div className="flex flex-col gap-1.5 flex-1 min-w-0">
                  <Label className="text-xs font-medium text-shell-text-secondary">
                    Screenshot (optional)
                  </Label>
                  <ScreenshotPicker value={screenshot} onChange={setScreenshot} />
                </div>
              </GroupCard>

              {/* Feedback messages */}
              {success && (
                <div
                  className="flex items-center gap-2 rounded-[20px] bg-shell-surface px-4 py-3 text-sm text-shell-ok"
                  role="status"
                >
                  <CheckCircle2 size={16} className="shrink-0" />
                  Thanks for the feedback!
                </div>
              )}
              {error && (
                <div
                  className="flex items-center gap-2 rounded-[20px] bg-shell-surface px-4 py-3 text-sm text-shell-danger"
                  role="alert"
                >
                  <AlertCircle size={16} className="shrink-0" />
                  {error}
                </div>
              )}

              <div className="flex justify-end">
                <PillButton type="submit" variant="primary" disabled={submitting} className="min-w-[100px]">
                  {submitting ? "Sending..." : "Send"}
                </PillButton>
              </div>
            </form>
          </>
        )}
      </div>
    </main>
  );

  const paneOpen = compact && showDetail;

  return (
    <div ref={root} className="flex h-full min-h-0 overflow-hidden bg-shell-bg text-shell-text max-md:[&_button:not([role=switch])]:min-h-11 max-md:[&_select]:min-h-11">
      {(!compact || !paneOpen) && side}
      {compact ? (
        paneOpen && (
          <div className="flex min-h-0 min-w-0 flex-1 flex-col">
            <div className="flex shrink-0 items-center px-3 pt-3">
              <RoundButton icon={ChevronLeft} label="Back to feedback" onClick={() => setShowDetail(false)} />
            </div>
            <div className="flex min-h-0 flex-1 flex-col">{main}</div>
          </div>
        )
      ) : (
        main
      )}
    </div>
  );
}
