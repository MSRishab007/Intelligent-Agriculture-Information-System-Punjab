import { useState } from "react";
import type { AdapterCase, Metric } from "../lib/api";
import { type Tone, WATER } from "../lib/colors";
import { cx, metricValue } from "../lib/format";

const statusFill = { met: "bg-success", partial: "bg-warn", below: "bg-danger" } as const;

/** Bullet bar: value against the rubric's floor and target ticks on one shared axis. */
export function BulletBar({ metric }: { metric: Metric }) {
  const floor = metric.floor ?? 0;
  const target = metric.target ?? 1;
  const domain = metric.id === "M17" ? 3 : metric.lower_is_better ? Math.max(floor, metric.value) : Math.max(1, metric.value);
  const at = (v: number) => `${Math.min(100, (v / domain) * 100)}%`;
  return (
    <div
      className="relative h-5"
      role="img"
      aria-label={`${metric.name}: ${metricValue(metric.id, metric.value)}, floor ${floor}, target ${target}`}
    >
      <div className="absolute inset-x-0 top-1.5 h-2 rounded-pill bg-surface-sunk" />
      <div
        className={cx("absolute left-0 top-1.5 h-2 origin-left animate-grow rounded-pill", statusFill[metric.status ?? "met"])}
        style={{ width: `max(${at(metric.value)}, 0.5rem)` }}
      />
      <span className="absolute top-0 h-5 w-px bg-line-strong" style={{ left: at(floor) }} title={`Floor ${floor}`} />
      <span className="absolute top-0 h-5 w-0.5 bg-ink" style={{ left: `calc(${at(target)} - 1px)` }} title={`Target ${target}`} />
    </div>
  );
}

/** Horizontal bar with a target line, for per-agent F1. */
export function ScoreBar({ value, target, label }: { value: number; target: number; label: string }) {
  return (
    <div className="relative h-5" role="img" aria-label={`${label}: ${value.toFixed(3)} against a target of ${target}`}>
      <div className="absolute inset-x-0 top-1.5 h-2 rounded-pill bg-surface-sunk" />
      <div className="absolute left-0 top-1.5 h-2 origin-left animate-grow rounded-pill bg-accent" style={{ width: `${value * 100}%` }} />
      <span className="absolute top-0 h-5 w-0.5 bg-ink" style={{ left: `calc(${target * 100}% - 1px)` }} title={`Target ${target}`} />
    </div>
  );
}

/** Per-case F1: adapter as a column, base model as a marker on the same axis. */
export function AdapterChart({ cases }: { cases: AdapterCase[] }) {
  const [active, setActive] = useState<number | null>(null);
  const W = 640, H = 220, left = 34, right = 8, top = 12, bottom = 34;
  const plotW = W - left - right, plotH = H - top - bottom;
  const band = plotW / Math.max(cases.length, 1);
  const barW = Math.min(18, band - 6);
  const y = (v: number) => top + plotH * (1 - v);
  const split = cases.findIndex((c) => c.pdf_file.includes("kharif"));
  const focus = active !== null ? cases[active] : null;

  return (
    <figure className="relative">
      <figcaption className="mb-3 flex flex-wrap items-center gap-x-5 gap-y-1 text-sm text-muted">
        <span className="flex items-center gap-2"><span aria-hidden className="h-3 w-3 rounded-sm bg-series-adapter" />QLoRA adapter</span>
        <span className="flex items-center gap-2"><span aria-hidden className="h-1 w-4 rounded-pill bg-series-base" />Base model</span>
      </figcaption>
      <svg viewBox={`0 0 ${W} ${H}`} className="w-full" role="img" aria-label="F1 per held-out case, adapter against base model">
        {[0, 0.5, 1].map((tick) => (
          <g key={tick}>
            <line x1={left} x2={W - right} y1={y(tick)} y2={y(tick)} className="stroke-line" strokeWidth={1} />
            <text x={left - 8} y={y(tick) + 4} textAnchor="end" className="fill-muted text-[11px] tabular">{tick.toFixed(1)}</text>
          </g>
        ))}
        {split > 0 && (
          <line x1={left + band * split} x2={left + band * split} y1={top} y2={H - bottom + 22} className="stroke-line-strong" strokeDasharray="3 3" />
        )}
        {cases.map((c, i) => {
          const cx0 = left + band * i + band / 2;
          const h = Math.max(plotH * c.adapter_f1, 0);
          return (
            <g key={c.case_id} onMouseEnter={() => setActive(i)} onMouseLeave={() => setActive(null)} onFocus={() => setActive(i)} onBlur={() => setActive(null)} tabIndex={0}
               aria-label={`Case ${i + 1}: adapter ${c.adapter_f1.toFixed(2)}, base ${c.base_f1.toFixed(2)}`} className="outline-none">
              <rect x={left + band * i} y={top} width={band} height={plotH + 20} className={active === i ? "fill-surface-sunk" : "fill-transparent"} />
              {h > 0
                ? <path d={`M${cx0 - barW / 2},${y(0)} v${-(h - 4)} q0,-4 4,-4 h${barW - 8} q4,0 4,4 v${h - 4} z`} className="fill-series-adapter" />
                : <rect x={cx0 - barW / 2} y={y(0) - 2} width={barW} height={2} className="fill-series-adapter" />}
              <rect x={cx0 - barW / 2 - 2} y={y(c.base_f1) - 2.5} width={barW + 4} height={5} rx={2.5} className="fill-series-base stroke-surface" strokeWidth={2} />
              <text x={cx0} y={H - bottom + 14} textAnchor="middle" className="fill-muted text-[10px] tabular">{i + 1}</text>
            </g>
          );
        })}
        {split > 0 && (
          <>
            <text x={left + (band * split) / 2} y={H - 4} textAnchor="middle" className="fill-muted text-[11px]">Rabi handbook cases</text>
            <text x={left + band * split + (band * (cases.length - split)) / 2} y={H - 4} textAnchor="middle" className="fill-muted text-[11px]">Kharif handbook cases</text>
          </>
        )}
      </svg>
      {focus && (
        <div className="pointer-events-none absolute right-2 top-9 rounded-md border border-line bg-surface px-3 py-2 text-xs shadow-raised">
          <p className="font-semibold text-ink">{focus.case_id}, {focus.pdf_file.split("/").pop()} p.{focus.pdf_page}</p>
          <p className="tabular mt-1 text-muted">Adapter {focus.adapter_f1.toFixed(3)}, base {focus.base_f1.toFixed(3)}, {focus.ref_fields} reference fields</p>
        </div>
      )}
    </figure>
  );
}

/** Single-series trend with a hover crosshair. `points` may contain gaps (null). */
export function TrendChart({ points, unit, label, format, compact = false, tone = WATER }: {
  points: { year: number; value: number | null }[]; unit: string; label: string; format: (v: number) => string; compact?: boolean; tone?: Tone;
}) {
  const [active, setActive] = useState<number | null>(null);
  const data = points.filter((p): p is { year: number; value: number } => p.value !== null);
  if (data.length < 2) return <p className="py-10 text-sm text-muted">Not enough years of data to draw a trend.</p>;
  const W = compact ? 420 : 640, H = 240, left = 8, right = 8, top = 16, bottom = 26;  // compact: narrow cards keep labels legible
  const years = data.map((p) => p.year), values = data.map((p) => p.value);
  const y0 = Math.min(...years), y1 = Math.max(...years);
  const max = Math.max(...values), min = Math.min(0, Math.min(...values));
  const x = (year: number) => left + ((year - y0) / (y1 - y0)) * (W - left - right);
  const y = (v: number) => top + (1 - (v - min) / (max - min || 1)) * (H - top - bottom);
  const path = data.map((p, i) => `${i ? "L" : "M"}${x(p.year).toFixed(1)},${y(p.value).toFixed(1)}`).join(" ");
  const focus = active !== null ? data[active] : data[data.length - 1];
  const ticks = [y0, Math.round((y0 + y1) / 2), y1];
  return (
    <figure>
      <figcaption className="flex items-baseline justify-between gap-3">
        <span className="tabular font-display text-2xl font-semibold text-ink">{format(focus.value)} <span className="text-sm font-normal text-muted">{unit}</span></span>
        <span className="tabular text-sm text-muted">{focus.year}{active === null ? ", latest" : ""}</span>
      </figcaption>
      <svg viewBox={`0 0 ${W} ${H}`} className="mt-2 w-full touch-none" role="img"
           aria-label={`${label}, ${y0} to ${y1}. Latest ${format(data[data.length - 1].value)} ${unit}; highest ${format(max)} ${unit}.`}
           onPointerMove={(e) => {
             const box = e.currentTarget.getBoundingClientRect();
             const year = y0 + ((e.clientX - box.left) / box.width * W - left) / (W - left - right) * (y1 - y0);
             setActive(data.reduce((best, p, i) => (Math.abs(p.year - year) < Math.abs(data[best].year - year) ? i : best), 0));
           }}
           onPointerLeave={() => setActive(null)}>
        {[0, 0.5, 1].map((t) => (
          <line key={t} x1={left} x2={W - right} y1={top + t * (H - top - bottom)} y2={top + t * (H - top - bottom)} className="stroke-line" strokeWidth={1} />
        ))}
        <path d={`${path} L${x(y1)},${y(min)} L${x(y0)},${y(min)} Z`} className={tone.area} />
        <path d={path} fill="none" className={tone.stroke} strokeWidth={2.5} strokeLinejoin="round" strokeLinecap="round" />
        {active !== null && <line x1={x(focus.year)} x2={x(focus.year)} y1={top} y2={H - bottom} className="stroke-line-strong" strokeWidth={1} />}
        <circle cx={x(focus.year)} cy={y(focus.value)} r={5} className={cx(tone.dot, "stroke-surface")} strokeWidth={2.5} />
        {ticks.map((year, i) => (
          <text key={year} x={x(year)} y={H - 6} textAnchor={i === 0 ? "start" : i === 2 ? "end" : "middle"} className="fill-muted text-[12px] tabular">{year}</text>
        ))}
      </svg>
    </figure>
  );
}

/** Ranked horizontal bars with the value written beside each bar. */
export function RankBars({ rows, format, onSelect, selected }: {
  rows: { label: string; value: number; note?: string; bar?: string }[]; format: (v: number) => string;
  onSelect?: (label: string) => void; selected?: string;
}) {
  const max = Math.max(...rows.map((r) => r.value), 1);
  return (
    <ul className="space-y-2.5">
      {rows.map((row) => {
        const body = (
          <>
            <div className="flex items-baseline justify-between gap-3 text-sm">
              <span className={cx("truncate", selected === row.label ? "font-semibold text-ink underline decoration-2 underline-offset-4" : "font-medium text-ink")}>{row.label}</span>
              <span className="tabular shrink-0 text-muted"><span className="font-semibold text-ink">{format(row.value)}</span>{row.note ? ` ${row.note}` : ""}</span>
            </div>
            <div className="mt-1 h-2 rounded-pill bg-surface-sunk">
              <div className={cx("h-2 origin-left animate-grow rounded-pill", row.bar ?? "bg-accent")} style={{ width: `max(${(row.value / max) * 100}%, 0.25rem)` }} />
            </div>
          </>
        );
        return (
          <li key={row.label}>
            {onSelect
              ? <button onClick={() => onSelect(row.label)} aria-pressed={selected === row.label} className="block w-full rounded-sm text-left">{body}</button>
              : body}
          </li>
        );
      })}
    </ul>
  );
}
