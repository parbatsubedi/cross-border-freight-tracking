"use client";

import { useMemo, useRef, useState } from "react";
import { fmtDateTime, fmtNumber, fmtTime } from "@/lib/format";

export interface TempPoint {
  t: string; // ISO time
  v: number;
}

const W = 720;
const H = 200;
const M = { top: 12, right: 16, bottom: 26, left: 40 };

/**
 * Single-series line chart of container temperature with the allowed band shaded.
 * Out-of-range readings are marked in the critical status colour *with* an icon in the tooltip/table,
 * so meaning never relies on colour alone. A table view is available below the plot.
 */
export function TempChart({ points, min, max, locale, label }: { points: TempPoint[]; min: number | null; max: number | null; locale: string; label: string }) {
  const svgRef = useRef<SVGSVGElement>(null);
  const [hover, setHover] = useState<number | null>(null);

  const geo = useMemo(() => {
    const ts = points.map((p) => new Date(p.t).getTime());
    const vs = points.map((p) => p.v);
    const lo = Math.min(...vs, min ?? Infinity) - 1;
    const hi = Math.max(...vs, max ?? -Infinity) + 1;
    const t0 = Math.min(...ts);
    const t1 = Math.max(...ts, t0 + 1);
    const x = (t: number) => M.left + ((t - t0) / (t1 - t0)) * (W - M.left - M.right);
    const y = (v: number) => M.top + (1 - (v - lo) / (hi - lo)) * (H - M.top - M.bottom);
    const step = (hi - lo) / 4;
    const yTicks = [0, 1, 2, 3, 4].map((i) => lo + i * step);
    const xTicks = [0, 0.25, 0.5, 0.75, 1].map((f) => t0 + f * (t1 - t0));
    return { ts, x, y, yTicks, xTicks };
  }, [points, min, max]);

  if (points.length < 2) return null;
  const out = (v: number) => (min !== null && v < min) || (max !== null && v > max);
  const path = points.map((p, i) => `${i ? "L" : "M"}${geo.x(geo.ts[i]).toFixed(1)},${geo.y(p.v).toFixed(1)}`).join("");

  const onMove = (e: React.PointerEvent<SVGSVGElement>) => {
    const rect = svgRef.current!.getBoundingClientRect();
    const px = ((e.clientX - rect.left) / rect.width) * W;
    let best = 0;
    for (let i = 1; i < points.length; i++) if (Math.abs(geo.x(geo.ts[i]) - px) < Math.abs(geo.x(geo.ts[best]) - px)) best = i;
    setHover(best);
  };

  const h = hover !== null ? points[hover] : null;
  const hx = hover !== null ? geo.x(geo.ts[hover]) : 0;

  return (
    <div className="relative">
      <svg ref={svgRef} viewBox={`0 0 ${W} ${H}`} className="w-full" role="img" aria-label={label}
           onPointerMove={onMove} onPointerLeave={() => setHover(null)}>
        <rect x={0} y={0} width={W} height={H} fill="var(--viz-surface)" />
        {min !== null && max !== null && (
          <rect x={M.left} width={W - M.left - M.right} y={geo.y(max)} height={geo.y(min) - geo.y(max)} fill="var(--viz-band)" />
        )}
        {geo.yTicks.map((v, i) => (
          <g key={i}>
            <line x1={M.left} x2={W - M.right} y1={geo.y(v)} y2={geo.y(v)} stroke="var(--viz-grid)" strokeWidth={1} />
            <text x={M.left - 6} y={geo.y(v) + 4} textAnchor="end" fontSize={11} fill="var(--viz-text-2)">{fmtNumber(v, locale, 0)}°</text>
          </g>
        ))}
        {[min, max].map((b, i) => b !== null && (
          <text key={i} x={W - M.right} y={geo.y(b) + (i === 0 ? 12 : -4)} textAnchor="end" fontSize={11} fill="var(--viz-text-2)">
            {fmtNumber(b, locale)} °C
          </text>
        ))}
        <line x1={M.left} x2={W - M.right} y1={H - M.bottom} y2={H - M.bottom} stroke="var(--viz-axis)" />
        {geo.xTicks.map((t, i) => (
          <text key={i} x={geo.x(t)} y={H - 8} textAnchor={i === 0 ? "start" : i === 4 ? "end" : "middle"} fontSize={11} fill="var(--viz-text-2)">
            {fmtTime(new Date(t).toISOString(), locale)}
          </text>
        ))}
        <path d={path} fill="none" stroke="var(--viz-series-1)" strokeWidth={2} strokeLinejoin="round" />
        {points.map((p, i) => out(p.v) && (
          <circle key={i} cx={geo.x(geo.ts[i])} cy={geo.y(p.v)} r={4} fill="var(--status-critical)" stroke="var(--viz-surface)" strokeWidth={2} />
        ))}
        {h && (
          <g pointerEvents="none">
            <line x1={hx} x2={hx} y1={M.top} y2={H - M.bottom} stroke="var(--viz-axis)" />
            <circle cx={hx} cy={geo.y(h.v)} r={5} fill="var(--viz-series-1)" stroke="var(--viz-surface)" strokeWidth={2} />
          </g>
        )}
      </svg>
      {h && (
        <div className="pointer-events-none absolute top-1 rounded-md bg-slate-900 px-2 py-1 text-xs text-white shadow"
             style={{ left: `${(hx / W) * 100}%`, transform: hx > W / 2 ? "translateX(-105%)" : "translateX(5%)" }}>
          <div>{fmtDateTime(h.t, locale)}</div>
          <div className="font-semibold tabular-nums">{out(h.v) ? "⚠ " : ""}{fmtNumber(h.v, locale)} °C</div>
        </div>
      )}
      <details className="mt-2 text-xs text-slate-500">
        <summary className="cursor-pointer">Table</summary>
        <table className="mt-2 w-full max-w-sm">
          <tbody>
            {points.slice(-50).map((p, i) => (
              <tr key={i} className="border-b border-slate-100">
                <td className="py-0.5">{fmtDateTime(p.t, locale)}</td>
                <td className="py-0.5 text-right tabular-nums">{out(p.v) ? "⚠ " : ""}{fmtNumber(p.v, locale)} °C</td>
              </tr>
            ))}
          </tbody>
        </table>
      </details>
    </div>
  );
}
