import { useState } from "react";
import { call, list } from "./api";
import type { Session, SessionLines } from "./types";
import { useRead } from "./use-read";
import { today } from "./words";

/** The day, the search and the open session. Held by the app, not the page, so
 *  they are still there on the way back; never stored or put in the address. */
export function useSessions(showing: boolean) {
  const [date, setDate] = useState(today);
  const [query, setQuery] = useState("");
  const [typed, setTyped] = useState("");
  const [view, setView] = useState<"calendar" | "list">("calendar");
  const [open, setOpen] = useState(0);

  const day = useRead<Session[]>(showing && !query ? date : null,
    () => list<Session>(`/api/memory/catalog/date/${date}`));
  const found = useRead<Session[]>(showing && query ? query : null,
    () => list<Session>(`/api/memory/catalog/search?q=${encodeURIComponent(query)}`));
  const reader = useRead<SessionLines>(showing && open ? String(open) : null,
    () => call<SessionLines>(`/api/memory/catalog/session/${open}/context`));

  return {
    date, query, typed, view, open, setView, setOpen,
    rows: query ? found : day,
    reader,
    showDay: (d: string) => {
      if (d === date && !query) day.reload();
      setDate(d);
      setQuery("");
      setTyped("");
      setOpen(0);
    },
    type: (text: string) => {
      setTyped(text);
      if (!text.trim() && query) { setQuery(""); setOpen(0); }
    },
    search: () => {
      const q = typed.trim();
      if (!q) return;
      if (q === query) found.reload();
      setQuery(q);
      setOpen(0);
    },
    clear: () => { setQuery(""); setTyped(""); setOpen(0); },
  };
}

export type Sessions = ReturnType<typeof useSessions>;
