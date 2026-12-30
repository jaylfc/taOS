import { useCallback, useEffect, useRef, useState } from "react";

const STEP = 0.25;
const MIN_ZOOM = 0.1;
const MAX_ZOOM = 5;
type Point = { x: number; y: number };
const CENTRE: Point = { x: 0, y: 0 };

/** The largest zoom that shows the whole picture, never above its real size (1). */
export function fitZoom(view: { width: number; height: number }, picture: { width: number; height: number }, rotation: number): number {
  const turned = rotation % 180 !== 0;
  const w = turned ? picture.height : picture.width;
  const h = turned ? picture.width : picture.height;
  return view.width && view.height && w && h ? Math.min(view.width / w, view.height / h, 1) : 1;
}

/** Zoom, turn and position of one picture. Zoom 1 is its real size. Until the person zooms, it follows the window. */
export function useImageView() {
  const [canvas, setCanvas] = useState<HTMLDivElement | null>(null);
  const imgRef = useRef<HTMLImageElement>(null);
  const [zoom, setZoom] = useState(1);
  const [rotation, setRotation] = useState(0);
  const [offset, setOffset] = useState(CENTRE);
  const fitted = useRef(true);
  const smallest = useRef(MIN_ZOOM);
  const pointers = useRef(new Map<number, Point>());
  const turn = useRef(0);
  turn.current = rotation;

  const fit = useCallback((angle: number) => {
    const img = imgRef.current;
    fitted.current = true;
    setOffset(CENTRE);
    const next = canvas && img
      ? fitZoom(canvas.getBoundingClientRect(), { width: img.naturalWidth, height: img.naturalHeight }, angle)
      : 1;
    smallest.current = Math.min(MIN_ZOOM, next);
    setZoom(next);
  }, [canvas]);

  const zoomBy = useCallback((change: (z: number) => number) => {
    fitted.current = false;
    setZoom((z) => Math.min(MAX_ZOOM, Math.max(smallest.current, change(z))));
  }, []);
  // Fixed steps would jump on a large photo that is shown at 8 %.
  const zoomIn = useCallback(() => zoomBy((z) => (z < 0.5 ? z * 1.25 : z + STEP)), [zoomBy]);
  const zoomOut = useCallback(() => zoomBy((z) => (z <= 0.5 ? z / 1.25 : z - STEP)), [zoomBy]);
  const fitToView = useCallback(() => fit(turn.current), [fit]);
  const rotate = useCallback(() => {
    const next = (turn.current + 90) % 360;
    setRotation(next);
    if (fitted.current) fit(next);
  }, [fit]);
  const pan = useCallback((x: number, y: number) => setOffset((o) => ({ x: o.x + x, y: o.y + y })), []);
  const reset = useCallback(() => {
    fitted.current = true;
    setZoom(1);
    setRotation(0);
    setOffset(CENTRE);
  }, []);

  useEffect(() => {
    if (!canvas) return;
    // Not through React: its wheel listener is passive and could not keep the page still.
    const onWheel = (e: WheelEvent) => {
      e.preventDefault();
      if (e.ctrlKey) zoomBy((z) => z * Math.exp(-e.deltaY / 200)); // two fingers on a touchpad
      else pan(-e.deltaX, -e.deltaY);
    };
    canvas.addEventListener("wheel", onWheel, { passive: false });
    const watcher = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(() => { if (fitted.current) fitToView(); });
    watcher?.observe(canvas);
    return () => { canvas.removeEventListener("wheel", onWheel); watcher?.disconnect(); };
  }, [canvas, fitToView, pan, zoomBy]);

  const onPointerDown = (e: React.PointerEvent<HTMLDivElement>) => {
    if (e.button !== 0) return;
    pointers.current.set(e.pointerId, { x: e.clientX, y: e.clientY });
    e.currentTarget.setPointerCapture?.(e.pointerId);
  };
  const onPointerMove = (e: React.PointerEvent<HTMLDivElement>) => {
    const before = pointers.current.get(e.pointerId);
    if (!before) return;
    const now = { x: e.clientX, y: e.clientY };
    const other = [...pointers.current].find(([id]) => id !== e.pointerId)?.[1];
    pointers.current.set(e.pointerId, now);
    if (!other) { pan(now.x - before.x, now.y - before.y); return; }
    const was = Math.hypot(before.x - other.x, before.y - other.y);
    const is = Math.hypot(now.x - other.x, now.y - other.y);
    if (was > 0) zoomBy((z) => (z * is) / was);
  };
  const onPointerUp = (e: React.PointerEvent<HTMLDivElement>) => { pointers.current.delete(e.pointerId); };

  return {
    zoom, rotation, offset, imgRef, setCanvas, zoomIn, zoomOut, rotate, fitToView, pan, reset,
    pointer: { onPointerDown, onPointerMove, onPointerUp, onPointerCancel: onPointerUp },
  };
}
