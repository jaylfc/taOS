import { useEffect, useState, type RefObject } from "react";
import { useIsMobile } from "@/hooks/use-is-mobile";

/** Under this width of the window there is no room for a side column. */
const COMPACT = 680;

/** One page at a time: on a phone, and in a desktop window made narrow. */
export function useCompact(root: RefObject<HTMLElement | null>, below = COMPACT): boolean {
  const phone = useIsMobile();
  const [narrow, setNarrow] = useState(false);
  useEffect(() => {
    const el = root.current;
    if (!el || typeof ResizeObserver === "undefined") return;
    const watch = new ResizeObserver(() => setNarrow(el.clientWidth > 0 && el.clientWidth < below));
    watch.observe(el);
    return () => watch.disconnect();
  }, [root, below]);
  return phone || narrow;
}
