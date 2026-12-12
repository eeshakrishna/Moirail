"use client";

import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { Button, ErrorNote, RetroLoader, Window } from "@/components/ui";
import type { ContradictionStats } from "@/lib/api";
import { fmtNum } from "@/lib/format";
import { useStats } from "@/lib/hooks";
import { useStoryId } from "../StoryShell";

// Chart colours, validated for CVD separation, lightness band and contrast
// against the panel surface (#211b38). Text never wears these.
const SERIES = { found: "#9478f0", resolved: "#1ea5bb" };
const STATUS = { open: "#c99230", resolved: "#2fa37a", dismissed: "#5d5480" };
const GRID = "#3a3160";

function useWidth<T extends HTMLElement>() {
  const ref = useRef<T>(null);
  const [w, setW] = useState(0);
  useEffect(() => {
    if (!ref.current) return;
    const ro = new ResizeObserver(([e]) => setW(e.contentRect.width));
    ro.observe(ref.current);
    return () => ro.disconnect();
  }, []);
  return [ref, w] as const;
}

const niceMax = (v: number) => {
  if (v <= 4) return Math.max(1, Math.ceil(v));
  const p = 10 ** Math.floor(Math.log10(v));
  return [1, 2, 2.5, 5, 10].map((m) => m * p).find((m) => m >= v) ?? v;
};

function Tooltip({ x, y, children }: { x: number; y: number; children: ReactNode }) {
  return (
    <div className="pointer-events-none absolute z-10 min-w-36 -translate-x-1/2 -translate-y-full bg-void/95 px-3 py-2 text-sm shadow-lg ring-1 ring-line"
         style={{ left: x, top: y - 10 }}>
      {children}
    </div>
  );
}

function ChartCard({ title, table, children }: { title: string; table: ReactNode; children: ReactNode }) {
  const [asTable, setAsTable] = useState(false);
  return (
    <Window title={title} icon="bars"
            actions={<Button size="sm" variant="ghost" onClick={() => setAsTable(!asTable)} aria-pressed={asTable}>
              {asTable ? "Chart" : "Table"}
            </Button>}>
      {asTable ? <div className="overflow-x-auto">{table}</div> : children}
    </Window>
  );
}

const th = "pixel py-2 pr-6 text-left text-[8px] uppercase text-fog";
const td = "py-2 pr-6 text-ink [font-variant-numeric:tabular-nums]";

/* ── stat tiles ─────────────────────────────────────────────────────────── */

function Tile({ label, value, hero = false, note }: { label: string; value: number; hero?: boolean; note?: string }) {
  return (
    <div className="panel px-frame p-5">
      <p className="mb-2 text-sm text-mist">{label}</p>
      <p className={`font-semibold text-ink ${hero ? "text-5xl" : "text-3xl"}`}>{fmtNum(value)}</p>
      {note && <p className="terminal mt-1 text-lg text-fog">{note}</p>}
    </div>
  );
}

/* ── status split: one whole, three parts ───────────────────────────────── */

function StatusSplit({ stats }: { stats: ContradictionStats }) {
  const [ref, width] = useWidth<HTMLDivElement>();
  const parts = [
    { key: "open", name: "Open", value: stats.open, color: STATUS.open, ink: "#11111f" },
    { key: "resolved", name: "Resolved", value: stats.by_status.resolved ?? 0, color: STATUS.resolved, ink: "#11111f" },
    { key: "dismissed", name: "Dismissed", value: stats.by_status.ignored ?? 0, color: STATUS.dismissed, ink: "#f1ecfa" },
  ];
  const total = parts.reduce((n, p) => n + p.value, 0);
  const [hover, setHover] = useState<string | null>(null);
  if (!total) return null;
  const gaps = (parts.filter((p) => p.value).length - 1) * 2;

  return (
    <div>
      <div ref={ref} className="relative flex h-7 gap-[2px]" role="img"
           aria-label={parts.map((p) => `${p.name} ${p.value}`).join(", ")}>
        {parts.filter((p) => p.value).map((p) => {
          const w = ((width - gaps) * p.value) / total;
          const share = `${Math.round((p.value / total) * 100)}%`;
          return (
            <div key={p.key} tabIndex={0}
                 onPointerEnter={() => setHover(p.key)} onPointerLeave={() => setHover(null)}
                 onFocus={() => setHover(p.key)} onBlur={() => setHover(null)}
                 className="relative flex items-center rounded-[4px] px-2 outline-offset-2 transition-[filter] hover:brightness-110"
                 style={{ width: w, background: p.color }}>
              {w > 44 && <span className="text-xs font-semibold" style={{ color: p.ink }}>{share}</span>}
              {hover === p.key && (
                <Tooltip x={w / 2} y={0}>
                  <p className="font-semibold text-ink">{p.value} · {share}</p>
                  <p className="text-mist">{p.name}</p>
                </Tooltip>
              )}
            </div>
          );
        })}
      </div>
      <ul className="mt-3 flex flex-wrap gap-x-5 gap-y-1 text-sm text-mist">
        {parts.map((p) => (
          <li key={p.key} className="flex items-center gap-2">
            <span className="h-2.5 w-2.5 rounded-[2px]" style={{ background: p.color }} />
            {p.name} <span className="text-ink">{p.value}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

/* ── contradictions per chapter: horizontal bars ────────────────────────── */

function ChapterBars({ stats }: { stats: ContradictionStats }) {
  const [metric, setMetric] = useState<"count" | "density">("count");
  const [ref, width] = useWidth<HTMLDivElement>();
  const [hover, setHover] = useState<number | null>(null);
  const rows = stats.by_chapter;
  const val = (r: (typeof rows)[number]) => (metric === "count" ? r.contradictions : r.per_1k_words);
  const max = niceMax(Math.max(...rows.map(val), 0));
  const labelW = 64;
  const plotW = Math.max(0, width - labelW - 48);
  const rowH = 34;
  const ticks = [0, max / 2, max];
  const fmt = (v: number) => (metric === "count" ? fmtNum(v) : v.toFixed(v < 10 ? 1 : 0));

  const table = (
    <table className="w-full text-sm">
      <thead><tr><th className={th}>Chapter</th><th className={th}>Contradictions</th><th className={th}>Per 1,000 words</th><th className={th}>Words</th></tr></thead>
      <tbody>{rows.map((r) => (
        <tr key={r.number} className="border-t border-line/50">
          <td className={td}>{r.number}{r.title ? ` · ${r.title}` : ""}</td><td className={td}>{r.contradictions}</td>
          <td className={td}>{r.per_1k_words.toFixed(2)}</td><td className={td}>{fmtNum(r.word_count)}</td>
        </tr>))}
      </tbody>
    </table>
  );

  return (
    <ChartCard title="Contradictions by chapter" table={table}>
      <div className="mb-4 flex gap-1" role="radiogroup" aria-label="Measure">
        {(["count", "density"] as const).map((m) => (
          <button key={m} type="button" role="radio" aria-checked={metric === m} onClick={() => setMetric(m)}
                  className={`terminal px-2 text-lg ${metric === m ? "text-cyan" : "text-fog hover:text-ink"}`}>
            {m === "count" ? "count" : "per 1,000 words"}
          </button>
        ))}
      </div>
      <div ref={ref} className="relative">
        {width > 0 && (
          <svg width={width} height={rows.length * rowH + 24} role="img"
               aria-label={`Contradictions by chapter, ${metric === "count" ? "count" : "per 1,000 words"}`}>
            {ticks.map((t) => {
              const x = labelW + (plotW * t) / max;
              return (
                <g key={t}>
                  <line x1={x} x2={x} y1={0} y2={rows.length * rowH} stroke={GRID} strokeWidth={1} />
                  <text x={x} y={rows.length * rowH + 16} textAnchor="middle" fill="#a39ac8" fontSize={12}
                        style={{ fontVariantNumeric: "tabular-nums" }}>{fmt(t)}</text>
                </g>
              );
            })}
            {rows.map((r, i) => {
              const v = val(r);
              const w = (plotW * v) / max;
              const y = i * rowH + (rowH - 18) / 2;
              const on = hover === r.number;
              return (
                <g key={r.number} tabIndex={0}
                   onPointerEnter={() => setHover(r.number)} onPointerLeave={() => setHover(null)}
                   onFocus={() => setHover(r.number)} onBlur={() => setHover(null)}
                   className="outline-none">
                  <rect x={0} y={i * rowH} width={width} height={rowH} fill={on ? "#30264d" : "transparent"} />
                  <text x={0} y={y + 13} fill="#b9b0d4" fontSize={13}>Ch {r.number}</text>
                  {v > 0 && (
                    <path
                      d={`M${labelW},${y} h${Math.max(0, w - 4)} a4,4 0 0 1 4,4 v10 a4,4 0 0 1 -4,4 h${-Math.max(0, w - 4)} z`}
                      fill={SERIES.found}
                    />
                  )}
                  <text x={labelW + w + 8} y={y + 13} fill="#f1ecfa" fontSize={13} fontWeight={600}>{fmt(v)}</text>
                </g>
              );
            })}
          </svg>
        )}
        {hover !== null && (() => {
          const i = rows.findIndex((r) => r.number === hover);
          const r = rows[i];
          return (
            <Tooltip x={labelW + plotW / 2} y={i * rowH + 4}>
              <p className="font-semibold text-ink">{r.contradictions} contradiction{r.contradictions === 1 ? "" : "s"}</p>
              <p className="text-mist">Chapter {r.number}{r.title ? ` · ${r.title}` : ""}</p>
              <p className="text-mist">{r.per_1k_words.toFixed(2)} per 1,000 words · {fmtNum(r.word_count)} words</p>
            </Tooltip>
          );
        })()}
      </div>
      <p className="mt-3 text-sm text-mist">Dismissed contradictions aren&apos;t counted.</p>
    </ChartCard>
  );
}

/* ── found vs resolved over time: two cumulative lines ──────────────────── */

function Timeline({ stats }: { stats: ContradictionStats }) {
  const [ref, width] = useWidth<HTMLDivElement>();
  const [hover, setHover] = useState<number | null>(null);
  const points = useMemo(() => {
    const out: { day: string; found: number; resolved: number }[] = [];
    for (const p of stats.timeline) {
      const prev = out.at(-1);
      out.push({ day: p.day, found: (prev?.found ?? 0) + p.detected, resolved: (prev?.resolved ?? 0) + p.resolved });
    }
    return out;
  }, [stats.timeline]);

  const fmtDay = (d: string) => new Date(`${d}T00:00:00`).toLocaleDateString("en-US", { month: "short", day: "numeric" });
  const table = (
    <table className="w-full text-sm">
      <thead><tr><th className={th}>Day</th><th className={th}>Found (total)</th><th className={th}>Resolved (total)</th><th className={th}>Found that day</th><th className={th}>Resolved that day</th></tr></thead>
      <tbody>{points.map((p, i) => (
        <tr key={p.day} className="border-t border-line/50">
          <td className={td}>{fmtDay(p.day)}</td><td className={td}>{p.found}</td><td className={td}>{p.resolved}</td>
          <td className={td}>{stats.timeline[i].detected}</td><td className={td}>{stats.timeline[i].resolved}</td>
        </tr>))}
      </tbody>
    </table>
  );

  if (points.length < 2) {
    return (
      <ChartCard title="Found and resolved over time" table={table}>
        <p className="text-mist">
          The trend line appears once there is activity on more than one day.
          {points.length === 1 && ` So far: ${points[0].found} found, ${points[0].resolved} resolved on ${fmtDay(points[0].day)}.`}
        </p>
      </ChartCard>
    );
  }

  const H = 220, padL = 36, padR = 90, padT = 12, padB = 28;
  const plotW = Math.max(0, width - padL - padR);
  const plotH = H - padT - padB;
  const max = niceMax(Math.max(...points.map((p) => p.found), 1));
  const X = (i: number) => padL + (plotW * i) / (points.length - 1);
  const Y = (v: number) => padT + plotH - (plotH * v) / max;
  const path = (k: "found" | "resolved") => points.map((p, i) => `${i ? "L" : "M"}${X(i)},${Y(p[k])}`).join(" ");
  const yTicks = [0, max / 2, max].filter((t, i, a) => a.indexOf(t) === i && Number.isInteger(t));
  const last = points[points.length - 1];
  // end labels: keep them apart only if the line ends are far enough apart; otherwise one label + legend
  const apart = Math.abs(Y(last.found) - Y(last.resolved)) >= 16;

  return (
    <ChartCard title="Found and resolved over time" table={table}>
      <ul className="mb-3 flex gap-5 text-sm text-mist">
        <li className="flex items-center gap-2"><span className="h-0.5 w-4" style={{ background: SERIES.found }} />Found (total)</li>
        <li className="flex items-center gap-2"><span className="h-0.5 w-4" style={{ background: SERIES.resolved }} />Resolved (total)</li>
      </ul>
      <div ref={ref} className="relative">
        {width > 0 && (
          <svg width={width} height={H} role="img" aria-label="Contradictions found and resolved over time"
               onPointerMove={(e) => {
                 const box = (e.currentTarget as SVGSVGElement).getBoundingClientRect();
                 const i = Math.round(((e.clientX - box.left - padL) / plotW) * (points.length - 1));
                 setHover(Math.max(0, Math.min(points.length - 1, i)));
               }}
               onPointerLeave={() => setHover(null)}>
            {yTicks.map((t) => (
              <g key={t}>
                <line x1={padL} x2={padL + plotW} y1={Y(t)} y2={Y(t)} stroke={GRID} strokeWidth={1} />
                <text x={padL - 8} y={Y(t) + 4} textAnchor="end" fill="#a39ac8" fontSize={12}>{t}</text>
              </g>
            ))}
            {[0, points.length - 1].map((i) => (
              <text key={i} x={X(i)} y={H - 8} textAnchor={i ? "end" : "start"} fill="#a39ac8" fontSize={12}>{fmtDay(points[i].day)}</text>
            ))}
            <path d={`${path("found")} L${X(points.length - 1)},${Y(0)} L${X(0)},${Y(0)} Z`} fill={SERIES.found} opacity={0.1} />
            <path d={path("found")} fill="none" stroke={SERIES.found} strokeWidth={2} strokeLinejoin="round" strokeLinecap="round" />
            <path d={path("resolved")} fill="none" stroke={SERIES.resolved} strokeWidth={2} strokeLinejoin="round" strokeLinecap="round" />
            {(["found", "resolved"] as const).map((k) => (
              <circle key={k} cx={X(points.length - 1)} cy={Y(last[k])} r={4} fill={SERIES[k]} stroke="#211b38" strokeWidth={2} />
            ))}
            <text x={X(points.length - 1) + 10} y={Y(last.found) + 4} fill="#f1ecfa" fontSize={13}>{last.found} found</text>
            {apart && <text x={X(points.length - 1) + 10} y={Y(last.resolved) + 4} fill="#f1ecfa" fontSize={13}>{last.resolved} resolved</text>}
            {hover !== null && (
              <g pointerEvents="none">
                <line x1={X(hover)} x2={X(hover)} y1={padT} y2={padT + plotH} stroke="#b9b0d4" strokeWidth={1} />
                {(["found", "resolved"] as const).map((k) => (
                  <circle key={k} cx={X(hover)} cy={Y(points[hover][k])} r={4} fill={SERIES[k]} stroke="#211b38" strokeWidth={2} />
                ))}
              </g>
            )}
          </svg>
        )}
        {hover !== null && (
          <Tooltip x={Math.min(Math.max(X(hover), 80), width - 80)} y={padT + 4}>
            <p className="mb-1 text-mist">{fmtDay(points[hover].day)}</p>
            {(["found", "resolved"] as const).map((k) => (
              <p key={k} className="flex items-center gap-2">
                <span className="h-0.5 w-3" style={{ background: SERIES[k] }} />
                <span className="font-semibold text-ink">{points[hover][k]}</span>
                <span className="text-mist">{k}</span>
              </p>
            ))}
          </Tooltip>
        )}
      </div>
    </ChartCard>
  );
}

/* ── the page ───────────────────────────────────────────────────────────── */

export function StatsView() {
  const storyId = useStoryId();
  const { data: stats, error, mutate } = useStats(storyId);
  if (error) return <ErrorNote error={error} onRetry={() => mutate()} />;
  if (!stats) return <RetroLoader label="Tallying the ledger" />;

  const resolved = stats.by_status.resolved ?? 0;
  const dismissed = stats.by_status.ignored ?? 0;
  const total = stats.open + resolved + dismissed;

  return (
    <div className="space-y-6">
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <Tile label="Open contradictions" value={stats.open} hero />
        <Tile label="Resolved" value={resolved} note={total ? `${Math.round((resolved / total) * 100)}% of all found` : undefined} />
        <Tile label="Dismissed" value={dismissed} />
        <Tile label="Passage pairs checked" value={stats.pairs_checked} />
      </div>

      {total > 0 && (
        <Window title="Where things stand" icon="journal">
          <StatusSplit stats={stats} />
        </Window>
      )}

      <div className="grid gap-6 xl:grid-cols-2">
        {stats.by_chapter.length > 0 && <ChapterBars stats={stats} />}
        <Timeline stats={stats} />
      </div>
    </div>
  );
}
