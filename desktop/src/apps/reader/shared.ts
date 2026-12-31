import { useEffect } from "react";

export function useEscapeBack(active: boolean, onBack: () => void, root: React.RefObject<HTMLDivElement | null>) {
  useEffect(() => {
    if (!active) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key !== "Escape" || e.defaultPrevented) return; // an open menu took it
      const target = e.target;
      const activeEl = document.activeElement;
      const targetNode = target instanceof Node ? target : null;
      const focusLoose = activeEl === document.body || activeEl === document.documentElement || activeEl === root.current;
      const inside = (targetNode ? root.current?.contains(targetNode) : false) || (activeEl instanceof Node ? root.current?.contains(activeEl) : false) || focusLoose;
      if (!inside) return;
      if (targetNode instanceof HTMLElement) {
        const tag = targetNode.tagName;
        if (tag === "INPUT" || tag === "TEXTAREA" || targetNode.isContentEditable) return;
      }
      onBack();
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [active, onBack, root]);
}
