import { useCallback, useRef, useState } from "react";
import { ApiError, apiFetch, said } from "./files-api";

export interface TrashItem {
  id: string;
  /** Where it was before, its name included. */
  path: string;
  deletedAt: string;
}

export interface TrashGroup {
  key: string;
  kind: "mine" | "folder" | "photos" | "agent";
  label: string;
  items: TrashItem[];
}

/** An agent's or a project's own folder, which has a bin of its own. */
export interface TrashSource {
  kind: "agent" | "project";
  key: string;
  label: string;
}

const SECTIONS = ["mine", "folder", "photos", "agents"] as const;
type Section = (typeof SECTIONS)[number];
type Row = { id: string; original_path: string; deleted_at: string; agent_name?: string };

const folderBin = (s: TrashSource) => s.kind === "agent"
  ? `/api/agents/${encodeURIComponent(s.key)}/workspace/trash`
  : `/api/projects/${encodeURIComponent(s.key)}/trash`;

const sameFolder = (a: TrashSource | null, b: TrashSource | null) => a?.kind === b?.kind && a?.key === b?.key;

const NOTHING: Record<Section, Row[]> = { mine: [], folder: [], photos: [], agents: [] };

/** All bins of the Files app. Each is read on its own: one that fails says so
 *  and the others stay. */
export function useTrash(agentName: (name: string) => string) {
  const [rows, setRows] = useState(NOTHING);
  const [errors, setErrors] = useState<Partial<Record<Section, string>>>({});
  const [loading, setLoading] = useState(false);
  const [busy, setBusy] = useState<ReadonlySet<string>>(new Set());
  const [source, setSource] = useState<TrashSource | null>(null);
  const shownSource = useRef<TrashSource | null>(null);
  const asked = useRef<Record<Section, number>>({ mine: 0, folder: 0, photos: 0, agents: 0 });

  const read = useCallback(async (section: Section, from: TrashSource | null) => {
    const turn = ++asked.current[section];
    const put = (list: Row[] | null, error?: string) => {
      if (turn !== asked.current[section]) return; // a newer question is on its way
      if (list) setRows((r) => ({ ...r, [section]: list }));
      setErrors((e) => ({ ...e, [section]: error }));
    };
    const url = section === "mine" ? "/api/workspace/trash"
      : section === "photos" ? "/api/photos/trash"
      : section === "agents" ? "/api/recycle"
      : from && folderBin(from);
    if (!url) return put([]);
    try {
      const data = await apiFetch<{ items?: Row[] }>(url);
      put(Array.isArray(data.items) ? data.items : []);
    } catch (e: unknown) {
      // somebody without access to Photos simply has no such bin
      if (section === "photos" && e instanceof ApiError && e.status === 403) return put([]);
      put(null, said(e, "The Recycle Bin could not be read."));
    }
  }, []);

  const readAll = useCallback(async (from: TrashSource | null) => {
    setLoading(true);
    await Promise.all(SECTIONS.map((s) => read(s, from)));
    setLoading(false);
  }, [read]);

  /** Opens the bins; `from` is the folder the person came from. */
  const open = useCallback((from: TrashSource | null) => {
    shownSource.current = from;
    setSource(from);
    setRows((r) => ({ ...r, folder: [] }));
    void readAll(from);
  }, [readAll]);
  const refresh = useCallback(() => readAll(source), [readAll, source]);

  /** null when it worked, else the reason. */
  const change = useCallback(async (section: Section, mark: string, url: string, opts: RequestInit, what: string): Promise<string | null> => {
    setBusy((b) => new Set(b).add(mark));
    try {
      await apiFetch(url, opts);
      // another folder's bin may be open by now: its rows stay its own
      if (section !== "folder" || sameFolder(shownSource.current, source)) await read(section, source);
      return null;
    } catch (e: unknown) {
      return `${what} ${said(e, "The controller did not answer.")}`;
    } finally {
      setBusy((b) => { const n = new Set(b); n.delete(mark); return n; });
    }
  }, [read, source]);

  const base = (g: TrashGroup) => g.kind === "mine" ? "/api/workspace/trash"
    : g.kind === "photos" ? "/api/photos/trash"
    : folderBin(source!);
  const section = (g: TrashGroup): Section => (g.kind === "agent" ? "agents" : g.kind);
  const agentBin = (g: TrashGroup) => `/api/agents/${encodeURIComponent(g.key.slice("agent:".length))}/recycle`;

  // Restore has no question before it, so the page itself says what went wrong.
  const restore = async (g: TrashGroup, item: TrashItem) => {
    const reason = await sendRestore(g, item);
    if (reason === null || (section(g) === "folder" && !sameFolder(shownSource.current, source))) return;
    setErrors((all) => ({ ...all, [section(g)]: reason }));
  };
  const sendRestore = (g: TrashGroup, item: TrashItem) => change(
    section(g), `${g.key}/${item.id}`,
    g.kind === "agent" ? `${agentBin(g)}/restore` : `${base(g)}/${encodeURIComponent(item.id)}/restore`,
    g.kind === "agent"
      ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ id: item.id }) }
      : { method: "POST" },
    "Not restored.",
  );
  const purge = (g: TrashGroup, item: TrashItem) => change(
    section(g), `${g.key}/${item.id}`,
    `${g.kind === "agent" ? agentBin(g) : base(g)}/${encodeURIComponent(item.id)}`,
    { method: "DELETE" }, "Not deleted.",
  );
  const emptyMine = () => change("mine", "mine", "/api/workspace/trash", { method: "DELETE" }, "Not emptied.");

  const items = (list: Row[]): TrashItem[] => list
    .map((r) => ({ id: r.id, path: r.original_path, deletedAt: r.deleted_at }))
    .sort((a, b) => new Date(b.deletedAt).getTime() - new Date(a.deletedAt).getTime());
  const groups: TrashGroup[] = [
    { key: "mine", kind: "mine" as const, label: "My Files", items: items(rows.mine) },
    { key: "folder", kind: "folder" as const, label: source ? `${source.label}, workspace` : "", items: items(rows.folder) },
    { key: "photos", kind: "photos" as const, label: "Photos", items: items(rows.photos) },
    ...[...new Set(rows.agents.map((r) => r.agent_name ?? ""))].map((name) => ({
      key: `agent:${name}`, kind: "agent" as const, label: agentName(name),
      items: items(rows.agents.filter((r) => r.agent_name === name)),
    })),
  ].filter((g) => g.items.length > 0);

  return {
    groups, loading, busy, open, refresh, restore, purge, emptyMine,
    errors: [...new Set(SECTIONS.map((s) => errors[s]).filter((e): e is string => !!e))],
    dismissErrors: () => setErrors({}),
  };
}

export type Trash = ReturnType<typeof useTrash>;
