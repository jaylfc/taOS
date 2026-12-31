import { formatMb, formatNetRate, formatRate, gigabytes, hardwareLabel, join, percent, temperature, type HwShape } from "./format";
import { gpuList, hasNpu, temperatures, type GpuDisplay } from "./gpus";
import { MeterLine } from "./MeterLine";
import { Sparkline } from "./Sparkline";
import { CoreBars, coreWords } from "./CoreBars";
import type { ActivityData, History } from "./types";
import type { Menu } from "./use-menu";

interface Shared { data: ActivityData; history: History; card?: boolean; menu: Menu; device?: string }

const on = (device?: string) => device ? ` on ${device}` : "";

/** The line of a part that another machine could not read. */
function Unread({ title, data, card, menu, device }: Omit<Shared, "history"> & { title: string }) {
  return data.unread?.includes(title) ? <MeterLine title={title} card={card} device={device} menu={menu} /> : null;
}

function processorName(hw: HwShape & { board?: string }): string {
  const parts = [hw.board ?? "", hardwareLabel("cpu", hw), hw.cpu?.arch ?? ""];
  return join(parts.filter((p, i) =>
    p && p !== "CPU" && parts.findIndex((q) => q.toLowerCase() === p.toLowerCase()) === i));
}

function Processor({ data, history, card, menu, device }: Shared) {
  const { cpu, hardware } = data;
  const cores = cpu.cores ?? [];
  const max = Math.max(0, ...cores.map((c) => c.freq_khz ?? 0));
  const ghz = max > 0 ? `${(max / 1e6).toFixed(1)} GHz` : "";
  const temps = temperatures(data);
  const note = join([
    card && ghz, processorName(hardware),
    cpu.load_avg && `load ${cpu.load_avg.map((v) => v.toFixed(2)).join(" ")}`,
  ]);
  return (
    <MeterLine
      title="Processor" card={card} device={device} menu={menu}
      detail={join([card && cores.length ? `${cores.length} cores` : ghz, temps.cpu !== null && temperature(temps.cpu)])}
      note={(note || cores.length > 0) && (
        <>
          <div>{note}</div>
          {cores.length > 0 && <div className="tabular-nums">{cores.map(coreWords).join("; ")}</div>}
        </>
      )}
      value={typeof cpu.overall_percent === "number" ? percent(cpu.overall_percent) : ""}
      sub={card || !cores.length ? "" : `all ${cores.length} cores`}
      chart={<Sparkline format={percent} series={[{ name: "Processor", values: history.cpu ?? [] }]} />}
      extra={!card && <CoreBars cores={cores} narrow={!!device} label={`Load of each processor core${on(device)}`} />}
    />
  );
}

function Memory({ data, history, card, menu, device }: Shared) {
  const { memory } = data;
  const zram = Array.isArray(data.zram) ? data.zram : [];
  if (!(memory.total_mb > 0)) return <Unread title="Memory" data={data} menu={menu} device={device} />;
  const note = [
    memory.swap_total_mb > 0 &&
      `Swap ${formatMb(memory.swap_used_mb)} of ${formatMb(memory.swap_total_mb)}, ${percent(memory.swap_percent)}`,
    ...zram.map((z) => `${z.device}: ${formatMb(z.compr_mb)} holds ${formatMb(z.orig_mb)} (${z.ratio.toFixed(1)}\u00d7)`),
  ].filter(Boolean) as string[];
  return (
    <MeterLine
      title="Memory" card={card} device={device} menu={menu}
      detail={`${gigabytes(memory.used_mb)} of ${gigabytes(memory.total_mb)} GB`}
      note={note.length > 0 && note.map((n) => <div key={n}>{n}</div>)}
      value={memory.percent === null ? "" : percent(memory.percent)}
      sub={!card && memory.swap_used_mb > 0 ? `${formatMb(memory.swap_used_mb)} swapped` : ""}
      chart={<Sparkline format={percent} series={[{ name: "Memory", values: history.mem ?? [] }]} />}
    />
  );
}

function Gpu({ gpu, index, total, data, history, card, menu, device }: Shared & { gpu: GpuDisplay; index: number; total: number }) {
  const temp = gpu.temperature ?? temperatures(data).gpu;
  const hasLoad = typeof gpu.load?.load_percent === "number";
  const hasVram = typeof gpu.vram_percent === "number";
  const title = total > 1 ? `Graphics card ${index + 1}` : "Graphics card";
  const vram = gpu.vram_total_mb && gpu.vram_used_mb !== null
    ? `${gigabytes(gpu.vram_used_mb)} of ${gigabytes(gpu.vram_total_mb)} GB` : "";
  const freq = gpu.load?.freq_hz;
  const note = join([
    freq ? `${Math.round(freq / 1e6)} MHz` : "",
    gpu.load?.freq_max_hz ? `max ${Math.round(gpu.load.freq_max_hz / 1e6)} MHz` : "",
    hasLoad && hasVram && `memory ${percent(gpu.vram_percent!)}`,
    hasVram && vram,
    gpu.shared_memory && "Shares system memory",
  ]);
  const series = [
    ...(hasLoad ? [{ name: `${title} load`, values: history[`gpu.${index}.load`] ?? [] }] : []),
    ...(hasVram ? [{ name: `${title} memory`, values: history[`gpu.${index}.vram`] ?? [] }] : []),
  ];
  return (
    <MeterLine
      title={title} card={card} device={device} menu={menu}
      detail={join([gpu.model || gpu.type?.toUpperCase(), temp !== null && temperature(temp), typeof gpu.watts === "number" && `${Math.round(gpu.watts)} W`])}
      note={note}
      message={hasLoad || hasVram ? "" : gpu.shared_memory ? "Shares system memory" : "Stats unavailable"}
      value={hasLoad ? percent(gpu.load!.load_percent!) : hasVram ? percent(gpu.vram_percent!) : ""}
      sub={card ? "" : vram}
      legend={series.length > 1 ? ["Load", "Memory"] : undefined}
      chart={<Sparkline format={percent} series={series} />}
    />
  );
}

function Npu({ data, history, card, menu, device }: Shared) {
  const { npu } = data;
  if (!hasNpu(data)) return null;
  const cores = npu.cores ?? [];
  const temp = temperatures(data).npu;
  const known = cores.flatMap((c) => c.load_percent ?? []);
  const samples = history.npu ?? (device && known.length ? [known.reduce((a, b) => a + b, 0) / known.length] : []);
  return (
    <MeterLine
      title="NPU" card={card} device={device} menu={menu}
      detail={join([npu.type, npu.tops ? `${npu.tops} TOPS` : "", temp !== null && temperature(temp)])}
      note={(npu.freq_hz || cores.length > 0) && (
        <>
          {npu.freq_hz ? <div>{`${(npu.freq_hz / 1e9).toFixed(2)} GHz`}</div> : null}
          {cores.length > 0 && <div>{cores.map(coreWords).join("; ")}</div>}
        </>
      )}
      message={cores.length ? "" : "Per-core readings need debugfs access on the controller."}
      value={cores.length && samples.length ? percent(samples[samples.length - 1]!) : ""}
      sub={!card && cores.length ? `average of ${cores.length} cores` : ""}
      chart={<Sparkline format={percent} series={[{ name: "NPU", values: samples }]} />}
      extra={!card && <CoreBars cores={cores} narrow={!!device} label={`Load of each NPU core${on(device)}`} />}
    />
  );
}

function Network({ data, history, card, menu, device }: Shared) {
  const net = Array.isArray(data.network) ? data.network : [];
  if (!net.length) return <Unread title="Network" data={data} menu={menu} device={device} />;
  const now = (way: "rx_bps" | "tx_bps") => {
    const known = net.flatMap((n) => n[way] ?? []);
    return device && known.length ? [known.reduce((a, b) => a + b, 0)] : [];
  };
  const rx = history.netRx ?? now("rx_bps");
  const tx = history.netTx ?? now("tx_bps");
  const rate = (v: number | null) => v === null ? "not known" : formatNetRate(v);
  return (
    <MeterLine
      title="Network" card={card} device={device} menu={menu} legend={["In", "Out"]}
      note={net.map((n) => <div key={n.name}>{`${n.name}: ${rate(n.rx_bps)} in, ${rate(n.tx_bps)} out`}</div>)}
      value={rx.length ? `${formatNetRate(rx[rx.length - 1]!)}${device ? " in" : ""}` : ""}
      sub={tx.length ? `${formatNetRate(tx[tx.length - 1]!)} out` : ""}
      chart={<Sparkline max={0} format={formatNetRate} series={[{ name: "Network in", values: rx }, { name: "Network out", values: tx }]} />}
    />
  );
}

function Drives({ data, history, card, menu, device }: Shared) {
  const { disk } = data;
  const sized = disk.total_gb > 0;
  const io = disk.io_rate;
  if (!sized && !io) return <Unread title="Drives" data={data} menu={menu} device={device} />;
  const free = disk.total_gb - disk.used_gb;
  return (
    <MeterLine
      title="Drives" card={card} device={device} menu={menu} legend={io ? ["Read", "Written"] : undefined}
      note={disk.drives ? disk.drives.map((d) => <div key={d.name}>{`${d.name}: ${d.used_gb} of ${d.total_gb} GB used`}</div>) : join([
        sized && `${disk.used_gb} of ${disk.total_gb} GB used`,
        io && `read ${formatRate(io.read_bps)}, written ${formatRate(io.write_bps)}`,
      ])}
      value={sized ? `${Math.round(disk.usage_percent)} % full` : ""}
      sub={sized ? `${free >= 1024 ? `${(free / 1024).toFixed(1)} TB` : `${free} GB`} free` : ""}
      chart={io ? <Sparkline max={0} format={formatRate} series={[
        { name: "Drives read", values: history.diskRead ?? [] },
        { name: "Drives written", values: history.diskWrite ?? [] },
      ]} /> : null}
    />
  );
}

function Temperatures({ data, history, card, menu, device }: Shared) {
  const zones = data.thermal ?? [];
  const rest = temperatures(data).rest;
  if (!rest.length) return <Unread title="Temperatures" data={data} menu={menu} device={device} />;
  const samples = history.temp ?? [];
  return (
    <MeterLine
      title="Temperatures" card={card} device={device} menu={menu}
      detail={rest.map((z) => `${z.name} ${temperature(z.temp_c)}`).join(", ")}
      value={`${Math.round(Math.max(...zones.map((z) => z.temp_c)))} \u00b0C`}
      sub="hottest"
      chart={<Sparkline max={Math.max(100, ...samples)} format={(v) => `${Math.round(v)} \u00b0C`} series={[{ name: "Hottest zone", values: samples }]} />}
    />
  );
}

/** A line for each part the controller reports; an unreported part has none. */
export function Meters(props: Shared) {
  const gpus = gpuList(props.data);
  return (
    <div className={props.card ? "flex flex-col gap-3" : "flex flex-col"}>
      <Processor {...props} />
      <Memory {...props} />
      {!gpus.length && <Unread {...props} title="Graphics card" />}
      {gpus.map((gpu, i) => <Gpu key={i} {...props} gpu={gpu} index={i} total={gpus.length} />)}
      <Npu {...props} />
      <Network {...props} />
      <Drives {...props} />
      <Temperatures {...props} />
    </div>
  );
}
