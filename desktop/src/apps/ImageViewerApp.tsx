import { useState, useRef, useEffect } from "react";
import { ChevronLeft, FolderOpen, ImageIcon, Maximize, RotateCw, ZoomIn, ZoomOut } from "lucide-react";
import { PillButton, RoundButton, useCompact, useMenu } from "@/components/look";
import { useImageView } from "./image-viewer/use-image-view";

const PAN_STEP = 40;

export function ImageViewerApp({ windowId: _windowId, url }: { windowId: string; url?: string }) {
  const root = useRef<HTMLDivElement>(null);
  const compact = useCompact(root);
  const [imageUrl, setImageUrl] = useState<string | null>(url ?? null);
  const [fileName, setFileName] = useState("");
  const { zoom, rotation, offset, imgRef, setCanvas, zoomIn, zoomOut, rotate, fitToView, pan, reset, pointer } = useImageView();
  const [error, setError] = useState<string | null>(null);
  const [page, setPage] = useState<"list" | "viewer">(url ? "viewer" : "list");
  const inputRef = useRef<HTMLInputElement>(null);
  const retryKeyRef = useRef(0);
  const [, bumpRetry] = useState(0);
  const imageUrlRef = useRef<string | null>(url ?? null);

  useEffect(() => {
    imageUrlRef.current = imageUrl;
  }, [imageUrl]);

  useEffect(() => {
    return () => {
      const current = imageUrlRef.current;
      if (current?.startsWith("blob:")) URL.revokeObjectURL(current);
    };
  }, []);

  useEffect(() => {
    if (!url) return;
    const current = imageUrlRef.current;
    if (current?.startsWith("blob:") && current !== url) URL.revokeObjectURL(current);
    setImageUrl(url);
    const path = decodeURIComponent(url.split("/").pop() ?? "");
    setFileName(path.split("/").pop() ?? "");
    reset();
    setPage("viewer");
    setError(null);
  }, [url, reset]);

  function loadFile(file: File) {
    const current = imageUrlRef.current;
    if (current?.startsWith("blob:")) URL.revokeObjectURL(current);
    if (!file.type.startsWith("image/")) {
      setImageUrl(null);
      setFileName(file.name);
      reset();
      setError("This file is not an image. Open another file to try again.");
      setPage("viewer");
      return;
    }
    const next = URL.createObjectURL(file);
    setImageUrl(next);
    setFileName(file.name);
    reset();
    setError(null);
    setPage("viewer");
  }

  function handleFileSelect(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (!file) return;
    loadFile(file);
    e.target.value = "";
  }

  function openPicker() {
    inputRef.current?.click();
  }

  function clearImage() {
    const current = imageUrlRef.current;
    if (current?.startsWith("blob:")) URL.revokeObjectURL(current);
    setImageUrl(null);
    setFileName("");
    reset();
    setError(null);
    setPage("list");
  }

  function retryLoad() {
    if (!imageUrl) { openPicker(); return; }
    setError(null);
    retryKeyRef.current += 1;
    bumpRetry((n) => n + 1);
  }

  const zoomPercent = Math.round(zoom * 100);
  const menu = useMenu(() => {
    if (!imageUrl) return [{ label: "Open image", action: openPicker }];
    return [
      { label: "Open image", action: openPicker },
      { label: "Zoom in", action: zoomIn },
      { label: "Zoom out", action: zoomOut },
      { label: "Rotate", action: rotate },
      { label: "Fit to view", action: fitToView },
      { label: "Close image", action: clearImage },
    ];
  });

  function onViewerKeyDown(e: React.KeyboardEvent<HTMLDivElement>) {
    if (e.target instanceof HTMLInputElement || e.target instanceof HTMLTextAreaElement) return;
    if (e.key === "+" || e.key === "=") { e.preventDefault(); zoomIn(); }
    else if (e.key === "-") { e.preventDefault(); zoomOut(); }
    else if (e.key === "ArrowLeft") { e.preventDefault(); pan(PAN_STEP, 0); }
    else if (e.key === "ArrowRight") { e.preventDefault(); pan(-PAN_STEP, 0); }
    else if (e.key === "ArrowUp") { e.preventDefault(); pan(0, PAN_STEP); }
    else if (e.key === "ArrowDown") { e.preventDefault(); pan(0, -PAN_STEP); }
    else if (e.key === "r" || e.key === "R") { e.preventDefault(); rotate(); }
    else if (e.key === "0" || e.key === "f" || e.key === "F") { e.preventDefault(); fitToView(); }
    else if (e.key === "Escape") { e.preventDefault(); if (compact && page === "viewer") setPage("list"); }
  }

  const zoomTools = (
    <>
      <RoundButton icon={ZoomOut} label="Zoom out" onClick={zoomOut} />
      <span className="w-12 text-center text-[13px] tabular-nums text-shell-text/70" aria-label={`Zoom level ${zoomPercent}%`}>{zoomPercent}%</span>
      <RoundButton icon={ZoomIn} label="Zoom in" onClick={zoomIn} />
      <div className="mx-1 h-5 w-px bg-shell-border" />
      <RoundButton icon={RotateCw} label="Rotate 90 degrees" onClick={rotate} />
      <RoundButton icon={Maximize} label="Fit to view" onClick={fitToView} />
    </>
  );
  const fileInput = <input ref={inputRef} type="file" accept="image/*" onChange={handleFileSelect} className="hidden" aria-label="Choose image file" />;

  const empty = (
    <div className="flex flex-1 flex-col">
      <div className="flex min-h-[52px] items-center gap-2 border-b border-shell-border bg-shell-bg-deep px-4">
        <h1 className="m-0 min-w-0 flex-1 truncate text-base font-semibold tracking-[-0.01em] text-shell-text">Image Viewer</h1>
      </div>
      <div className="flex flex-1 flex-col items-center justify-center gap-5 p-8">
        <div className="flex flex-col items-center gap-4 rounded-[20px] bg-shell-surface px-10 py-9 text-center">
          <span className="flex h-14 w-14 items-center justify-center rounded-2xl bg-shell-surface-active text-shell-text/70">
            <ImageIcon size={26} aria-hidden="true" />
          </span>
          <div className="flex flex-col gap-1">
            <h2 className="m-0 text-[15px] font-semibold tracking-[-0.01em] text-shell-text">No image loaded</h2>
            <p className="m-0 text-[13px] text-shell-text/70">Pick an image file to get started.</p>
          </div>
          <PillButton variant="primary" icon={FolderOpen} onClick={openPicker} accessibleName="Open image">
            Open Image
          </PillButton>
        </div>
      </div>
      {fileInput}
    </div>
  );

  const list = imageUrl ? (
    <div className="flex flex-1 flex-col">
      <div className="flex min-h-[52px] items-center gap-2 border-b border-shell-border bg-shell-bg-deep px-4">
        <h1 className="m-0 min-w-0 flex-1 truncate text-base font-semibold tracking-[-0.01em] text-shell-text">Image Viewer</h1>
        <RoundButton icon={FolderOpen} label="Open image" onClick={openPicker} />
      </div>
      <div className="flex min-h-0 flex-1 flex-col gap-0.5 overflow-y-auto p-3">
        <button type="button" aria-label={fileName || "Current image"} aria-current="page" onClick={() => setPage("viewer")} className="flex h-11 w-full shrink-0 items-center gap-[11px] rounded-xl bg-accent-soft px-2.5 text-left text-sm font-semibold text-shell-text">
          <ImageIcon aria-hidden="true" size={19} strokeWidth={1.8} className="shrink-0 text-accent-strong" />
          <span className="min-w-0 flex-1 truncate">{fileName || "Current image"}</span>
        </button>
      </div>
      {fileInput}
    </div>
  ) : empty;

  const viewer = (imageUrl || error) ? (
    <div className="flex min-h-0 min-w-0 flex-1 flex-col">
      <div className="flex min-h-[52px] items-center gap-1 border-b border-shell-border bg-shell-bg-deep px-3 py-2">
        {compact && <RoundButton icon={ChevronLeft} label="Back to list" onClick={() => setPage("list")} className="mr-1 shrink-0" />}
        {!compact && <h1 className="mr-2 min-w-0 shrink-0 truncate text-sm font-semibold text-shell-text" title="Image Viewer">Image Viewer</h1>}
        <span className="mr-2 min-w-[100px] flex-1 truncate text-[13px] text-shell-text/70" title={fileName}>{fileName}</span>
        {!compact && !error && <>{zoomTools}<div className="mx-1 h-5 w-px bg-shell-border" /></>}
        <RoundButton icon={FolderOpen} label="Open image" onClick={openPicker} />
      </div>
      {error ? (
        <div className="flex flex-1 flex-col items-center justify-center gap-3 p-6 text-center">
          <div role="alert" className="text-sm text-shell-text">{error}</div>
          <div className="flex items-center gap-2">
            <PillButton variant="primary" icon={FolderOpen} onClick={openPicker} accessibleName="Open another image">Open another image</PillButton>
            {imageUrl && <PillButton variant="tint" onClick={retryLoad}>Try again</PillButton>}
          </div>
        </div>
      ) : imageUrl ? (
        <div ref={setCanvas} data-testid="image-canvas" {...menu.bind} tabIndex={0} aria-label="Image view" onKeyDown={onViewerKeyDown} {...pointer} className="flex min-h-0 flex-1 items-center justify-center overflow-hidden bg-shell-bg-deep outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-accent touch-none cursor-grab active:cursor-grabbing" onDoubleClick={fitToView}>
          <img
            key={retryKeyRef.current}
            ref={imgRef}
            src={imageUrl ?? undefined}
            alt={fileName}
            className="max-w-none shrink-0 select-none"
            style={{ transform: `translate(${offset.x}px, ${offset.y}px) scale(${zoom}) rotate(${rotation}deg)`, transformOrigin: "center center" }}
            draggable={false}
            onLoad={fitToView}
            onError={() => setError("Could not show this image. Pick another file to try again.")}
          />
        </div>
      ) : null}
      {compact && !error && imageUrl && (
        <div className="flex min-h-[52px] items-center justify-center gap-1 border-t border-shell-border bg-shell-bg-deep px-3 py-2" style={{ paddingBottom: "max(env(safe-area-inset-bottom, 0px), 0.5rem)" }}>
          {zoomTools}
        </div>
      )}
      {fileInput}
    </div>
  ) : empty;

  const paneOpen = page === "viewer" && (!!imageUrl || !!error);
  return (
    <div ref={root} className="flex h-full min-h-0 overflow-hidden bg-shell-bg text-shell-text">
      {compact ? (paneOpen ? viewer : list) : viewer}
      {menu.node}
    </div>
  );
}
