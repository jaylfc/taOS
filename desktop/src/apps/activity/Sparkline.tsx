import { useLayoutEffect, useRef, useState } from "react";
import { SAMPLES } from "./history";

export interface Series { values: number[]; name: string }

const COLOURS = ["var(--color-shell-hue-blue)", "var(--color-shell-hue-purple)"];

/** "Processor: now 34 %, average 30 %, peak 61 %": the chart in words. */
export function summary(series: Series[], format: (v: number) => string): string {
  return series.map(({ name, values }) => {
    if (!values.length) return `${name}: no samples yet`;
    const average = values.reduce((a, b) => a + b, 0) / values.length;
    return `${name}: now ${format(values[values.length - 1]!)}, average ${format(average)}, peak ${format(Math.max(...values))}`;
  }).join(". ");
}

/** Thin lines on one axis, newest at the right. `max` 0 scales to the data.
 *  Nothing moves but the data, so there is no motion to reduce. */
export function Sparkline({ series, max = 100, format, height = 50 }: {
  series: Series[]; max?: number; format: (v: number) => string; height?: number;
}) {
  const box = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(430);
  useLayoutEffect(() => {
    const el = box.current;
    if (!el || typeof ResizeObserver === "undefined") return;
    const watch = new ResizeObserver(([entry]) => {
      const w = Math.round(entry!.contentRect.width);
      if (w > 0) setWidth(w);
    });
    watch.observe(el);
    return () => watch.disconnect();
  }, []);

  const top = max > 0 ? max : Math.max(1, ...series.flatMap((s) => s.values)) * 1.2;
  const inner = width - 5;
  const step = inner / (SAMPLES - 1);
  const words = summary(series, format);

  return (
    <div ref={box} className="min-w-0 flex-1">
      <svg role="img" aria-label={words} width="100%" height={height} viewBox={`0 0 ${width} ${height}`} className="block overflow-visible">
        <title>{words}</title>
        <path d={`M0 ${height - 0.5}H${width}`} stroke="var(--color-shell-border)" />
        {series.map(({ values, name }, i) => {
          if (!values.length) return null;
          const points = values.map((v, n) => [
            inner - (values.length - 1 - n) * step,
            height - 2 - (Math.min(Math.max(v, 0), top) / top) * (height - 4),
          ] as const);
          const path = points.reduce((d, [x, y], n) => {
            if (n === 0) return `M${x.toFixed(1)} ${y.toFixed(1)}`;
            const [px, py] = points[n - 1]!;
            const mid = ((px + x) / 2).toFixed(1);
            return `${d} C${mid} ${py.toFixed(1)} ${mid} ${y.toFixed(1)} ${x.toFixed(1)} ${y.toFixed(1)}`;
          }, "");
          const [lastX, lastY] = points[points.length - 1]!;
          return (
            <g key={name}>
              {series.length === 1 && points.length > 1 && (
                <path d={`${path} L${lastX} ${height} L${points[0]![0].toFixed(1)} ${height}Z`} fill={COLOURS[i]} opacity={0.13} />
              )}
              <path data-line="" d={path} fill="none" stroke={COLOURS[i]} strokeWidth={2} strokeLinecap="round" />
              <circle cx={lastX} cy={lastY} r={4} fill={COLOURS[i]} stroke="var(--color-shell-bg)" strokeWidth={2} />
            </g>
          );
        })}
      </svg>
    </div>
  );
}
