import { useEffect, useRef, useState } from "react";
import type { ExternalAgentSummary } from "./names";

export function useExternalRegistry() {
  const [externalAgents, setExternalAgents] = useState<ExternalAgentSummary[]>([]);
  const [externalRegistryLoaded, setExternalRegistryLoaded] = useState(false);
  const registryReqSeq = useRef(0);

  // Reload the external registry roster so a rename (which updates a registry
  // display_name, not a project_members row) is reflected in the label. Members
  // list alone does not carry the display_name, so onRefresh is not enough.
  const reloadExternalRegistry = () => {
    const seq = ++registryReqSeq.current;
    return fetch("/api/agents/registry", { credentials: "include" })
      .then((r) => (r.ok ? r.json() : []))
      .then((rows) => {
        if (seq !== registryReqSeq.current) return;
        if (Array.isArray(rows)) {
          const active = rows.filter(
            (e: { origin?: string; status?: string }) =>
              e.origin === "external-selfjoin" && e.status === "active",
          );
          setExternalAgents(
            active.map(
              (e: { handle?: string; canonical_id?: string; display_name?: string; framework?: string }) => ({
                handle: e.handle || "",
                canonical_id: e.canonical_id,
                display_name: e.display_name,
                framework: e.framework,
              }),
            ),
          );
        }
        setExternalRegistryLoaded(true);
      })
      .catch(() => {
        if (seq === registryReqSeq.current) setExternalRegistryLoaded(true);
      });
  };

  useEffect(() => {
    let cancelled = false;
    const seq = ++registryReqSeq.current;
    fetch("/api/agents/registry", { credentials: "include" })
      .then((r) => (r.ok ? r.json() : []))
      .then((rows) => {
        if (cancelled) return;
        if (seq !== registryReqSeq.current) return;
        if (Array.isArray(rows)) {
          const active = rows.filter(
            (entry: { origin?: string; status?: string }) =>
              entry.origin === "external-selfjoin" && entry.status === "active",
          );
          setExternalAgents(
            active.map(
              (entry: {
                handle?: string;
                canonical_id?: string;
                display_name?: string;
                framework?: string;
              }) => ({
                handle: entry.handle || "",
                canonical_id: entry.canonical_id,
                display_name: entry.display_name,
                framework: entry.framework,
              }),
            ),
          );
        }
        setExternalRegistryLoaded(true);
      })
      .catch(() => {
        if (!cancelled) setExternalRegistryLoaded(true);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  return { externalAgents, externalRegistryLoaded, reloadExternalRegistry };
}
