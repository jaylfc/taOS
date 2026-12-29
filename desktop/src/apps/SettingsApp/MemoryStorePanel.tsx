import { useCallback, useEffect, useRef, useState } from "react";
import { AlertCircle, CheckCircle2 } from "lucide-react";
import { PillButton } from "@/components/look";
import { Group, Loading, Problem, Row, Spot } from "./parts";
import { useLatest } from "@/hooks/use-overlap";
import { withCsrf } from "@/lib/csrf";

interface StoreStatus {
  state: string;
  can_serve: boolean;
  message: string;
  next_step: string;
  convert_available: boolean;
}

interface ConvertRecord {
  state: string;
  ok?: boolean;
  message: string;
  backup_path?: string | null;
}

interface MemoryStoreData {
  status: StoreStatus | null;
  converting: boolean;
  last_convert: ConvertRecord | null;
}

const POLL_MS = 2000;

/** Settings -> Memory -> Memory store.
 *
 *  GET /api/memory-store reports what the taOSmd store check found and the last
 *  conversion; POST /api/memory-store/convert {confirm: true} starts the optional,
 *  one-way vector conversion in the background. The owner's confirmation here is
 *  the consent; an agent asking for the same thing raises a card in Decisions.
 *  The layout is one column, so it reads the same on a phone.
 */
export function MemoryStorePanel() {
  const [data, setData] = useState<MemoryStoreData | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [confirming, setConfirming] = useState(false);
  const [starting, setStarting] = useState(false);
  const mounted = useRef(true);
  useEffect(() => {
    mounted.current = true;
    return () => { mounted.current = false; };
  }, []);

  // polls overlap: an older answer must not bring a finished conversion back
  const take = useLatest();
  const load = useCallback(async () => {
    const newest = take();
    try {
      const res = await fetch("/api/memory-store", { credentials: "include" });
      const body = await res.json().catch(() => null);
      const usable = res.ok && typeof body?.converting === "boolean";
      if (!mounted.current || !newest(usable)) return;
      if (!usable) {
        setError("Could not load the memory store status.");
        return;
      }
      setError(null);
      setData(body as MemoryStoreData);
    } catch {
      if (mounted.current && newest(false)) setError("Could not reach taOS.");
    }
  }, [take]);

  useEffect(() => { void load(); }, [load]);

  const running = !!data?.converting || starting;
  useEffect(() => {
    if (!running) return;
    const t = setInterval(() => { void load(); }, POLL_MS);
    return () => clearInterval(t);
  }, [running, load]);

  const convert = async () => {
    setStarting(true);
    setError(null);
    try {
      const res = await fetch("/api/memory-store/convert", withCsrf({
        method: "POST",
        credentials: "include",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ confirm: true }),
      }));
      const body = await res.json().catch(() => null);
      if (!mounted.current) return;
      if (!res.ok) {
        setError(body?.error || body?.detail || `Could not start the conversion (${res.status}).`);
      } else if (body?.state === "consent_requested") {
        setError("Approval is needed first. Open Decisions to approve it.");
      }
      setConfirming(false);
      // what was asked before the conversion was taken on says nothing now
      take()();
      await load();
    } catch {
      if (mounted.current) setError("Could not reach taOS.");
    } finally {
      if (mounted.current) setStarting(false);
    }
  };

  const status = data?.status;
  const last = data?.last_convert;
  const showLast = last && last.state !== "running";
  const fine = status?.state === "current" || status?.state === "old";

  return (
    <section aria-label="Memory store">
      <Spot id="memory.store">
        {error && <Problem onRetry={() => void load()}>{error}</Problem>}
        {!data && !error && <Loading />}
        {data && (
          <Group title="Memory store">
            <Row
              title={status ? status.message : "The memory store has not been checked yet."}
              icon={fine ? <CheckCircle2 size={20} className="text-shell-ok" /> : <AlertCircle size={20} className="text-warning-text" />}
              hint={(data.converting || showLast) && (
                <>
                  {data.converting && (
                    <span role="status" className="block">
                      Converting. Your memories stay safe: taOSmd keeps a backup and puts everything back if anything fails.
                    </span>
                  )}
                  {showLast && (
                    <span role="status" className={last.ok ? "block" : "block text-warning-text"}>
                      {last.message}
                      {last.backup_path ? ` Backup: ${last.backup_path}` : ""}
                    </span>
                  )}
                </>
              )}
            >
              {status?.convert_available && !data.converting && !confirming && (
                <PillButton onClick={() => setConfirming(true)}>Convert vectors...</PillButton>
              )}
            </Row>
            {confirming && !data.converting && (
              <div className="flex min-w-0 flex-1 flex-col gap-3 py-1" role="group" aria-label="Confirm conversion">
                <p className="m-0 text-[13px] text-shell-text">
                  This is optional and one way: older taOSmd releases cannot read the store afterwards.
                  taOSmd takes a verified backup first and restores it if anything fails.
                </p>
                <div className="flex flex-wrap justify-end gap-2">
                  <PillButton onClick={() => setConfirming(false)}>Cancel</PillButton>
                  <PillButton variant="primary" disabled={starting} onClick={() => void convert()}>Convert now</PillButton>
                </div>
              </div>
            )}
          </Group>
        )}
      </Spot>
    </section>
  );
}
