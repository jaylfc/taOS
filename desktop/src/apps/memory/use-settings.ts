import { useEffect, useRef, useState } from "react";
import { call, list, unsure, whyOf } from "./api";
import type { Said } from "./PageFrame";
import type { Endpoint, Schema, SchemaProperty, Values } from "./types";
import type { MemoryData } from "./use-memory-data";
import { useRead } from "./use-read";
import { cron, secretKey, title } from "./words";

export const LOCAL_SERVICE = "http://localhost:7900";
const ORDER = ["default_strategy", "processing_schedule", "enricher_model", "crystallize_enabled", "secret_filter_mode",
  "retention_hot_threshold", "retention_warm_threshold", "retention_cold_threshold", "archive_compress_days"];

export interface Field {
  key: string; title: string; help: string; kind: "bool" | "choice" | "number" | "text";
  value: unknown; choices: string[]; secret: boolean; hint: string; problem: string;
}

const numeric = (p?: SchemaProperty) => p?.type === "number" || p?.type === "integer";

export function problemWith(p: SchemaProperty | undefined, value: unknown): string {
  if (!p || !numeric(p)) return "";
  const text = String(value).trim();
  const n = Number(text);
  if (!text || !Number.isFinite(n)) return "Type a number.";
  if (p.type === "integer" && !Number.isInteger(n)) return "Type a whole number.";
  const { minimum: lo, maximum: hi } = p;
  const low = lo !== undefined && n < lo, high = hi !== undefined && n > hi;
  if ((low || high) && lo !== undefined && hi !== undefined) return `Between ${lo} and ${hi}.`;
  if (low) return `At least ${lo}.`;
  if (high) return `At most ${hi}.`;
  return "";
}

export interface ModelChoice {
  id: string;
}

/** The settings form, the memory model and the service address. One change at a time. */
export function useSettings(showing: boolean, admin: boolean, data: MemoryData, onRefused: () => void) {
  const [edits, setEdits] = useState<Values>({});
  const [said, setSaid] = useState<Said>({ error: "", notice: "" });
  const [busy, setBusy] = useState("");
  const running = useRef(false);
  const [picking, setPicking] = useState(false);

  const schema = useRead<Schema>(showing && admin ? "schema" : null,
    () => call<Schema>("/api/memory/backend/settings-schema"), onRefused);
  const values = useRead<Values>(showing && admin ? "settings" : null,
    () => call<Values>("/api/memory/settings"), onRefused);
  const choices = useRead<string[]>(picking ? "providers" : null, async () => {
    const providers = await list<{ models?: (string | { id?: string; name?: string })[] }>("/api/providers");
    const ids = providers.flatMap((p) => (p.models ?? []).map((m) => (typeof m === "string" ? m : m.id || m.name || "")));
    return [...new Set(ids.filter(Boolean))].sort((a, b) => a.localeCompare(b, "en", { sensitivity: "base" }));
  });

  // the change nobody confirmed, until what it touched has been read again
  const [doubt, setDoubt] = useState<"" | "settings" | "model" | "service">("");
  const reread = doubt === "settings" ? values : doubt === "model" ? data.model
    : doubt === "service" ? data.endpoint : null;
  const settled = !!reread && !reread.loading && !reread.error && reread.data !== undefined;
  useEffect(() => {
    if (!settled) return;
    setDoubt("");
    setSaid({ error: "", notice: "Shown now is what the controller has." });
  }, [settled]);
  const props = schema.data?.properties ?? {};
  const loaded = !!schema.data && !!values.data;
  const keys = [...ORDER.filter((k) => k in props), ...Object.keys(props).filter((k) => !ORDER.includes(k))];
  const fields: Field[] = !loaded ? [] : keys.map((key) => {
    const p = props[key]!;
    const secret = secretKey(key);
    const kind = p.type === "boolean" ? "bool" : p.enum ? "choice" : numeric(p) ? "number" : "text";
    let value = key in edits ? edits[key] : secret ? "" : values.data![key] ?? p.default;
    if (kind === "number" || kind === "text") value = value === undefined || value === null ? "" : String(value);
    return {
      key, kind, secret, value,
      title: p.title ?? title(key), help: p.description ?? "", choices: p.enum ?? [],
      hint: key === "processing_schedule" ? cron(String(value ?? "")) : "",
      problem: key in edits ? problemWith(p, edits[key]) : "",
    };
  });
  const dirty = Object.keys(edits).length > 0;
  const canSave = loaded && dirty && !busy && admin && fields.every((f) => !f.problem);

  const quiet = () => {
    setDoubt("");
    setSaid({ error: "", notice: "" });
  };

  const edit = (key: string, value: unknown) => {
    const stored = values.data?.[key];
    const same = secretKey(key) ? value === ""
      : typeof value === "boolean" ? stored === value : String(stored ?? "") === String(value);
    setEdits((e) => {
      const next = { ...e, [key]: value };
      if (same) delete next[key];
      return next;
    });
    quiet();
  };

  /** Runs one change; says what happened; the guard is taken at the door. */
  const change = async <T,>(op: "settings" | "model" | "service", send: () => Promise<T>, done: (value: T) => string, failed: () => void) => {
    if (running.current) return false;
    running.current = true;
    setBusy(op);
    quiet();
    let ok = false;
    try {
      const value = await send();
      setSaid({ error: "", notice: done(value) });
      ok = true;
    } catch (e) {
      if (whyOf(e) === "refused") onRefused();
      setSaid({ notice: "", error: whyOf(e) === "refused" ? "Only an administrator can change this."
        : unsure(e) ? "Could not confirm whether the change was saved. Look again before trying once more."
        : "Not saved: the controller did not accept this change." });
      if (unsure(e)) setDoubt(op);
      failed();
    }
    running.current = false;
    setBusy("");
    return ok;
  };

  const save = () => {
    if (!canSave) return;
    const changes: Values = {};
    for (const [key, value] of Object.entries(edits)) {
      changes[key] = numeric(props[key]) ? Number(String(value).trim()) : value;
    }
    void change("settings", () => call<Values>("/api/memory/settings", "PUT", changes),
      (stored) => { values.put(stored); setEdits({}); return "Settings saved."; },
      // show what is really there again, not what was typed
      () => { setEdits({}); values.reload(); });
  };

  const setModel = (model: string | null) =>
    change("model", () => call<{ model: string | null }>("/api/memory/model", "PUT", model ? { model } : { clear: true }),
      (answer) => {
        data.model.put({ supported: true, model: answer.model ?? null });
        return model ? `Memory now uses ${model}.` : "Using the built-in default.";
      },
      data.model.reload);

  const connect = (url: string) =>
    change("service", () => call<Endpoint>("/api/settings/memory-url", "PUT", { url }),
      (answer) => {
        data.endpoint.put(answer);
        data.stats.reload();
        return answer.reachable ? "Connected."
          : "Saved, but nothing answers there. Use the controller's own service to go back.";
      },
      data.endpoint.reload);

  return {
    schema, values, choices, fields, loaded, dirty, canSave, busy, said, edit, save, setModel, connect, quiet,
    picking, setPicking,
    discard: () => { setEdits({}); quiet(); },
  };
}

export type SettingsState = ReturnType<typeof useSettings>;
