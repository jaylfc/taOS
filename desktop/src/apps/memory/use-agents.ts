import { useRef, useState } from "react";
import { agentConfigUrl, call, unsure, whyOf } from "./api";
import type { Said } from "./PageFrame";
import type { Agent, Schema, Values } from "./types";
import { useRead } from "./use-read";
import { title } from "./words";

export const LAYERS = [
  { id: "archive", title: "Kept events", detail: "Everything said and done" },
  { id: "catalog", title: "Sessions", detail: "Events sorted by day and subject" },
  { id: "vector", title: "Search index", detail: "Finding by meaning" },
  { id: "kg", title: "Facts", detail: "Who, what and how they connect" },
  { id: "crystal", title: "Summaries", detail: "Short stories of sessions" },
];

export const agentTitle = (a: Agent) => a.display_name || a.name;
export const agentLine = (a: Agent, config?: Values) =>
  typeof config?.strategy === "string" && config.strategy ? `${title(config.strategy)} strategy`
    : a.memory_mode ? `${title(a.memory_mode)} memory` : "";

/** The chosen agent's memory settings. They are changed only over what was
 *  read, one change at a time, sent whole with the change in them. */
export function useAgents(showing: boolean, admin: boolean, onRefused: () => void) {
  const [name, setName] = useState("");
  const [said, setSaid] = useState<Said>({ error: "", notice: "" });
  const [saving, setSaving] = useState(false);
  const busy = useRef(false);
  const chosen = useRef("");
  chosen.current = name;
  const [lines, setLines] = useState<Record<string, Values>>({});

  const config = useRead<Values>(showing && admin && name ? name : null,
    async () => {
      const value = await call<Values>(agentConfigUrl(name));
      if (Array.isArray(value)) throw new Error("not settings");
      return value;
    }, onRefused, (value, of) => setLines((l) => ({ ...l, [of]: value })));
  const schema = useRead<Schema>(showing && admin ? "schema" : null,
    () => call<Schema>("/api/memory/backend/settings-schema"), onRefused);

  const save = async (key: string, value: unknown) => {
    const read = config.data;
    // while it is being read again, what was read may no longer be what is kept
    if (!read || config.loading || config.error || busy.current) return;
    const of = name;
    busy.current = true;
    setSaving(true);
    setSaid({ error: "", notice: "" });
    try {
      const stored = await call<Values>(agentConfigUrl(of), "PUT", { ...read, [key]: value });
      setLines((l) => ({ ...l, [of]: stored }));
      if (chosen.current === of) {
        config.put(stored);
        setSaid({ error: "", notice: "Saved." });
      }
    } catch (e) {
      if (whyOf(e) === "refused") onRefused();
      if (chosen.current === of) {
        setSaid({ notice: "", error: unsure(e)
          ? "The controller did not answer. Look again before trying once more."
          : "Not saved: the controller did not accept this change." });
        config.reload(); // what is really there
      }
    }
    busy.current = false;
    setSaving(false);
  };

  return {
    name, config, schema, said, saving, lines, save,
    choose: (next: string) => {
      if (next === chosen.current) return;
      setName(next);
      setSaid({ error: "", notice: "" });
    },
  };
}

export type AgentsState = ReturnType<typeof useAgents>;
