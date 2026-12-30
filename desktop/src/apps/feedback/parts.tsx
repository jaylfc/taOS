import { copyText } from "@/lib/clipboard";
import { useRef } from "react";
import { ImagePlus, X, Clock } from "lucide-react";
import { useMenu } from "@/components/look";

export type FeedbackType = "bug" | "feature";

export interface FeedbackItem {
  id: string;
  type: FeedbackType;
  title: string;
  body: string;
  app: string;
  created_at: string;
  has_screenshot: boolean;
}

export function relativeTime(iso: string): string {
  const diff = Date.now() - new Date(iso).getTime();
  const mins = Math.floor(diff / 60_000);
  if (mins < 1) return "just now";
  if (mins < 60) return `${mins}m ago`;
  const hrs = Math.floor(mins / 60);
  if (hrs < 24) return `${hrs}h ago`;
  const days = Math.floor(hrs / 24);
  return `${days}d ago`;
}

export function TypeToggle({
  value,
  onChange,
}: {
  value: FeedbackType;
  onChange: (v: FeedbackType) => void;
}) {
  return (
    <div
      className="inline-flex rounded-full bg-shell-surface-active p-0.5"
      role="group"
      aria-label="Feedback type"
    >
      {(["bug", "feature"] as const).map((t) => (
        <button
          key={t}
          type="button"
          onClick={() => onChange(t)}
          className={[
            "rounded-full px-4 py-1.5 text-sm font-medium transition-colors max-md:min-h-11",
            value === t
              ? "bg-shell-bg text-shell-text shadow-sm"
              : "text-shell-text-secondary hover:text-shell-text",
          ].join(" ")}
          aria-pressed={value === t}
        >
          {t === "bug" ? "Bug Report" : "Feature Request"}
        </button>
      ))}
    </div>
  );
}

export function ScreenshotPicker({
  value,
  onChange,
}: {
  value: string;
  onChange: (v: string) => void;
}) {
  const fileRef = useRef<HTMLInputElement>(null);

  function readFile(file: File) {
    const reader = new FileReader();
    reader.onload = (e) => {
      const result = e.target?.result;
      if (typeof result === "string") onChange(result);
    };
    reader.readAsDataURL(file);
  }

  function handleFile(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (file) readFile(file);
    e.target.value = "";
  }

  function handlePaste(e: React.ClipboardEvent<HTMLDivElement>) {
    for (const item of Array.from(e.clipboardData.items)) {
      if (item.type.startsWith("image/")) {
        const file = item.getAsFile();
        if (file) {
          readFile(file);
          e.preventDefault();
          return;
        }
      }
    }
  }

  if (value) {
    return (
      <div className="relative inline-block" onPaste={handlePaste}>
        <img
          src={value}
          alt="Screenshot preview"
          className="max-h-40 rounded-[20px] bg-shell-surface object-contain"
        />
        <button
          type="button"
          onClick={() => onChange("")}
          className="absolute -right-2 -top-2 rounded-full bg-shell-bg-deep p-0.5 text-shell-text-secondary ring-1 ring-shell-border hover:text-shell-text"
          aria-label="Remove screenshot"
        >
          <X size={14} />
        </button>
      </div>
    );
  }

  return (
    <div
      className="flex items-center gap-2"
      onPaste={handlePaste}
      tabIndex={0}
      aria-label="Screenshot paste target"
    >
      <input
        ref={fileRef}
        type="file"
        accept="image/*"
        className="hidden"
        onChange={handleFile}
        aria-label="Choose screenshot file"
      />
      <button
        type="button"
        onClick={() => fileRef.current?.click()}
        className="flex items-center gap-1.5 rounded-full bg-shell-surface-active px-3 py-2 text-sm text-shell-text-secondary hover:text-shell-text transition-colors max-md:min-h-11"
      >
        <ImagePlus size={14} />
        Add screenshot
      </button>
      <span className="text-xs text-shell-text-tertiary">or paste from clipboard</span>
    </div>
  );
}

export function TypeBadge({ type }: { type: FeedbackType }) {
  return (
    <span
      className={[
        "inline-flex shrink-0 items-center self-start rounded-full px-2 py-0.5 text-xs font-medium",
        type === "bug"
          ? "bg-shell-danger/10 text-shell-danger"
          : "bg-accent/10 text-accent",
      ].join(" ")}
    >
      {type === "bug" ? "Bug" : "Feature"}
    </span>
  );
}

export function SubmissionRow({ item }: { item: FeedbackItem }) {
  const menu = useMenu(() => [
    { label: "Copy title", action: () => void copyText(item.title) },
  ]);
  return (
    <div {...menu.bind} className="flex items-start gap-3">
      {menu.node}
      <div className="flex flex-1 flex-col gap-1 min-w-0">
        <div className="flex min-w-0 items-center gap-2">
          <TypeBadge type={item.type} />
          <span className="min-w-0 truncate text-sm font-medium text-shell-text">
            {item.title}
          </span>
        </div>
        <div className="flex items-center gap-2 text-xs text-shell-text-tertiary">
          <Clock size={11} className="shrink-0" />
          {relativeTime(item.created_at)}
        </div>
      </div>
    </div>
  );
}
