import { useEffect, useRef, useState } from "react";
import { createSseConnection } from "@/lib/sse";
import {
  fetchModelActivity, mergeModelActivityEvents, modelActivityStreamUrl,
  MAX_MODEL_ACTIVITY_EVENTS, type ModelActivityEvent, type ModelActivityFilters,
} from "@/lib/model-activity-api";

/** Ring kept in memory, shorter than the server's 500 on purpose. */
const MAX_EVENTS = MAX_MODEL_ACTIVITY_EVENTS;
/** No SSE replay: the history fetch already delivered that window. */
const STREAM_REPLAY = 0;
/** Cap on the seq de-dupe set, mirroring lib/sse.ts MAX_SEEN_IDS. */
const MAX_SEEN_SEQS = 512;

function union(existing: string[], incoming: string[]): string[] {
  const out = new Set(existing);
  for (const value of incoming) {
    if (value) out.add(value);
  }
  return [...out].sort();
}

/** #208: history from GET /api/activity/models, kept live over SSE. */
export function useModelActivity() {
  const [worker, setWorker] = useState("");
  const [model, setModel] = useState("");
  const [event, setEvent] = useState("");
  const [events, setEvents] = useState<ModelActivityEvent[]>([]);
  const [workers, setWorkers] = useState<string[]>([]);
  const [models, setModels] = useState<string[]>([]);
  const [eventTypes, setEventTypes] = useState<string[]>([]);
  const [loading, setLoading] = useState(true);
  const [live, setLive] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [reloadKey, setReloadKey] = useState(0);

  const seen = useRef<{ order: number[]; set: Set<number> }>({ order: [], set: new Set() });

  useEffect(() => {
    const active: ModelActivityFilters = {};
    if (worker) active.worker = worker;
    if (model) active.model = model;
    if (event) active.event = event;

    let cancelled = false;
    seen.current = { order: [], set: new Set() };
    setEvents([]);
    setLoading(true);
    setError(null);

    const markSeen = (seq: number): boolean => {
      const s = seen.current;
      if (s.set.has(seq)) return false;
      s.set.add(seq);
      s.order.push(seq);
      if (s.order.length > MAX_SEEN_SEQS) {
        const oldest = s.order.shift();
        if (oldest !== undefined) s.set.delete(oldest);
      }
      return true;
    };

    const absorb = (incoming: ModelActivityEvent[]) => {
      if (incoming.length === 0) return;
      setWorkers((prev) => union(prev, incoming.map((e) => e.worker)));
      setModels((prev) => union(prev, incoming.map((e) => e.model)));
    };

    fetchModelActivity({ ...active, limit: MAX_EVENTS })
      .then((res) => {
        if (cancelled) return;
        for (const ev of res.events) markSeen(ev.seq);
        absorb(res.events);
        // MERGE, don't replace: live frames may already have landed while this
        // request was in flight, and with no SSE replay a replace would drop
        // them for good.
        setEvents((prev) => mergeModelActivityEvents(res.events, prev));
        if (res.event_types.length > 0) setEventTypes(res.event_types);
      })
      .catch((e: unknown) => {
        if (cancelled) return;
        setError(e instanceof Error ? e.message : "Failed to load model activity");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });

    // SSE needs a browser EventSource; degrade to history-only when the
    // environment has none (jsdom, older webviews) instead of throwing.
    const close = typeof EventSource === "undefined"
      ? () => {}
      : createSseConnection({
          url: modelActivityStreamUrl({ ...active, limit: STREAM_REPLAY }),
          onOpen: () => {
            if (!cancelled) setLive(true);
          },
          onError: () => {
            if (!cancelled) setLive(false);
          },
          onMessage: (msg) => {
            if (cancelled) return;
            let ev: ModelActivityEvent;
            try {
              ev = JSON.parse(msg.data) as ModelActivityEvent;
            } catch {
              return;
            }
            if (typeof ev?.seq !== "number" || !markSeen(ev.seq)) return;
            absorb([ev]);
            setEvents((prev) => mergeModelActivityEvents([ev], prev));
          },
          getMessageId: (msg) => msg.data,
        });

    return () => {
      cancelled = true;
      close();
      setLive(false);
    };
  }, [worker, model, event, reloadKey]);

  return {
    worker, model, event, setWorker, setModel, setEvent,
    /** "Show its activity": that one thing, whatever was filtered before. */
    showOnly: (only: { worker?: string; model?: string }) => {
      setWorker(only.worker ?? "");
      setModel(only.model ?? "");
      setEvent("");
    },
    events, workers, models, eventTypes, loading, live, error,
    reload: () => setReloadKey((k) => k + 1),
  };
}

export type ModelFeed = ReturnType<typeof useModelActivity>;
