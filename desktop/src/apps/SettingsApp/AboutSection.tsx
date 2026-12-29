import { Copy } from "lucide-react";
import { PillButton } from "@/components/look";
import { copyText } from "@/lib/clipboard";
import { Group, Loading, Problem, Row } from "./parts";
import { isObject, useRead } from "./use-read";

interface SystemAnswer {
  hardware?: {
    cpu?: { arch?: string; model?: string; cores?: number; soc?: string };
    ram_mb?: number;
    gpu?: { type?: string; model?: string; vram_mb?: number };
    npu?: { type?: string; tops?: number };
    disk?: { total_gb?: number; type?: string };
    os?: { distro?: string; version?: string };
  };
  resources?: { ram_total_mb?: number; disk_total_gb?: number };
}

const UNKNOWN = "Not known";
const kind = (type: string | undefined) => (!type ? UNKNOWN : type === "none" ? "None" : type);

/** The words for each part. What the controller does not report is unknown, never "none". */
function describe(data: SystemAnswer): [id: string, title: string, value: string][] {
  const hw = data.hardware ?? {};
  const cpu = hw.cpu?.model || hw.cpu?.soc;
  const ram = data.resources?.ram_total_mb ?? hw.ram_mb ?? 0;
  const disk = data.resources?.disk_total_gb ?? hw.disk?.total_gb ?? 0;
  const vram = hw.gpu?.vram_mb ?? 0;
  const tops = hw.npu?.tops ?? 0;
  return [
    ["about.cpu", "Processor", cpu
      ? `${cpu}${hw.cpu?.cores ? `, ${hw.cpu.cores} cores` : ""}${hw.cpu?.arch ? ` (${hw.cpu.arch})` : ""}` : UNKNOWN],
    ["about.gpu", "Graphics card", `${hw.gpu?.model || kind(hw.gpu?.type)}${vram > 0 ? ` (${(vram / 1024).toFixed(1)} GB)` : ""}`],
    ["about.npu", "AI processor (NPU)", `${kind(hw.npu?.type)}${tops > 0 ? `, ${tops} TOPS` : ""}`],
    ["about.ram", "Memory (RAM)", ram >= 1024 ? `${(ram / 1024).toFixed(1)} GB` : ram > 0 ? `${ram} MB` : UNKNOWN],
    ["about.disk", "Disk", disk > 0 ? `${disk} GB${hw.disk?.type ? ` ${hw.disk.type}` : ""}` : UNKNOWN],
    ["about.os", "Operating system", [hw.os?.distro, hw.os?.version].filter(Boolean).join(" ") || UNKNOWN],
  ];
}

function Fact({ id, title, value }: { id: string; title: string; value: string }) {
  return (
    <Row title={title} setting={id}
      menu={() => [{ label: `Copy ${title.toLowerCase()}`, icon: <Copy size={14} />, action: () => void copyText(value) }]}>
      <span className="select-text text-right text-sm text-shell-text/70 [overflow-wrap:anywhere]">{value}</span>
    </Row>
  );
}

export function AboutSection() {
  const system = useRead("/api/system", (b) => (isObject(b) && (b.hardware || b.resources) ? (b as SystemAnswer) : null));
  const version = useRead("/api/version", (b) => (isObject(b) && typeof b.version === "string" ? b.version : null));
  return (
    <section aria-label="System information">
      {version.failed && <Problem onRetry={version.reload}>Could not read the taOS version.</Problem>}
      {version.data && (
        <Group label="taOS"><Fact id="about.version" title="taOS version" value={version.data} /></Group>
      )}
      <Group title="Hardware" action={<PillButton onClick={() => void system.reload()} disabled={system.busy}>Detect again</PillButton>}>
        {system.data && describe(system.data).map(([id, title, value]) => <Fact key={id} id={id} title={title} value={value} />)}
      </Group>
      {system.failed && <Problem onRetry={system.reload}>Could not read the hardware.</Problem>}
      {!system.data && system.busy && <Loading />}
    </section>
  );
}
