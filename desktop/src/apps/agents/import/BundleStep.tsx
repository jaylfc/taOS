import { useRef, useState } from "react";
import { Upload, X, Check, FileArchive, Copy, ExternalLink } from "lucide-react";
import { copyText } from "@/lib/clipboard";
import { validateBundleFile, formatBundleSize, ACCEPTED_BUNDLE_EXTENSIONS } from "../importBundle";

const FILE_ACCEPT = ACCEPTED_BUNDLE_EXTENSIONS.join(",");

// Command the user runs in their existing Hermes CLI to produce the bundle.
const HERMES_EXPORT_CMD = "hermes profile export <agent-name>";
const HERMES_DOCS_URL =
  "https://hermes-agent.nousresearch.com/docs/user-guide/profile-distributions";

export function BundleStep({ bundle, setBundle }: { bundle: File | null; setBundle: (f: File | null) => void }) {
  const [dragging, setDragging] = useState(false);
  const [cmdCopied, setCmdCopied] = useState(false);
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const bundleCheck = validateBundleFile(bundle);

  function handleFiles(files: FileList | null) {
    const f = files && files[0] ? files[0] : null;
    if (f) setBundle(f);
  }

  async function handleCopyCmd() {
    const ok = await copyText(HERMES_EXPORT_CMD);
    if (ok) {
      setCmdCopied(true);
      setTimeout(() => setCmdCopied(false), 2000);
    }
  }

  return (
            <div className="space-y-3">
              <span className="block text-xs text-shell-text-secondary mb-2">Profile Bundle</span>

              {/* How to get your bundle */}
              <div className="rounded-lg border border-shell-border bg-shell-bg-deep px-4 py-3 space-y-2.5">
                <div className="text-xs font-medium text-shell-text">How to get your bundle</div>
                <p className="text-xs text-shell-text-secondary leading-relaxed">
                  taOS imports a Hermes profile export bundle. In your existing Hermes CLI, run the
                  command below to produce a portable archive (.tar.gz / .zip), then upload it here.
                </p>
                <div className="flex items-center gap-2 px-2.5 py-1.5 rounded-md border border-shell-border bg-shell-surface">
                  <code className="flex-1 min-w-0 text-xs font-mono text-shell-text truncate">
                    {HERMES_EXPORT_CMD}
                  </code>
                  <button
                    type="button"
                    onClick={handleCopyCmd}
                    className="flex items-center gap-1 text-xs text-shell-text-tertiary hover:text-shell-text transition-colors shrink-0"
                    aria-label="Copy export command"
                  >
                    {cmdCopied ? <Check size={13} /> : <Copy size={13} />}
                    {cmdCopied ? "Copied" : "Copy"}
                  </button>
                </div>
                <p className="text-xs text-shell-text-tertiary leading-relaxed">
                  Your API keys are not in the bundle by design, so you'll add those in the Secrets step.
                </p>
                <a
                  href={HERMES_DOCS_URL}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="inline-flex items-center gap-1 text-[13px] font-semibold text-accent-strong"
                >
                  Learn more
                  <ExternalLink size={12} />
                </a>
              </div>

              <div
                role="button"
                tabIndex={0}
                aria-label="Choose a profile bundle, or drop a file here"
                onClick={() => fileInputRef.current?.click()}
                onKeyDown={(e) => {
                  if (e.key === "Enter" || e.key === " ") {
                    e.preventDefault();
                    fileInputRef.current?.click();
                  }
                }}
                onDragOver={(e) => {
                  e.preventDefault();
                  setDragging(true);
                }}
                onDragLeave={() => setDragging(false)}
                onDrop={(e) => {
                  e.preventDefault();
                  setDragging(false);
                  handleFiles(e.dataTransfer.files);
                }}
                className={`flex flex-col items-center justify-center gap-2 px-4 py-8 rounded-[20px] border border-dashed text-center cursor-pointer transition-colors ${
                  dragging
                    ? "border-accent bg-accent/10"
                    : "border-shell-border-strong bg-shell-bg-deep hover:bg-shell-surface-active"
                }`}
              >
                <Upload size={22} className="text-shell-text-tertiary" />
                <div className="text-sm text-shell-text">
                  Drop your bundle here, or <span className="text-accent-strong">browse</span>
                </div>
                <div className="text-xs text-shell-text-tertiary">
                  {ACCEPTED_BUNDLE_EXTENSIONS.join(", ")} · up to 200 MB
                </div>
              </div>
              <input
                ref={fileInputRef}
                type="file"
                accept={FILE_ACCEPT}
                className="sr-only"
                aria-hidden="true"
                tabIndex={-1}
                onChange={(e) => handleFiles(e.target.files)}
              />

              {bundle && (
                <div className="flex items-center gap-2 px-3 py-2.5 rounded-lg border border-accent/30 bg-accent/5">
                  <FileArchive size={16} className="text-accent shrink-0" />
                  <div className="min-w-0 flex-1">
                    <div className="text-sm font-medium truncate">{bundle.name}</div>
                    <div className="text-xs text-shell-text-tertiary">{formatBundleSize(bundle.size)}</div>
                  </div>
                  <button
                    type="button"
                    onClick={() => setBundle(null)}
                    className="text-shell-text-tertiary hover:text-[var(--color-shell-hue-red)] transition-colors shrink-0"
                    aria-label="Remove selected bundle"
                  >
                    <X size={14} />
                  </button>
                </div>
              )}

              {bundle && !bundleCheck.ok && bundleCheck.error && (
                <p className="text-xs text-[var(--color-shell-hue-red)]" role="alert">{bundleCheck.error}</p>
              )}

              <p className="text-xs text-shell-text-tertiary">
                Secrets are not included in the bundle by design, so you'll supply them in the next step.
              </p>
            </div>
  );
}
