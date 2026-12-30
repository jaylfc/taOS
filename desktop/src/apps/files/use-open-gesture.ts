import { useRef, type MouseEvent, type PointerEvent } from "react";
import type { FileEntry } from "./files-types";

/** How an entry opens, the same in grid and list: a folder with one click; a
 *  file with a double click of the mouse, one tap, or Enter. With `single`
 *  (the phone's page) one click is always enough. */
export function useOpenGesture(file: FileEntry, openFile: (file: FileEntry) => void, single = false) {
  // a click event does not tell in every browser what made it
  const last = useRef("");
  return {
    onPointerDown: (e: PointerEvent) => { last.current = e.pointerType; },
    onKeyDown: () => { last.current = ""; },
    onClick: (e: MouseEvent) => {
      const byKey = e.detail === 0;
      if (file.is_dir || single || byKey || last.current === "touch" || last.current === "pen") openFile(file);
    },
    onDoubleClick: () => {
      if (!file.is_dir && !single && last.current !== "touch" && last.current !== "pen") openFile(file);
    },
  };
}
