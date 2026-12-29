import { useState } from "react";
import { Copy, ExternalLink } from "lucide-react";
import { PillButton } from "@/components/look";
import { copyText } from "@/lib/clipboard";
import { RestartProgressModal } from "./_shared";
import { Group, Loading, Problem, Row } from "./parts";
import { isObject, useRead } from "./use-read";

export function ControllerSection() {
  const version = useRead("/api/version", (b) =>
    isObject(b) ? { host: typeof b.mdns_hostname === "string" && b.mdns_hostname ? b.mdns_hostname : null } : null);
  const [copied, setCopied] = useState<"" | "yes" | "no">("");
  const [restart, setRestart] = useState<"idle" | "asking" | "running">("idle");
  const [error, setError] = useState<string | null>(null);

  const url = version.data?.host ? `http://${version.data.host}:${window.location.port || "6969"}` : null;
  const copy = async () => {
    if (url) setCopied((await copyText(url)) ? "yes" : "no");
  };

  const startRestart = async () => {
    setRestart("asking");
    setError(null);
    let started = false;
    try {
      started = (await fetch("/api/system/restart/prepare", { method: "POST" })).ok;
    } catch { /* told below */ }
    if (!started) setError("Could not start the restart. Nothing was restarted.");
    setRestart(started ? "running" : "idle");
  };

  return (
    <section aria-label="Controller">
      {version.failed && <Problem onRetry={version.reload}>Could not read the address of the controller.</Problem>}
      {!version.data && version.busy && <Loading />}
      {url && (
        <Group label="Address">
          <Row title="Local address" setting="controller.address"
            hint={(
              <>
                <a href={url} target="_blank" rel="noopener noreferrer" className="select-text rounded text-accent-strong underline-offset-2 outline-none hover:underline focus-visible:ring-2 focus-visible:ring-accent">{url}</a>
                {copied && (
                  <span role="status" className={`block ${copied === "no" ? "text-shell-danger" : "text-shell-ok"}`}>
                    {copied === "no" ? "Copy failed, select the address to copy it" : "Copied"}
                  </span>
                )}
              </>
            )}
            menu={() => [
              { label: "Open in a new tab", icon: <ExternalLink size={14} />, action: () => window.open(url, "_blank", "noopener") },
              { label: "Copy address", icon: <Copy size={14} />, action: () => void copy() },
            ]}
          >
            <PillButton icon={Copy} accessibleName="Copy local address" onClick={() => void copy()}>Copy</PillButton>
          </Row>
        </Group>
      )}
      {error && <Problem>{error}</Problem>}
      <Group label="Restart">
        <Row title="Restart taOS" setting="controller.restart" hint="For a change that only counts after a restart. Your agents are prepared first.">
          <PillButton accessibleName="Restart taOS server" disabled={restart !== "idle"} onClick={() => void startRestart()}>
            {restart === "asking" ? "Starting..." : "Restart"}
          </PillButton>
        </Row>
      </Group>
      {restart === "running" && <RestartProgressModal onClose={() => setRestart("idle")} />}
    </section>
  );
}
