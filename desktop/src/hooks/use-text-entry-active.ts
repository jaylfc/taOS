import { useEffect, useState } from "react";

const TEXT_INPUT_TYPES = new Set(["text", "search", "email", "url", "tel", "password", "number"]);

function focusedElement(): Element | null {
  let el = document.activeElement;
  while (el?.shadowRoot?.activeElement) el = el.shadowRoot.activeElement;
  return el;
}

/** True when the element takes typed text and would raise a keyboard. */
export function isTextEntryElement(el: Element | null): boolean {
  if (!el) return false;
  if (el.getAttribute("inputmode") === "none") return false;
  if (el instanceof HTMLInputElement) {
    return TEXT_INPUT_TYPES.has(el.type) && !el.readOnly && !el.disabled;
  }
  if (el instanceof HTMLTextAreaElement) return !el.readOnly && !el.disabled;
  if (el instanceof HTMLElement) {
    const ce = el.getAttribute("contenteditable");
    return ce !== null && ce !== "false" && el.isContentEditable !== false;
  }
  return false;
}

/**
 * True while a field that takes text has the focus. It turns off a moment
 * later than the focus leaves, so a jump from one field to the next does not
 * flash. A field that is taken out of the page loses the focus without an
 * event, so the page is watched for that.
 */
export function useTextEntryActive(enabled = true, settleMs = 100): boolean {
  const [active, setActive] = useState(false);

  useEffect(() => {
    if (!enabled) return;
    let field: Element | null = null;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const check = () => {
      const el = focusedElement();
      if (isTextEntryElement(el)) {
        clearTimeout(timer);
        timer = undefined;
        field = el;
        setActive(true);
      } else if (field && timer === undefined) {
        timer = setTimeout(() => {
          timer = undefined;
          field = null;
          setActive(false);
        }, settleMs);
      }
    };
    const observer = new MutationObserver(() => {
      if (field && !field.isConnected) check();
    });
    document.addEventListener("focusin", check);
    document.addEventListener("focusout", check);
    observer.observe(document, { subtree: true, childList: true });
    check();
    return () => {
      clearTimeout(timer);
      document.removeEventListener("focusin", check);
      document.removeEventListener("focusout", check);
      observer.disconnect();
      setActive(false);
    };
  }, [enabled, settleMs]);

  return active;
}
