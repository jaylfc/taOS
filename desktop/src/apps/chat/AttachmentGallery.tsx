// desktop/src/apps/chat/AttachmentGallery.tsx
import { useState } from "react";
import type { AttachmentRecord } from "@/lib/chat-attachments-api";
import { AttachmentLightbox } from "./AttachmentLightbox";
import { isSafeUrl, isExternalUrl, urlHost } from "./url-safety";

export function AttachmentGallery({ attachments }: { attachments: AttachmentRecord[] }) {
  const [lightboxStart, setLightboxStart] = useState<number | null>(null);
  // Keyed by URL, not array index, so a changing attachments list cannot
  // mark a different image loaded through index drift.
  const [loadedExternal, setLoadedExternal] = useState<Set<string>>(new Set());
  if (!attachments?.length) return null;
  const images = attachments.filter((a) => a.mime_type?.startsWith("image/"));
  const files = attachments.filter((a) => !a.mime_type?.startsWith("image/"));

  const gridClass = images.length > 1 ? "grid grid-cols-2 gap-1 max-w-md" : "";

  return (
    <div className="flex flex-col gap-2 mt-1">
      {images.length > 0 && (
        <div className={gridClass}>
          {images.slice(0, 4).map((img, i) => {
            // PR 4502: an agent-supplied image URL is never loaded unprompted.
            // Unsafe URLs (javascript:/data:/vbscript:, protocol-relative)
            // render as a plain chip with no image at all; external http(s)
            // URLs are click-to-load (the image host would otherwise see the
            // viewer's IP); same-origin URLs load inline.
            if (!isSafeUrl(img.url)) {
              return (
                <span
                  key={img.url}
                  className="flex items-center gap-2 bg-shell-surface-hover rounded px-2 py-1 text-sm max-w-sm"
                >
                  <span aria-hidden>🖼️</span>
                  <span className="truncate">{img.filename}</span>
                </span>
              );
            }
            if (isExternalUrl(img.url) && !loadedExternal.has(img.url)) {
              return (
                <button
                  key={img.url}
                  onClick={() => setLoadedExternal((s) => new Set(s).add(img.url))}
                  className="relative block bg-shell-surface-hover hover:bg-shell-border-strong rounded px-2 py-1 text-sm max-w-sm"
                  title={`Load image from ${urlHost(img.url)}`}
                >
                  <span aria-hidden>🖼️</span>
                  <span className="truncate">{urlHost(img.url)}</span>
                  <span className="ml-1 text-xs opacity-60">click to load</span>
                </button>
              );
            }
            return (
              <button key={img.url} onClick={() => setLightboxStart(i)} className="relative block">
                <img
                  src={img.url}
                  alt={img.filename}
                  className={images.length === 1
                    ? "max-w-[560px] max-h-[400px] rounded"
                    : "object-cover w-full h-32 rounded"}
                />
                {images.length > 4 && i === 3 && (
                  <span className="absolute inset-0 bg-black/60 flex items-center justify-center text-white">
                    +{images.length - 4} more
                  </span>
                )}
              </button>
            );
          })}
        </div>
      )}
      {files.length > 0 && (
        <div className="flex flex-col gap-1">
          {files.map((f) => {
            // PR 4502: only http/https/same-origin URLs become a live href;
            // anything else (javascript:, data:, vbscript:, //host) renders
            // as plain text with no link.
            const safe = isSafeUrl(f.url);
            const className =
              "flex items-center gap-2 bg-shell-surface-hover hover:bg-shell-border-strong rounded px-2 py-1 text-sm max-w-sm";
            return safe ? (
              <a key={f.url} href={f.url} target="_blank" rel="noreferrer" className={className}>
                <span aria-hidden>📄</span>
                <span className="truncate">{f.filename}</span>
                <span className="ml-auto text-xs opacity-60">
                  {Math.max(1, Math.round(f.size / 1024))} KB
                </span>
              </a>
            ) : (
              <span key={f.url} className={className}>
                <span aria-hidden>📄</span>
                <span className="truncate">{f.filename}</span>
                <span className="ml-auto text-xs opacity-60">
                  {Math.max(1, Math.round(f.size / 1024))} KB
                </span>
              </span>
            );
          })}
        </div>
      )}
      {lightboxStart !== null && (
        <AttachmentLightbox
          images={images}
          startIndex={lightboxStart}
          onClose={() => setLightboxStart(null)}
        />
      )}
    </div>
  );
}