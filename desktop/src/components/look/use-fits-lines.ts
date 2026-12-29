import { useCallback, useLayoutEffect, useRef, useState } from "react";

export const ASK_LINES = 4;
export const QUESTION_LINE = 21;
export const DETAIL_LINE = 19;

/** Counts the lines of the two paragraphs inside `ref` and says whether they
 *  fit. `fits` is null before the first measure, and false when the words
 *  cannot be measured: unknown is never treated as readable. */
export function useFitsLines(question: string, detail: string) {
  const ref = useRef<HTMLDivElement>(null);
  const [state, setState] = useState<{ key: string; fits: boolean; question: number }>();
  const key = JSON.stringify([question, detail]);

  const measure = useCallback(() => {
    const box = ref.current;
    if (!box) return;
    const count = (p: Element | undefined) => {
      const el = p as HTMLElement | undefined;
      return el ? Math.round(el.offsetHeight / Number(el.dataset.lineHeight)) : 0;
    };
    const q = count(box.children[0]);
    const d = count(box.children[1]);
    const fits = box.offsetWidth > 0 && q + d > 0 && q + d <= ASK_LINES;
    setState((old) => (old && old.key === key && old.fits === fits && old.question === q ? old : { key, fits, question: q }));
  }, [key]);

  useLayoutEffect(() => {
    measure();
    if (typeof ResizeObserver === "undefined" || !ref.current) return;
    const watch = new ResizeObserver(measure);
    // the paragraphs too: a late font changes their height, not the box's width
    watch.observe(ref.current);
    for (const child of ref.current.children) watch.observe(child);
    return () => watch.disconnect();
  }, [measure]);

  const current = state?.key === key ? state : undefined;
  return { ref, fits: current ? current.fits : null, lines: { question: current?.question ?? 0 } };
}
