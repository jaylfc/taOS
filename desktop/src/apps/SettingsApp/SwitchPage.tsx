import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { Toggle } from "@/components/look";
import { withCsrf } from "@/lib/csrf";
import { Group, Loading, Problem, Row } from "./parts";

interface Answer {
  enabled: boolean;
  [key: string]: unknown;
}

/** A page with one switch the controller keeps. It shows only what the
 *  controller said: nothing before the first answer, and after a save that
 *  failed it reads again, since the change may have been made in part. */
export function SwitchPage({ url, name, label, setting, id, failed: failedText, hint, locked }: {
  url: string;
  name: string;
  /** Name of the page for a screen reader. */
  label: string;
  setting: string;
  id: string;
  /** Said when the value could not be read. */
  failed: string;
  hint: (answer: Answer) => ReactNode;
  /** The switch cannot be used on this device. */
  locked?: (answer: Answer) => boolean;
}) {
  const [data, setData] = useState<Answer | null>(null);
  const [failed, setFailed] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const seq = useRef(0);

  const load = useCallback(async () => {
    const mine = ++seq.current;
    let problem: string | null = failedText;
    try {
      const res = await fetch(url, { credentials: "include" });
      if (mine !== seq.current) return;
      const body = await res.json().catch(() => null);
      if (mine !== seq.current) return;
      if (res.ok && typeof body?.enabled === "boolean") {
        setData(body);
        problem = null;
      }
    } catch {
      problem = "Could not reach taOS.";
    }
    if (mine !== seq.current) return;
    setFailed(problem);
    if (problem) setData(null);
  }, [url, failedText]);

  useEffect(() => {
    void load();
    return () => { seq.current += 1; };
  }, [load]);

  const toggle = async (next: boolean) => {
    const mine = ++seq.current;
    setBusy(true);
    setError(null);
    let problem: string | null = null;
    try {
      const res = await fetch(url, withCsrf({
        method: "PUT",
        credentials: "include",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ enabled: next }),
      }));
      const body = await res.json().catch(() => null);
      if (mine !== seq.current) return;
      if (res.ok && typeof body?.enabled === "boolean") setData((now) => ({ ...now, ...body }));
      else problem = body?.error || body?.detail || `Failed to save (${res.status})`;
    } catch {
      problem = "Could not reach taOS.";
    }
    if (mine !== seq.current) return;
    if (problem) {
      setError(problem);
      await load();
    }
    setBusy(false);
  };

  return (
    <section aria-label={label}>
      {error && <Problem>{error}</Problem>}
      {failed && <Problem role={error ? "status" : "alert"} onRetry={() => { setFailed(null); void load(); }}>{failed}</Problem>}
      {!data && !failed && <Loading />}
      {data && (
        <Group label={`${name} switch`}>
          <Row title={name} setting={setting} htmlFor={id} hint={hint(data)}>
            <Toggle id={id} label={name} checked={data.enabled} disabled={busy || !!locked?.(data)} onChange={(v) => void toggle(v)} />
          </Row>
        </Group>
      )}
    </section>
  );
}
